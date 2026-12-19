import datetime as dt
import json
import os
import shutil
import shlex
from unittest.mock import patch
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
        self.cfg = (self.vault, self.folder, "{month}.{day}.{year} - Daily Notes.md", ["Work", "Carried Over"], False, ["Personal"])
        self.path = self.folder / tasks.filename(self.cfg[2], DAY)
        self.path.write_bytes(SAMPLE)
        # Exercise the production CLI request and JS callback with a test-only
        # Obsidian simulator; no production direct-write path exists.
        binary = self.vault / "bin"
        binary.mkdir()
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is required for the Obsidian integration tests")
        cli = binary / "obsidian"
        fake = Path(__file__).with_name("fake_obsidian.cjs")
        cli.write_text("#!/bin/sh\nexec " + shlex.quote(node) + " " + shlex.quote(str(fake)) + ' "$@"\n')
        cli.chmod(0o700)
        self.environment = patch.dict(os.environ, {"PATH": str(binary) + os.pathsep + os.environ["PATH"], "OBSI_BAR_TEST_VAULT": str(self.vault)})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def read(self, **kwargs):
        return tasks.read_note(self.cfg, today=DAY, **kwargs)

    def edit(self, note, row, checked, **kwargs):
        return tasks.set_checked(self.cfg, note["path"], note["revision"], row["offset"], checked, today=DAY, **kwargs)

    def test_setup_saves_valid_config_and_preserves_other_keys(self):
        location = self.vault / "settings.json"
        location.write_text(json.dumps({"extra": "preserved"}))
        saved = tasks.save_settings(location, str(self.vault), "Daily",
                                    "{month}.{day}.{year} - Daily Notes.md", "Work, Carried Over")
        self.assertEqual(saved["sections"], ["Work", "Carried Over"])
        self.assertEqual(json.loads(location.read_text())["extra"], "preserved")
        self.assertEqual(tasks.config(location), self.cfg)
        self.assertFalse(tasks.settings(location)["hideCompleted"])
        self.assertEqual(tasks.settings(location)["personalSections"], ["Personal"])

    def test_hide_completed_preference_round_trips(self):
        location = self.vault / "settings.json"
        fields = (location, str(self.vault), "Daily", self.cfg[2], "Work, Carried Over")
        tasks.save_settings(*fields, hide_completed=True)
        tasks.save_settings(*fields)
        self.assertTrue(tasks.settings(location)["hideCompleted"])
        cfg = tasks.config(location)
        note = tasks.read_note(cfg, today=DAY)
        self.assertTrue(note["hideCompleted"])
        self.assertTrue(any(row["checked"] for row in note["tasks"]))
        tasks.save_settings(*fields, hide_completed=False)
        self.assertFalse(tasks.settings(location)["hideCompleted"])

    def test_custom_personal_headings_round_trip_and_support_edits(self):
        location = self.vault / "settings.json"
        fields = (location, str(self.vault), "Daily", self.cfg[2], "Work, Carried Over")
        tasks.save_settings(*fields, personal_sections="Home, Errands")
        tasks.save_settings(*fields)
        self.assertEqual(tasks.settings(location)["personalSections"], ["Home", "Errands"])
        self.cfg = tasks.config(location)
        self.path.write_bytes(SAMPLE + b"## Home\n- [ ] Water plants\n## Errands\n- [ ] Buy batteries\n")
        note = self.read()
        self.assertEqual(note["personalSections"], ["Home", "Errands"])
        self.assertEqual([r["section"] for r in note["tasks"]], ["Work"] * 3 + ["Carried Over", "Home", "Errands"])
        result = self.edit(note, note["tasks"][-1], True)
        self.assertTrue(result["tasks"][-1]["checked"])

    def test_setup_starts_with_defaults_without_config(self):
        location = self.vault / "new-settings.json"
        self.assertFalse(location.exists())
        self.assertEqual(tasks.settings(location)["sections"], ["Work", "Carried Over"])
        tasks.save_settings(location, str(self.vault), "Daily", "{year}.md", "Work")
        self.assertEqual(tasks.settings(location)["sections"], ["Work"])

    def test_setup_rejects_invalid_folder_without_changing_config(self):
        location = self.vault / "settings.json"
        location.write_text('{"vault":"old"}')
        with self.assertRaises((ValueError, OSError)):
            tasks.save_settings(location, str(self.vault), "Missing", "{year}.md", "Work")
        self.assertEqual(location.read_text(), '{"vault":"old"}')

    def test_nested_sections_and_alias(self):
        rows = self.read()["tasks"]
        self.assertEqual([r["depth"] for r in rows], [0, 1, 1, 0, 0])
        self.assertEqual(rows[0]["text"], "Client installation")
        self.assertEqual([r["section"] for r in rows], ["Work"] * 3 + ["Carried Over", "Personal"])
        self.assertTrue(rows[3]["checked"])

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

    def test_growth_after_descriptor_stat_is_bounded(self):
        real_fstat = tasks.os.fstat
        def grow_after_check(fd):
            info = real_fstat(fd)
            self.path.write_bytes(b"a" * (tasks.MAX_BYTES + 100))
            return info
        with patch.object(tasks.os, "fstat", side_effect=grow_after_check):
            with self.assertRaisesRegex(ValueError, "too large"):
                self.read()

    def test_replacement_before_open_is_checked_on_opened_descriptor(self):
        real_open = tasks.os.open
        def replace_before_open(path, flags):
            self.path.write_bytes(b"a" * (tasks.MAX_BYTES + 1))
            return real_open(path, flags)
        with patch.object(tasks.os, "open", side_effect=replace_before_open):
            with self.assertRaisesRegex(ValueError, "too large"):
                self.read()

    def test_replacement_after_open_reads_original_descriptor(self):
        real_open = tasks.os.open
        def replace_after_open(path, flags):
            fd = real_open(path, flags)
            self.path.rename(self.vault / "original.md")
            self.path.write_bytes(b"a" * (tasks.MAX_BYTES + 1))
            return fd
        with patch.object(tasks.os, "open", side_effect=replace_after_open):
            note = self.read()
        self.assertEqual(note["revision"], tasks.digest(SAMPLE))

    def test_fifo_rejected_without_blocking(self):
        self.path.unlink()
        os.mkfifo(self.path)
        with self.assertRaisesRegex(ValueError, "regular file"):
            self.read()

    def test_intervening_edit_at_obsidian_process_callback_is_preserved(self):
        note = self.read()
        with patch.dict(os.environ, {"OBSI_BAR_TEST_BEFORE_PROCESS": "\nExternal change\n"}):
            with self.assertRaisesRegex(ValueError, "changed in Obsidian"):
                self.edit(note, note["tasks"][0], True)
        self.assertEqual(self.path.read_bytes(), SAMPLE + b"\nExternal change\n")

    def test_cli_unavailable_never_falls_back_to_file_writes(self):
        note = self.read()
        with patch.object(tasks.shutil, "which", return_value=None):
            with self.assertRaises(tasks.EditingUnavailable):
                self.edit(note, note["tasks"][0], True)
        self.assertEqual(self.path.read_bytes(), SAMPLE)

    def test_disabled_cli_is_read_only_even_when_binary_exists(self):
        from types import SimpleNamespace
        note = self.read()
        def disabled(*args, **kwargs):
            kwargs["stdout"].write(b"Command line interface is not enabled.\n")
            return SimpleNamespace(returncode=0)
        with patch.object(tasks.subprocess, "run", side_effect=disabled):
            with self.assertRaises(tasks.EditingUnavailable):
                self.edit(note, note["tasks"][0], True)
        self.assertEqual(self.path.read_bytes(), SAMPLE)

    def test_missing_coordinated_api_marks_editing_unavailable(self):
        from types import SimpleNamespace
        import base64
        note = self.read()
        def unsupported(*args, **kwargs):
            response = {"ok": False, "editingUnavailable": True, "error": "Coordinated API unavailable"}
            kwargs["stdout"].write(b"OBSI_BAR_RESULT:" + base64.b64encode(json.dumps(response).encode()))
            return SimpleNamespace(returncode=0)
        with patch.object(tasks.subprocess, "run", side_effect=unsupported):
            with self.assertRaises(tasks.EditingUnavailable):
                self.edit(note, note["tasks"][0], True)
        self.assertEqual(self.path.read_bytes(), SAMPLE)

    def test_no_runtime_direct_file_write_operations(self):
        import ast
        tree = ast.parse(Path(tasks.__file__).read_text())
        forbidden = {"pwrite", "write_bytes", "write_text", "replace", "rename", "truncate", "ftruncate"}
        note_functions = {"read_bounded_note", "read_note", "run_in_obsidian", "set_checked"}
        calls = {n.func.attr for function in tree.body
                 if isinstance(function, ast.FunctionDef) and function.name in note_functions
                 for n in ast.walk(function)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        self.assertFalse(calls & forbidden)

    def test_large_note_rejected(self):
        self.path.write_bytes(b"a" * (tasks.MAX_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "too large"):
            self.read()


if __name__ == "__main__":
    unittest.main()
