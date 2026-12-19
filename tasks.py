#!/usr/bin/env python3
"""Bounded daily-note reader; checkbox edits are delegated to Obsidian."""
import argparse
import datetime as dt
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import shutil
import subprocess
import tempfile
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
    personal_sections = obj.get("personalSections", ["Personal"])
    for key, names in (("sections", sections), ("personalSections", personal_sections)):
        if not isinstance(names, list) or not names or not all(isinstance(name, str) for name in names):
            raise ValueError(f"{key} must be a nonempty list of heading names.")
    hide_completed = obj.get("hideCompleted", False)
    if not isinstance(hide_completed, bool):
        raise ValueError("hideCompleted must be true or false.")
    return vault, folder, pattern, sections, hide_completed, personal_sections


def settings(path):
    defaults = {"vault": "", "dailyFolder": "Notes/Daily Notes",
                "filename": "{month}.{day}.{year} - Daily Notes.md",
                "sections": ["Work", "Carried Over"], "personalSections": ["Personal"],
                "hideCompleted": False}
    location = Path(path).expanduser()
    if location.exists():
        saved = json.loads(location.read_text())
        if not isinstance(saved, dict):
            raise ValueError("Configuration must be a JSON object.")
        defaults.update({key: saved[key] for key in defaults if key in saved})
    return defaults


def heading_names(value):
    if len(value) > 1024:
        raise ValueError("A setup field is too long.")
    names = [part.strip() for part in value.split(",")]
    if any(not name or "\n" in name or "\r" in name for name in names):
        raise ValueError("Enter heading names separated by commas.")
    return names


def save_settings(path, vault, folder, pattern, sections, hide_completed=None,
                  personal_sections=None):
    if not vault or not folder or not pattern or not sections:
        raise ValueError("Fill in every setup field.")
    if len(vault) > 4096 or len(folder) > 1024 or len(pattern) > 256:
        raise ValueError("A setup field is too long.")
    location = Path(path).expanduser()
    existing = {}
    if location.exists():
        existing = json.loads(location.read_text())
        if not isinstance(existing, dict):
            raise ValueError("Configuration must be a JSON object.")
    proposed = {**existing, "vault": vault.strip(), "dailyFolder": folder.strip(),
                "filename": pattern.strip(), "sections": heading_names(sections)}
    if personal_sections is not None:
        proposed["personalSections"] = heading_names(personal_sections)
    if hide_completed is not None:
        proposed["hideCompleted"] = hide_completed
    # Apply the same checks as normal reads before changing the saved config.
    with tempfile.TemporaryDirectory() as directory:
        probe = Path(directory) / "config.json"
        probe.write_text(json.dumps(proposed))
        config(probe)
    location.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".obsidian-tasks-", dir=location.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(proposed, stream, indent=2)
            stream.write("\n")
        os.chmod(temporary, 0o600)
        os.replace(temporary, location)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return proposed


def filename(pattern, day):
    return pattern.format(year=day.year, month=day.month, day=day.day,
                          month02=f"{day.month:02}", day02=f"{day.day:02}")


def resolve_note(cfg, latest=False, today=None):
    today = today or dt.date.today()
    _, folder, pattern = cfg[:3]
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


def parse(data, sections, personal_sections=("Personal",)):
    sections = set(sections).union(personal_sections)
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


class EditingUnavailable(ValueError):
    pass


def read_bounded_note(path):
    """Open once, inspect that descriptor, then read at most MAX_BYTES + 1."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Daily note must be a regular file.")
        if info.st_size > MAX_BYTES:
            raise ValueError("Daily note is too large (maximum 2 MiB).")
        chunks = []
        remaining = MAX_BYTES + 1
        while remaining:
            chunk = os.read(fd, min(remaining, 65536))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > MAX_BYTES:
            raise ValueError("Daily note is too large (maximum 2 MiB).")
        return data
    finally:
        os.close(fd)


def read_note(cfg, latest=False, today=None):
    path, day = resolve_note(cfg, latest, today)
    result = {"date": day.isoformat(), "path": str(path), "exists": False,
              "historical": day < (today or dt.date.today()),
              "upcoming": day > (today or dt.date.today()), "tasks": [], "revision": "",
              "hideCompleted": cfg[4], "personalSections": cfg[5],
              "uri": "obsidian://open?path=" + quote(str(path), safe="")}
    try:
        data = read_bounded_note(path)
    except FileNotFoundError:
        return result
    result.update(exists=True, tasks=parse(data, cfg[3], cfg[5]), revision=digest(data))
    return result


def run_in_obsidian(vault, request):
    executable = shutil.which("obsidian")
    if not executable:
        raise EditingUnavailable("Inline editing requires Obsidian's CLI. Enable it in Settings → General → Advanced, then reopen this popup.")
    source = Path(__file__).with_name("obsidian-edit.js").read_text()
    # JSON serialization keeps paths/data out of executable JavaScript syntax.
    payload = base64.b64encode(json.dumps(request, ensure_ascii=True).encode()).decode("ascii")
    expression = "(" + source + ")(app,JSON.parse(Buffer.from(" + json.dumps(payload) + ",\"base64\").toString(\"utf8\")))"
    code = "(async()=>{try{return 'OBSI_BAR_RESULT:'+Buffer.from(JSON.stringify(await " + expression + ")).toString('base64');}catch(e){return 'OBSI_BAR_RESULT:'+Buffer.from(JSON.stringify({ok:false,editingUnavailable:e.editingUnavailable===true,error:String(e.message||e)})).toString('base64');}})()"
    args = [executable, "vault=" + vault.name, "eval", "code=" + code]
    # Use a temporary output file so diagnostics cannot grow an unbounded
    # in-memory buffer. The response itself is bounded before decoding.
    with tempfile.TemporaryFile() as output:
        try:
            completed = subprocess.run(args, cwd=str(vault), stdout=output,
                                       stderr=output, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise EditingUnavailable("Obsidian CLI is unavailable or timed out. Open Obsidian, enable its CLI, then reopen this popup.") from exc
        if os.fstat(output.fileno()).st_size > 4 * MAX_BYTES:
            raise EditingUnavailable("Obsidian CLI returned an oversized response; no direct file edit was attempted.")
        output.seek(0)
        text = output.read(4 * MAX_BYTES + 1).decode("utf-8", errors="replace")
    marker = "OBSI_BAR_RESULT:"
    match = re.search(re.escape(marker) + r"([A-Za-z0-9+/=]+)", text)
    if completed.returncode or not match:
        raise EditingUnavailable("Inline editing requires Obsidian's CLI. Enable it in Settings → General → Advanced, then reopen this popup.")
    try:
        result = json.loads(base64.b64decode(match[1], validate=True))
        if not isinstance(result, dict):
            raise ValueError("Invalid response object")
    except (ValueError, TypeError) as exc:
        raise EditingUnavailable("Obsidian CLI returned an unsupported response; inline editing is disabled.") from exc
    if not result.get("ok") and result.get("editingUnavailable"):
        raise EditingUnavailable(result.get("error", "Coordinated editing is unavailable."))
    if not result.get("ok"):
        raise ValueError(result.get("error", "Obsidian declined the edit."))
    try:
        data = base64.b64decode(result["data"], validate=True)
    except (ValueError, KeyError, TypeError) as exc:
        raise EditingUnavailable("Obsidian CLI returned invalid note data.") from exc
    if len(data) > MAX_BYTES:
        raise ValueError("Daily note is too large (maximum 2 MiB).")
    return data


def set_checked(cfg, expected_path, revision, offset, checked, latest=False, today=None):
    note = read_note(cfg, latest, today)
    if note["path"] != expected_path:
        raise ValueError("The date or note changed. Reopen the menu and try again.")
    if not note["exists"] or note["revision"] != revision:
        raise ValueError("The note changed elsewhere. Reopen the menu and try again.")
    if not isinstance(checked, bool) or not any(row["offset"] == offset for row in note["tasks"]):
        raise ValueError("Task no longer matches. Reopen the menu and try again.")
    path = Path(note["path"])
    data = run_in_obsidian(cfg[0], {
        "vault": str(cfg[0]), "path": path.relative_to(cfg[0]).as_posix(),
        "revision": revision, "offset": offset, "checked": checked,
    })
    # The live editor may not have flushed to disk yet. Render its confirmed
    # result immediately rather than displaying an older disk snapshot.
    note.update(tasks=parse(data, cfg[3], cfg[5]), revision=digest(data))
    return note


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["list", "set", "settings", "configure"])
    parser.add_argument("--config", default=str(Path.home() / ".config/omarchy/obsidian-tasks.json"))
    parser.add_argument("--latest", action="store_true")
    parser.add_argument("--path")
    parser.add_argument("--revision")
    parser.add_argument("--offset", type=int)
    parser.add_argument("--checked", choices=["true", "false"])
    parser.add_argument("--vault")
    parser.add_argument("--daily-folder")
    parser.add_argument("--filename")
    parser.add_argument("--sections")
    parser.add_argument("--personal-sections")
    parser.add_argument("--hide-completed", choices=["true", "false"])
    args = parser.parse_args()
    try:
        if args.action == "settings":
            result = settings(args.config)
        elif args.action == "configure":
            if any(value is None for value in (args.vault, args.daily_folder, args.filename, args.sections)):
                raise ValueError("Missing setup fields.")
            hide_completed = None if args.hide_completed is None else args.hide_completed == "true"
            result = save_settings(args.config, args.vault, args.daily_folder, args.filename,
                                   args.sections, hide_completed, args.personal_sections)
        else:
            cfg = config(args.config)
            if args.action == "set":
                if any(v is None for v in (args.path, args.revision, args.offset, args.checked)):
                    raise ValueError("Missing checkbox edit arguments.")
                result = set_checked(cfg, args.path, args.revision, args.offset,
                                     args.checked == "true", args.latest)
            else:
                result = read_note(cfg, args.latest)
        print(json.dumps({"ok": True, **result}))
    except EditingUnavailable as exc:
        print(json.dumps({"ok": False, "editingUnavailable": True, "error": str(exc)}))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))


if __name__ == "__main__":
    main()
