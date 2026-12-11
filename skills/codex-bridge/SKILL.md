---
name: codex-bridge
description: >-
  Orchestrate local Codex CLI (GPT) from Antigravity (Gemini) in a quality-first dual-model
  loop: Gemini leads planning, design, review, and final polish; Codex executes rigorous
  implementation, scientific computing, data processing, and read-only technical audits.
  Use when delegating substantial work to Codex/GPT, running review-and-revise resume loops,
  forking experimental branches, or running two-tier read-only audits.
---

# Codex Bridge — Quality-First Gemini × Codex Collaboration

This skill structures collaboration between **Antigravity (Gemini 4 Neon)** and **local Codex CLI (GPT)** around each model's strengths:

- **Antigravity / Gemini (Lead Orchestrator, Designer, Reviewer & Final Polisher)**: understands messy human intent, inspects context, designs architecture/UX/visual direction, sets interfaces and acceptance criteria, independently inspects Codex outputs, drives directed revisions, and performs the **Final Polish Pass** before delivery.
- **Local Codex CLI / GPT (Rigorous Executor & Optional Read-Only Auditor)**: executes substantial, well-bounded engineering/scientific blocks (backend logic, algorithms, numerical simulation, data pipelines, plotting scripts, multi-file debugging) and optional read-only technical audits.

## Bundled Components

- Bridge CLI (zero third-party dependencies, Windows / macOS / Linux): [codex_bridge.py](./scripts/codex_bridge.py)
- Strict execution report schema: [codex_report.schema.json](./schemas/codex_report.schema.json)
- Strict two-tier read-only review schema: [codex_review.schema.json](./schemas/codex_review.schema.json)
- Dispatch, revision, audit, and final-polish templates: [prompt_contract.md](./references/prompt_contract.md)

## Core Principles

1. **Quality First Over Disk Shrinking**: Keep sessions **resumable by default (`ephemeral=false`)** so multi-turn review-and-revise preserves full context. Keep Codex's native session cache in its default `$CODEX_HOME` location. Use `--prune-generated-images` (lossless) to remove redundant intermediate renders only after final outputs succeed; reserve `--ephemeral` for trivial throwaway one-shots that will never need `resume`.
2. **Strict Workspace Hygiene (No Stray Files)**: Always anchor `--workdir` directly to the active Antigravity workspace directory (or the user-specified task subfolder inside it). Pass long specs via `--stdin` or write temporary prompt files inside the conversation's artifact `scratch/` directory—never scatter stray prompt/temp files in the project root.
3. **Dispatch Threshold (Avoid Communication Overhead)**:
   - **Delegate to Codex**: substantial, self-contained blocks with fixed interfaces and clear acceptance criteria (backend modules, algorithms, numerical simulation, data analysis, scientific figures via scripts, complex debugging).
   - **Do Directly in Gemini**: edits under ~40 lines, wording/copy fixes, UI/visual polish, or tightly coupled back-and-forth tweaks where writing a dispatch spec costs more than doing the edit.

## Configuration Precedence

`CLI flags` > `Env vars (CODEX_BRIDGE_*)` > `Optional ~/.codex-bridge.json` > `Codex ~/.codex/config.toml`:

- `CODEX_BRIDGE_MODEL` / `CODEX_BRIDGE_EFFORT`: default executor model & reasoning effort (unset -> Codex `config.toml`).
- `CODEX_BRIDGE_REVIEW_MODEL` / `CODEX_BRIDGE_REVIEW_EFFORT`: optional dedicated reviewer tier for `review` (e.g., `gpt-6.2-sol` + `high`, escalating to `gpt-6.2-astra` + `xhigh` for high-stakes logic).
- `CODEX_BRIDGE_MAX_REVIEW_ROUNDS`: revision-loop cap before escalating to the user (default `2`).
- `CODEX_BRIDGE_IDLE_TIMEOUT`: stall-only watchdog in seconds (default `600` = terminates only if Codex emits zero output for 10 minutes; resets on every live event so healthy long tasks finish cleanly).
- `CODEX_BRIDGE_SANDBOX` (default `workspace-write`; `review` defaults to `read-only`), `CODEX_BRIDGE_APPROVAL` (default `never`).
- `CODEX_BRIDGE_EPHEMERAL` (default `false`; `resume`/`fork` always stay resumable unless `--ephemeral` is passed explicitly on CLI).
- `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` (lossless post-success cleanup of `$CODEX_HOME/generated_images/<session_id>`).
- `CODEX_BRIDGE_STATE_DIR` (optional centralized bridge log/telemetry directory to keep workspaces spotless).
- `CODEX_BRIDGE_ALLOW_API_KEY` (default `false`: strips `OPENAI_API_KEY` / `CODEX_API_KEY` to guarantee ChatGPT subscription billing).
- `CODEX_BRIDGE_CODEX_BIN` (explicit `codex` binary path).

## 5-Stage Closed-Loop Workflow

### Stage 1: Plan, Design & Lock Interfaces (Gemini Lead)
- Inspect the workspace, code, data, and constraints first. Design the architecture, deliverables, interfaces, and objective acceptance criteria.
- For major architecture/direction choices, present a concise plan with your recommendation for user sign-off; for clear or small tasks, proceed directly.
- **Optional Plan Challenge**: For high-stakes or complex technical designs, run `codex_bridge.py review` (read-only) so Codex independently checks assumptions, edge cases, and blind spots before implementation starts.

### Stage 2: Compile Dispatch Spec & Run Codex (`run`)
Compile a structured task spec following [prompt_contract.md](./references/prompt_contract.md) §1 (Objective, Context & Inputs, Interfaces & Editable Scope, Technical Requirements, Acceptance & Sibling Completeness, Verification Criteria).

```bash
# 1. Start a resumable implementation session anchored to the active workspace
python "<skill_dir>/scripts/codex_bridge.py" run \
  --workdir "<active_workspace_dir>" \
  --name "<task-alias>" \
  --prompt-file "<scratch_or_prompt_file>"

# 2. Send targeted Gemini review feedback back to the same Codex session (max 2 rounds)
python "<skill_dir>/scripts/codex_bridge.py" resume \
  --workdir "<active_workspace_dir>" \
  --session "<task-alias>" \
  --prompt-file "<feedback_prompt_file>"

# 3. Fork a parallel experimental branch when comparing alternatives
python "<skill_dir>/scripts/codex_bridge.py" fork \
  --workdir "<active_workspace_dir>" \
  --session "<task-alias>" \
  --new-name "<branch-alias>" \
  --prompt-file "<branch_prompt_file>"

# 4. Run a read-only two-tier Codex audit (plan challenge or high-stakes final check)
python "<skill_dir>/scripts/codex_bridge.py" review \
  --workdir "<active_workspace_dir>" \
  --name "<review-alias>" \
  --prompt-file "<audit_prompt_file>"

# 5. Diagnostics, quota, models, telemetry, and optional cache cleanup
python "<skill_dir>/scripts/codex_bridge.py" doctor
python "<skill_dir>/scripts/codex_bridge.py" quota
python "<skill_dir>/scripts/codex_bridge.py" models
python "<skill_dir>/scripts/codex_bridge.py" telemetry --limit 20
python "<skill_dir>/scripts/codex_bridge.py" list --workdir "<active_workspace_dir>"
python "<skill_dir>/scripts/codex_bridge.py" cleanup --workdir "<active_workspace_dir>"
```

- **Never kill healthy long runs with short wall-clock `--timeout`**: Leave `--timeout 0` (the default) for substantial tasks! Rely on `--idle-timeout` (default `600s`, resets on every live event) plus Antigravity's non-destructive `NotificationTimeoutSeconds` (`600`–`900s`) so a healthy 10–25 minute task is never aborted right before finishing.
- **Shard very large batch workloads**: When auditing >8 repositories, >50 large files, or multi-stage heavy pipelines, split into 2–3 concurrent `codex_bridge.py run` sessions (distinct `--name` aliases, ~5–8 items per batch) and synthesize in Gemini, rather than cramming everything into one monolithic turn.
- Pass `--image "<path>"` (repeatable) whenever Codex needs to inspect figures, diagrams, or UI screenshots.

### Stage 3: Independent Gemini Inspection (Never Trust Summaries Blindly)
After Codex finishes, inspect the **real deliverables** before accepting anything:
1. Check `ok`, `workspace_audit.changed_files` (objective Git or filesystem delta), `report.verification`, and `report.artifacts`.
2. Read the actual diff/key files, visually inspect generated figures/UI with `read_file`, and run verification commands/tests yourself as the user would.
3. Check **sibling completeness**: verify that any changed rule, name, parameter, or behavior was updated across all parallel places rather than half-applied.

### Stage 4: Directed Revision Loop (Gemini → Codex `resume`, Max 2 Rounds)
Classify every issue found in Stage 3 into two strict tiers:
- **Blocking (Must-Fix → bounce back via `resume`)**: wrong logic/math/facts, failing tests, broken interfaces, unmet acceptance criteria, or incomplete sibling edits. Compile a focused Revision Spec ([prompt_contract.md](./references/prompt_contract.md) §2) naming exact file/line evidence, explicit `Keep Unchanged` constraints, sibling audit, and a mechanical check/test to prevent recurrence.
- **Polish (Non-Blocking → hold for Stage 5, NEVER bounce back to Codex)**: stiff/robotic phrasing, overly verbose labels, visual/aesthetic refinements, or tiny formatting tweaks.

**Hard Loop Cap (`max_review_rounds = 2`)**: Allow at most **2 revision rounds** per task. If `review_loop_warning` triggers or blocking issues still remain after Round 2, stop looping and escalate cleanly to the user with the concrete blocker, options, and recommendation.

### Stage 5: Gemini Final Polish Pass & Regression Re-Check → Deliver
Once Codex's output meets technical and functional standards:
1. **Final Polish Pass (Gemini)**: Directly refine human-facing copy, labels, headings, UI/figure typography, layout cleanliness, and code comments to eliminate GPT-isms and unnecessary clutter.
2. **Mandatory Regression Re-Check (Anti-Carelessness Guard)**: After making final edits, **re-run the relevant tests/scripts or re-inspect visual outputs** to prove nothing in Codex's verified logic regressed. If your final edits touched high-stakes logic (critical math, auth/permissions, data persistence), optionally run a read-only `codex_bridge.py review` gate.
3. **Plain-Language Delivery**: Never dump raw JSON, command logs, or defensive boilerplate. Lead with:
   - **Core Conclusion**: Direct outcome and verified numbers upfront.
   - **Deliverables**: Clickable paths to created/updated files or figures.
   - **Material Assumptions / Blockers**: Only decision-relevant items (omit if none).
   - **Next Options**: 1–3 concrete follow-ups only if further iteration is useful.

## Guardrails

- **Data Privacy**: Local Codex CLI sends prompts and read workspace context to OpenAI's backend. Never feed restricted, confidential, or regulated materials into Codex unless explicitly authorized by the user.
- **No `codex mcp-server` Dependency**: Modern Codex CLI (`0.172.0+`) removed `codex mcp-server`; task execution uses `codex exec` / `resume` / `fork`, while `codex app-server --stdio` is used only for short-lived `account/rateLimits/read` quota lookups.
