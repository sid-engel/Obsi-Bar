// Test-only Obsidian CLI simulator. Never used by the installed plugin.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const vault = process.env.OBSI_BAR_TEST_VAULT;
if (!vault || !fs.realpathSync(vault).startsWith(fs.realpathSync(require('node:os').tmpdir()) + '/')) {
    throw new Error('Fake Obsidian is restricted to a disposable test vault.');
}
const pendingEditor = path.join(vault, '.pending-editor');
let openedFile;
const app = {
    workspace: {
        getLeavesOfType: () => {
            if (!fs.existsSync(pendingEditor) || !openedFile) return [];
            const current = fs.readFileSync(path.join(vault, openedFile.path), 'utf8');
            return [{ view: {
                file: openedFile,
                editor: {
                    getValue: () => current,
                    offsetToPos: offset => offset,
                    transaction: ({ changes: [{ from, to, text }] }) => {
                        fs.writeFileSync(pendingEditor, current.slice(0, from) + text + current.slice(to));
                    }
                }
            } }];
        }
    },
    vault: {
        adapter: { getBasePath: () => vault },
        getAbstractFileByPath: p => (openedFile = { path: p, extension: path.extname(p).slice(1) }),
        process: async (file, transform) => {
            const target = path.resolve(vault, file.path);
            if (!target.startsWith(fs.realpathSync(vault) + '/')) throw new Error('Outside fixture');
            if (process.env.OBSI_BAR_TEST_BEFORE_PROCESS) {
                fs.appendFileSync(target, process.env.OBSI_BAR_TEST_BEFORE_PROCESS);
            }
            const current = fs.readFileSync(target, 'utf8');
            const result = transform(current);
            fs.writeFileSync(target, result);
            return result;
        }
    }
};
const code = process.argv.find(arg => arg.startsWith('code='))?.slice(5);
if (!code) throw new Error('Missing eval code');
Promise.resolve(vm.runInNewContext(code, {app, require, Buffer}, {timeout: 2000}))
    .then(result => console.log(result))
    .catch(error => { console.error(error.message); process.exitCode = 1; });
