# Obsi-Bar

Your Obsidian daily checklist, one click away in Omarchy.

![Obsi-Bar daily task popup with fictional example tasks](preview.png)

Click the Obsidian icon in your bar to see the Work and Carried Over tasks in your current daily note. Click a task to check or uncheck it directly in the Markdown file.

Native Omarchy popup, nested tasks, dimmed completed items, scrollable list, and an Open daily note button. No AI, network calls, task database, or Obsidian community plugin. Obsidian does not need to be running to update tasks.

## Development status

Obsi-Bar is a local prototype with backend tests, manifest validation, and a live QML integration check. The initial running-shell translation error was resolved by restarting Omarchy to load the installed shell code. If the plugin reports `Commons.Translations is not a type` after an Omarchy update, run `omarchy restart shell` to refresh the running host.

## Requirements

- Omarchy's Quickshell plugin host (developed against 4.6.1).
- Python 3.10 or newer; standard library only.
- Obsidian installed for the icon and `obsidian://` links.
- `xdg-open` from `xdg-utils` for the Open daily note action (normally included with Omarchy).

## Installation

Install through Omarchy's plugin manager:

```bash
omarchy plugin add https://github.com/sid-engel/Obsi-Bar --enable
cp -n ~/.config/omarchy/plugins/sid.obsidian-tasks/examples/config.json ~/.config/omarchy/obsidian-tasks.json
```

The copy command preserves an existing configuration. Edit `~/.config/omarchy/obsidian-tasks.json` to set your vault path, daily folder, filename pattern, and included headings. Click the Obsidian icon to open your task list.

To update a plugin installed through the plugin manager:

```bash
omarchy plugin update sid.obsidian-tasks
```

## Uninstall

Remove the plugin from Omarchy:

```bash
omarchy plugin remove sid.obsidian-tasks
```

This removes the plugin and its bar entry. Your Obsidian vault, notes, and saved Obsi-Bar configuration are preserved. Checkbox edits already made in your notes are retained.

Optionally delete the saved configuration if you no longer need it:

```bash
rm -i ~/.config/omarchy/obsidian-tasks.json
```

If you configured a custom `configPath`, that file is also preserved; remove it separately only if you want to discard it.

## Local development installation

Keep this repository outside your vault. From the repository root:

```bash
mkdir -p ~/.config/omarchy/plugins/sid.obsidian-tasks
cp manifest.json BarWidget.qml tasks.py ~/.config/omarchy/plugins/sid.obsidian-tasks/
cp -r i18n ~/.config/omarchy/plugins/sid.obsidian-tasks/
cp -n examples/config.json ~/.config/omarchy/obsidian-tasks.json
```

Edit `~/.config/omarchy/obsidian-tasks.json` to point at your vault, then:

```bash
omarchy plugin validate ~/.config/omarchy/plugins/sid.obsidian-tasks
omarchy bar put sid.obsidian-tasks --section right
omarchy-shell shell reloadPlugins
```

Use the plugin-manager installation above for Git-based updates. Local development copies need to be refreshed manually. No vault data or machine-specific configuration belongs in this repository.

## Configuration

See [examples/config.json](examples/config.json). Paths may start with `~`. The daily folder must be inside the vault. Filename placeholders are `{year}`, `{month}`, `{day}`, `{month02}`, and `{day02}`. For ISO dates use `{year}-{month02}-{day02}.md`. Section names refer to level-two Markdown headings and match exactly; nested subheadings remain in that section.

An optional bar-widget setting `configPath` selects a different configuration file. The default is `~/.config/omarchy/obsidian-tasks.json`.

The plugin reads today's note using the computer's local date. It never creates a note or carries tasks forward. When today's note is missing, Show latest note explicitly opens the newest matching active daily note by calendar date, excluding archive subfolders. It also includes upcoming notes prepared by a weekly automation (within one year before or after today). That view is explicitly labeled with its date; checkbox changes apply to the displayed note. Back to today restores the default view.

## Behavior and editing safety

- Work and Carried Over are the default sections. Personal and other sections are excluded.
- Children retain their indentation. Clicking a parent does not toggle children.
- Completed items remain visible so you can uncheck them.
- The popup grows with its contents up to half the current monitor’s height, including headings and footer. Longer task lists scroll within that limit.
- Wikilinks display their label, but the original syntax stays untouched in the file.
- Opening refreshes the list. While open, it refreshes every two seconds, including across midnight. While closed, it runs no polling timer or helper process.
- Every edit verifies the full-file SHA-256 revision, the task's byte offset, and the current date/path. Stale views fail rather than guessing among repeated task names. The next refresh reloads the list; click again after reviewing it.
- The helper locks against other instances of itself and changes only the checkbox's single ASCII byte. It preserves line endings, Unicode, unrelated content, and file permissions. Symlinked daily notes are rejected.
- External editors and sync tools do not necessarily honor file locks. A narrow race between verification and writing remains possible; there is no cross-application transaction protocol. This tool does not provide backups or replace Obsidian Sync history.
- Fenced code blocks, frontmatter, and HTML comments are excluded. This is a focused daily-note parser, not a complete Obsidian Markdown renderer; unusual mixed HTML/task lines are skipped. Dataview queries are not executed. Notes are limited to 2 MiB.
- Task text is rendered as plain text; it cannot load markup resources or execute commands. The only launched application is the explicit Open daily note action via an encoded Obsidian URI.

## Development

```bash
python3 -m unittest discover -s tests -v
omarchy plugin validate .
omarchy agent look plugin .
# Opens a temporary test window; requires an active Omarchy desktop and QtTest:
python3 tests/run_ui_smoke.py
# Also test a daily note prepared in advance by a weekly automation:
python3 tests/run_ui_smoke.py --upcoming
# Check the vertical bar geometry without changing your actual bar:
python3 tests/run_ui_smoke.py --upcoming --vertical
```

Backend tests use disposable fictional vaults, covering single-byte edits, stale revisions, duplicates, Unicode, CRLF, nesting, excluded sections, missing days, midnight, symlinks, and markup-shaped text. The live UI smoke test uses QtTest mouse events to check and uncheck tasks, then checks external-edit refresh, scrolling, missing-day handling, and explicit historical fallback. It uses a temporary copy with test-only view access and never changes your configured vault.

English strings live in `i18n/en.json`; Omarchy falls back to English for other languages. Contributions can add language catalogs.

## License

MIT. Obsidian and Omarchy are trademarks of their respective owners. This is an independent integration; the icon is loaded from the locally installed Obsidian application and is not redistributed here.
