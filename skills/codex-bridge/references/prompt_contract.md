# Prompt Compilation, Review Feedback & Final-Authoring Contract

This reference standardizes handoffs across the 5-stage **Gemini (Lead / Gatekeeper / Final Author) × Codex (Rigorous Engineering Executor / Read-Only Auditor)** workflow.

> **Role Boundary Reminder**: Never dispatch final human-facing persuasive prose (rebuttal letters, academic narratives, executive reports, UX storytelling) directly to Codex as the finished deliverable. Use Codex for technical audits (`review`), math/code verification, data extraction, or structured engineering skeletons; Gemini authors and generates the final reader-facing copy in Stage 5.

---

## 1. Initial Dispatch Spec (`run`)

Pass via `--stdin` or a temporary UTF-8 file in the conversation `scratch/` directory (never leave stray prompt files in the project root):

```markdown
## Objective
State the exact technical outcome, engineering module, calculation, or intermediate draft artifact to produce in 1–2 sentences.

## Context & Inputs
- Active workspace path and relevant input files (code, datasets, reference plots)
- Locked domain parameters, formulas, stance/goal constraints, or design decisions so Codex does not guess

## Interfaces & Editable Scope
- Fixed interfaces, schemas, function signatures, or file naming conventions to satisfy
- Allowed directories/files to create or modify (e.g., `scripts/`, `src/`, `results/`)
- Read-only files that must not be modified

## Technical Requirements & Sibling Completeness
- Methods, algorithms, statistical tests, tolerances, seeds, or plotting specs
- List any sibling files/entries that must stay consistent when a rule, name, or parameter changes
- Persist key quantitative outputs into a structured file (CSV/JSON) or stdout

## Acceptance & Verification Criteria
- Exact commands, tests, or checks Codex must run directly and pass
- Report real errors or blockers candidly; never fabricate execution results

## Output Discipline
- Conform strictly to `codex_report.schema.json`; keep the JSON report concise and factual (lead `core_conclusion` with direct findings and key numbers)
- If producing a human-readable draft, follow its audience and explanatory-clarity needs—do NOT let terse JSON-report style make deliverable text choppy or unreadable
```

---

## 2. Gemini → Codex Review-Feedback Spec (`resume`, Max 2 Rounds)

Use whenever Gemini's Stage 3 independent inspection finds **Blocking** defects—including technical/math/code bugs, incomplete sibling edits, **OR** goal/stance/explanatory-logic failure. Hold purely stylistic prose/layout polish for Gemini's Stage 5 Final Authoring Pass.

```markdown
## Blocking Issues to Fix (Round <1|2> of 2)
1. [Location: `<file>:<line or section>`]
   - Defect: <exact wrong behavior, calculation error, missing requirement, or goal/explanatory-logic failure>
   - Evidence: <test failure, measured value, diff inspection, or reader-perspective review finding>
   - Required Fix: <concrete target behavior and communicative/technical outcome>
2. ...

## Sibling Audit & Regression Guardrail
- Check parallel/sibling occurrences of the same defect class across `<scope>` and fix them together.
- Add or update a mechanical check (unit test, assertion, or validation check) so this defect class cannot silently recur.

## Keep Unchanged
- Preserve verified outputs, interfaces, and parameters that already passed inspection:
  - <item 1>
  - <item 2>

## Re-Verification
- Re-run `<verification commands/tests>` and report measured before/after outcomes in `key_metrics` and `verification`.
```

---

## 3. Read-Only Technical Audit Spec (`review`)

Use either (a) before executing a high-stakes design/plan or rebuttal strategy (Plan & Rigor Challenge) or (b) after Gemini makes non-trivial final logic edits (Final Rigor Gate). Runs under `read-only` sandbox with `codex_review.schema.json`.

```markdown
## Audit Target
- Scope to inspect: <plan summary, target files, git diff, manuscript/data claims, or calculation outputs>
- Original user goal & locked invariants: <1–3 bullets>

## Focus Areas
- Mathematical/physical/logical correctness, edge cases with concrete failure paths, interface compatibility, and sibling completeness

## Two-Tier Severity Gate
- `blocking_issues`: ONLY provable defects causing wrong results, contradictions, broken contracts, data loss, crashes, or unmet requirements (must include exact location + concrete evidence).
- `advisory_notes`: Non-blocking suggestions or low-probability edge cases (never set `verdict: "request_changes"` for advisory items).
```

---

## 4. Stage 5 Gemini Final Authoring, Full Polish & Plain-Language Delivery Checklist

Before returning results to the user after Codex's engineering substance passes Stage 3–4 (mechanically guarded by `hooks/quality_gate.py`):

1. **Stage 3 4-Axis Sign-Off (No Rubber-Stamping)**:
   - Confirmed technical accuracy (tests/math/files inspected directly).
   - Confirmed **User-Goal & Stance Fit** (reads comfortably and genuinely serves the user's real communicative or engineering goal—not merely passing keyword assertions).
2. **Gemini Final Authoring / Full Polish Pass**:
   - For any human-facing document, prose, report, letter, presentation, or UI copy: **rewrite/regenerate the full reader-facing text and presentation directly as Gemini** so it reads naturally, persuasively, and comfortably. Never leave choppy/robotic GPT fragments behind or settle for patching 2–3 opening sentences.
   - For code deliverables: remove redundant GPT boilerplate/defensive comments and refine user-facing logs/UI text without altering verified core logic.
3. **Mandatory Post-Edit Regression Re-Check**:
   - Re-run tests/scripts and visually re-inspect modified PDFs/figures/UI (`read_file`) **after** Gemini's final edits to guarantee zero regressions.
   - For high-stakes logic edits, optionally run `codex_bridge.py review` as a final read-only gate.
4. **Plain-Language Delivery**:
   - **Core Conclusion**: Direct answer and verified metrics upfront.
   - **Deliverables**: Clickable paths to created/modified files or figures.
   - **Material Assumptions / Blockers**: Only items that change interpretation or decisions (omit if none).
   - **Next Options**: Concise actionable follow-ups only when helpful.
   - **Do NOT**: paste raw JSON, narrate shell commands/troubleshooting steps, or add defensive boilerplate.
