#!/usr/bin/env python3
"""Local, dependency-free daily-note reader and conservative checkbox editor."""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from urllib.parse import quote

MAX_BYTES = 2 * 1024 * 1024
TASK = re.compile(r"^([ \t]*)(?:[-+*]|\d+[.)])\s+\[([ xX])\](?:[ \t]+(.*)|$)")
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def config(path):
    obj = json.loads(Path(path).expanduser().read_text())
    vault = Path(obj["vault"]).expanduser().resolve(strict=True)
    folder = (vault / obj.get("dailyFolder", "Notes/Daily Notes")).resolve(strict=True)
    if not folder.is_relative_to(vault):
        raise ValueError("Daily folder must be inside the vault.")
    pattern = obj.get("filename", "{month}.{day}.{year} - Daily Notes.md")
    probe = pattern.format(year=2026, month=12, day=13, month02="12", day02="13")
    if Path(probe).name != probe or not probe.endswith(".md"):
        raise ValueError("Filename must be a Markdown basename, not a path.")
    sections = obj.get("sections", ["Work", "Carried Over"])
    if not isinstance(sections, list) or not sections or not all(isinstance(s, str) for s in sections):
        raise ValueError("sections must be a nonempty list of heading names.")
    return vault, folder, pattern, sections


def filename(pattern, day):
    return pattern.format(year=day.year, month=day.month, day=day.day,
                          month02=f"{day.month:02}", day02=f"{day.day:02}")


def resolve_note(cfg, latest=False, today=None):
    today = today or dt.date.today()
    vault, folder, pattern, sections = cfg
    day = today
    path = folder / filename(pattern, day)
    if latest and not path.is_file():
        # Explicit fallback: newest active daily note, including a prepared
        # upcoming day. Compare calendar dates, never filenames or mtimes.
        available = {entry.name for entry in folder.iterdir() if entry.is_file()}
        for ago in range(-366, 367):
            day = today - dt.timedelta(days=ago)
            path = folder / filename(pattern, day)
            if path.name in available:
                break
        else:
            day, path = today, folder / filename(pattern, today)
    if path.is_symlink() or not path.resolve().is_relative_to(folder):
        raise ValueError("Daily note must be a regular file inside the daily folder.")
    return path, day


def parse(data, sections):
    text = data.decode("utf-8")
    rows, stack = [], []
    section = None
    offset = 0
    fence = None
    comment = False
    frontmatter = False
    for index, line in enumerate(text.splitlines(keepends=True)):
        raw = line.rstrip("\r\n")
        start = offset
        offset += len(line.encode("utf-8"))
        if index == 0 and raw.lstrip("\ufeff") == "---":
            frontmatter = True
            continue
        if frontmatter:
            if raw in ("---", "..."):
                frontmatter = False
            continue
        if comment:
            if "-->" in raw:
                comment = False
            continue
        if "<!--" in raw:
            comment = "-->" not in raw.split("<!--", 1)[1]
            continue
        fm = re.match(r"^\s*(`{3,}|~{3,})(.*)$", raw)
        if fence:
            if fm and fm[1][0] == fence[0] and len(fm[1]) >= len(fence) and not fm[2].strip():
                fence = None
            continue
        if fm:
            fence = fm[1]
            continue
        heading = HEADING.match(raw)
        if heading and len(heading[1]) <= 2:
            section = heading[2] if len(heading[1]) == 2 and heading[2] in sections else None
            stack = []
            continue
        match = TASK.match(raw) if section else None
        if not match:
            continue
        indent = len(match[1].expandtabs(4))
        while stack and stack[-1] >= indent:
            stack.pop()
        depth = len(stack)
        stack.append(indent)
        label = match[3] or ""
        label = re.sub(r"\[\[([^\]\n]+)\]\]", lambda m: m[1].split("|", 1)[-1], label)
        rows.append({"line": index + 1, "offset": start + len(raw[:match.start(2)].encode("utf-8")),
                     "checked": match[2].lower() == "x", "text": label,
                     "depth": depth, "section": section, "calendar": "#cal" in label})
    return rows


def read_note(cfg, latest=False, today=None):
    path, day = resolve_note(cfg, latest, today)
    result = {"date": day.isoformat(), "path": str(path), "exists": path.is_file(),
              "historical": day < (today or dt.date.today()),
              "upcoming": day > (today or dt.date.today()), "tasks": [], "revision": "",
              "uri": "obsidian://open?path=" + quote(str(path), safe="")}
    if result["exists"]:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("Daily note is too large (maximum 2 MiB).")
        data = path.read_bytes()
        result.update(tasks=parse(data, cfg[3]), revision=digest(data))
    return result


def set_checked(cfg, expected_path, revision, offset, checked, latest=False, today=None):
    path, _ = resolve_note(cfg, latest, today)
    if str(path) != expected_path:
        raise ValueError("The date or note changed. Refresh and try again.")
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise ValueError("Not a supported daily-note file.")
        data = os.pread(fd, MAX_BYTES + 1, 0)
        if digest(data) != revision:
            raise ValueError("The note changed elsewhere. Refreshed; please click again.")
        row = next((r for r in parse(data, cfg[3]) if r["offset"] == offset), None)
        if row is None:
            raise ValueError("Task no longer matches. Refresh and try again.")
        current = path.stat(follow_symlinks=False)
        if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
            raise ValueError("The note was replaced. Refresh and try again.")
        if row["checked"] != checked:
            # A single-byte edit: no rewrite of unrelated text, newlines, or metadata.
            os.pwrite(fd, b"x" if checked else b" ", offset)
            os.fsync(fd)
    finally:
        os.close(fd)
    return read_note(cfg, latest, today)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["list", "set"])
    parser.add_argument("--config", default=str(Path.home() / ".config/omarchy/obsidian-tasks.json"))
    parser.add_argument("--latest", action="store_true")
    parser.add_argument("--path")
    parser.add_argument("--revision")
    parser.add_argument("--offset", type=int)
    parser.add_argument("--checked", choices=["true", "false"])
    args = parser.parse_args()
    try:
        cfg = config(args.config)
        if args.action == "set":
            if any(v is None for v in (args.path, args.revision, args.offset, args.checked)):
                raise ValueError("Missing checkbox edit arguments.")
            result = set_checked(cfg, args.path, args.revision, args.offset,
                                 args.checked == "true", args.latest)
        else:
            result = read_note(cfg, args.latest)
        print(json.dumps({"ok": True, **result}))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))


if __name__ == "__main__":
    main()
