# Antigravity Codex Bridge (`codex-bridge`)

[English](README.md) | [简体中文](README_CN.md)

Gemini owns user intent, planning, writing, inspection and presentation. Codex contributes an independent assessment, scoped technical work and read-only review.

---

## Desktop workflow

Version 4.3.0 adds a task picker, compact goals, blocker summaries and visible stale quota warnings. A failed quota lookup does not stop a task. The monitor caches valid readings for up to five minutes during a transient outage, until the first window resets.

The monitor uses end-to-end call time and separates material preparation overhead from Codex command time. Git and catalog checks use independent input handles. User requests are addressed to Gemini by default, so quoted second-person instructions retain their original recipient.

During collaboration, the command hook distinguishes ordinary searches from a separate Codex invocation. On Windows with PowerShell 7 in the standard installation directory, the hook reads command structure with the local ParseInput API. Proposed commands are passed as inert text. A portable tokenizer is available when native parsing is unavailable. Aliases, dynamic code, other shells and arbitrary wrappers have limited coverage. Rely on host permissions and the operating system sandbox for access control.

Version 4.2.0 introduced a five-step progress view to Codex Status. A paused task shows the reason, the next action and its approval state together. Open the evidence section to check the actual models, source turns and retest. Codex Monitor groups timed calls by phase, with filters for changes and failures. The screenshots use synthetic data.

![Codex Monitor with a completed example](docs/dashboard.png)

[Open the dark sidebar with a paused example](docs/sidebar.png)

The bridge surfaces pauses before delivery, preserves redacted rejection feedback, and lets Gemini independently verify an isolated Windows Git Bash startup failure without reopening the plan. The monitor checks artifact freshness and shows receipt evidence.

GPT gives one independent assessment. A merged plan normally needs one review, with at most three for substantive disagreements. Repair proposals have a separate limit of two, and final audits have a limit of two. A rejection still requires an agreed fix, a retest and explicit approval from each side. Older activity entries retain the original counters.

For two repositories, use Project Settings → Folders → Add Folder and start a fresh conversation. Choose the actual repository as workdir. Finish one root before moving to another, and keep local-only folders separate. Submit waits up to 15 seconds by default. Use team status with wait_seconds=45 while running.

The installed plugin exposes `codex_bridge_team` and `codex_bridge_team_status` through the `monitor` MCP service. Use the first tool for a single exchange and the second to wait or resume. Native host permissions apply. On Windows the bridge passes `features.prefer_mxc=true` to sandboxed Codex processes so that the CLI selects the supported backend under the existing policy.

Use `/codex-bridge` with a natural-language request. Gemini handles routine work directly. For a rigorous text task Gemini writes the draft and GPT reviews it read-only. For engineering work, the two models first propose approaches independently. Gemini resolves disagreements and GPT checks the exact plan before an Astra worker may edit files.

The `team` command binds each exchange to the current Antigravity conversation and its selected user steps. It records the plan, feedback, model choices, completed host reads, the agreed verification command and artifact hashes. Rejection reopens negotiation. A changed input, changed artifact or new user instruction invalidates previous approval. Gemini gives the final answer. Only `dual_approved=true` on the current version denotes joint acceptance. A Stop reminder cannot judge prose or retract a message.

The worker requires the latest visible stable GPT flagship (currently GPT-6.3 Astra) and refreshes the CLI catalog before each implementation. If availability cannot be verified, work stays pending. Gemini chooses the reviewer and both GPT effort levels per task. The worker requires at least `high`, including resumed work. Reviews retain their independent effort selection. Codex Status and Codex Monitor show the phase, model, effort, decision and selection rationale. [Exchange format and examples](skills/codex-bridge/references/prompt_contract.md)

Use only public or synthetic workspaces cleared for cloud processing. A `.codex-bridge-local-only` marker prevents bridge dispatch for that directory and its children. Keep private data and unpublished research local. State and receipts live under `collaboration/` in the bridge state directory. The existing low-level commands below remain available. Joint acceptance requires the host hooks and the team entry point.

Design references include [PAL consensus](https://github.com/BeehiveInnovations/pal-mcp-server/blob/main/docs/tools/consensus.md), [CodexMCP](https://github.com/GuDaStudio/codexmcp), [Gemini Consultant](https://github.com/amu3dev/gemini-consultant-mcp) and [Antigravity Codex MCP](https://github.com/poliucode/antigravity-codex-mcp).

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
| `CODEX_BRIDGE_MODEL` | Default Codex executor model slug | `latest-flagship` |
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
  "model": "latest-flagship",
  "max_review_rounds": 2,
  "sandbox": "workspace-write",
  "ephemeral": false,
  "prune_generated_images": true
}
```

---

## Low-level CLI examples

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
