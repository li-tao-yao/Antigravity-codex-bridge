<p align="center">
  <img src="docs/bridge-en.png" width="100%" alt="Antigravity Codex Bridge 6.0.0 · Boss-Manager-Tech Lead dual-model collaboration in Google Antigravity">
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="#why-not-another-multi-agent-swarm">Philosophy</a> ·
  <a href="#six-core-innovations">Innovations</a> ·
  <a href="#architecture-and-modes">Architecture</a> ·
  <a href="#verifiable-showcases">Showcases</a> ·
  <a href="#install-or-upgrade">Quick Start</a> ·
  <a href="docs/guide.en.md">Full Guide</a>
</p>

<p align="center">
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.0"><img src="https://img.shields.io/github/v/release/li-tao-yao/Antigravity-codex-bridge?style=flat-square&color=10B981&labelColor=0F172A" alt="GitHub Release"></a>
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/stargazers"><img src="https://img.shields.io/github/stars/li-tao-yao/Antigravity-codex-bridge?style=flat-square&color=2563EB&labelColor=0F172A" alt="GitHub Stars"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&labelColor=0F172A" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Dependencies-Zero-10B981?style=flat-square&labelColor=0F172A" alt="Zero Dependencies">
  <img src="https://img.shields.io/badge/MCP%20Apps-Offline%20Dual--View-0EA5E9?style=flat-square&labelColor=0F172A" alt="Offline Dual-View MCP Apps">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-64748B?style=flat-square&labelColor=0F172A" alt="MIT License"></a>
</p>

<p align="center">
  <strong>Bring the human Boss → Project Manager → Tech Lead workflow directly into Google Antigravity.</strong><br>
  You stay in one chat with <strong>Gemini</strong>. <strong>Gemini</strong> dispatches <strong>Codex (GPT)</strong> for read-only review or delegated architecture &amp; build,<br>
  handles context handoffs, independently verifies the output, and delivers within a hard 3-round ceiling.
</p>

<p align="center">
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-Windows.zip"><img src="docs/windows.svg" height="36" alt="Download for Windows"></a>
  &nbsp;
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-macOS.zip"><img src="docs/macos.svg" height="36" alt="Download for macOS"></a>
  &nbsp;
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-Linux.zip"><img src="docs/linux.svg" height="36" alt="Download for Linux"></a>
</p>

<p align="center">
  <a href="docs/dashboard-en.png"><img src="docs/dashboard-en.png" width="70%" alt="Global dashboard showing delivered build, verified access, per-issue decisions, usage and time by phase"></a>
  <a href="docs/sidebar-en.png"><img src="docs/sidebar-en.png" width="28.3%" alt="Dark right-pane sidebar showing read-only review progress, applied vs kept decisions and issue dispositions"></a>
  <br>
  <sub><a href="docs/dashboard-en.png">Global Dashboard (<code>codex_bridge_monitor</code>)</a> · <a href="docs/sidebar-en.png">Right-Pane Sidebar (<code>codex_bridge_status</code>)</a> &nbsp;|&nbsp; Sample data. Click to enlarge.</sub>
</p>

---

## Why Not Another Multi-Agent Swarm?

Using **Gemini** and **Codex (GPT)** together for research writing, data analysis, or complex engineering usually breaks down in one of two ways:

- **Manual tab-switching**: You become a human courier—copying prompts, syncing file paths, translating feedback, and mediating minor disagreements between two windows.
- **Over-engineered agent swarms & approval theater**: Endless pre-planning committees, model-auditing-model loops, and unbounded reflection burn time and quota—yet still let both models **inherit the exact same upstream error** when they only read the same summary, or loop endlessly over cosmetic nitpicks.

**Antigravity-codex-bridge** models how effective human teams actually ship—one owner, clear delegation, independent verification, and hard stopping rules:

| Human Role | Assigned To | Owns | Explicitly Does Not Do |
| :--- | :--- | :--- | :--- |
| **Boss** | **You** | Goals, hard constraints, authorization scope, and cost boundaries; escalations only for genuine goal conflicts, scope changes, or major trade-offs | Copy-pasting prompts/files or arbitrating routine technical preferences |
| **Project Manager** | **Gemini** | Sole user contact and final decision-maker; chooses model & reasoning effort per round, separates hard `constraints` from adjustable `design`, spot-checks originals or live outputs independently, declines low-value nitpicks, and delivers | Rubber-stamping summaries without checks, or forcing extra rounds once goals are met |
| **Tech Lead / Reviewer** | **Codex (GPT)** | **`building`**: Empowered within scope to challenge initial plans, refine architecture, test a hard representative case, implement, and self-verify in one turn<br>**`writing`**: Strict `read-only` audit of math, data definitions, logic, and claim boundaries | Expanding file/network/directory permissions, spawning nested review cycles, or hijacking final authorship |

### How It Compares

| Dimension | Manual Dual-Window | Typical Multi-Agent Swarms | Antigravity-codex-bridge v6.0 |
| :--- | :--- | :--- | :--- |
| **User Entry** | Constant copy-paste across apps | Noisy multi-persona chatter | **Single Antigravity chat** led by Gemini |
| **Design Autonomy** | Manual prompt rewriting | Rigid execution or plan-only churn | **Delegated Tech Lead authority in `building`**: refine design + test hard case + build in Round 1 |
| **Iteration Control** | Manual stop | Unbounded reflection & self-review loops | **Single warm session + hard 3-round ceiling**; Round-1 delivery allowed; one-click **End after round** |
| **Risk Governance** | Eyeballing diffs | Coarse pass/fail or silent risk clearing | **Numbered per-issue tracking (`R1-1` / `P0-1`)**; declining a preference never wipes out a real bug |
| **Shared Workspaces** | Manual file picking | Cross-project diffs pollute context | **4-layer artifact isolation + per-root scope**; zero cross-project contamination & SHA-256 history rollback |
| **Runtime & Billing** | Ad-hoc scripts | Heavy dependencies & API key billing | **Zero-dependency Python 3.10+ stdlib**; strips API keys by default to use your local Codex subscription |

---

## Six Core Innovations

1. **Delegated Tech Lead Design Authority + Standing Design / Round Delta Separation**
   - Separates immutable `constraints` from an adjustable standing `design` / `plan`. In `building`, Codex can challenge flawed initial assumptions, adopt a stronger architecture or taxonomy within constraints, validate the hardest representative case, and implement + self-test in the same turn—pausing for a sample-first check only when a wrong route risks extensive irreversible rework. Design authority never expands sandbox, folder, network, or write permissions.
   - Combines and deduplicates `design`/`plan` separately from per-round `feedback`/`handoff` (eliminating silent field overwrite). Follow-up rounds keep, replace, or explicitly withdraw the standing design with `""` so obsolete plans never resurrect, while chronological user corrections always take highest priority.
2. **4-Layer Shared-Workspace Artifact Isolation & Verified Rollback (New in v6.0)**
   - When multiple projects share a root folder, the bridge strictly separates **deliverables (`outputs`)**, **supporting scripts (`attachments`)**, **task-owned diffs (`changed`)**, and **local-audit-only workspace changes (`unclaimed_changes`)** across prompts, Markdown handoffs, telemetry, and dashboard views—keeping sibling projects and scratch clutter out of model context.
   - Structural per-root `ArtifactScope` (zero hardcoded folder names; hidden helper directories never widen discovery) preserves in-scope undeclared files as `candidates` / `candidate_copies`. Selecting an earlier round via `selected_round` verifies archived copy SHA-256 hashes before preview and never overwrites current workspace files.
3. **Per-Issue ID Governance & Anti-False-Positive Rework Loop (New in v6.0)**
   - Injects strict 8-field JSON Schema (`collaboration.schema.json`) descriptions directly into worker prompts as a single source of truth—cleanly separating completed work (`important_changes`), empirical checks & limits (`checks`), optional ideas (`improvements` / `optional`), and unresolved material risks (`important`, `[]` when clean).
   - Assigns stable IDs (`R1-1`, `P0-1`, …) with structured per-item `issue_resolutions` (`resolved`, `declined`, `remaining`). Rejecting a cosmetic preference cannot silently dismiss an independent bug; declined items propagate via `declined_issues` so Codex does not re-raise them without new objective evidence.
   - When a follow-up cleanly returns `ready=true` and `important=[]`, prior unpinned issues transition to `recheck_issues` so Gemini verifies the fix and delivers cleanly with `checks`—eliminating false "major risk still remains" alarms.
4. **SHA-256 Frozen Evidence & Independent Spot-Checking**
   - Immutable `inputs` are pinned by SHA-256 across the entire lifecycle; any source mutation blocks blind follow-ups and flags attention. In `writing`, drafts in `outputs` can be revised in place and re-reviewed in the same session, backed by concurrent-edit detection and independent JSONL `files_touched == 0` enforcement.
   - Manager rules require Gemini to independently spot-check 1–2 high-impact samples directly against authorized originals or live outputs (declaring evidence limits when originals are absent) so both models never silently inherit the same summary error.
5. **Bidirectional Markdown Handoffs + Zero-CDN Offline Dual-View MCP Apps**
   - Every round records human-readable `1-Gemini-to-GPT.md` and `1-GPT-to-Gemini.md` handoffs plus `packet_sha256` fingerprints outside your repository in the bridge state directory.
   - Ships two prebuilt, single-file offline HTML MCP App views (no Node.js runtime needed, zero external assets): a **Right-Pane Sidebar** for live step traces, applied/kept comparisons, issue dispositions, and one-click artifact/handoff path copy; and a **Global Dashboard** for subscription quota windows, **Requested vs. Runtime-Verified Permissions**, phase timing, and per-round delta token usage across consecutive resumed turns.
6. **Zero-Dependency, Subscription-First, Cross-Platform Engineering**
   - Built entirely on the **Python 3.10+ standard library** with zero third-party Python dependencies.
   - Strips `OPENAI_API_KEY` and `CODEX_API_KEY` from child environments by default so team calls run on your signed-in local Codex subscription instead of accidental API billing.
   - First-class Windows, macOS, and Linux support: Windows hooks support PowerShell 7, Codex-bundled PowerShell, and Windows PowerShell 5.1, plus signature- and path-verified Microsoft Store `OpenAI.Codex` discovery without touching `WindowsApps` ACLs; ships platform ZIPs, portable `python3` export, and `SHA256SUMS.txt`.

---

## Architecture and Modes

```mermaid
flowchart LR
    U["Boss (You)<br/>Goal · Hard Constraints · Scope"] --> G["Project Manager (Gemini · Sole Contact)<br/>Select Model & Effort · Constraints vs Adjustable Design"]
    G -->|"Quick edit / single-model fit"| D["Gemini completes & delivers directly"]
    G -->|"writing · Read-Only Review"| W["Codex Reviewer<br/>read-only · no sandbox net · SHA-256 inputs<br/>Graded output: important / improvements / optional"]
    G -->|"building · Design & Build"| B["Codex Tech Lead<br/>Refine architecture · test hard case · build & self-test<br/>4-layer isolation: outputs / attachments / candidates"]
    W --> V{"Gemini Independent Verification<br/>Spot-check originals/outputs · Per-ID disposition<br/>Same Codex session · Max 3 rounds"}
    B --> V
    V -->|"Observed gap / user correction<br/>Failure + impact + stop criterion"| G
    V -->|"Goal met · nitpicks declined · cap/stop"| OUT["Verified Delivery<br/>Paths · Empirical checks · Open limits<br/>Markdown handoffs & Offline Dual-View UI"]
```

| Scenario | Mode | Division of Labor | Sandbox & Permission Boundary |
| :--- | :--- | :--- | :--- |
| Quick Q&A, minor copy edit | **Direct** | Gemini completes independently | No external Codex call |
| Papers, peer-review rebuttals, patent disclosures, reports, slide copy | **`writing` (Read-Only Review)** | Gemini drafts, edits, and finalizes; Codex audits read-only with graded evidence; Gemini decides per item | Enforced `read-only` sandbox, command networking disabled, no extra writable roots, independent `files_touched == 0` check |
| Scientific computing, web workbenches, data pipelines, coded animations, scripts | **`building` (Design & Implementation)** | Gemini defines goal, hard constraints, and acceptance criteria; Codex acts as Tech Lead to optimize design, test hard cases, build, and self-test; Gemini verifies live outputs | Defaults to `workspace-write` + `network_access: false`; configurable per project/user/env; design authority never escalates permissions |

### Ready-to-Use Prompt Recipes

Start a chat in Antigravity with `/antigravity-codex-bridge` (or `/codex-bridge`) and state the deliverable, files, and acceptance check:

```text
# 1. Paper / Peer-Review Rebuttal (writing · read-only review)
/antigravity-codex-bridge Revise reply.md using data.csv. You own structure, wording, and final sign-off; ask Codex to audit numerical definitions, statistical claims, and boundary conditions read-only. Keep data.csv immutable and choose the model effort yourself.
```

```text
# 2. Engineering Feature / Interactive Tool (building · delegated Tech Lead design)
/antigravity-codex-bridge Add batch export to the workbench while preserving directory structure and never overwriting duplicate filenames. Codex may refine the implementation architecture and self-test with duplicate-name fixtures; verify the exported archive yourself before delivering.
```

```text
# 3. Complex Synthesis / Verified Scripts (building · hybrid task)
/antigravity-codex-bridge Build a verified technical guide and Python validation script from the source notes in this folder. Set the hard constraints and sample checks, authorize Codex to refine the taxonomy and verify the hardest edge case in Round 1, then spot-check originals and outputs before deciding whether a second pass is needed.
```

---

## Verifiable Showcases

### Showcase A · `writing` Read-Only Numerical & Logic Audit (Verifiable in 30 Seconds)

Fixed immutable input `data.csv` (100% synthetic 4-point dataset):

| Specimen | Point | Baseline Error (mm) | New Method Error (mm) | Delta (mm) |
| :---: | :---: | :---: | :---: | :---: |
| A | 1 | 1 | 2 | +1 (worse) |
| A | 2 | 2 | 3 | +1 (worse) |
| A | 3 | 6 | 1 | -5 (better) |
| B | 1 | 4 | 5 | +1 (worse) |

- **Initial Draft (plausible-sounding, yet hides 4 substantive errors)**:
  > We verified stability across four specimens. The new method improved every specimen, reducing mean error from 3.25 mm to 2.75 mm (an 18.18% reduction), significantly outperforming baseline and supporting cross-specimen generalization.
- **What Codex Catches in Round 1 Read-Only Audit** (`data.csv` pinned in `inputs`, draft in `outputs`):
  1. **`R1-1` Unit-of-analysis error**: Only two specimens (A with 3 points, B with 1 point) exist—multiple points on one specimen cannot be presented as four independent specimens.
  2. **`R1-2` Wrong denominator**: Relative reduction vs. baseline is `(3.25 - 2.75) / 3.25 = 15.38%`; `18.18%` mistakenly divided by the new-method mean (`2.75`).
  3. **`R1-3` Simpson-like weighting reversal & single-point skew**: Specimen A improved (`3 → 2 mm`), while Specimen B degraded (`4 → 5 mm`), contradicting "improved every specimen." Equal-weighted by specimen, baseline `(3+4)/2 = 3.50 mm` equals new method `(2+5)/2 = 3.50 mm`. Net gain comes solely from A point 3.
  4. **`R1-4` Unsupported generalization**: No statistical test is provided, and the two specimens move in opposite directions.
- **Same-Session Convergence**: Gemini verifies `data.csv`, rewrites the draft cleanly, and re-submits in the same session. Codex confirms `ready=true, important=[]`, moving prior IDs to `recheck_issues`, and Gemini delivers the calibrated result with recorded `checks` in 2 rounds.

### Showcase B · `building` Delegated Architecture + Independent Verification

1. **Design & Build in One Turn**: Gemini defines the user's goal, immutable `constraints`, acceptance criteria, and an adjustable `design`. Codex spots a cleaner modular split for tricky edge cases, tests a hard representative fixture, implements the full solution, and self-verifies in Round 1—recording its trade-offs in `important_changes` and placing helper validators in `attachments` without cluttering `outputs`.
2. **Evidence-Based Verification, Zero Nitpick Loops**: Gemini inspects live outputs against original requirements rather than trusting summaries alone. Real defects trigger a surgical Round 2 carrying exact failure observations, impact, and stop conditions; low-value style suggestions are declined per item without masking real bugs, and adequate work delivers immediately.

---

## Install or Upgrade

Prerequisites: **Google Antigravity**, **Python 3.10+**, and a signed-in local **Codex** (`codex login status`). The plugin reuses your local Codex login and bundles prebuilt offline views—**no Node.js or third-party Python packages are required to run it**.

### Option 1: First-Time Install via Platform ZIP (Recommended)

Download the **Windows / macOS / Linux** ZIP at the top of this page, extract it, open a terminal in the directory containing `codex-bridge`, and run:

```sh
agy plugin validate --strict ./codex-bridge
agy plugin install ./codex-bridge
```

### Option 2: Upgrade or Install Without `agy`

Extract the [v6.0.0 source bundle](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/Antigravity-codex-bridge-v6.0.0.zip) (or clone tag `v6.0.0`) and run from the directory containing `scripts`:

- **Windows**: `python scripts/install_global.py --mode plugin --force`
- **macOS / Linux**: `python3 scripts/install_global.py --mode plugin --force`

**Quit and reopen Antigravity completely**, confirm **Antigravity-codex-bridge** is enabled in Plugins, and start a fresh chat with `/antigravity-codex-bridge`.

> Need environment diagnostics or custom settings? See the [Full Installation, Settings & Troubleshooting Guide](docs/guide.en.md#installation-checks) and [v6.0.0 Release Notes & SHA-256 Checksums](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.0).

---

## Security, Boundaries & Verification

- **Model Services vs. Sandbox Networking**: **Share only material approved for the model services involved.** Both modes communicate with their respective model services; `writing` enforces `read-only` with sandbox command networking disabled; `building` defaults to `workspace-write` + `network_access: false` unless explicitly enabled in user/workspace/env settings (see [Permissions & Folders](docs/guide.en.md#permissions-and-folders)).
- **Shared Roots & Local-Only Opt-Out**: In multi-project roots, point Gemini at the specific subproject `workdir`; exclude sensitive folders with an empty `.codex-bridge-local-only` file. Application-level artifact scoping and credential checks reduce accidental leaks but **do not replace OS-level access controls**.
- **Test Footprint & Compatibility**: Verified by **256 automated Python unit tests** (covering shared-root concurrency isolation, read-only write detection, per-issue dispositions, Windows Store & PowerShell host discovery, secret redaction, and installer safety), **43 UI bundle renderer tests**, and `agy plugin validate --strict .`. Version `6.0.0` retains `budget_version: 5` for read-only compatibility with existing task history.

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
