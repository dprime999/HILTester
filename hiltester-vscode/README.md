# HILTester VS Code extension v0.3.0 — release-first

The extension is a **frontend**, not a second provisioning engine. It runs `launch.py` from a selected extracted HILTester release and the release's own `interface/backend/clean.py`. The VSIX is an installer only: placing it inside a folder does not change the backend used by an already-installed extension.

## Install / update (recommended)

1. Extract the HILTester release and verify `launch.py`, `release.json`, `interface/backend/run_all.py`, `starter.tar.gz`, and `runner-image.tar.gz` are present.
2. Open release folder in VS Code. In **Extensions → ... → Install from VSIX...** choose the packaged `hiltester-vscode-0.3.0.vsix`. Reload VS Code.
3. Run **HILTester: Open Dashboard**, click **Select Release** if one wasn't automatically detected, then select the extracted release folder. The dashboard shows its version and absolute path.
4. Reuse your existing project (`demo3`) or create one; configure GitHub repo, hostname, username, Wi-Fi, credentials. Load and validate the manifest from the selected release.
5. Use Actions. Actual interactive backend prompts appear in the **VS Code Task Terminal**, not the webview log. Type `ERASE` only after verifying the USB model/capacity. After flashing, move the USB drive to the Pi, connect MCUs and power it on; then press Enter in the terminal.

## Modes and important distinction

| Button | Release action |
|---|---|
| FULL PROVISION | `python launch.py deploy` (or `deploy-test` when Run Actions checkbox enabled), fresh Pi |
| BURN USB | `python launch.py usb`, with interactive disk selection |
| PROVISION ONLY | `python launch.py deploy --existing-pi` (or `deploy-test` if Run Actions enabled) |
| DEPLOY-TEST | Choose **Fresh Pi** (OS flash) or **Existing Pi** (skip flash) then `python launch.py deploy-test` |
| CLEAN GITHUB / DEPROVISION | The selected release's `interface/backend/clean.py` with required typed confirmations |

The extension appends `--project`, `--repo`, `--hostname`, `--username`, `--wifi-ssid`, `--wifi-country`, `--hardware-manifest`, `--no-clone`, and other appropriate selections. **It never adds `--existing-pi` on a fresh run, never adds `--assume-yes`, and never guesses a disk path.** On a fresh deployment, when the backend asks whether the Pi is already provisioned, answer **No**. GitHub repo populated is an independent question.

Both `--existing-pi` and a "GitHub already populated" setting skip different operations. The extension's saved credentials are passed to the task process environment. It does not run Python in the extension install directory.

## Build your own VSIX after changing source

Install Node.js LTS (which includes npm), then from `HILTester/hiltester-vscode`:

```powershell
npm install
npm run check
npm run package
```

This produces `hiltester-vscode-0.3.0.vsix`. Increment `version` in `package.json` on future updates. Install via **Extensions → ... → Install from VSIX...** and Reload Window. For F5 development, open the `hiltester-vscode` folder itself as the VS Code workspace.

## Include the extension in new offline releases

Build VSIX **before** running your release packaging. Ensure the release packager actually copies `hiltester-vscode/hiltester-vscode-0.3.0.vsix` (or a `hiltester-vscode/` distribution folder) into the output release. The provided `release.py` wasn't included, so inclusion cannot be guaranteed without checking the resulting ZIP. After extraction, install that VSIX; select the **extracted release root**, not the extension's source folder.

Bundling the VSIX does **not** automatically install it in VS Code. Saved projects are kept in VS Code's per-extension global storage and backend state under `~/.hiltester/projects/<project>`; updating the VSIX doesn't intentionally erase them. Avoid reusing the same backend project name across different releases unless you intend to reuse its SSH key/state.

## Cancellation / safety

Tasks are run using VS Code `ProcessExecution` (not shell command interpolation) and open a dedicated interactive terminal. Press **Ctrl+C** in the terminal to interrupt. The Stop button requests task termination. A completed terminal task reports its exit code; **remote GitHub jobs or Pi changes already started may continue**. Cleanup and flashing still require backend typed confirmations. The checkbox for Actions may trigger MCU firmware flashing. No live hardware/release test was performed in this build.
