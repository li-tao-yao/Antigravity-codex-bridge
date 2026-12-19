<p align="center">
  <img src="docs/bridge-en.png" width="100%" alt="Antigravity Codex Bridge 6.0.0 · Use Gemini and Codex in one chat">
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong> &nbsp; / &nbsp; <a href="#install-or-upgrade">Install</a> · <a href="#start-a-task">Usage</a> · <a href="docs/guide.en.md">Guide</a>
</p>

<p align="center">
  <strong>Talk to Gemini. Bridge handles the handoff.</strong><br>
  Gemini shares the brief and file paths.<br>
  Codex reviews or builds. Gemini verifies.
</p>

<p align="center">
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-Windows.zip"><img src="docs/windows.svg" height="36" alt="Download for Windows"></a>
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-macOS.zip"><img src="docs/macos.svg" height="36" alt="Download for macOS"></a>
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-Linux.zip"><img src="docs/linux.svg" height="36" alt="Download for Linux"></a>
</p>

<p align="center">
  <a href="docs/dashboard-en.png"><img src="docs/dashboard-en.png" width="70%" alt="Dashboard with the delivered build, access level, usage and time by phase"></a>
  <a href="docs/sidebar-en.png"><img src="docs/sidebar-en.png" width="28.3%" alt="Dark sidebar with review progress and Gemini’s decisions"></a>
  <br>
  <sub><a href="docs/dashboard-en.png">Dashboard</a> · <a href="docs/sidebar-en.png">Sidebar</a> &nbsp; / &nbsp; Sample data. Click to enlarge.</sub>
</p>

## Install or upgrade

You'll need **Google Antigravity**, **Python 3.10+** and a signed-in copy of **Codex**. The plugin uses your local Codex login. Both views come prebuilt. You can run the plugin without Node.js or third-party Python packages.

**First install** Download the ZIP for your platform above and extract it. Open a terminal in the directory containing the `codex-bridge` folder and run both commands.

```sh
agy plugin validate --strict ./codex-bridge
agy plugin install ./codex-bridge
```

**Upgrading or installing without `agy`** Extract the [v6.0.0 source bundle](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/Antigravity-codex-bridge-v6.0.0.zip). From the directory containing `scripts`, run the command for your platform.

- **Windows**  `python scripts/install_global.py --mode plugin --force`
- **macOS / Linux**  `python3 scripts/install_global.py --mode plugin --force`

Quit and reopen Antigravity. Confirm **Antigravity-codex-bridge** is enabled in Plugins. If the plugin or slash command is missing, see [installation checks](docs/guide.en.md#installation-checks).

## Start a task

Start a new chat with `/antigravity-codex-bridge`, then describe **what to deliver, which files to use and how to check the result**. Gemini gathers the context, writes the instructions for Codex and verifies the work. The final answer comes back in the same chat.

### Ask for a review　`writing`

You or Gemini provide a draft. Codex checks the evidence, calculations and reasoning in a read-only sandbox. Gemini decides which comments to act on and edits the draft.

> `/antigravity-codex-bridge` Ask Codex to check the numbers. Verify and edit the report.

### Ask for implementation　`building`

Gemini sets the goal and constraints. Codex can revise the design, test the hardest case, implement the solution and run checks. Gemini inspects the result and decides whether it needs another pass.

> `/antigravity-codex-bridge` Have Codex add batch export. Test duplicate file names.

### Follow the work

- **Choose a model.** Leave the choice to Gemini or specify an available model and effort level. Builds require at least `high`. Reviews can use lighter settings.
- **Open a view.** Ask Gemini to open the sidebar for live progress or the dashboard for usage and recent calls.
- **Stop when the work passes.** One round can be enough. Follow-ups reuse the same Codex session, up to three rounds per task. Select **End after round** to prevent another dispatch.
- **Trace a decision.** Open **Preview** in the sidebar to copy paths to the files and both handoff notes. Expand **Checks & reasoning** or **Versions & choices** to see what changed, what Gemini verified and what remains open.

## What's new in 6.0

- **Deliverables.** The plugin separates final files, attachments and other workspace changes so parallel tasks stay distinct.
- **Issue tracking.** Each important issue gets an ID. Gemini can mark it resolved, declined or open, then recheck fixes in the next round.
- **Handoffs.** Each handoff separates the standing design from feedback for this round. Gemini can keep, replace or withdraw the design.
- **Usage.** For consecutive successful rounds in the same task and session, the dashboard subtracts comparable cumulative token counts to show per-round usage. Raw records stay intact.

[Release notes] and SHA-256 checksums](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.0) · [Collaboration protocol (Chinese)](skills/antigravity-codex-bridge/references/prompt_contract.md)

## Permissions and data

**Share only material approved for the model services involved.** Both modes communicate with those services. In review mode, Codex cannot edit workspace files or run networked commands in its sandbox. Builds default to workspace writes with command networking disabled. Other eligible folders bound to the same conversation may be included.

For a shared workspace, point Gemini at the specific project folder. Mark folders that should stay out of the collaboration with `.codex-bridge-local-only`. File classification controls what appears in the delivery list. It does not enforce filesystem access. [Permissions, logs and local storage](docs/guide.en.md#permissions-and-folders)

---

[User guide](docs/guide.en.md)　·　[Development and tests](docs/guide.en.md#development-and-tests)　·　[Report an issue](https://github.com/li-tao-yao/Antigravity-codex-bridge/issues)　·　[Context Anchor](https://github.com/li-tao-yao/context-anchor)　·　[MIT License](LICENSE)
