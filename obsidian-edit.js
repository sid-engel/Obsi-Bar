async function editTask(app, request) {
    // Runs inside Obsidian via its official CLI. Never write through fs.
    function unavailable(message) {
        const error = new Error(message);
        error.editingUnavailable = true;
        throw error;
    }
    const { createHash } = require("node:crypto");
    const { realpathSync } = require("node:fs");
    if (!app?.vault || typeof app.vault.adapter?.getBasePath !== "function"
        || realpathSync(app.vault.adapter.getBasePath()) !== request.vault) {
        unavailable("The running Obsidian vault does not match the configured vault.");
    }
    if (typeof request.path !== "string" || request.path.startsWith("/")
        || request.path.split("/").some(part => !part || part === "." || part === "..")
        || !Number.isInteger(request.offset) || request.offset < 0
        || !/^[a-f0-9]{64}$/.test(request.revision) || typeof request.checked !== "boolean") {
        throw new Error("Invalid Obsi-Bar edit request.");
    }
    const file = app.vault.getAbstractFileByPath(request.path);
    if (!file || file.extension !== "md") throw new Error("Daily note is not available in Obsidian.");
    let markerIndex;
    function update(data) {
        if (typeof data !== "string" || Buffer.byteLength(data, "utf8") > 2 * 1024 * 1024) {
            throw new Error("Daily note is too large (maximum 2 MiB).");
        }
        if (createHash("sha256").update(data, "utf8").digest("hex") !== request.revision) {
            throw new Error("The note changed in Obsidian. Refreshed; please click again.");
        }
        const bytes = Buffer.from(data, "utf8");
        if (request.offset >= bytes.length || bytes[request.offset - 1] !== 91
            || bytes[request.offset + 1] !== 93 || ![32, 88, 120].includes(bytes[request.offset])) {
            throw new Error("Task no longer matches. Refresh and try again.");
        }
        markerIndex = bytes.subarray(0, request.offset).toString("utf8").length;
        return data.slice(0, markerIndex) + (request.checked ? "x" : " ") + data.slice(markerIndex + 1);
    }
    const views = (app.workspace?.getLeavesOfType("markdown") || [])
        .map(leaf => leaf.view)
        .filter(view => view?.file?.path === file.path && view.editor
            && typeof view.editor.getValue === "function");
    let updated;
    let backend;
    if (views.length) {
        const editor = views[0].editor;
        if (typeof editor.transaction !== "function" || typeof editor.offsetToPos !== "function") {
            unavailable("Coordinated editor updates are unavailable in this Obsidian version.");
        }
        // No await between inspecting the live buffers and the transaction.
        // User/editor events cannot interleave on this JavaScript turn.
        const current = editor.getValue();
        if (views.some(view => view.editor.getValue() !== current)) {
            throw new Error("Open editors disagree. Save the note in Obsidian and refresh.");
        }
        updated = update(current);
        if (updated !== current) {
            editor.transaction({ changes: [{
                from: editor.offsetToPos(markerIndex),
                to: editor.offsetToPos(markerIndex + 1),
                text: request.checked ? "x" : " "
            }] });
        }
        backend = "editor";
    } else {
        if (typeof app.vault.process !== "function") {
            unavailable("Coordinated Vault.process updates are unavailable in this Obsidian version.");
        }
        // Obsidian owns the read/modify/save operation. Validate the CURRENT
        // contents inside its synchronous callback, never an earlier read.
        updated = await app.vault.process(file, update);
        backend = "vault.process";
    }
    return { ok: true, backend, data: Buffer.from(updated, "utf8").toString("base64") };
}
