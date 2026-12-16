<div align="center">

<img src="assets/logo.svg" alt="Antigravity-codex-bridge Logo" width="72" height="72" />

# Antigravity-codex-bridge

**Gemini-led collaboration with Codex in Google Antigravity.**

*Read-only peer review, direct implementation, resumable single-session follow-ups (up to 3 rounds), traceable handoffs, and a built-in activity monitor.*

[简体中文](README.md) · **English** · [Modes](#two-collaboration-modes) · [Monitor](#built-in-activity-monitor) · [Quick Start](#quick-start) · [Walkthrough](#synthetic-walkthrough) · [Permissions & Data](#permissions-multi-folder-scope--data-handling)

`v5.0.1` · `Google Antigravity Plugin` · `MCP Apps` · `Python 3.10+ (Stdlib Only)` · `MIT License`

</div>

---

## Overview

Using Gemini and Codex together for research writing, analysis, or software engineering often devolves into manual window-hopping and copy-pasting context. In earlier iterations, multi-stage approvals—blind pre-assessments, plan voting, model self-reviews, and mandatory dual sign-offs—added heavy handoff overhead and stalled routine tasks.

**Antigravity-codex-bridge v5.0** streamlines dual-model collaboration into direct execution, inspection, and evidence-based follow-up:

- **Gemini directs**: scopes the goal, drafts or designs, inspects real outputs, decides whether to adopt or decline advice, and delivers the final result.
- **Codex contributes by role**: performs read-only auditing in `writing` mode, or implements and self-tests code, calculations, UIs, and scripts directly in `building` mode.
- **Resumable sessions & traceable records**: reuses one Codex session per task (hard cap of 3 rounds), writes numbered local Markdown handoff mirrors (`1-Gemini-to-GPT.md`, `1-GPT-to-Gemini.md`), and tracks SHA-256 fingerprints of fixed reference inputs.

---

## Two Collaboration Modes

```mermaid
flowchart LR
    U["User Request<br/>/antigravity-codex-bridge or Natural Language"] --> G["Gemini Director<br/>Routes · Selects Model & Effort"]
    G -->|"Simple Q&A / local edits"| D["Gemini Completes Directly"]
    G -->|"writing · Read-Only Review"| W1["Gemini Drafts / Revises Working Files<br/>(inputs tracked by SHA-256)"] --> W2["Codex Read-Only Audit<br/>(Important / Improvements / Optional)"] --> W3{"Gemini Inspects & Decides<br/>(Up to 3 rounds)"}
    W3 -->|"Substantive revision / correction"| W2
    W3 -->|"Deliver or cap reached"| OUT["Final Delivery, Checks & Open Risks"]
    G -->|"building · Implementation"| B1["Gemini Defines Goal, Design & Criteria"] --> B2["Codex Builds & Self-Tests<br/>(≥ high · Eligible Bound Folders)"] --> B3{"Gemini Tests Real Output<br/>(Up to 3 rounds)"}
    B3 -->|"Observed substantive gap"| B2
    B3 -->|"Accepted or cap reached"| OUT
```

| Use Case | Mode | Division of Labor | Sandbox & Scope |
| :--- | :--- | :--- | :--- |
| Simple Q&A or minor local edits | **Direct** | Gemini handles directly without calling Codex | No external dispatch |
| Papers, rebuttals, patent disclosures, proposals, slide copy | **`writing` (Read-Only Review)** | Gemini drafts and revises; Codex audits read-only with tiered feedback; Gemini decides what to adopt | Enforced `read-only` sandbox, sandbox command networking disabled, no extra writable roots |
| Scientific computing, data pipelines, UI workbenches, scripted renders | **`building` (Implementation)** | Gemini sets goal and criteria; Codex builds and self-tests directly (no GPT-reviews-GPT loop); Gemini verifies real output | Built-in default `workspace-write` with sandbox command networking disabled; configurable per user or workspace |

---

## Built-In Activity Monitor

Installed as a full plugin, the bridge provides two zero-dependency single-file offline **MCP Apps** views natively inside Antigravity (screenshots show demo data from an ultrasonic workbench run):

<table>
  <tr>
    <td width="34%" valign="top">
      <strong>Right Sidebar · Codex Status</strong><br/>
      <sub>Model, effort & selection origin, verified runtime permissions, delivery summary, accepted/kept contrast, and copyable artifact/handoff paths</sub>
      <p></p>
      <img src="docs/sidebar.png" alt="Codex Status Sidebar Preview" width="100%" />
    </td>
    <td width="66%" valign="top">
      <strong>Full Dashboard · Codex Monitor</strong><br/>
      <sub>Task switcher, periodically refreshed subscription quota (60s backend cache), aggregate usage, phase timing, and expandable run history</sub>
      <p></p>
      <img src="docs/dashboard.png" alt="Codex Monitor Dashboard Preview" width="100%" />
    </td>
  </tr>
</table>

- **Auto-follow retention**: Completed tasks with Codex output (`round >= 1`) stay expanded for **10 minutes** in auto-follow mode and fold into history upon expiry or when a new handoff starts preparing; zero-round failures, cancelled tasks, and direct runs fold into history immediately.
- **Fault-tolerant telemetry**: Common telemetry lock or write errors surface a monitor warning without interrupting an active Codex execution or discarding its result.

---

## Quick Start

### Prerequisites

1. **Google Antigravity** (Desktop IDE or `agy` CLI).
2. **Codex CLI** installed and signed in (`codex login status`). The bridge reuses your signed-in Codex CLI and strips OpenAI API key passthrough by default; actual model availability, entitlements, and usage limits depend on your Antigravity and Codex accounts.
3. **Python 3.10+** (standard library only; no third-party Python packages required).
4. **Model catalog requirements**: `building` defaults to resolving the newest qualifying flagship from your local Codex catalog (version ≥ 6.3 flagship or `astra`, minimum effort `high`). If no qualifying flagship is present in the catalog, default dispatch stops rather than silently downgrading; Gemini may also explicitly select another catalog GPT supporting `high` or above. `writing` supports lighter efforts such as `medium`.

### Option 1: Install as a Full Antigravity Plugin (Recommended)

Includes the skill, MCP server, visual monitor views, and lifecycle hooks:

```bash
git clone https://github.com/li-tao-yao/Antigravity-codex-bridge.git
cd Antigravity-codex-bridge

# Installs to ~/.gemini/config/plugins/codex-bridge (displayName: Antigravity-codex-bridge)
# Windows
python scripts/install_global.py --mode plugin --force

# macOS / Linux
python3 scripts/install_global.py --mode plugin --force
```

On macOS and Linux, run the installer with a stable Python 3.10+ interpreter. It writes the absolute interpreter path into all three hooks and the MCP server configuration. Reinstall if you move the interpreter. Use `python3` for the Python examples below.

On Windows the hook checks the standard PowerShell 7 location, executable search path, Codex runtime and Windows PowerShell 5.1. To install via agy on a system with only `python3`, export a portable directory first. The desktop application must be able to find `python3` on PATH.

```bash
python3 scripts/install_global.py --portable-python3 --target ../codex-bridge-python3
agy plugin validate --strict ../codex-bridge-python3
agy plugin install ../codex-bridge-python3
```

If the desktop environment provides `python`, you can also validate and install directly from the repository with `agy`.

```bash
agy plugin validate --strict .
agy plugin install .
```

> **Restart required**: Fully quit and reopen Antigravity after installing or upgrading so the MCP server, monitor views, and hooks reload.<br/>
> `displayName` is `Antigravity-codex-bridge` and the slash command is `/antigravity-codex-bridge` (hooks remain compatible with legacy `/codex-bridge`), while manifest `name` and install directory stay `codex-bridge` for upgrade compatibility.

### Option 2: Install as a Standalone Global Skill

Installs only the skill instructions and underlying CLI scripts (**excludes** the MCP server, visual monitor, and lifecycle hooks). Because the managed `team` workflow requires host session bindings created by plugin hooks, install Option 1 (full plugin) for session-bound dual-model collaboration:

```bash
python scripts/install_global.py --mode skill --force
```

---

## Synthetic Walkthrough

Using a **4-point synthetic dataset** (`data.csv`), any reader can verify how a read-only `writing` review catches quantitative flaws and re-checks the revised draft in Round 2:

| Specimen | Point | Baseline Error (mm) | New Method Error (mm) | Delta (mm) |
| :---: | :---: | :---: | :---: | :---: |
| A | 1 | 1 | 2 | +1 (worse) |
| A | 2 | 2 | 3 | +1 (worse) |
| A | 3 | 6 | 1 | -5 (better) |
| B | 1 | 4 | 5 | +1 (worse) |

- **Flawed initial draft**: Claims 4 specimens were tested, the new method improved every specimen, mean error fell from 3.25 mm to 2.75 mm (an 18.18% reduction), and results significantly outperform baseline across specimens.
- **Round 1 read-only audit findings**:
  1. Only 2 specimens (A with 3 points, B with 1 point) are recorded, not 4 independent specimens.
  2. Relative reduction against baseline is `(3.25 - 2.75) / 3.25 = 15.38%`, not `18.18%` (which divided by the new mean `2.75`).
  3. Specimen A's mean fell (3 → 2 mm) while Specimen B's single point rose (4 → 5 mm), contradicting improvement on every specimen. Under equal specimen weighting, both methods tie at **3.50 mm** (`(3 + 4) / 2` vs. `(2 + 5) / 2`); the 15.38% drop holds only under equal point weighting.
  4. The net 2 mm total reduction came entirely from point A3 (`6 → 1 mm`); the other 3 points each worsened by 1 mm.
  5. No statistical test is provided, and opposite specimen trends cannot support cross-specimen generalization.
- **Round 2 verification & delivery**: Gemini substantively rewrote the rebuttal to note that current records do not establish point-level independence within Specimen A, report both point-weighted (15.38% reduction driven solely by A3) and specimen-weighted (3.50 mm tie) means, state opposite specimen directions, and note the absence of statistical testing — then resumed the same Codex session to verify both the revised text and unchanged `data.csv` SHA-256 before delivering.

---

## Collaboration Mechanics

- **Single resumable session (max 3 rounds)**: After each turn, the bridge provides evidence-based guidance on whether a follow-up is warranted; Gemini decides whether to `iterate` or `deliver`. Reaching the 3-round ceiling or requesting stop ends further dispatch and honestly marks unresolved items (`attention`) or unverified status (`unchecked`).
- **Numbered Markdown handoffs**: Writes `1-Gemini-to-GPT.md` and `1-GPT-to-Gemini.md` (up to round 3) in the user-level collaboration state directory (`handoffs/<task_id>/`), copyable from the monitor preview without cluttering project repos.
- **Fixed `inputs` vs. editable `outputs`**: In `writing`, `inputs` tracks SHA-256 digests of fixed reference data and flags or blocks further dispatch if modified; `outputs` lists editable manuscripts (`.docx`, `.pptx`, `.md`, `.tex`, etc.) that can be revised in place and re-reviewed in the same session, while flagging concurrent edits during a review.
- **Model selection & catalog resilience**: Uses a short-lived verified catalog fallback for transient CLI refresh errors, and reports effort selection origin (`gemini`, `user`, `inherited`, `minimum`, `fallback`) in the monitor.

---

## Permissions, Multi-Folder Scope & Data Handling

To keep trust boundaries explicit, **model service communication**, **sandbox networking**, **filesystem writes**, and **sensitive-content checks** are separate controls:

1. **Model service communication**: Both `writing` and `building` send authorized task materials to Gemini and Codex model services. Only submit materials approved for those services.
2. **Sandbox command networking**:
   - `writing`: Always `read-only` sandbox with sandbox command networking disabled and no extra writable roots.
   - `building`: **Built-in default** is `workspace-write` with **`network_access: false`**, automatically passing eligible sibling folders bound in the same Antigravity conversation via `--add-dir`.
   - Precedence: Environment variables → workspace `.codex-bridge.json` → user `~/.codex-bridge.json` → built-in defaults.
   - **Important**: Setting `sandbox: "danger-full-access"` overrides `network_access: false` (effective networking becomes `true`) and must not be treated as an offline sandbox. The monitor separates requested access from runtime-verified access.
3. **Sensitive-content checks & local-only isolation**:
   - All bound folders work by default without directory-name blocks; place an empty `.codex-bridge-local-only` file in any directory that must remain strictly local.
   - Pre-dispatch checks scan for sensitive filenames (`.env*`, `.pem`, `.key`, `credentials.json`), common credential patterns (`API_KEY=...`, `Bearer ...`, private keys), and explicit AI-targeted opt-outs; model reports returned by Codex are scanned again for potential credential leaks, while prompts prohibit external uploads, `git push`, or publishing. These checks reduce accidental disclosure and do **not** constitute OS-level DLP.

<details>
<summary><strong>Expand: Optional User Config, Environment Variables & CLI Diagnostics</strong></summary>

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

> Note: `"network_access": true` above is opt-in; without this file, `building` defaults to `workspace-write` with sandbox command networking disabled.

| Variable | Purpose | Default / Example |
| :--- | :--- | :--- |
| `CODEX_BRIDGE_SANDBOX` | Override build sandbox (`read-only` / `workspace-write` / `danger-full-access`) | `workspace-write` |
| `CODEX_BRIDGE_NETWORK_ACCESS` | Override sandbox command networking under `workspace-write` (`true` / `false`) | `false` (built-in) |
| `CODEX_BRIDGE_APPROVAL` | Sandbox approval policy (keep `never` for non-interactive runs) | `never` |
| `CODEX_BRIDGE_MODEL` | Default CLI model policy | `latest-flagship` |
| `CODEX_BRIDGE_EFFORT` | Default reasoning effort (`low` .. `xhigh` / `max` / `ultra` / `persistent`) | `high` |
| `CODEX_BRIDGE_IDLE_TIMEOUT` | Stall watchdog seconds (`0` disables) | `600` |
| `CODEX_BRIDGE_EPHEMERAL` | Standalone CLI only (`team` explicitly passes `--no-ephemeral` to preserve session resume) | `false` |
| `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` | Standalone CLI only (`team` explicitly passes `--no-prune-generated-images`) | `false` |
| `CODEX_BRIDGE_STATE_DIR` | Central directory for collaboration state (`~/.codex-bridge-state/collaboration/<hash>/`), handoffs, and gzipped logs (workspace logs otherwise default to `<workdir>/.codex-bridge/`) | `~/.codex-bridge-state` |
| `CODEX_BRIDGE_CODEX_BIN` | Explicit path to the `codex` executable | `/opt/homebrew/bin/codex` |

```bash
# Check local Codex CLI, login status, and model catalog
python skills/antigravity-codex-bridge/scripts/codex_bridge.py doctor

# Preview and prune old Codex session caches tracked for a workspace
python skills/antigravity-codex-bridge/scripts/codex_bridge.py cleanup --workdir "/path/to/project" --include-sessions
python skills/antigravity-codex-bridge/scripts/codex_bridge.py cleanup --workdir "/path/to/project" --include-sessions --apply
```

</details>

---

## Related Project

- **[Context Anchor](https://github.com/li-tao-yao/context-anchor)**: Zero-dependency local working memory and cross-chat continuity plugin for Google Antigravity, preserving confirmed baselines, user corrections, and project state across context compactions.

## Development, Testing & Contributing

See [Skill Guide](skills/antigravity-codex-bridge/SKILL.md) and [Protocol Contract](skills/antigravity-codex-bridge/references/prompt_contract.md) for protocol details:

```bash
# Install UI build/test dependencies (developers only)
npm ci --prefix ui

# Run Python unit tests
python -m unittest discover -s tests -v

# Rebuild offline single-file MCP App UI bundles and run UI tests
cd ui && npm run build && cd ..
node --test ui/tests/render.test.mjs

# Strict Antigravity plugin validation
agy plugin validate --strict .
```

## License

[MIT License](LICENSE)
