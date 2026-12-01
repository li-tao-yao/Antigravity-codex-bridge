# Antigravity Codex Bridge (`codex-bridge`)

[English](README.md) | [简体中文](README_CN.md)

An **Antigravity Plugin & Skill** that lets **Antigravity (Gemini)** act as your conversational project manager, prompt compiler, verifier, and plain-language translator while driving your locally authenticated **Codex CLI (GPT)** as a background engine for scientific research, numerical simulation, data processing, figure generation, and heavy coding.

---

## Why This Workflow Exists

- **Best of both subscriptions, zero extra API keys**: Reuses your Gemini subscription (inside Antigravity) and your ChatGPT Plus/Pro subscription (via local `codex` CLI login). Strips `OPENAI_API_KEY` / `CODEX_API_KEY` from Codex subprocesses by default to prevent accidental pay-as-you-go billing.
- **Eliminates robotic / defensive GPT output**: Every call combines an execution-contract prompt header with `codex exec --output-schema` strict JSON enforcement, forcing Codex to return factual metrics, artifacts, and verification status. Antigravity independently inspects deliverables (backed by objective Git / filesystem change audits) and translates them into concise human language.
- **Built-in Clean MCP Apps Monitor (`v2.0`)**: Ships a zero-dependency Python stdio MCP server bundled directly in the plugin (`mcp_config.json`) exposing a minimalist right-pane **Codex Status** live progress bar (`aux_pane`) and a left-sidebar **Codex Monitor** global dashboard (`global`) showing official ChatGPT subscription rate-limit windows, token usage, call history, and Codex disk-cache footprint.
- **Built for modern Codex CLI (`0.172.0+`)**: Uses the stable `codex exec` / `resume` / `fork` execution path for tasks (supporting `--image`, `--ephemeral`, `fork`, and long-running background wakeups without MCP timeouts) and short-lived `codex app-server --stdio` RPC only for official quota queries (`account/rateLimits/read`).
- **Disk-cache hygiene (`--ephemeral`, `--prune-generated-images`, `--state-dir`, `cleanup`)**: Stops large session rollouts and intermediate image renders from silently filling up your system drive (`~/.codex/`).
- **Cross-platform, zero third-party runtime dependencies**: Pure Python 3.10+ standard library supporting Windows, macOS, and Linux (including Windows Store / macOS Desktop Codex auto-discovery).

> *Credit*: Official quota RPC (`account/rateLimits/read`), API-key guard, and Antigravity MCP Apps monitoring ideas were inspired by [poliucode/antigravity-codex-mcp](https://github.com/poliucode/antigravity-codex-mcp) (MIT).

---

## Architecture

```text
You (natural language goals, messy ideas, quick feedback)
  │
  ▼
Antigravity / Gemini  [Orchestrator, Prompt Compiler, Verifier, Translator]
  ├─ 1. Compiles intent into structured engineering specs (--prompt-file)
  ├─ 2. Dispatches `codex_bridge.py run | resume | fork` (supports parallel runs)
  ├─ 3. Enforces strict JSON report via `--output-schema` (strips filler/hedging)
  ├─ 4. Inspects real artifacts/plots & self-repairs minor script errors (<=2 turns)
  └─ 5. Reports plain-language conclusions, metrics, files, and clear next options
  │
  ▼
Local Codex CLI / GPT  [Background Computation, Simulation, Coding & Image Gen]
  └─ Runs inside sandbox (`workspace-write` / `read-only` / `--worktree`)
```

---

## Prerequisites

1. **Antigravity** (IDE or `agy` CLI)
2. **Codex CLI** installed and logged in (`codex login status` -> `Logged in using ChatGPT` or API key)
3. **Python 3.10+** (standard library only; no `pip install` needed)

---

## Installation

### Option 1: Install as an Antigravity Plugin (Recommended)

```bash
# Clone the repository
git clone https://github.com/li-tao-yao/Antigravity-codex-bridge.git
cd Antigravity-codex-bridge

# Install as a global Antigravity plugin (~/.gemini/config/plugins/codex-bridge)
python scripts/install_global.py --mode plugin --force
```

Or validate & install directly with `agy`:

```bash
agy plugin validate --strict .
agy plugin install .
```

### Option 2: Install as a Standalone Global Skill

```bash
python scripts/install_global.py --mode skill --force
```

---

## Configuration (CLI Flags > Env Vars > `~/.codex-bridge.json` > Codex Default)

No personal model or hardware defaults are hardcoded in this repository. By default, omitting `--model` and `--effort` delegates cleanly to your existing `~/.codex/config.toml`.

### Environment Variables

| Variable | Description | Example |
| :--- | :--- | :--- |
| `CODEX_BRIDGE_MODEL` | Default Codex model slug | `gpt-6.2-astra` |
| `CODEX_BRIDGE_EFFORT` | Default reasoning effort (`low`/`medium`/`high`/`xhigh`/`max`/`ultra`) | `xhigh` |
| `CODEX_BRIDGE_SANDBOX` | Default sandbox (`read-only`/`workspace-write`/`danger-full-access`) | `workspace-write` |
| `CODEX_BRIDGE_APPROVAL` | Approval policy inside sandbox (default `never`) | `never` |
| `CODEX_BRIDGE_EPHEMERAL` | Set `1`/`true` to skip writing session rollouts to `$CODEX_HOME/sessions/` | `1` |
| `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` | Set `1`/`true` to auto-delete intermediate raw images in `$CODEX_HOME/generated_images/<id>` after successful turns | `1` |
| `CODEX_BRIDGE_STATE_DIR` | Store `.codex-bridge` run logs outside clean deliverable folders | `/tmp/codex-bridge-state` |
| `CODEX_BRIDGE_NO_INHERIT_PATH` | Set `1`/`true` to disable forwarding host `PATH` into Codex sandbox | `0` |
| `CODEX_BRIDGE_CODEX_BIN` | Explicit path to `codex` binary | `/opt/homebrew/bin/codex` |

### Optional Machine-Local Defaults (`~/.codex-bridge.json`)

Create `~/.codex-bridge.json` (outside any git repo) to persist your personal defaults across shells:

```json
{
  "model": "gpt-6.2-astra",
  "effort": "xhigh",
  "sandbox": "workspace-write",
  "prune_generated_images": true
}
```

---

## Quick Usage

### Verify Environment

```bash
python skills/codex-bridge/scripts/codex_bridge.py doctor
```

### Run, Resume, Fork & Cleanup

**macOS / Linux (Bash/Zsh):**

```bash
# 1. Start a multi-turn task
python skills/codex-bridge/scripts/codex_bridge.py run \
  --workdir /path/to/project \
  --name sim-01 \
  --prompt "Fit data.csv with single and double exponential decay models and compare AIC/BIC."

# 2. Iterate on the same Codex session with feedback
python skills/codex-bridge/scripts/codex_bridge.py resume \
  --workdir /path/to/project \
  --session sim-01 \
  --prompt "Trim the first 5 ms of noise, re-fit, and plot residuals."

# 3. Fork a parallel comparison branch
python skills/codex-bridge/scripts/codex_bridge.py fork \
  --workdir /path/to/project \
  --session sim-01 \
  --new-name sim-01-huber \
  --prompt "Re-run using Huber robust loss and compare fitted decay constants."

# 4. One-off task without writing Codex session cache or leaving intermediate images
python skills/codex-bridge/scripts/codex_bridge.py run \
  --workdir /path/to/output \
  --name quick-fig \
  --ephemeral \
  --prune-generated-images \
  --state-dir /tmp/codex-bridge-state \
  --prompt-file task.md
```

**Windows (PowerShell 7):**

```powershell
# Start a one-off task with clean C-drive cache control
python skills/codex-bridge/scripts/codex_bridge.py run `
  --workdir "D:\projects\sim" `
  --name "quick-fig" `
  --ephemeral `
  --prune-generated-images `
  --prompt-file "task.md"

# Preview and clean cached Codex artifacts for bridge-tracked sessions
python skills/codex-bridge/scripts/codex_bridge.py cleanup --workdir "D:\projects\sim" --include-sessions
python skills/codex-bridge/scripts/codex_bridge.py cleanup --workdir "D:\projects\sim" --include-sessions --apply
```

---

## Where Files Are Stored (Cache & Disk Footprint Guide)

| Location | Contents | How to Minimize / Control |
| :--- | :--- | :--- |
| `<workdir>/` | Final scripts, datasets, and figures produced by Codex | Your deliverables |
| `<workdir>/.codex-bridge/` (or `--state-dir`) | Lightweight text logs (`sessions.json`, `prompt.md`, `events.jsonl`, `result.json`) | Pass `--state-dir` to keep deliverable directories spotless |
| `$CODEX_HOME/sessions/` (`~/.codex/sessions/`) | Full Codex rollout JSONL (can grow 10–30+ MB when inspecting images) | Pass `--ephemeral` for one-off tasks, or run `cleanup --include-sessions --apply` |
| `$CODEX_HOME/generated_images/<id>/` | Raw intermediate renders from Codex's native `image_generation` tool | Pass `--prune-generated-images` (or set `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES=1`) |

---

## Development & Tests

```bash
python -m unittest discover -s tests -v
agy plugin validate --strict .
```

## License

[MIT](LICENSE)
