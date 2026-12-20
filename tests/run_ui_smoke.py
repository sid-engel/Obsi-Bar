#!/usr/bin/env python3
"""Live Omarchy/QtTest check; opens a temporary window and uses fictional notes."""
import datetime as dt
import json
import os
import sys
from pathlib import Path
import shutil
import subprocess
import tempfile
import shlex

repo = Path(__file__).resolve().parents[1]
omarchy = Path(os.environ.get('OMARCHY_PATH', '/usr/share/omarchy'))
with tempfile.TemporaryDirectory(prefix='obsi-bar-ui-') as tmp:
    root = Path(tmp)
    shell = root / 'config'
    shell.mkdir()
    for item in (omarchy / 'shell').iterdir():
        if item.name != 'shell.qml':
            (shell / item.name).symlink_to(item)
    plugin = root / 'plugin'
    plugin.mkdir()
    for name in ('tasks.py', 'obsidian-edit.js', 'manifest.json'):
        shutil.copy2(repo / name, plugin / name)
    shutil.copytree(repo / 'i18n', plugin / 'i18n')
    # Expose the view only in this disposable test copy, for QtTest mouse events.
    qml = (repo / 'BarWidget.qml').read_text().replace(
        '    id: root\n', '    id: root\n    property int testListRuns: 0\n    readonly property alias testPersonalTab: personalTabButton\n    readonly property alias testWorkTab: workTabButton\n    readonly property alias testTaskView: taskList\n    readonly property alias testBusy: worker.running\n    readonly property alias testPopup: popup\n    readonly property alias testLatestButton: latestButton\n    readonly property alias testSetupButton: setupButton\n    readonly property alias testRefreshButton: refreshButton\n    readonly property alias testSectionsField: sectionsField\n    readonly property alias testPersonalSectionsField: personalSectionsField\n    readonly property alias testHideCompletedToggle: hideCompletedToggle\n    readonly property alias testSaveButton: saveButton\n', 1)
    qml = qml.replace('    function refresh(previousSnapshot) { run("list", null, previousSnapshot) }',
                      '    function refresh(previousSnapshot) { testListRuns++; run("list", null, previousSnapshot) }')
    # Keep the test popup open if the user clicks elsewhere during the check.
    qml = qml.replace('        open: root.popupOpen', '        triggerMode: \"hover\"\n        open: root.popupOpen')
    (plugin / 'BarWidget.qml').write_text(qml)
    folder = root / 'vault' / 'Daily'
    folder.mkdir(parents=True)
    today = dt.date.today()
    fallback_day = today + dt.timedelta(days=1 if '--upcoming' in sys.argv else -1)
    def name(day):
        return f'{day.month}.{day.day}.{day.year} - Daily Notes.md'
    note = folder / name(today)
    extra_sections = '## Home\n- [x] Water plants\n- [ ] Clear desk\n## Errands\n- [ ] Buy batteries\n\n'
    note.write_text((repo / 'examples/daily-note.md').read_text().replace('## Personal', extra_sections + '## Personal'))
    original = note.read_bytes()
    note.rename(folder / name(fallback_day))
    settings = root / 'settings.json'
    settings.write_text(json.dumps({'vault': str(root / 'vault'), 'dailyFolder': 'Daily'}))
    editor = root / 'edit.py'
    editor.write_text('''from pathlib import Path
import sys
p = Path(''' + repr(str(note)) + ''')
if sys.argv[1] == 'activate':
    p.with_name(''' + repr(name(fallback_day)) + ''').rename(p)
elif sys.argv[1] == 'append':
    additions = ''.join(f'- [ ] External update {i}\\n' for i in range(25))
    personal = ''.join(f'- [ ] Personal update {i}\\n' for i in range(25))
    p.write_text(p.read_text().replace('## Carried Over', additions + '## Carried Over') + personal)
elif sys.argv[1] == 'begin-editor-test':
    (p.parent.parent / '.pending-editor').touch()
elif sys.argv[1] == 'flush-editor':
    pending = p.parent.parent / '.pending-editor'
    previous = p.read_text()
    updated = pending.read_text()
    assert '- [ ] [[Example Client]]' in previous and '- [x] [[Example Client]]' in updated
    p.write_text(updated)
    pending.unlink()
elif sys.argv[1] == 'edit-personal':
    p.write_text(p.read_text().replace('Personal update 0', 'Updated personal task', 1))
elif sys.argv[1] == 'unrelated':
    (p.parent / 'unrelated.md').write_text('Unrelated note')
else:
    p.rename(p.with_name(''' + repr(name(fallback_day)) + '''))
''')
    template = (repo / 'tests/Smoke.qml.in').read_text()
    for token, value in {
        '__PLUGIN_URL__': (plugin / 'BarWidget.qml').as_uri(),
        '__VERTICAL__': '--vertical' in sys.argv,
        '__POSITION__': 'left' if '--vertical' in sys.argv else 'top',
        '__SETTINGS_PATH__': str(settings),
        '__EDITOR_PATH__': str(editor),
    }.items():
        template = template.replace(token, json.dumps(value))
    (shell / 'shell.qml').write_text(template)
    # Use only a disposable simulator in UI smoke tests. This does not assert
    # that a real Obsidian instance has been exercised.
    binary = root / "bin"
    binary.mkdir()
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js is required for the UI smoke test")
    cli = binary / "obsidian"
    cli.write_text("#!/bin/sh\nexec " + shlex.quote(node) + " " + shlex.quote(str(repo / "tests/fake_obsidian.cjs")) + ' "$@"\n')
    cli.chmod(0o700)
    environment = dict(os.environ, PATH=str(binary) + os.pathsep + os.environ["PATH"], OBSI_BAR_TEST_VAULT=str(root / "vault"))
    result = subprocess.run(['quickshell', '-n', '-p', str(shell), '--no-color'],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=30, env=environment)
    print(result.stdout)
    if result.returncode or 'TEST_FAIL' in result.stdout or 'TEST_PASS complete' not in result.stdout:
        raise SystemExit('Obsi-Bar UI smoke test failed')
    saved = json.loads(settings.read_text())
    if saved['sections'] != ['Work'] or saved['personalSections'] != ['Home', 'Errands'] or saved['hideCompleted'] is not True:
        raise SystemExit('Setup form did not save the selected headings and completion filter')
    previous = folder / name(fallback_day)
    expected = original.decode().replace('- [ ] Receive approval', '- [x] Receive approval').replace(
        '- [ ] Pick up groceries', '- [x] Pick up groceries').replace(
        '## Carried Over', ''.join(f'- [ ] External update {i}\n' for i in range(25)) + '## Carried Over')
    expected += ''.join(f'- [ ] Personal update {i}\n' for i in range(25))
    expected = expected.replace('Personal update 0', 'Updated personal task', 1)
    if previous.read_text() != expected:
        raise SystemExit('Unexpected file changes after UI tests')
    print('PASS: only the expected checkbox edits and external update remain.')
