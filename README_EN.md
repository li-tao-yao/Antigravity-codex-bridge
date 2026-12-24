<p align="center">
  <img src="docs/bridge-en.png" width="100%" alt="Antigravity Codex Bridge 6.0.1 · Bounded Dual-Model Collaboration in Google Antigravity">
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="#demo-video">Video</a> ·
  <a href="#design-rationale-and-three-tier-delegation">Design Model</a> ·
  <a href="#architecture-and-modes">Architecture</a> ·
  <a href="#core-mechanisms-and-engineering-design">Engineering</a> ·
  <a href="#verifiable-walkthroughs">Walkthroughs</a> ·
  <a href="#install-or-upgrade">Install</a> ·
  <a href="docs/guide.en.md">Full Guide</a>
</p>

<p align="center">
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.1"><img src="https://img.shields.io/github/v/release/li-tao-yao/Antigravity-codex-bridge?style=flat-square&color=0D9488&labelColor=0F172A" alt="GitHub Release"></a>
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/stargazers"><img src="https://img.shields.io/github/stars/li-tao-yao/Antigravity-codex-bridge?style=flat-square&color=2563EB&labelColor=0F172A" alt="GitHub Stars"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-334155?style=flat-square&labelColor=0F172A" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Python%20Deps-Stdlib%20Only-0F766E?style=flat-square&labelColor=0F172A" alt="No Third-Party Python Packages">
  <img src="https://img.shields.io/badge/MCP%20Apps-Offline%20Dual--View-0284C7?style=flat-square&labelColor=0F172A" alt="Offline Dual-View MCP Apps">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-475569?style=flat-square&labelColor=0F172A" alt="MIT License"></a>
</p>

<p align="center">
  In a single <strong>Google Antigravity</strong> chat, <strong>Antigravity (Gemini)</strong> coordinates the work, verifies results, and delivers the final output.<br>
  <strong>Codex (GPT)</strong> reviews drafts in read-only mode or designs, implements, and tests solutions within the authorized scope.<br>
  Follow-ups reuse the same Codex session with per-round handoff records, bounded to up to three rounds per task.
</p>

<p align="center">
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.1/codex-bridge-6.0.1-Windows.zip"><img src="docs/windows.svg" height="36" alt="Download for Windows"></a>
  &nbsp;
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.1/codex-bridge-6.0.1-macOS.zip"><img src="docs/macos.svg" height="36" alt="Download for macOS"></a>
  &nbsp;
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.1/codex-bridge-6.0.1-Linux.zip"><img src="docs/linux.svg" height="36" alt="Download for Linux"></a>
</p>

## Demo Video

> 78-second code-driven promo video (with sound) — created collaboratively by **Antigravity (Gemini)** and **Codex (GPT)** using this plugin, showcasing the three-tier delegation model, structured bidirectional handoff engine, a real multi-round build walkthrough, the 3-round cap rationale, and the offline dual-view dashboards.

https://github.com/user-attachments/assets/2ffd9537-6b50-4c10-825a-8a9d50bb9bdb

<p align="center">
  <a href="docs/dashboard-en.png"><img src="docs/dashboard-en.png" width="70%" alt="Global dashboard showing delivered build, verified access, per-issue decisions, usage and time by phase"></a>
  <a href="docs/sidebar-en.png"><img src="docs/sidebar-en.png" width="28.3%" alt="Dark right-pane sidebar showing read-only review progress, applied vs kept decisions and issue dispositions"></a>
  <br>
  <sub><a href="docs/dashboard-en.png">Global Dashboard (<code>codex_bridge_monitor</code>)</a> · <a href="docs/sidebar-en.png">Right-Pane Sidebar (<code>codex_bridge_status</code>)</a> &nbsp;|&nbsp; Sample data. Click to enlarge.</sub>
</p>

---

## Design Rationale and Three-Tier Delegation

When combining **Antigravity (Gemini)** and **Codex (GPT)** on a research manuscript or a complex engineering task, the main bottleneck is rarely single-turn model capability—it is the collaboration structure itself:

- Switching between two windows by hand splits prompts, file paths, and revision state across tools, leaving no reliable audit trail.
- Adding multi-stage pre-planning committees and circular self-review slows delivery—and when both models rely on the same intermediate summary, an upstream calculation or framing error can still pass unnoticed by both sides, while stylistic preferences trigger unnecessary rework.

**Antigravity-codex-bridge** models the delegation boundaries of an engineering team: source evidence, working drafts, and review records are tracked separately, Gemini owns coordination and original-source spot-checking, and dual-model work stays within a clear three-tier structure:

| Tier | Role | Core Responsibilities | Explicit Boundaries |
| :--- | :--- | :--- | :--- |
| **Direction & Scope** | **User** | Sets deliverables, hard constraints, and authorization boundaries; intervenes only on genuine goal conflicts, scope changes, or major cost trade-offs | Does not shuttle prompts or files across apps or arbitrate routine technical preferences |
| **Coordination & Verification** | **Antigravity (Gemini)** | Sole user contact and delivery owner; selects model and reasoning effort per round, separates hard constraints from adjustable design, spot-checks originals or live outputs, and adjudicates findings | Never reports a solo check as dual-verified; avoids extra rounds for low-value stylistic preferences |
| **Specialist Review / Tech Lead** | **Codex (GPT)** | **`writing`**: Audits calculations, definitions, logic, and claim scope in a strict `read-only` sandbox<br>**`building`**: Refines architecture within constraints, validates a representative hard case, and implements + self-tests in the same turn | Design authority never expands file, folder, network, or write permissions; no nested review loops or unilateral sign-off |

### Comparison with Common Workflows

| Dimension | Manual Dual-Window | Typical Multi-Agent Approval Chains | Antigravity-codex-bridge v6.0 |
| :--- | :--- | :--- | :--- |
| **User Entry** | Window switching and manual file syncing | Multi-persona chatter or repetitive checkpoints | **Single Antigravity chat**, coordinated end-to-end by Gemini |
| **Design Autonomy** | Manual prompt rewriting per turn | Rigid step execution or plan-only iteration | **Delegated Tech Lead authority in `building`**: refine design, test a hard case, and build in Round 1 |
| **Iteration Control** | Manual stop judgment | Open-ended reflection and circular self-review | **Single warm session + hard 3-round ceiling**; Round-1 delivery allowed; one-click **End after round** |
| **Issue Governance** | Manual diff inspection | Coarse pass/fail verdicts that can mask open risks | **Stable per-issue IDs (`R1-1` / `P0-1`)** for material risks, separate from ordinary preferences |
| **Shared Workspaces** | Manual file selection | Sibling-project diffs leak into model context | **Artifact ownership tracking + per-root candidate scoping**, with non-destructive historical preview |
| **Runtime & Sign-In** | Ad-hoc local scripts | Heavy dependency chains and API-key setup | **Python 3.10+ stdlib only**; strips API-key env vars by default to reuse local Codex sign-in |

---

## Architecture and Modes

```mermaid
flowchart LR
    U["User<br/>Goal · Hard Constraints · Scope"] --> G["Antigravity (Gemini) (Lead Coordinator · Sole Contact)<br/>Model & Effort Selection · Constraints vs Adjustable Design"]
    G -->|"Single-model fit"| D["Antigravity (Gemini) completes and delivers directly"]
    G -->|"writing · Read-Only Review"| W["Codex (GPT) Read-Only Review<br/>read-only · no sandbox net · SHA-256 input checks<br/>Graded schema: important / improvements / optional"]
    G -->|"building · Design & Build"| B["Codex (GPT) Tech Lead<br/>Refine design · validate hard case · build & self-test<br/>Separate outputs / attachments / candidates"]
    W --> V{"Antigravity (Gemini) Independent Verification<br/>Spot-check originals/outputs · Per-ID risk disposition<br/>Reuse same Codex session · Max 3 rounds"}
    B --> V
    V -->|"Substantive gap or user correction<br/>Observed failure + impact + stop criterion"| G
    V -->|"Goal met · non-blocking items declined · cap/stop"| OUT["Verified Delivery<br/>File paths · Empirical checks · Open boundaries<br/>Bidirectional Markdown Records & Offline Dual-View UI"]
```

| Scenario | Mode | Division of Labor | Sandbox & Permission Boundary |
| :--- | :--- | :--- | :--- |
| Direct Q&A, minor copy edits, quick local fixes | **Direct** | Handled solely by Antigravity (Gemini) | No external Codex call |
| Research papers, peer-review rebuttals, patent disclosures, analytical reports | **`writing` (Read-Only Review)** | Antigravity (Gemini) drafts, revises, and finalizes; Codex (GPT) audits read-only with graded evidence; Gemini adjudicates findings | Enforced `read-only` sandbox, command networking disabled, no extra writable roots, post-run `files_touched == 0` check |
| Scientific computing, web workbenches, data pipelines, coded animations, engineering scripts | **`building` (Design & Build)** | Antigravity (Gemini) defines goals, hard constraints, and acceptance cases; Codex (GPT) may refine architecture, test hard cases, build, and self-test; Gemini verifies live outputs | Built-in defaults `workspace-write` + `network_access: false` (configurable); design authority never escalates permissions |

### Prompt Examples

Invoke `/antigravity-codex-bridge` (or `/codex-bridge`) in Antigravity with the deliverable, source files, and verification criteria:

```text
# 1. Research Manuscript / Rebuttal (writing · read-only review)
/antigravity-codex-bridge Revise reply.md against data.csv. You own structure, phrasing, and final sign-off; ask Codex to audit numerical definitions, statistical inference, and claim scope read-only. Leave data.csv untouched and select model effort autonomously.
```

```text
# 2. Engineering Feature / Workbench (building · delegated design & implementation)
/antigravity-codex-bridge Add batch export to the workbench while preserving directory hierarchy and preventing duplicate-filename overwrites. Codex may refine the implementation architecture and self-test with duplicate-name fixtures; verify the live output before delivering.
```

```text
# 3. Technical Specification & Validator (building · hybrid deliverable)
/antigravity-codex-bridge Produce a verifiable technical specification and Python validation script from the source materials in this folder. Define hard constraints and sample checks, authorize Codex to refine module structure and test the hardest edge case in Round 1, then spot-check originals and outputs before deciding whether a second pass is needed.
```

---

## Core Mechanisms and Engineering Design

### 1. Delegated Tech Lead Authority and Design/Feedback Separation

- **Hard constraints vs. adjustable baseline**: Handoffs separate immutable requirements (`constraints`) from an adjustable reference plan (`design` / `plan`). In `building` mode, Codex can improve architecture or edge-case handling within constraints, validate a representative hard case, and implement + self-test in the same turn—documenting trade-offs and verification commands in `important_changes`, and pausing for a sample-first check only when a wrong route risks extensive irreversible rework. Design authority never expands sandbox, folder, network, or write permissions.
- **No silent overwrites across turns**: Standing `design` and per-round `feedback`/`handoff` are merged and deduplicated independently. Follow-up turns can inherit, replace, or explicitly withdraw an obsolete design by passing `""`, while chronological user corrections always take highest precedence.

### 2. Artifact Ownership and Change Tracking in Shared Workspaces (v6.0)

- **Clear separation of deliverables and workspace changes**: When multiple projects share a workspace root, prompts, local records, telemetry, and dashboard views distinguish **declared deliverables (`outputs`)**, **supporting helpers (`attachments`—additional files reported by Codex when `outputs` is explicitly declared; if `outputs` is omitted, valid reported `artifacts` become `outputs`)**, **task-owned file change records (`changed`)**, and **local-audit-only workspace diffs (`unclaimed_changes`)**.
- **Per-root candidate scoping and non-destructive historical preview**: Structural per-root `ArtifactScope` governs candidate discovery for undeclared new files without hardcoded folder names (hidden helper directories do not widen discovery; `ArtifactScope` governs ownership discovery and does not replace OS filesystem access controls). Selecting an earlier round (`selected_round`) never overwrites current files on disk; when current disk contents differ at delivery, preview validates the SHA-256 of any available archived copy. Files larger than **8 MiB** retain fingerprints only and should be saved separately across rounds.

### 3. Strict-Schema Per-Issue Governance (v6.0)

- **Single semantic contract**: Descriptions from the strict 8-field JSON Schema (`collaboration.schema.json`, `additionalProperties: false`) are injected directly into worker prompts to separate completed work (`important_changes`), empirical checks and limits (`checks`), optional ideas (`improvements` / `optional`), and unresolved material risks (`important`, strictly `[]` when none remain).
- **Numbered risks vs. ordinary preferences**: Material risks receive stable identifiers (`R1-1`, `P0-1`, …) adjudicated individually via `issue_resolutions` (`resolved`, `declined`, `remaining`), so declining one item cannot clear an unrelated defect. Ordinary stylistic preferences do not receive risk IDs and are recorded via `decisions.declined` without triggering extra review turns.
- **Clean re-verification handoff**: When a follow-up review returns `ready=true` with `important=[]`, previously unaddressed issue IDs transition to `recheck_issues` so Gemini empirically verifies the fix, while items explicitly marked `remaining` by Gemini stay in `open_issues` until resolved. Once verified with recorded `checks`, delivery completes cleanly.

### 4. SHA-256 Evidence Verification and Independent Spot-Checking

- **Checkpoint fingerprint verification**: The plugin fingerprints fixed reference files (`inputs`) with SHA-256 and verifies them before dispatch, after worker return, and at delivery (application-level drift detection, not OS write protection). Unexpected source changes block blind follow-ups or surface a re-verification prompt. In `writing`, drafts in `outputs` can be revised in place and re-reviewed in the same session, paired with concurrent-modification checks and JSONL `files_touched == 0` verification.
- **Original-source spot-checking**: Coordinator rules require Gemini to inspect 1–2 high-impact samples directly against authorized originals or live outputs (declaring evidence limits when originals are absent) rather than relying solely on intermediate summaries.

### 5. Per-Round Bidirectional Handoff Records and Offline Dual-View MCP Apps

- **Out-of-repo local handoff records**: Each turn writes human-readable `1-Gemini-to-GPT.md` and `1-GPT-to-Gemini.md` records in the bridge state directory alongside a `packet_sha256` fingerprint of the structured handoff packet, keeping project repositories clean.
- **Prebuilt single-file offline views**: Ships two zero-CDN HTML MCP App views (no Node.js runtime needed). The **Right-Pane Sidebar** tracks live progress, applied/kept decisions, and per-issue dispositions; the **Global Dashboard** displays subscription quota windows, phase timing, **Requested vs. Runtime-Verified Permissions**, and per-round token deltas calculated between comparable cumulative totals of adjacent successful resumed turns in the same task and session.

### 6. Python Standard Library Only, Local Codex Sign-In and Cross-Platform Runtime

- **No third-party Python packages required**: Core scripts run purely on the **Python 3.10+ standard library** (requiring Google Antigravity and local Codex CLI).
- **Local Codex sign-in by default**: Team calls strip `OPENAI_API_KEY` and `CODEX_API_KEY` from child environments by default so execution uses your local Codex login; actual quota and billing depend on your signed-in account and provider terms.
- **Cross-platform compatibility**: Supports Windows, macOS, and Linux. Windows hooks support PowerShell 7, Codex-bundled PowerShell, and Windows PowerShell 5.1, with signature- and path-verified Microsoft Store `OpenAI.Codex` package discovery requiring no `WindowsApps` ACL changes. Shipped as platform ZIPs, portable `python3` exports, and `SHA256SUMS.txt` manifests.

---

## Verifiable Walkthroughs

### Walkthrough 1: `writing` Read-Only Numerical & Logical Audit (Verifiable in 30 Seconds)

Given a synthetic 4-point reference table `data.csv` listed in `inputs`:

| Specimen | Point | Baseline Error (mm) | New Method Error (mm) | Delta (mm) |
| :---: | :---: | :---: | :---: | :---: |
| A | 1 | 1 | 2 | +1 (worse) |
| A | 2 | 2 | 3 | +1 (worse) |
| A | 3 | 6 | 1 | -5 (better) |
| B | 1 | 4 | 5 | +1 (worse) |

> **Key contrast**: Pooled across all 4 points, mean error drops from `3.25 mm` to `2.75 mm` (**15.38%** reduction); equal-weighted by specimen, however, baseline and new method are identical at **3.50 mm**—because only point A3 improved while the other three points degraded.

- **Initial draft (in `outputs`, fluent on the surface yet hiding four substantive errors)**:
  > We verified stability across four specimens. The new method improved every specimen, reducing mean error from 3.25 mm to 2.75 mm (an 18.18% reduction), significantly outperforming baseline and supporting cross-specimen generalization.
- **Numbered findings caught by Codex in Round 1 (read-only)**:
  1. **`R1-1` Unit-of-analysis mismatch**: Only two specimens exist (A with 3 points, B with 1 point); repeated points on Specimen A cannot be counted as four independent specimens.
  2. **`R1-2` Denominator error**: Relative reduction against baseline is `(3.25 - 2.75) / 3.25 = 15.38%`; `18.18%` erroneously divided by the new-method mean (`2.75`).
  3. **`R1-3` Weighting basis alters the conclusion & single-point dominance**: Specimen A improved (`3.00 → 2.00 mm`), while Specimen B degraded (`4.00 → 5.00 mm`), refuting "improved every specimen." Equal-weighted by specimen, both sit at `3.50 mm`, with all net improvement coming from A3 alone.
  4. **`R1-4` Unsupported generalization**: No statistical significance test is presented and the two specimens move in opposite directions.
- **Same-session convergence**: Gemini verifies `data.csv`, rewrites the draft in place, and re-submits to the same Codex session. Codex returns `ready=true, important=[]`, moving unaddressed IDs into `recheck_issues`, and Gemini delivers the calibrated text with recorded `checks` in Round 2.

### Walkthrough 2: `building` Delegated Architecture and Live Verification

1. **Single-turn design refinement and implementation**: Gemini specifies the goal, immutable `constraints`, acceptance cases, and an adjustable `design`, with primary deliverables declared in `outputs`. Codex identifies a cleaner modular split, validates the hardest duplicate-name edge case, builds the implementation, and runs automated tests in Round 1—documenting its rationale in `important_changes`. Because primary outputs are pre-declared, helper validator scripts reported by Codex are routed to `attachments` rather than `outputs`.
2. **Empirical verification and targeted convergence**: Gemini tests live outputs against the original requirements. Substantive defects trigger a focused Round 2 with exact failure observations, impact, and stop conditions; non-blocking stylistic preferences are logged via `decisions.declined` without adding review rounds, and verified deliverables ship cleanly.

---

## Install or Upgrade

Prerequisites: **Google Antigravity**, **Python 3.10+**, and a signed-in local **Codex** (`codex login status`). The plugin uses only the Python standard library and bundles prebuilt offline views—**no Node.js or third-party Python packages are required to run it**.

### Option 1: First-Time Install via Platform ZIP (Recommended)

Download the **Windows / macOS / Linux** ZIP at the top of this page, extract it, open a terminal in the directory containing `codex-bridge`, and run:

```sh
agy plugin validate --strict ./codex-bridge
agy plugin install ./codex-bridge
```

### Option 2: Upgrade or Install Without `agy`

Extract the [v6.0.1 source bundle](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.1/Antigravity-codex-bridge-v6.0.1.zip) (or clone tag `v6.0.1`) and run from the directory containing `scripts`:

- **Windows**: `python scripts/install_global.py --mode plugin --force`
- **macOS / Linux**: `python3 scripts/install_global.py --mode plugin --force`

**Quit and reopen Antigravity completely**, confirm **Antigravity-codex-bridge** is enabled under Plugins, and start a fresh chat with `/antigravity-codex-bridge`.

> For environment diagnostics, configuration precedence, or troubleshooting, see the [Full Installation, Settings & Troubleshooting Guide](docs/guide.en.md#installation-checks) and [v6.0.1 Release Notes & SHA-256 Checksums](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.1).

---

## Permissions, Security Boundaries and Verification

- **Model services vs. sandbox command networking**: **Only include material approved for the model services involved.** Both modes communicate with their respective model providers; `writing` enforces a `read-only` sandbox with command networking disabled; `building` defaults to `workspace-write` with `network_access: false` unless explicitly configured otherwise (see [Permissions and Folders](docs/guide.en.md#permissions-and-folders)).
- **Shared roots and local-only exclusions**: In multi-project roots, point Gemini at the target subproject `workdir`; exclude sensitive folders by placing an empty `.codex-bridge-local-only` file inside them. Application-layer scoping and secret filtering reduce accidental exposure but **do not replace OS-level access controls**.
- **Test coverage and compatibility**: Verified by **273 automated Python unit tests** (covering shared-root artifact ownership, read-only write verification, per-issue governance, Windows Store and PowerShell host discovery, redaction, and installer safety), **43 single-file UI renderer tests**, and `agy plugin validate --strict .`. Version `6.0.1` retains `budget_version: 5` for read-only compatibility with existing task history.

---

<p align="center">
  <a href="docs/guide.en.md">Full User Guide</a> ·
  <a href="skills/antigravity-codex-bridge/SKILL.md">Collaboration Skill (zh)</a> ·
  <a href="skills/antigravity-codex-bridge/references/prompt_contract.md">Handoff Protocol (zh)</a> ·
  <a href="docs/guide.en.md#development-and-tests">Development &amp; Tests</a> ·
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/issues">Report an Issue</a> ·
  <a href="https://github.com/li-tao-yao/context-anchor">Context Anchor</a> ·
  <a href="LICENSE">MIT License</a>
</p>
