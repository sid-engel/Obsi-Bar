const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const vm = require('node:vm');
const {createHash} = require('node:crypto');
const source = fs.readFileSync(path.join(__dirname, '../obsidian-edit.js'), 'utf8');
const editTask = vm.runInNewContext('(' + source + ')', {require, Buffer});
const hash = s => createHash('sha256').update(s).digest('hex');
function fixture(t) {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'obsi-edit-'));
    t.after(() => fs.rmSync(root, {recursive: true}));
    const original = '## Work\n- [ ] Parent 🎉\n  - [ ] Café ☕ child\n';
    const state = {content: original, processCalls: 0, transactionCalls: 0, leaves: []};
    const app = {
        vault: {
            adapter: {getBasePath: () => root},
            getAbstractFileByPath: p => ({path: p, extension: 'md'}),
            process: async (_, update) => {
                state.processCalls++;
                if (state.beforeProcess) state.content = state.beforeProcess;
                const next = update(state.content);
                state.content = next;
                return next;
            }
        },
        workspace: {getLeavesOfType: () => state.leaves}
    };
    const request = {vault: root, path: 'Daily.md', revision: hash(original),
                     offset: Buffer.from(original).indexOf('[ ]') + 1, checked: true};
    function openEditor(content = original) {
        const model = {content};
        const editor = {
            getValue: () => model.content,
            offsetToPos: offset => {
                const prefix = model.content.slice(0, offset).split('\n');
                return {line: prefix.length - 1, ch: prefix.at(-1).length};
            },
            transaction: tx => {
                state.transactionCalls++;
                const change = tx.changes[0];
                const lines = model.content.split('\n');
                const before = lines.slice(0, change.from.line).join('\n');
                const offset = before.length + (change.from.line ? 1 : 0) + change.from.ch;
                model.content = model.content.slice(0, offset) + change.text + model.content.slice(offset + 1);
            }
        };
        state.leaves.push({view: {file: {path: 'Daily.md'}, editor}});
        return {model, editor};
    }
    return {state, app, request, original, openEditor};
}
test('closed note uses Vault.process and preserves Unicode and children', async t => {
    const f = fixture(t);
    const result = await editTask(f.app, f.request);
    assert.equal(result.backend, 'vault.process');
    assert.equal(f.state.content, f.original.replace('[ ]', '[x]'));
    assert.equal(f.state.processCalls, 1);
});
test('change immediately before process callback is preserved', async t => {
    const f = fixture(t);
    f.state.beforeProcess = 'External insertion\n' + f.original;
    await assert.rejects(editTask(f.app, f.request), /changed in Obsidian/);
    assert.equal(f.state.content, f.state.beforeProcess);
});
test('open note changes live editor using one transaction, never Vault.process', async t => {
    const f = fixture(t); const {model} = f.openEditor();
    const result = await editTask(f.app, f.request);
    assert.equal(result.backend, 'editor');
    assert.equal(model.content, f.original.replace('[ ]', '[x]'));
    assert.equal(f.state.content, f.original); // disk can still be awaiting autosave
    assert.equal(f.state.processCalls, 0);
    assert.equal(f.state.transactionCalls, 1);
});
test('unsaved editor content is preserved, not replaced with a disk snapshot', async t => {
    const f = fixture(t); const {model} = f.openEditor(f.original + 'Unsaved text');
    await assert.rejects(editTask(f.app, f.request), /changed in Obsidian/);
    assert.equal(model.content, f.original + 'Unsaved text');
    assert.equal(f.state.processCalls, 0);
    assert.equal(f.state.transactionCalls, 0);
});
test('different buffers for the same note fail closed', async t => {
    const f = fixture(t); f.openEditor(); f.openEditor('Another buffer');
    await assert.rejects(editTask(f.app, f.request), /Open editors disagree/);
    assert.equal(f.state.transactionCalls, 0);
});
test('Unicode byte offset converts to the correct editor UTF-16 position', async t => {
    const f = fixture(t); const {model} = f.openEditor();
    f.request.offset = Buffer.from(f.original).lastIndexOf('[ ]') + 1;
    await editTask(f.app, f.request);
    assert.equal(model.content, f.original.replace('  - [ ]', '  - [x]'));
});
test('missing coordinated API disables edits without a filesystem fallback', async t => {
    const f = fixture(t); delete f.app.vault.process;
    await assert.rejects(editTask(f.app, f.request), e => e.editingUnavailable === true);
    assert.equal(f.state.content, f.original);
});
test('wrong vault is rejected before any edit', async t => {
    const f = fixture(t); f.request.vault += '-other';
    await assert.rejects(editTask(f.app, f.request), /does not match/);
    assert.equal(f.state.processCalls, 0);
});
test('oversized content at process time is rejected', async t => {
    const f = fixture(t); f.state.beforeProcess = 'a'.repeat(2 * 1024 * 1024 + 1);
    await assert.rejects(editTask(f.app, f.request), /too large/);
    assert.equal(f.state.content.length, 2 * 1024 * 1024 + 1);
});
