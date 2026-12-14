# Marketplace readiness

Audited on December 13, 2026 against the [submission requirements](https://github.com/omacom/omarchy-plugin-marketplace/blob/main/SUBMISSION.md), [publishing guide](https://plugins.omarchy.org/publish.html), and [security baseline](https://github.com/omacom/omarchy-plugin-marketplace/blob/main/SECURITY.md).

## Repository requirements

- Public GitHub repository: https://github.com/sid-engel/Obsi-Bar
- One plugin; root `manifest.json`, `README.md`, and MIT `LICENSE`.
- Lowercase namespaced ID: `sid.obsidian-tasks`, outside the reserved `omarchy.*` namespace. No matching ID or repository appeared in the marketplace registry, including retired IDs, at audit time.
- Manifest includes author, description, version, MIT license metadata, bar-widget entry point, and valid default placement.
- README documents installation, configuration, usage, dependencies, updates, and uninstall, including optional removal of saved configuration.
- Configuration setup preserves an existing config. Installing the plugin does not rewrite vault notes or user configuration.
- Runtime dependencies: Omarchy/Quickshell, Python 3.10+, Obsidian with its official CLI enabled for edits, and `xdg-open` from `xdg-utils`.
- Root `preview.png`: 880 × 978 pixels, below the marketplace's 50 MB / 40 MP limits. Captured from the real widget using fictional tasks, with no user desktop or vault data.
- No symlinks or credentials in the tracked plugin source.
- Runtime stays inside the Omarchy shell. The separate Quickshell process used by development smoke tests is not part of the installed plugin runtime.

## Validation

- `omarchy plugin validate .`: passed.
- `qmllint -I /usr/share/omarchy/shell BarWidget.qml`: passed without diagnostics.
- Backend regression suite: 28 Python tests and 9 JavaScript edit-function tests passed, using disposable fixtures and a test-only CLI simulator.
- Live UI smoke tests: passed with horizontal and vertical bar facades, including missing-note-to-latest expansion, mouse checkbox toggles, external refresh, scrolling, half-screen popup cap, and dated upcoming-note fallback.
- Marketplace's `checkRepositoryReadiness` rules, applied locally to the source: **compatible**, zero errors or warnings, no omitted files.
- Marketplace's `buildSecurityBaseline` rules, applied locally to runtime source and README using its scan-path policy: **passed**, no findings or reported capabilities, approval not blocked by the baseline.

These are local checks using the marketplace's upstream rule implementations. They do not constitute marketplace verification or maintainer approval. The submission workflow must independently scan the exact published commit.

## Suggested listing metadata

- Name: Obsi-Bar
- Category: Productivity
- Tags: bar, quickshell
- Description: An Omarchy bar plugin for viewing and checking off Obsidian daily-note tasks without leaving your desktop.

Submitting the listing is a separate step. Use the marketplace's submission form and confirm its ownership and other checklist statements before submitting. This audit did not create a submission issue.

## Manual-review follow-up (0.2.0)

The marketplace reviewer found two issues not established by the original static checks: an uncoordinated file-write race and a path-stat/unbounded-read race. Version 0.2.0 removes all direct note writes. Checkbox edits execute through Obsidian's official CLI, using live editor transactions or `Vault.process()` with in-callback revision validation. Unavailable APIs cause edits to be refused, with no raw-filesystem fallback. The reader opens once, inspects the descriptor, and bounds its read on that descriptor.

Tests specifically cover those review findings. Real-app verification depends on enabling Obsidian's CLI; do not interpret simulator results as a real-app test or marketplace approval.
