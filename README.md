# Antigravity Codex Bridge (`codex-bridge`)

[English](README.md) | [简体中文](README_CN.md)

An **Antigravity Plugin & Skill** that lets **Antigravity (Gemini)** act as your conversational project manager, prompt compiler, verifier, and plain-language translator while driving your locally authenticated **Codex CLI (GPT)** as a background engine for scientific research, numerical simulation, data processing, figure generation, and heavy coding.

---

## Why This Workflow Exists

- **Mechanically enforced Gemini-lead quality loop (`v2.4.1`)**: Bundles an always-active division-of-labor rule (`rules/AGENTS.md`), an `orchestrator_gate` payload on every `run`/`resume`/`fork`, and dual native Antigravity hooks (`hooks.json` → `hooks/quality_gate.py`): a `PreToolUse` upstream guard blocking direct delegation of final persuasive human-facing prose (e.g., rebuttal letters) to Codex write runs, plus a `Stop` hook (with `transcript_full.jsonl` + `telemetry.jsonl` zero-truncation lookup and triple anti-loop guard) verifying Stage 3 inspection, Stage 5 target-file authoring, and post-edit regression re-check.
- **Best of both subscriptions, zero extra API keys**: Reuses your Gemini subscription (inside Antigravity) and your ChatGPT Plus/Pro subscription (via local `codex` CLI login). Strips `OPENAI_API_KEY` / `CODEX_API_KEY` from Codex subprocesses by default to prevent accidental pay-as-you-go billing.
- **Eliminates robotic / defensive GPT output**: Every call pairs phase-specific contracts (`run` / `resume` / `review`) with strict `--output-schema` JSON enforcement and objective workspace file-change audits (Git SHA-1 + `diff --stat`, or non-Git filesystem snapshots).
- **Built-in User-First MCP Apps Console & Quota Monitor (`v2.3`)**: Ships a zero-dependency Python stdio MCP server bundled directly in the plugin (`mcp_config.json`) exposing a right-pane **Codex Status** console (`aux_pane`) and left-sidebar **Codex Monitor** workbench (`global`) with distinct color-coded info blocks (model, workspace folder, full date/time), human-readable live progress and outcomes (hiding noisy raw shell dumps behind an optional expandable drawer), official subscription quota windows, and stall-watchdog (`--idle-timeout`) timeout diagnostics.
- **Built for modern Codex CLI (`0.172.0+`)**: Uses the stable `codex exec` / `resume` / `fork` execution path for tasks (supporting `--image`, `fork`, and long-running background wakeups without MCP timeouts) and short-lived `codex app-server --stdio` RPC only for official quota queries (`account/rateLimits/read`).
- **Workspace hygiene with quality-first caching**: Anchors `--workdir` to the active workspace and keeps sessions resumable by default (`ephemeral: false`) in `$CODEX_HOME`, with lossless `--prune-generated-images` and optional `--ephemeral` / `cleanup` on demand.
- **Cross-platform, zero third-party runtime dependencies**: Pure Python 3.10+ standard library supporting Windows, macOS, and Linux (including Windows Store / macOS Desktop Codex auto-discovery).

> *Credit*: Official quota RPC (`account/rateLimits/read`), API-key guard, and Antigravity MCP Apps monitoring ideas were inspired by [poliucode/antigravity-codex-mcp](https://github.com/poliucode/antigravity-codex-mcp) (MIT).

---

## Architecture

```text
You (natural language goals, messy ideas, sign-off)
  │
  ▼
Antigravity / Gemini  [Lead Orchestrator, Designer, Reviewer, Final Polisher]
  ├─ 1. Plan & Design: inspect context, design interfaces & acceptance criteria
  │     (optional read-only `codex_bridge.py review` to challenge complex plans)
  ├─ 2. Dispatch: send substantial blocks via `codex_bridge.py run` (resumable)
  ├─ 3. Review & Revise Loop (max 2 rounds): inspect real diff/files/plots;
  │     bounce Blocking defects back via `resume` (hold Polish items for Step 4)
  ├─ 4. Final Polish Pass: Gemini refines copy/visuals/readability & re-verifies
  └─ 5. Deliver: concise plain-language summary, metrics, and clickable paths
  │
  ▼
Local Codex CLI / GPT  [Rigorous Executor & Read-Only Two-Tier Auditor]
  └─ Runs anchored to active workspace (`workspace-write` / `read-only` / `--worktree`)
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
| `CODEX_BRIDGE_MODEL` | Default Codex executor model slug | `gpt-6.2-astra` |
| `CODEX_BRIDGE_EFFORT` | Default executor reasoning effort (`low`/`medium`/`high`/`xhigh`/`max`/`ultra`/`persistent`) | `xhigh` |
| `CODEX_BRIDGE_REVIEW_MODEL` | Optional dedicated model for `review` audits (falls back to `MODEL`) | `gpt-6.2-sol` |
| `CODEX_BRIDGE_REVIEW_EFFORT` | Optional reasoning effort for `review` audits (falls back to `EFFORT`) | `high` |
| `CODEX_BRIDGE_MAX_REVIEW_ROUNDS` | Max revision rounds before warning to escalate (default `2`) | `2` |
| `CODEX_BRIDGE_IDLE_TIMEOUT` | Stall watchdog in seconds (default `600`; resets on every live event; `0` disables) | `600` |
| `CODEX_BRIDGE_SANDBOX` | Default sandbox (`read-only`/`workspace-write`/`danger-full-access`) | `workspace-write` |
| `CODEX_BRIDGE_APPROVAL` | Approval policy inside sandbox (default `never`) | `never` |
| `CODEX_BRIDGE_EPHEMERAL` | Set `1`/`true` only for throwaway one-shots (default `false` to preserve `resume` context) | `0` |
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
  "review_model": "gpt-6.2-sol",
  "review_effort": "high",
  "max_review_rounds": 2,
  "sandbox": "workspace-write",
  "ephemeral": false,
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

# 4. Read-only two-tier technical audit (blocking vs advisory)
python skills/codex-bridge/scripts/codex_bridge.py review \
  --workdir /path/to/project \
  --name plan-audit \
  --prompt "Audit the proposed API contract and recent git diff for provable blocking defects."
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
| `$CODEX_HOME/sessions/` (`~/.codex/sessions/`) | Full Codex session rollouts (required for multi-turn `resume` quality) | Keep enabled by default (`ephemeral: false`); clean old sessions on demand via `cleanup --include-sessions --apply` |
| `$CODEX_HOME/generated_images/<id>/` | Raw intermediate renders from Codex's native `image_generation` tool | Pass `--prune-generated-images` (or set `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES=1`) |

---

## Development & Tests

```bash
python -m unittest discover -s tests -v
agy plugin validate --strict .
```

## License

[MIT](LICENSE)
