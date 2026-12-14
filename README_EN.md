<div align="center">

<img src="assets/logo.svg" alt="Antigravity-codex-bridge Logo" width="76" height="76" />

# Antigravity-codex-bridge

**Gemini-Led Dual-Model Collaboration Plugin for Google Antigravity (v5.0)**

*Combine Gemini's product sense, editorial craft, and visual taste with GPT's rigorous reasoning and engineering execution.*<br/>
*Zero copy-pasting between windows. Zero multi-agent committee deadlocks. Crisp 1–3 round delivery grounded in real verification.*

[简体中文](README.md) · **English** · [Quick Start](#30-second-quick-start) · [Visual Monitor](#visual-dual-view-monitor) · [2-Round Case Study](#what-real-2-round-collaboration-looks-like) · [Permissions & Safety](#permissions-multi-folder-access--safety)

`v5.0.0` · `Google Antigravity Plugin` · `MCP Apps` · `Python 3.10+` · `Zero Runtime Deps` · `MIT License`

</div>

---

## Why This Plugin?

Anyone who uses both **Gemini** and **GPT (Codex)** seriously runs into three familiar walls:

1. **Single-model blind spots**: Gemini excels at understanding user intent, writing natural prose, and designing clean interfaces, yet can occasionally be overly optimistic about subtle edge cases. GPT excels at rigorous auditing, numerical verification, and disciplined implementation, yet isn't always the most natural voice for final prose or visual layout.
2. **Manual window-hopping fatigue**: Copying drafts, error logs, corrections, and handoff instructions back and forth between two apps burns focus and breaks flow.
3. **Bloated multi-agent bureaucracy**: Heavyweight frameworks that enforce pre-flight blind assessments, plan voting, GPT-reviewing-GPT loops, and mandatory dual sign-offs often burn 20+ minutes nitpicking without delivering a usable artifact.

**Antigravity-codex-bridge v5.0** brings collaboration back to how two complementary colleagues actually work:

| Dimension | Single Model | Heavy Multi-Agent Approval Loops | **Antigravity-codex-bridge v5.0** |
| :--- | :--- | :--- | :--- |
| **Strength Pairing** | Pick one side | Overlapping roles & self-reviews | **Gemini directs, designs & accepts × GPT peer-reviews read-only or builds with latest flagship** |
| **Context Handoff** | Manual copy-paste | Re-reading bloated transcripts | **Single resumable Codex session + automatic bidirectional Markdown handoffs + live user corrections** |
| **Round Control** | Manual prodding | Endless nitpicking / blocked sign-offs | **Evidence-driven 1–3 rounds; Gemini owns final decisions and can deliver at any round** |
| **Visibility** | Chat stream only | Opaque logs | **Zero-dependency offline MCP Apps monitor: live progress, effort rationale, decision contrast & quota** |
| **Safety & Access** | Ad-hoc caution | Over-blocking or wide open | **Read-only offline reviews + immutable raw inputs + tiered sandbox config + credential hard-blocks** |

---

## Visual Dual-View Monitor

Ships zero-dependency, single-file offline **MCP Apps** panels natively inside Antigravity — inspect model/effort choices, verified runtime permissions, delivery summaries, accepted vs. declined decisions, and official subscription quota at a glance:

<table>
  <tr>
    <td width="34%" valign="top">
      <strong>Right Sidebar · Codex Status</strong><br/>
      <sub>Top model/effort & verified-access strip, focal delivery card, accepted/kept contrast, copyable handoff paths, and collapsible drawers</sub>
      <p></p>
      <img src="docs/sidebar.png" alt="Codex Status Right Sidebar" width="100%" />
    </td>
    <td width="66%" valign="top">
      <strong>Full Dashboard · Codex Monitor</strong><br/>
      <sub>Task switcher, official subscription quota & reset countdown, usage stats, phase timing breakdown, and expandable call history</sub>
      <p></p>
      <img src="docs/dashboard.png" alt="Codex Monitor Full Dashboard" width="100%" />
    </td>
  </tr>
</table>

> Monitor ergonomics: Recently delivered tasks remain expanded for **10 minutes** in auto-follow mode (or until a new handoff begins), while older or zero-round failed records stay cleanly tucked into history. Telemetry writes are completely isolated from execution so lock contention never interrupts a running GPT turn.

---

## Key Capabilities

- **Deliverable-driven routing, zero ceremony**
  - Simple Q&A or local tweaks: handled directly by Gemini with zero overhead.
  - **`writing` (read-only peer review)**: Papers, peer-review rebuttals, patent disclosures, slides, proposals — Gemini drafts first, GPT audits read-only for logic, math, and evidence gaps, and Gemini decides what to adopt or decline.
  - **`building` (latest-flagship execution)**: Code, scientific computing, data pipelines, frontend workbenches, scripted animations — Gemini specifies goals, design, and acceptance criteria; the latest GPT flagship builds and self-tests directly (**zero GPT-reviews-GPT loops**), and Gemini inspects the real artifact before delivering.
- **Evidence-triggered 1–3 round convergence**
  - **1-round fast exit**: Clean first-round outputs deliver immediately.
  - **Natural 2nd round when it matters**: Substantive rewrites in `writing`, observed functional/UX/reusability gaps in `building`, or mid-task user corrections naturally trigger a focused Round 2 in the same Codex session.
  - **Narrow 3rd round ceiling**: Reserved strictly for unresolved critical risks, regressions, or late user corrections — hard-capped at 3 rounds so collaboration never deadlocks.
- **Automatic latest flagship & transparent effort selection**
  - Dynamically resolves the latest GPT flagship from your local Codex model catalog (`building` minimum `high`; Gemini can select `xhigh` or other supported catalog models/efforts per task).
  - Short-lived verified catalog fallback prevents transient CLI refresh hiccups from aborting dispatch, and the monitor distinguishes explicit Gemini choices, user overrides, inherited settings, and fallbacks.
- **Bidirectional Markdown handoffs & immutable raw data protection**
  - Writes local human-readable `Gemini-to-GPT.md` and `GPT-to-Gemini.md` records per round inside the bridge state directory (keeping your project repo clean).
  - In `writing` mode, fixed evidence stays pinned in `inputs` while editable working manuscripts (`.docx`, `.pptx`, `.md`, `.tex`, etc.) live in `outputs` — allowing in-place revisions for Round 2 re-review while guaranteeing raw data integrity.
- **Reuse existing subscriptions, zero Python dependencies**
  - Runs on Python 3.10+ standard library only (`zero pip runtime deps`) using your existing Google Antigravity and Codex CLI subscriptions.

---

## Architecture & Workflow

```mermaid
flowchart LR
    U["User Request<br/>/antigravity-codex-bridge or Natural Language"] --> G["Gemini Director<br/>Routes · Designs · Chooses Effort"]
    G -->|"Simple edits / styling"| D["Gemini Completes Directly"]
    G -->|"writing · Read-Only Audit"| W1["Gemini Drafts / Revises<br/>(inputs pinned immutable)"] --> W2["GPT Read-Only Review<br/>(Important / Improvements / Optional)"] --> W3{"Gemini Inspects & Decides<br/>(1–3 rounds max)"}
    W3 -->|"Substantive rewrite / correction"| W2
    W3 -->|"Ready"| OUT["Final Polish & Delivery"]
    G -->|"building · Flagship Build"| B1["Gemini Defines Design & Criteria"] --> B2["Latest GPT Flagship Builds & Self-Tests<br/>(≥ high · Bound Folders · Subagents)"] --> B3{"Gemini Tests Live Output<br/>(1–3 rounds max)"}
    B3 -->|"Observed functional / UX gap"| B2
    B3 -->|"Verified"| OUT
```

---

## What Real 2-Round Collaboration Looks Like

From an isolated live dual-model test on a **synthetic railway-engineering rebuttal** (`reply.md` + immutable `data.csv`, with **no round count or effort pre-specified**):

- **Round 1 (GPT-6.3-Astra · `high` read-only review, 40s)**: Caught all **5 critical scientific flaws** hidden in the draft — conflating 4 measurement points across 2 specimens with 4 independent specimens, using the wrong denominator to claim an 18.18% reduction instead of 15.38%, and claiming statistical significance without any test. Crucially, GPT spotted a deeper flaw masked by the overall mean: **the entire 15.38% average improvement came from a single point (6 mm → 1 mm), while the other 3 points all worsened by 1 mm.**
- **Gemini's Autonomous Call**: Verified `data.csv`, substantively rewrote `reply.md` to tighten every claim, and **autonomously dispatched Round 2** in the same session to verify the rewrite.
- **Round 2 (same session read-only check, 33s)**: Verified `data.csv` SHA-256 remained untouched, confirmed all numbers and specimen-level caveats matched the data, and closed all 5 critical risks.
- **Clean Exit**: Gemini delivered the verified revision immediately without starting a 3rd round.

---

## 30-Second Quick Start

### Prerequisites

1. **Google Antigravity** (Desktop IDE or `agy` CLI)
2. **Codex CLI** installed and logged in (`codex login status`)
3. **Python 3.10+** (standard library only; zero `pip` runtime dependencies)

### Option 1: Install as an Antigravity Plugin (Recommended)

```bash
git clone https://github.com/li-tao-yao/Antigravity-codex-bridge.git
cd Antigravity-codex-bridge

# Installs to ~/.gemini/config/plugins/codex-bridge (displayName: Antigravity-codex-bridge)
python scripts/install_global.py --mode plugin --force
```

Or validate and install via `agy`:

```bash
agy plugin validate --strict .
agy plugin install .
```

> **Important**: Fully quit and restart Antigravity after installing or upgrading so the MCP server, sidebar panels, and hooks reload cleanly.<br/>
> Manifest `displayName` is **`Antigravity-codex-bridge`** and the slash command is **`/antigravity-codex-bridge`** (backward-compatible with legacy `/codex-bridge`), while manifest `name` and install directory stay `codex-bridge` for seamless upgrades.

### Option 2: Standalone Global Skill

```bash
python scripts/install_global.py --mode skill --force
```

---

## Starter Prompts

<details open>
<summary><strong>1. Peer-Review Rebuttal / Paper Audit (<code>writing</code>)</strong></summary>

```text
/antigravity-codex-bridge Revise reply.md against data.csv. You own structure, tone, and final copy; have GPT audit the numbers, claims, and reviewer blind spots read-only. Keep data.csv untouched, and decide the model effort and whether a second check is needed yourself.
```

</details>

<details>
<summary><strong>2. Interactive Research Workbench / App (<code>building</code>)</strong></summary>

```text
/antigravity-codex-bridge Design a local single-file ultrasonic A-scan waveform analysis workbench (CSV import, interactive gates, export). You own product design and visual polish; hand implementation and self-testing to the latest GPT flagship, test the live UI in the browser yourself, then deliver.
```

</details>

<details>
<summary><strong>3. Scripted Educational Animation / Visualization (<code>building</code>)</strong></summary>

```text
/antigravity-codex-bridge Build a 15-second Python-rendered teaching animation explaining sampling rate and aliasing. You direct storyboard, pacing, and styling; GPT writes and renders the script and verifies frame count; inspect keyframes yourself and deliver the video plus editable source code.
```

</details>

---

## Permissions, Multi-Folder Access & Safety

- **`writing` mode**: Always `read-only`, offline, with zero extra writable folders.
- **`building` mode**: Defaults to `workspace-write` and automatically shares eligible sibling folders bound in the same Antigravity conversation via `--add-dir`. GPT may use subagents within a single round for parallel research, coding, or verification.
- **Precedence**: Environment variables → workspace `.codex-bridge.json` → user `~/.codex-bridge.json` → built-in defaults. The monitor separates **Requested access** from **Verified access** read from runtime logs.

### Recommended User Defaults (`~/.codex-bridge.json`)

```json
{
  "model": "latest-flagship",
  "sandbox": "workspace-write",
  "network_access": true,
  "approval": "never",
  "ephemeral": false,
  "prune_generated_images": false
}
```

- Keeps filesystem writes bounded to the workspace while enabling package installation, documentation lookups, and localhost self-tests;
- For a trusted engineering folder requiring local browser automation or cross-drive tools, place `{"sandbox": "danger-full-access"}` in that folder's `.codex-bridge.json`; to force offline execution in a sensitive folder, set `{"network_access": false}`.

### Practical Safety Guardrails

- **Open by default for research & engineering folders**: Works out of the box across all bound workspaces via natural language or `/antigravity-codex-bridge`. Drop an empty `.codex-bridge-local-only` file in any directory you want strictly isolated.
- **No external uploads or unapproved publishing**: Prompts strictly prohibit uploading workspace files/data to external services, `git push`, or publishing, and protect raw evidence from overwrite.
- **Targeted hard blocks**: Always blocks real credentials/keys (`API_KEY=...`, `Bearer ...`, private key blocks), sensitive files (`.env*`, `.pem`, `.key`, `credentials.json`), `.codex-bridge-local-only` directories, and explicit AI-targeted opt-outs (e.g., "do not send to GPT").

<details>
<summary><strong>Expand: Environment Variables & CLI Diagnostics</strong></summary>

| Variable | Purpose | Default / Example |
| :--- | :--- | :--- |
| `CODEX_BRIDGE_SANDBOX` | Override build sandbox (`read-only` / `workspace-write` / `danger-full-access`) | `workspace-write` |
| `CODEX_BRIDGE_NETWORK_ACCESS` | Toggle network under `workspace-write` (`true` / `false`) | `true` |
| `CODEX_BRIDGE_APPROVAL` | Sandbox approval policy (keep `never` for non-interactive runs) | `never` |
| `CODEX_BRIDGE_MODEL` | Default CLI model strategy (`latest-flagship` recommended) | `latest-flagship` |
| `CODEX_BRIDGE_EFFORT` | Default reasoning effort (`low` .. `xhigh` / `max` / `ultra` / `persistent`) | `high` |
| `CODEX_BRIDGE_IDLE_TIMEOUT` | Stall-only watchdog seconds (`0` disables) | `600` |
| `CODEX_BRIDGE_EPHEMERAL` | Disable session persistence (`false` recommended for multi-round resume) | `false` |
| `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` | Auto-prune `$CODEX_HOME/generated_images/<id>` after success | `false` |
| `CODEX_BRIDGE_STATE_DIR` | Keep state, handoffs, and gzipped logs outside project repos | `D:\cache\codex-bridge` |
| `CODEX_BRIDGE_CODEX_BIN` | Explicit path to the `codex` executable | `/opt/homebrew/bin/codex` |

```bash
# Verify local Codex CLI, authentication, and model catalog
python skills/antigravity-codex-bridge/scripts/codex_bridge.py doctor

# Preview and prune old Codex session caches tracked for a workspace
python skills/antigravity-codex-bridge/scripts/codex_bridge.py cleanup --workdir "/path/to/project" --include-sessions
python skills/antigravity-codex-bridge/scripts/codex_bridge.py cleanup --workdir "/path/to/project" --include-sessions --apply
```

</details>

---

## FAQ

<details>
<summary><strong>Do I need separate paid API keys?</strong></summary>

No. The plugin reuses your existing Google Antigravity Gemini environment and your local logged-in Codex CLI subscription (`codex login status`), with live subscription quota displayed directly in the monitor.

</details>

<details>
<summary><strong>Pairs well with Context Anchor?</strong></summary>

Yes! Pair with **[Context Anchor](https://github.com/li-tao-yao/context-anchor)** for long-running multi-version projects: `Context Anchor` preserves confirmed baselines, user corrections, and project continuity across context compactions and new chats, while `Antigravity-codex-bridge` handles dual-model execution and peer review.

</details>

---

## Development, Testing & Contributing

Verified with **218 Python unit tests**, **41 UI render & interaction tests**, and zero-finding `agy plugin validate --strict` checks. See [Skill Guide](skills/antigravity-codex-bridge/SKILL.md) and [Protocol Contract](skills/antigravity-codex-bridge/references/prompt_contract.md) for protocol internals:

```bash
# Install UI build/test dependencies (developers only)
npm ci --prefix ui

# Run all Python unit tests
python -m unittest discover -s tests -v

# Rebuild offline single-file MCP App UI bundles and run UI tests
cd ui && npm run build && cd ..
node --test ui/tests/render.test.mjs

# Strict Antigravity plugin validation
agy plugin validate --strict .
```

## License

Released under the [MIT License](LICENSE). If this plugin saves you from window-hopping between Gemini and GPT, consider leaving a Star ⭐
