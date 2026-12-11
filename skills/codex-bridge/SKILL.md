---
name: codex-bridge
description: >-
  Orchestrate local Codex CLI (GPT) from Antigravity (Gemini) in a quality-first dual-model
  loop: Gemini leads planning, design, substantive review, and final authoring/polish; Codex
  executes rigorous engineering, scientific computing, data processing, and read-only technical
  audits. Use when delegating substantial technical work to Codex/GPT, running review-and-revise
  resume loops, forking experimental branches, or running two-tier read-only audits.
---

# Codex Bridge — Quality-First Gemini × Codex Collaboration (v2.4.2)

This skill structures collaboration between **Antigravity (Gemini 4 Neon)** and **local Codex CLI (GPT)** with strict role boundaries and mechanical quality-gate enforcement:

- **Antigravity / Gemini (Lead Orchestrator, Gatekeeper & Final Author)**: interprets user intent and stance, designs architecture/document/UI direction, locks interfaces and acceptance criteria, conducts **substantive 4-axis review** of Codex outputs, drives targeted `resume` revision loops, and performs the **Mandatory Gemini Final Authoring / Full Polish Pass** before delivering to the user.
- **Local Codex CLI / GPT (Engineering & Analytical Worker + Read-Only Auditor)**: executes substantial, well-bounded engineering/scientific blocks (code modules, algorithms, debugging, numerical simulation, data pipelines, math/physics verification, structured evidence tables, plotting scripts) and read-only technical audits (`review`).

## Bundled Components

- Always-active division-of-labor rule: [rules/AGENTS.md](../../../rules/AGENTS.md)
- Mechanical `PreToolUse` + `Stop` quality gates: [hooks.json](../../../hooks.json) → [hooks/quality_gate.py](../../../hooks/quality_gate.py)
- Bridge CLI (zero third-party dependencies, Windows / macOS / Linux): [codex_bridge.py](./scripts/codex_bridge.py)
- Strict execution report schema: [codex_report.schema.json](./schemas/codex_report.schema.json)
- Strict two-tier read-only review schema: [codex_review.schema.json](./schemas/codex_review.schema.json)
- Dispatch, revision, audit, and final-authoring templates: [prompt_contract.md](./references/prompt_contract.md)

## Hard Role Boundaries (Non-Negotiable)

| Task Type | Owner | Rule |
| :--- | :--- | :--- |
| Code modules, algorithms, numerical simulation, data processing, multi-file debugging, plotting scripts, math/code audits | **Codex (GPT)** → reviewed & polished by **Gemini** | Delegate via `codex_bridge.py run` (or `review` for read-only audits). Treat every output as an **intermediate engineering draft**. |
| **Final human-facing persuasive or narrative writing**: peer-review rebuttal/response letters, academic prose/polishing, executive reports, proposals, presentation storytelling, UX copy | **Gemini Directly (NEVER delegate final copy to Codex)** | Codex's factual/terse style produces choppy, defensive, unreadable prose. For hybrid tasks (e.g., physics audit + rebuttal letter), use Codex **only** for read-only technical audit (`review`), numerical calculations, or raw evidence tables — **Gemini writes and builds the final reader-facing deliverable directly**. |
| Edits under ~40 lines, wording tweaks, tightly coupled visual/layout iteration | **Gemini Directly** | Skip Codex dispatch overhead. |

## Core Principles

1. **Codex Output Is Always a Draft ("半成品底稿")**: Never forward raw Codex prose, raw Codex Word/Markdown/HTML documents, or unverified diffs straight to the user. Every `run` / `resume` / `fork` returns an `orchestrator_gate` payload and is mechanically checked by the plugin's `Stop` hook (`hooks/quality_gate.py`).
2. **Quality First Over Disk Shrinking**: Keep sessions **resumable by default (`ephemeral=false`)** so multi-turn review-and-revise preserves full context. Keep Codex's native session cache in its default `$CODEX_HOME` location. Use `--prune-generated-images` (lossless) only after final outputs succeed; reserve `--ephemeral` for throwaway one-shots that will never need `resume`.
3. **Strict Workspace Hygiene (No Stray Files)**: Always anchor `--workdir` directly to the active Antigravity workspace directory (or the user-specified task subfolder inside it). Pass long specs via `--stdin` or write temporary prompt files inside the conversation's artifact `scratch/` directory—never scatter stray prompt/temp files in the project root.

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

## 5-Stage Closed-Loop Workflow (Mechanically Enforced)

### Stage 1: Plan, Classify Boundary & Lock Interfaces (Gemini Lead)
- Inspect the workspace, code, data, and constraints first.
- **Check the Hard Role Boundary table above**: split hybrid tasks cleanly so Codex handles ONLY technical verification/computation/data/code while Gemini retains ownership of reader-facing narrative, persuasion, and final document/UI presentation.
- **Optional Plan / Technical Challenge**: For high-stakes math, physics, or architecture decisions, run `codex_bridge.py review` (read-only) so Codex independently checks assumptions, edge cases, and blind spots before implementation starts.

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

- **Never kill healthy long runs with short wall-clock `--timeout`**: Leave `--timeout 0` (the default) for substantial tasks; rely on `--idle-timeout` (default `600s`) plus Antigravity's `NotificationTimeoutSeconds` (`600`–`900s`).
- **Shard very large batch workloads**: Split >8 repositories or >50 large files into 2–3 concurrent `codex_bridge.py run` sessions (distinct `--name` aliases) and synthesize in Gemini.
- Pass `--image "<path>"` (repeatable) whenever Codex needs to inspect figures, diagrams, or UI screenshots.

### Stage 3: Independent 4-Axis Gemini Inspection (Never Trust Summaries or Regex Alone)
After Codex finishes, check `orchestrator_gate` and inspect the **real deliverables** across **all 4 axes**:
1. **Technical & Empirical Correctness**: Check `ok`, `workspace_audit.changed_files`, real diffs, code/math logic, and run verification tests/commands yourself.
2. **User-Goal, Stance & Audience Fit (CRITICAL — Not Just Keyword Regexes!)**: Read the actual output from the end reader/user's seat. Does it actually accomplish *why* the user asked for it? Does it explain clearly and hold the intended constructive stance—or does it feel cold, defensive, disconnected, or missing its core explanatory purpose?
3. **Sibling Completeness**: Verify every changed rule, symbol, parameter, or behavior was updated across all parallel places.
4. **Human Readability & Visual Comfort**: Inspect rendered figures/PDFs/UI via `read_file` and check whether prose reads naturally and comfortably for a human reader.

### Stage 4: Directed Revision Loop (Gemini → Codex `resume`, Max 2 Rounds)
Classify every defect found in Stage 3 into two strict tiers:
- **Blocking (Must-Fix → bounce back via `resume`)**:
  - Wrong logic/math/facts, failing tests, broken interfaces, incomplete sibling edits, **OR**
  - **Goal / Stance / Explanatory-Logic Failure** (e.g., misses the user's real communicative purpose, lacks clear logical explanation, or solves the wrong framing).
  Compile a focused Revision Spec ([prompt_contract.md](./references/prompt_contract.md) §2) with exact location/evidence, concrete target behavior, `Keep Unchanged` constraints, and a verification check.
- **Gemini-Owned Polish & Authoring (Hold for Stage 5)**:
  - Tone, prose flow, de-GPT-ification, cohesive storytelling, typography, layout aesthetics, and copy clarity—owned directly by Gemini in Stage 5 once the technical substance passes.

**Hard Loop Cap (`max_review_rounds = 2`)**: Allow at most **2 revision rounds** per task. If `review_loop_warning` triggers or blocking issues still remain after Round 2, stop looping and escalate cleanly to the user with concrete options and a recommendation.

### Stage 5: Mandatory Gemini Final Authoring, Full Polish & Regression Re-Check → Deliver
Once Codex's engineering substance passes Stage 3–4, **Gemini takes full ownership of the final deliverable**:
1. **Full Final Authoring / Polish Pass (NO Superficial Patching)**:
   - **Human-facing documents, prose, reports, letters, presentations, UI copy**: Rewrite/regenerate the full reader-facing text and presentation cleanly as Gemini—coherent, natural, comfortable to read, and directly aligned with the user's goal. **Swapping 2–3 opening sentences inside Codex's raw prose is forbidden and does NOT count as Stage 5.**
   - **Code & data deliverables**: Simplify over-engineered GPT boilerplate, clarify comments/logs/UX messages, and ensure clean formatting without breaking verified logic.
2. **Mandatory Post-Edit Regression Re-Check (Mechanically Enforced by `Stop` Hook)**:
   - After Gemini's final edits, **re-run verification commands/tests and visually re-inspect rendered PDFs/figures/UI (`read_file`)** to prove zero regressions.
   - If Gemini attempts to reply without inspecting Codex's output, without rewriting/polishing human-facing files Codex touched, or without re-verifying after its final edit, the bundled `Stop` hook (`hooks/quality_gate.py`) will block termination and force completion of the missed gate(s).
3. **Plain-Language Delivery**: Never dump raw JSON, command logs, or defensive boilerplate. Lead with:
   - **Core Conclusion**: Direct outcome and verified numbers upfront.
   - **Deliverables**: Clickable paths to created/updated files or figures.
   - **Material Assumptions / Blockers**: Only decision-relevant items (omit if none).
   - **Next Options**: 1–3 concrete follow-ups only if further iteration is useful.

## Guardrails

- **Data Privacy**: Local Codex CLI sends prompts and read workspace context to OpenAI's backend. Never feed restricted, confidential, or regulated materials into Codex unless explicitly authorized by the user.
- **No `codex mcp-server` Dependency**: Modern Codex CLI (`0.172.0+`) removed `codex mcp-server`; task execution uses `codex exec` / `resume` / `fork`, while `codex app-server --stdio` is used only for short-lived `account/rateLimits/read` quota lookups.
