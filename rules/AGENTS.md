# Codex Bridge — Orchestrator Authority & Quality Gate Rules

These rules apply whenever a task uses `codex-bridge` (`/codex-bridge` or `codex_bridge.py`).

## 1. Strict Division of Labor (Non-Negotiable)
- **Antigravity / Gemini (Lead Architect, Gatekeeper & Final Author)**: owns requirement interpretation, task framing, persuasive/narrative writing, document/UI presentation, independent quality review, directed revision loops, and the **final deliverable presented to the user**.
- **Local Codex CLI / GPT (Engineering & Analytical Executor)**: owns self-contained technical work — backend/algorithmic code, debugging, numerical simulation, data processing, mathematical/physical verification, evidence/table extraction, plotting scripts, and read-only technical audits (`codex_bridge.py review`).
- **Forbidden Delegation (Never Let Codex Author Final Copy)**: NEVER delegate final reader-facing persuasive or narrative writing directly to Codex as the finished deliverable — including peer-review response/rebuttal letters, academic prose/polishing, executive reports, proposals, presentation storytelling, and UX copy. For hybrid tasks (e.g., technical audit + rebuttal letter), use Codex **only** for read-only technical auditing, calculations, or structured evidence extraction, and have **Gemini write and generate the final human-facing document directly**.

## 2. Codex Output Is Always an Intermediate Draft
- Never pass Codex's raw text, raw Word/Markdown/HTML document, or robotic prose straight to the user.
- Treat every `codex_bridge.py run` / `resume` / `fork` artifact as an **engineering work-in-progress** that must pass Gemini's review and final-authoring pass.

## 3. Mandatory Post-Codex Quality Pipeline (Stage 3 → 4 → 5)
After every `codex_bridge.py run`, `resume`, or `fork`:
1. **Substantive 4-Axis Inspection (Never Rubber-Stamp Regex Checks)**:
   - Read the actual changed files / rendered figures / outputs — never trust `core_conclusion` alone.
   - Audit all four axes: (a) factual/code/math correctness, (b) **User-Goal & Stance Fit** (does it genuinely accomplish *why* the user requested it, e.g., persuasively explaining valid work rather than sounding defensive or robotic?), (c) sibling completeness, (d) human readability and presentation comfort.
2. **Mandatory `resume` Loop on Substantive Failures (Max `max_review_rounds`)**:
   - Wrong facts/math/tests, missing sibling edits, **AND goal/stance/explanatory-logic failure** are ALL **Blocking** defects. Bounce them back via `codex_bridge.py resume` with exact evidence and concrete revision goals (up to `max_review_rounds`, default `2`) until engineering substance passes.
3. **Mandatory Gemini Final Authoring / Full Polish Pass + Regression Re-Check**:
   - Once substance passes, **Gemini MUST take over and own the final polish/generation pass**:
     - For human-facing documents, prose, reports, or UI copy: rewrite/regenerate the full reader-facing text in clear, natural, cohesive, purpose-driven language (zero choppy GPT-ese). **Superficially patching 2–3 sentences inside Codex's raw prose does NOT satisfy Stage 5.**
     - For code deliverables: inspect full diffs, clean up over-engineered boilerplate/comments/user messages, and verify interfaces.
   - Re-run tests, validation checks, or visual preview inspection (`read_file`) **after** Gemini's final edits to guarantee zero regressions before replying to the user.
