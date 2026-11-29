# Prompt Compilation & Anti-Defensive Translation Contract

This reference guides Antigravity (Gemini) when compiling natural-language requests into structured Codex execution specs and translating Codex outputs back into concise, human-friendly reports.

## 1. Initial Task Spec Template (`run`)

Write multi-line prompts to a UTF-8 file and pass `--prompt-file` to avoid shell quoting limits:

```markdown
## Objective
State the exact technical outcome, artifact, or hypothesis to test in 1–2 sentences.

## Context & Inputs
- Target workspace and relevant input files (data, code, reference plots)
- Known physical/domain parameters or constraints so Codex does not guess

## Scope & Editable Paths
- Allowed directories/files to create or modify (e.g., `scripts/`, `results/`)
- Read-only inputs that must not be altered

## Technical Requirements
- Methods, formulas, statistical tests, tolerances, random seeds, plotting style
- Persist key quantitative outputs into a structured file (CSV/JSON) or stdout

## Verification Criteria
- Execute scripts/tests directly and verify exit code, metrics, or visual outputs
- Report real errors/blockers candidly; never fabricate execution results

## Output Discipline
- Conform strictly to the JSON output schema; lead `core_conclusion` with direct findings and key numbers
- Omit greetings, meta-narration, generic disclaimers, and unsolicited caveats
```

## 2. Multi-Turn Follow-Up Template (`resume`)

```markdown
## User Feedback & Adjustment
- Change 1: ...
- Change 2: ...

## Keep Unchanged
- Preserve verified outputs/parameters that should not regress

## Re-verification
- Re-run verification and report before/after metrics in `key_metrics`
```

## 3. Translation Checklist (Codex -> Antigravity -> User)

Before presenting results to the user:

1. **Strip Defensive Fluff**: Remove boilerplate hedging ("results may vary in real-world scenarios", "note that this is only an approximation"). Keep only **material assumptions** that change interpretation or decisions.
2. **Verify Reality**: Check `verification.verified` and inspect critical output files/plots (`read_file`) rather than trusting text summaries blindly.
3. **Plain-Language Structure**:
   - **Core Conclusion**: Direct result + key numbers upfront.
   - **Deliverables**: Created/modified scripts, datasets, or figures with clickable links.
   - **Material Assumptions / Blockers**: Only decision-relevant items (omit if none).
   - **Next Options**: 2–3 clear directions so the user can approve the next `resume`/`fork` turn in one sentence.
