---
name: codex-bridge
description: >-
  Orchestrate local Codex CLI (GPT) from Antigravity (Gemini) for scientific research,
  data processing, numerical simulation, image generation, and heavy engineering tasks.
  Use when delegating work to Codex/GPT, iterating via resume, forking parallel branches,
  or translating Codex outputs into concise, non-defensive human-readable reports.
---

# Codex Bridge — Antigravity × Codex Orchestration Skill

This skill turns Antigravity (Gemini) into an **orchestrator, prompt compiler, verifier, and plain-language translator**, driving the user's locally authenticated Codex CLI (`codex exec` / `resume` / `fork`) as a background execution engine.

## Bundled Components

- Bridge CLI (zero third-party dependencies, Windows / macOS / Linux): [codex_bridge.py](./scripts/codex_bridge.py)
- Strict JSON output schema (strips filler & defensive caveats): [codex_report.schema.json](./schemas/codex_report.schema.json)
- Prompt compilation & translation contract: [prompt_contract.md](./references/prompt_contract.md)

## Configuration Precedence

Every execution parameter resolves in strict priority order:

1. **CLI flags** (`--model`, `--effort`, `--sandbox`, `--ephemeral`, `--prune-generated-images`, `--state-dir`, ...)
2. **Environment variables**:
   - `CODEX_BRIDGE_MODEL` (if unset, delegates to the user's `~/.codex/config.toml` default)
   - `CODEX_BRIDGE_EFFORT` (`low` | `medium` | `high` | `xhigh` | `max` | `ultra` | `persistent`; unset -> Codex default)
   - `CODEX_BRIDGE_SANDBOX` (`read-only` | `workspace-write` | `danger-full-access`; default `workspace-write`)
   - `CODEX_BRIDGE_APPROVAL` (default `never`)
   - `CODEX_BRIDGE_EPHEMERAL` (`1`/`true` -> pass `--ephemeral`, skip writing rollout JSONL to `$CODEX_HOME/sessions/`)
   - `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` (`1`/`true` -> delete only this session's intermediate cache under `$CODEX_HOME/generated_images/<id>` after final outputs succeed)
   - `CODEX_BRIDGE_STATE_DIR` (store `.codex-bridge` session logs & live telemetry outside clean deliverable folders)
   - `CODEX_BRIDGE_ALLOW_API_KEY` (`1`/`true` -> allow `OPENAI_API_KEY` / `CODEX_API_KEY` passthrough; stripped by default to guarantee ChatGPT subscription billing)
   - `CODEX_BRIDGE_CODEX_BIN` (explicit path to `codex` binary)
3. **Optional machine-local defaults file**: `~/.codex-bridge.json` (never committed to git; accepts keys `model`, `effort`, `sandbox`, `approval`, `ephemeral`, `prune_generated_images`, `state_dir`, `allow_api_key`, `codex_bin`).
4. **Built-in defaults**: `sandbox=workspace-write`, `approval=never`, subscription-only API-key guard enabled, model/effort inherited from Codex's own `config.toml`. On `resume`/`fork`, omitted flags inherit the saved session's settings automatically.

## 4-Step Execution Workflow

### Step 1: Align High-Level Direction
- When the goal and key constraints are clear, compile the spec and dispatch directly without asking approval on every prompt draft (unless the user asks to review prompts first).
- Only pause to ask 1–3 concise questions when missing inputs would fundamentally change the scientific method or target files.

### Step 2: Compile Engineering Spec & Dispatch
1. Never forward vague conversational chat verbatim. Compile a structured task spec following [prompt_contract.md](./references/prompt_contract.md) (Objective, Inputs, Editable Scope, Technical Requirements, Verification Criteria).
2. Write long prompts to a UTF-8 file and pass `--prompt-file` so shell quoting never breaks across Windows PowerShell, macOS, or Linux:

```bash
# New multi-turn session
python "<skill_dir>/scripts/codex_bridge.py" run \
  --workdir "<workspace_dir>" \
  --name "<task-alias>" \
  --prompt-file "<prompt_file>"

# One-off task with zero disk session bloat and auto-cleaned image cache
python "<skill_dir>/scripts/codex_bridge.py" run \
  --workdir "<workspace_dir>" \
  --name "<task-alias>" \
  --ephemeral \
  --prune-generated-images \
  --prompt-file "<prompt_file>"

# Continue an existing session based on user feedback
python "<skill_dir>/scripts/codex_bridge.py" resume \
  --workdir "<workspace_dir>" \
  --session "<task-alias>" \
  --prompt-file "<followup_prompt_file>"

# Fork a parallel experimental branch
python "<skill_dir>/scripts/codex_bridge.py" fork \
  --workdir "<workspace_dir>" \
  --session "<task-alias>" \
  --new-name "<branch-alias>" \
  --prompt-file "<branch_prompt_file>"

# Diagnostics, quota, model catalog, telemetry, history, and safe cache cleanup
python "<skill_dir>/scripts/codex_bridge.py" doctor
python "<skill_dir>/scripts/codex_bridge.py" quota
python "<skill_dir>/scripts/codex_bridge.py" models
python "<skill_dir>/scripts/codex_bridge.py" telemetry --limit 20
python "<skill_dir>/scripts/codex_bridge.py" list --workdir "<workspace_dir>"
python "<skill_dir>/scripts/codex_bridge.py" show --workdir "<workspace_dir>" --session "<task-alias>"
python "<skill_dir>/scripts/codex_bridge.py" cleanup --workdir "<workspace_dir>" --include-sessions
```

3. **Long-running simulations & live status panel**: Run via backgroundable terminal commands (`WaitMsBeforeAsync: 10000`, generous `NotificationTimeoutSeconds`) so long runs complete asynchronously and wake Antigravity automatically without polling. Live progress milestones stream directly to `active_calls.json` / `telemetry.jsonl` so the bundled right-pane **Codex Status** (`aux_pane`) and left-sidebar **Codex Monitor** (`global`) MCP App dashboards update in real time.
4. **Visual inputs**: Pass `--image "<path>"` (repeatable) whenever Codex should inspect plots, diagrams, or reference photos.
5. **Disk-cache discipline**: For one-off tasks that do not need multi-turn `resume`, prefer `--ephemeral`. Whenever Codex invokes native image generation and saves final deliverables into `--workdir`, pass `--prune-generated-images` so raw intermediate renders in `$CODEX_HOME/generated_images/` do not accumulate on the system drive.

### Step 3: Verify Deliverables & Silent Self-Repair
1. Inspect `ok`, `workspace_audit.changed_files` (objective Git or filesystem delta), `report.status`, `report.verification`, and `report.artifacts`. Independently spot-check critical generated data, logs, or figures (`read_file`) rather than trusting text summaries alone.
2. If Codex hits a fixable engineering error (syntax bug, missing import, typo, skipped verification, schema parse error) on a resumable session, silently `resume` up to 2 times to fix and re-verify before reporting back.

### Step 4: Plain-Language, Non-Defensive Report
Never paste raw Codex JSON or boilerplate disclaimers to the user. Synthesize concisely:
1. **Core Conclusion**: Direct answer and verified metrics upfront.
2. **Deliverables**: Clickable paths to created/modified scripts, datasets, or figures.
3. **Material Assumptions / Blockers**: Only decision-relevant limits or real blockers.
4. **Next Options**: 2–3 actionable follow-ups for rapid iteration via `resume` or `fork`.

## Guardrails

- **Data Privacy**: Local Codex CLI sends prompts and read workspace context to OpenAI's backend. Never feed restricted, confidential, or regulated materials into Codex unless explicitly authorized by the user.
- **No `codex mcp-server` Dependency**: Modern Codex CLI (`0.172.0+`) removed `codex mcp-server`; this skill relies exclusively on `codex exec` / `resume` / `fork`.
