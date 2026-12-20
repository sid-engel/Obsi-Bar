# Obsi-Bar

Your Obsidian daily checklist, one click away in Omarchy.

[View Obsi-Bar on the Omarchy marketplace](https://plugins.omarchy.org/plugin.html?id=sid.obsidian-tasks).

![Obsi-Bar daily task popup with fictional example tasks](preview.png)

Click the Obsidian icon in your bar to see tasks in your current daily note. The Work tab shows Work and Carried Over by default. The popup remembers which tab you last used and where you scrolled in each tab. By default, the Personal tab shows tasks under `## Personal`. Click a task to check or uncheck it directly in the Markdown file.

Native Omarchy popup, nested tasks, dimmed completed items, a scrollable list that keeps its position after checkbox edits, and an Open daily note button. No AI, network calls, task database, or Obsidian community plugin. Browsing works without Obsidian running. Checkbox edits require Obsidian’s enabled CLI and are performed through the app’s editor or Vault API; there is no direct-file-write fallback.

## Status

Obsi-Bar is publicly available on the [Omarchy marketplace](https://plugins.omarchy.org/plugin.html?id=sid.obsidian-tasks). Backend tests, manifest validation, a live QML integration check, and real-app Obsidian CLI checks cover the core workflow. Installation requires the vault setup and CLI setup described below.

If the plugin reports `Commons.Translations is not a type` after an Omarchy update, run `omarchy restart shell` to refresh the running host.

## Requirements

- Omarchy's Quickshell plugin host (developed against 4.6.1).
- Python 3.10 or newer; standard library only.
- Obsidian installed for the icon and `obsidian://` links. For checkbox edits, use an Obsidian 1.12.7+ installer with its official CLI enabled under Settings → General → Advanced. The app must support CLI `eval`, editor transactions, and `Vault.process()`; the helper rejects edits if these are unavailable.
- `xdg-open` from `xdg-utils` for the Open daily note action (normally included with Omarchy).

## Installation

Install through Omarchy's plugin manager:

```bash
omarchy plugin add https://github.com/sid-engel/Obsi-Bar --enable
```

Click the Obsidian icon, choose the settings button in the popup's top-right corner, and enter your vault path, daily folder, filename pattern, and task headings. Obsi-Bar validates the choices and saves them to `~/.config/omarchy/obsidian-tasks.json`. Existing configuration remains available in the form and is preserved until you save a valid replacement. Enable the official CLI in Obsidian’s Settings → General → Advanced to check or uncheck tasks. If the CLI is unavailable, a click explains the requirement and disables further checkbox edits until you reopen the popup; browsing and Open daily note remain available.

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
cp manifest.json BarWidget.qml tasks.py obsidian-edit.js ~/.config/omarchy/plugins/sid.obsidian-tasks/
cp -r i18n ~/.config/omarchy/plugins/sid.obsidian-tasks/
```

Use the settings button in the popup to point at your vault, then:

```bash
omarchy plugin validate ~/.config/omarchy/plugins/sid.obsidian-tasks
omarchy bar put sid.obsidian-tasks --section right
omarchy-shell shell reloadPlugins
```

Use the plugin-manager installation above for Git-based updates. Local development copies need to be refreshed manually. No vault data or machine-specific configuration belongs in this repository.

## Configuration

See [examples/config.json](examples/config.json). Paths may start with `~`. The daily folder must be inside the vault. Filename placeholders are `{year}`, `{month}`, `{day}`, `{month02}`, and `{day02}`. For ISO dates use `{year}-{month02}-{day02}.md`. Section names refer to level-two Markdown headings and match exactly; nested subheadings remain in that section.

Use the settings button to change these values later. Enter headings for each tab as comma-separated lists. If a heading appears in both lists, it appears in the Personal tab. The daily folder must already exist; saving settings never creates or changes vault notes.

An optional bar-widget setting `configPath` selects a different configuration file. The default is `~/.config/omarchy/obsidian-tasks.json`.

The plugin reads today's note using the computer's local date. It never creates a note or carries tasks forward. When today's note is missing, Show latest note explicitly opens the newest matching active daily note by calendar date, excluding archive subfolders. It also includes upcoming notes prepared by a weekly automation (within one year before or after today). That view is explicitly labeled with its date; checkbox changes apply to the displayed note. Back to today restores the default view.

## Behavior and editing safety

- Each tab shows its own completion count for its configured headings.
- Use **Search this tab** to filter the displayed tasks by text. Matches keep their parent tasks for context. Press **Esc** in the search box or click **Clear** to restore the full list at your previous scroll position.
- Children retain their indentation. Clicking a parent does not toggle children.
- Completed items are visible by default. Enable **Hide completed tasks** in the popup settings to filter them out of both tabs while keeping them in each tab’s completion count.
- The popup grows with its contents up to half the current monitor’s height, including headings and footer. Longer task lists scroll within that limit.
- Wikilinks display their label, but the original syntax stays untouched in the file.
- Opening the popup reads the selected note once. Checking or unchecking a task writes through Obsidian, then reads the selected note once. If that read returns the pre-edit revision, the popup keeps the edit Obsidian already confirmed. Use the refresh button next to Settings to read external changes while the popup is open and keep your tab and scroll position. Reopening the popup also reads those changes. There is no file watcher or polling timer. Show latest note and Back to today read the selected note when clicked; saving settings closes the popup, and reopening reads with the new settings. Reopen after midnight to switch to the new day's note.
- Every edit checks the date/path, SHA-256 revision, and permitted task offset, then sends a fixed packaged edit function and a base64-encoded JSON request to Obsidian’s official CLI. Paths and request values are data, not executable text. The selected app vault must match the configured filesystem vault.
- For an open note, the app checks its live editor buffers and makes one editor transaction without an asynchronous gap between inspection and the transaction. Unsaved text that differs from the displayed snapshot causes a rejection. For a closed note, the app rechecks the revision inside `Vault.process()` and changes the checkbox in that synchronous callback. Repeated task names are never guessed or relocated.
- The helper never opens a note for writing and never falls back to raw byte writes, rename-based saves, or advisory file locks. Edits depend on Obsidian’s documented coordination APIs. If the CLI or required API is unavailable, edits are refused. This is not a general transaction protocol for arbitrary external programs; Obsidian owns the edit and save, and its normal sync/history behavior applies.
- File reads open the note once with no symlink following, inspect that descriptor for a regular file and size, and read at most 2 MiB + 1 byte from the same descriptor. Growth beyond the cap is rejected. Fenced code blocks, frontmatter, and HTML comments are excluded. This is a focused daily-note parser, not a complete Obsidian Markdown renderer; unusual mixed HTML/task lines are skipped. Dataview queries are not executed. Notes are limited to 2 MiB.
- Task text is rendered as plain text; it cannot load markup resources or execute commands. Open daily note launches an encoded Obsidian URI; an explicit checkbox click invokes Obsidian’s CLI. The CLI may launch Obsidian if it is not already running.

## Development

```bash
python3 -m unittest discover -s tests -v
node tests/test_obsidian_edit.cjs
omarchy plugin validate .
omarchy agent look plugin .
# Opens a temporary test window; requires an active Omarchy desktop and QtTest:
python3 tests/run_ui_smoke.py
# Also test a daily note prepared in advance by a weekly automation:
python3 tests/run_ui_smoke.py --upcoming
# Check the vertical bar geometry without changing your actual bar:
python3 tests/run_ui_smoke.py --upcoming --vertical
```

Development tests require Node.js in addition to Python and QtTest. Backend tests use a test-only Obsidian CLI simulator and disposable fictional vaults, covering single-byte edits, stale revisions, duplicates, Unicode, CRLF, nesting, excluded sections, missing days, midnight, symlinks, and markup-shaped text. JavaScript tests exercise the real edit function with simulated editor/Vault APIs, including an intervening change at the process callback, unsaved editor text, and unavailable APIs. The live UI smoke test uses a test-only CLI simulator and QtTest mouse events to check and uncheck tasks, then verifies one read after each checkbox edit, no read after an external edit until reopening, scrolling, missing-day handling, and explicit historical fallback. It uses a temporary copy with test-only view access and never changes your configured vault. Simulated tests do not substitute for real-app integration verification.

English strings live in `i18n/en.json`; Omarchy falls back to English for other languages. Contributions can add language catalogs.

## License

MIT. Obsidian and Omarchy are trademarks of their respective owners. This is an independent integration; the icon is loaded from the locally installed Obsidian application and is not redistributed here.

## Coordinated edits and review fixes

The initial direct-byte writer was removed after manual marketplace review. Obsidian documents [`Vault.process()`](https://docs.obsidian.md/plugins/vault) as the coordinated read/modify/write API and recommends validating the current content inside its callback. Obsi-Bar also uses live editor transactions when a note is open, preserving unsaved edits by rejecting a stale displayed snapshot.

The reader now enforces its regular-file and size checks on the same open descriptor used for the bounded read. Tests cover growth after the descriptor stat, replacement before and after open, FIFOs, and symlinks. An unavailable editing backend always fails closed.
