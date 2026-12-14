import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tasks

DAY = dt.date(2026, 12, 11)
SAMPLE = ("---\ndate: 12.11.2026\n---\n## Work\n"
          "- [ ] [[Example Client|Client]] installation\n"
          "\t- [x] Café ☕ setup\n\t- [ ] Verify\n"
          "## Carried Over\n- [X] Prior task\n"
          "## Personal\n- [ ] Keep private\n").encode()


class TaskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name)
        self.folder = self.vault / "Daily"
        self.folder.mkdir()
        self.cfg = (self.vault, self.folder, "{month}.{day}.{year} - Daily Notes.md", ["Work", "Carried Over"])
        self.path = self.folder / tasks.filename(self.cfg[2], DAY)
        self.path.write_bytes(SAMPLE)

    def read(self, **kwargs):
        return tasks.read_note(self.cfg, today=DAY, **kwargs)

    def edit(self, note, row, checked, **kwargs):
        return tasks.set_checked(self.cfg, note["path"], note["revision"], row["offset"], checked, today=DAY, **kwargs)

    def test_nested_sections_and_alias(self):
        rows = self.read()["tasks"]
        self.assertEqual([r["depth"] for r in rows], [0, 1, 1, 0])
        self.assertEqual(rows[0]["text"], "Client installation")
        self.assertEqual(len(rows), 4)
        self.assertTrue(rows[-1]["checked"])

    def test_toggle_changes_exactly_one_byte(self):
        note = self.read()
        row = note["tasks"][2]  # Offset follows non-ASCII text.
        self.edit(note, row, True)
        expected = bytearray(SAMPLE)
        expected[row["offset"]] = ord("x")
        self.assertEqual(self.path.read_bytes(), bytes(expected))
        note = self.read()
        self.edit(note, note["tasks"][2], False)
        self.assertEqual(self.path.read_bytes(), SAMPLE)

    def test_parent_does_not_change_children(self):
        note = self.read()
        result = self.edit(note, note["tasks"][0], True)
        self.assertFalse(result["tasks"][2]["checked"])

    def test_stale_revision_preserves_external_edit(self):
        note = self.read()
        changed = SAMPLE + b"\nExternal edit\n"
        self.path.write_bytes(changed)
        with self.assertRaisesRegex(ValueError, "changed elsewhere"):
            self.edit(note, note["tasks"][0], True)
        self.assertEqual(self.path.read_bytes(), changed)

    def test_duplicate_text_targets_exact_row(self):
        self.path.write_text("## Work\n- [ ] Same\n- [ ] Same\n")
        note = self.read()
        result = self.edit(note, note["tasks"][1], True)
        self.assertEqual([r["checked"] for r in result["tasks"]], [False, True])

    def test_crlf_and_no_final_newline_preserved(self):
        content = b"## Work\r\n- [ ] First\r\n- [ ] Last"
        self.path.write_bytes(content)
        note = self.read()
        self.edit(note, note["tasks"][1], True)
        self.assertEqual(self.path.read_bytes(), b"## Work\r\n- [ ] First\r\n- [x] Last")

    def test_fences_comments_frontmatter_and_other_sections(self):
        data = b"---\n- [ ] yaml\n---\n## Work\n```md\n- [ ] code\n## Personal\n```\n<!--\n- [ ] comment\n-->\n- [ ] real\n## Notes\n- [ ] not work\n"
        self.assertEqual([r["text"] for r in tasks.parse(data, ["Work"])], ["real"])

    def test_nested_fence_and_subheading(self):
        data = b"## Work\n### Client\n  ~~~\n- [ ] hidden\n  ~~~\n  - [ ] visible\n"
        self.assertEqual([r["text"] for r in tasks.parse(data, ["Work"])], ["visible"])

    def test_missing_today_requires_explicit_fallback(self):
        tomorrow = DAY + dt.timedelta(days=1)
        note = tasks.read_note(self.cfg, today=tomorrow)
        self.assertFalse(note["exists"])
        note = tasks.read_note(self.cfg, latest=True, today=tomorrow)
        self.assertTrue(note["historical"])
        self.assertEqual(note["path"], str(self.path))

    def test_weekly_prepared_monday_is_available_on_sunday(self):
        sunday = DAY + dt.timedelta(days=2)
        monday = sunday + dt.timedelta(days=1)
        archive = self.folder / "Archived"
        archive.mkdir()
        self.path.rename(archive / self.path.name)
        prepared = self.folder / tasks.filename(self.cfg[2], monday)
        prepared.write_bytes(SAMPLE)
        self.assertFalse(tasks.read_note(self.cfg, today=sunday)["exists"])
        note = tasks.read_note(self.cfg, latest=True, today=sunday)
        self.assertEqual(note["path"], str(prepared))
        self.assertTrue(note["upcoming"])
        self.assertFalse(note["historical"])
        row = note["tasks"][0]
        result = tasks.set_checked(self.cfg, note["path"], note["revision"], row["offset"], True, latest=True, today=sunday)
        self.assertTrue(result["tasks"][0]["checked"])
        self.assertEqual((archive / self.path.name).read_bytes(), SAMPLE)

    def test_latest_uses_calendar_order_not_filename_or_mtime(self):
        self.path.unlink()
        older = self.folder / "12.9.2026 - Daily Notes.md"
        newer = self.folder / "12.10.2026 - Daily Notes.md"
        newer.write_bytes(SAMPLE)
        older.write_bytes(SAMPLE)
        self.assertEqual(self.read(latest=True)["path"], str(newer))

    def test_latest_with_no_matching_note_stays_missing(self):
        self.path.unlink()
        note = self.read(latest=True)
        self.assertFalse(note["exists"])
        self.assertEqual(note["date"], DAY.isoformat())

    def test_midnight_rejects_old_target(self):
        note = self.read()
        with self.assertRaisesRegex(ValueError, "date or note changed"):
            tasks.set_checked(self.cfg, note["path"], note["revision"], note["tasks"][0]["offset"], True, today=DAY + dt.timedelta(days=1))

    def test_invalid_offset_cannot_edit_other_text(self):
        note = self.read()
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            self.edit(note, {"offset": 0}, True)
        self.assertEqual(self.path.read_bytes(), SAMPLE)

    def test_symlink_is_rejected(self):
        target = self.vault / "other.md"
        self.path.rename(target)
        self.path.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "regular file"):
            self.read()

    def test_config_cannot_escape_vault(self):
        cfg = self.vault / "config.json"
        cfg.write_text(json.dumps({"vault": str(self.vault), "dailyFolder": ".."}))
        with self.assertRaisesRegex(ValueError, "inside the vault"):
            tasks.config(cfg)

    def test_padded_filename_supported(self):
        self.assertEqual(tasks.filename("{year}-{month02}-{day02}.md", dt.date(2026, 1, 2)), "2026-01-02.md")

    def test_markup_is_data_and_ui_uses_plain_text(self):
        data = b'## Work\n- [ ] <img src="https://example.invalid/tracker">\n'
        self.assertEqual(tasks.parse(data, ["Work"])[0]["text"], '<img src="https://example.invalid/tracker">')
        qml = (Path(__file__).resolve().parents[1] / "BarWidget.qml").read_text()
        self.assertEqual(qml.count("Text {"), qml.count("textFormat: Text.PlainText"))
        self.assertIn('tooltipText: strings.t("tooltip")', qml)

    def test_large_note_rejected(self):
        self.path.write_bytes(b"a" * (tasks.MAX_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "too large"):
            self.read()


if __name__ == "__main__":
    unittest.main()
