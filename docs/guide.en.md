# Installation, settings and troubleshooting

[Home](../README_EN.md) · [简体中文](guide.zh-CN.md) · [Installation checks](#installation-checks) · [Model selection](#model-selection) · [Permissions](#permissions-and-folders) · [Records](#task-records) · [Development](#development-and-tests)

## Installation checks

The full plugin includes a skill, lifecycle hooks, an MCP server and two views. Look for **Antigravity-codex-bridge** in Plugins. The plugin ID and directory name are `codex-bridge`. The chat command is `/antigravity-codex-bridge`.

1. Choose one package on the [release page](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.1). A platform ZIP contains `codex-bridge/plugin.json`. The source bundle includes `scripts/install_global.py`, UI sources and tests.
2. Close the desktop app and follow the [installation steps](../README_EN.md#install-or-upgrade). The Windows ZIP calls `python`. The macOS and Linux ZIPs call `python3`. The desktop app must be able to find the relevant command. For a custom environment on macOS or Linux, run the source installer with a stable Python 3.10+ interpreter. It records the interpreter's absolute path for both hooks and MCP. Reinstall if you move that interpreter.
3. The default destination is `~/.gemini/config/plugins/codex-bridge`. Back up any local edits before updating. The source installer's `--force` option updates managed files. A standalone `--mode skill` installation lacks the hooks, conversation binding and monitor required for full collaboration.
4. Quit and reopen Antigravity. Confirm the plugin is enabled, then start a new conversation. For CLI users, `agy plugin list --json` should include `codex-bridge` with `enabled` set to `true`.

In hosts with MCP UI support, `codex_bridge_status` opens the sidebar for the current task. `codex_bridge_monitor` opens the global dashboard for recent calls and usage.

You can also obtain the source from the release tag.

```sh
git clone --branch v6.0.1 --depth 1 https://github.com/li-tao-yao/Antigravity-codex-bridge.git
cd Antigravity-codex-bridge
```

Run `python scripts/install_global.py --mode plugin --force` at the repository root. Use `python3` for Python commands on macOS and Linux.

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| Slash command missing | Check that `plugin.json` is directly inside the plugin folder. Look for a second nested folder or a skill-only installation. |
| Model list loads but no work starts | Inspect the dispatch result. A non-interactive CLI session may be unable to ask for permission. Check in an interactive session first. For unattended use, follow the [Antigravity permissions guide](https://antigravity.google/docs/permissions/?tab=cli) and allow only the tools you need. |
| Codex not found | Try `codex --version` and `codex login status`. If you have only the desktop app, use `doctor` below to check discovery. You can set `CODEX_BRIDGE_CODEX_BIN` to a trusted executable. |
| Model or effort unavailable | Check sign-in, refresh the catalog and ask Gemini to choose a visible model supporting the required effort. |
| Still waiting | Check the latest activity and round in the sidebar. Status polling does not dispatch another job. Avoid starting a duplicate conversation. |
| Warning after delivery | Expand the issue decisions and checks. Look for a changed or missing file, or a fix that still needs verification. |
| Need to verify the download | Compare the ZIP's SHA-256 with the release's `SHA256SUMS.txt`. Use `Get-FileHash` on Windows, `shasum -a 256` on macOS or `sha256sum` on Linux. |

Run diagnostics from the repository or the full plugin folder. Redact local paths before posting the output publicly.

```sh
python skills/antigravity-codex-bridge/scripts/codex_bridge.py doctor
python skills/antigravity-codex-bridge/scripts/codex_bridge.py models --refresh
```

On Windows, the hooks can use PowerShell 7, a PowerShell runtime bundled with Codex or Windows PowerShell 5.1. Codex discovery prefers explicit settings and PATH. If the usual locations fail, the plugin checks the Microsoft Store desktop package registered to the current user and validates its publisher, package name and path. There is no need to change WindowsApps permissions.

## Model selection

- Reviews can use lighter effort levels. Builds require at least `high`. The available options depend on your current Codex login and catalog.
- The default flagship policy ranks eligible visible models by version. It requires a flagship designation or an eligible Astra entry, version 6.3 or later. If no qualifying model can be confirmed, default dispatch stops. Gemini can explicitly select another available model supporting the build minimum. The plugin does not infer model access from a plan name.
- Gemini can select a model and effort for each round. The monitor distinguishes Gemini's choice, a user request, an inherited setting and a fallback. **Requested access** reflects the dispatch settings. **Verified access** is backed by the run record.
- After choosing `writing` or `building`, follow-ups stay in the same Codex session. Finish the current task before changing permission scope or moving to another project.

## Permissions and folders

**Read-only applies to Codex.** Gemini can still edit a draft you authorize it to revise. In `writing`, Codex uses `read-only` with no sandbox command networking or additional writable folders. The built-in `building` settings are below.

```json
{
  "sandbox": "workspace-write",
  "network_access": false,
  "approval": "never"
}
```

Build settings take precedence in this order, highest first. Environment variables override `.codex-bridge.json` in the main working directory, followed by `~/.codex-bridge.json` and the built-in defaults. The project file only supplies the three settings above. With `danger-full-access`, networking is available even if `network_access` is false. Inspect settings before opening an unfamiliar project.

- Model services receive the material you send for processing. Sandbox network settings govern commands. Team calls strip `OPENAI_API_KEY` and `CODEX_API_KEY` from the child environment and use your local Codex login.
- Other eligible folders bound to the same conversation may be passed to Codex with `--add-dir`. Bind only what you need. Place an empty `.codex-bridge-local-only` file in folders you want excluded. Markers and credential checks cannot replace system access controls. Keep secrets out of prompts, attachments and drafts.
- Choose a specific subproject as the working directory. A top-level file can broaden candidate discovery for its root. With declared outputs, additional reported files are attachments. Without an explicit list, the plugin can use valid artifacts reported by the builder. Other workspace changes remain in the audit and do not automatically become deliverables.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `CODEX_BRIDGE_CODEX_BIN` | Absolute path to the Codex executable |
| `CODEX_BRIDGE_STATE_DIR` | Central location for state, handoffs and run records |
| `CODEX_BRIDGE_SANDBOX` / `CODEX_BRIDGE_NETWORK_ACCESS` / `CODEX_BRIDGE_APPROVAL` | Override the build sandbox, command networking and approval policy |
| `CODEX_BRIDGE_IDLE_TIMEOUT` | Seconds with no output before timeout. Defaults to 600. Set to 0 to disable |
| `CODEX_BRIDGE_MODEL` / `CODEX_BRIDGE_EFFORT` | Defaults for direct CLI calls. Team dispatch uses the current catalog and round selection |
| `CODEX_BRIDGE_EPHEMERAL` / `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` | Direct CLI options for ephemeral sessions and generated image cleanup. Team calls retain sessions and disable automatic image cleanup |

## Task records

By default, each exchange writes handoffs under `~/.codex-bridge-state/collaboration/<conversation-hash>/handoffs/<task-id>/`. A configured `state_dir` replaces the base directory. Open **Preview** to copy paths.

| Record | What it contains |
| --- | --- |
| `1-Gemini-to-GPT.md` | User requirements, current design, sources and instructions for this round |
| `1-GPT-to-Gemini.md` | Results, checks, trade-offs and unresolved issues |
| `active.json` and `versions/` | Conversation state and small-file copies. Files over 8 MiB keep only fingerprints. Save separate versions of large files |
| `<workdir>/.codex-bridge/` | Local run records when central storage is not configured. Native Codex sessions also remain in `$CODEX_HOME/sessions/` |

Fixed inputs use SHA-256 fingerprints. Keep drafts separate from source data so that you can edit and resubmit them. In automatic view, completed results generally fold into history after ten minutes. Expand the earlier task to inspect it. `attention` means an item needs review. `unchecked` means the result was saved but verification is incomplete. The round limit stops further dispatch.

For adjacent successful rounds in the same task and session, the dashboard uses differences between comparable cumulative totals to show per-round usage. It keeps the original value when a prior record is missing or a counter resets. For billing, consult the provider's records.

## Development and tests

Use the full repository. The UI build requires Node.js and npm. Build before testing so both single-file views reflect the current source.

```sh
npm ci --prefix ui
npm run build --prefix ui
node --test ui/tests/render.test.mjs
python -m unittest discover -s tests -v
agy plugin validate --strict .
```

To export a portable folder with `python3` launchers, run `python3 scripts/install_global.py --portable-python3 --target ../codex-bridge`. See the [collaboration skill](../skills/antigravity-codex-bridge/SKILL.md) and [handoff protocol](../skills/antigravity-codex-bridge/references/prompt_contract.md) for the full contract in Chinese. Version 6.0.1 retains `budget_version: 5` for compatibility with existing task records.
