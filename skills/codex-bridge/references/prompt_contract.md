# Prompt Compilation, Review Feedback & Final-Polish Contract

This reference standardizes handoffs across the 5-stage **Gemini (Lead / Designer / Reviewer / Final Polisher) × Codex (Rigorous Executor / Read-Only Auditor)** workflow.

---

## 1. Initial Dispatch Spec (`run`)

Pass via `--stdin` or a temporary UTF-8 file in the conversation `scratch/` directory (never leave stray prompt files in the project root):

```markdown
## Objective
State the exact technical outcome, module, calculation, or artifact to produce in 1–2 sentences.

## Context & Inputs
- Active workspace path and relevant input files (code, datasets, reference plots)
- Locked domain parameters, formulas, or design decisions so Codex does not guess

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
- Conform strictly to `codex_report.schema.json`; lead `core_conclusion` with direct findings and key numbers
- Omit greetings, meta-narration, generic disclaimers, and unsolicited caveats
```

---

## 2. Gemini → Codex Review-Feedback Spec (`resume`, Max 2 Rounds)

Use ONLY when Gemini's independent inspection finds **Blocking** defects. Hold non-blocking wording/aesthetic tweaks for Gemini's Stage 5 Final Polish Pass.

```markdown
## Blocking Issues to Fix (Round <1|2> of 2)
1. [Location: `<file>:<line or section>`]
   - Defect: <exact wrong behavior, calculation error, broken interface, or missing requirement>
   - Evidence: <test failure, measured value, diff inspection, or visual inspection result>
   - Required Fix: <concrete target behavior>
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

Use either (a) before executing a high-stakes design/plan (Plan Challenge) or (b) after Gemini makes non-trivial final logic edits (Final Rigor Gate). Runs under `read-only` sandbox with `codex_review.schema.json`.

```markdown
## Audit Target
- Scope to inspect: <plan summary, target files, git diff, or calculation outputs>
- Original user goal & locked invariants: <1–3 bullets>

## Focus Areas
- Mathematical/logical correctness, edge cases with concrete failure paths, interface compatibility, and sibling completeness

## Two-Tier Severity Gate
- `blocking_issues`: ONLY provable defects causing wrong results, broken contracts, data loss, crashes, or unmet requirements (must include exact location + concrete evidence).
- `advisory_notes`: Non-blocking suggestions or low-probability edge cases (never set `verdict: "request_changes"` for advisory items).
```

---

## 4. Stage 5 Final Polish & Plain-Language Delivery Checklist (Gemini)

Before returning results to the user after Codex's output meets functional/rigor standards:

1. **Final Polish Pass (Gemini)**:
   - Strip robotic/GPT-style wording, verbose explanations, and redundant labels from user-facing text, UI, figures, or reports.
   - Refine visual clarity, typography, and readability without altering verified core logic.
2. **Mandatory Regression Re-Check**:
   - Re-run tests/scripts or re-inspect modified images/UI (`read_file`) to guarantee zero regressions from final edits.
   - For high-stakes logic edits, optionally run `codex_bridge.py review` as a final read-only gate.
3. **Plain-Language Delivery**:
   - **Core Conclusion**: Direct answer and verified metrics upfront.
   - **Deliverables**: Clickable paths to created/modified files or figures.
   - **Material Assumptions / Blockers**: Only items that change interpretation or decisions (omit if none).
   - **Next Options**: Concise actionable follow-ups only when helpful.
   - **Do NOT**: paste raw JSON, narrate shell commands/troubleshooting steps, or add defensive boilerplate.
