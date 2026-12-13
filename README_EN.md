<div align="center">

# Antigravity-codex-bridge

**Gemini-Led Dual-Model Collaboration Plugin for Google Antigravity (v5.0)**<br/>
*Gemini directs, verifies, and delivers; GPT provides read-only peer review or latest-flagship execution in 1–3 rounds.*

[简体中文](README.md) · **English** · [Skill Guide](skills/codex-bridge/SKILL.md) · [Protocol Contract](skills/codex-bridge/references/prompt_contract.md)

![Version](https://img.shields.io/badge/version-v5.0.0-007761?style=flat-square)
![Python](https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square)
![Dependencies](https://img.shields.io/badge/runtime%20deps-zero-2ea44f?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-64748b?style=flat-square)

</div>

---

## Why v5.0?

Multi-agent setups often burn time on pre-flight committees, plan voting, and models reviewing themselves. **Antigravity-codex-bridge v5.0** keeps collaboration centered on the actual deliverable:

- **Clear division of labor**: Gemini handles simple edits directly; drafts, papers, and proposals use **read-only review (`writing`)**; code, calculations, UIs, and simulations go straight to **latest-flagship implementation (`building`)** — with zero blind pre-assessments or GPT-reviews-GPT loops.
- **One session, crisp finish**: Each task reuses a single resumable Codex session, typically finishing in **1–2 rounds** (hard cap: **3 rounds**), and can deliver early whenever the result is ready.
- **Automatic latest flagship & dynamic effort**: `building` dynamically resolves the newest GPT flagship from your local Codex model catalog (minimum `high`, scaling up to `xhigh` / `max` / `ultra` / `persistent` for complex tasks). Gemini selects the reviewer model and effort per task.
- **High-clarity visual monitor**: Ships zero-dependency single-file MCP Apps views — **Codex Status** (right sidebar) and **Codex Monitor** (full dashboard) — putting model/effort, verified permissions, delivery summary, attention alerts, and accepted/declined decisions right at the top.
- **Practical privacy guardrails**: Supports explicit `/codex-bridge` opt-in for research folders (`sharing=research`), per-directory permission overrides, and multi-folder `--add-dir` context. Hard blocks target real credentials, private files, `.codex-bridge-local-only` markers, and explicit AI-targeted local-only instructions without false-blocking policy discussions.

---

## Visual Monitor Preview

<table>
  <tr>
    <td width="34%" valign="top">
      <strong>Right Sidebar (Codex Status)</strong><br/>
      <sub>Top telemetry strip for model/effort & verified access, focal result card, decision contrast, and collapsible drawers</sub>
      <p></p>
      <img src="docs/sidebar.png" alt="Codex Status Sidebar" width="100%" />
    </td>
    <td width="66%" valign="top">
      <strong>Full Dashboard (Codex Monitor)</strong><br/>
      <sub>Live workflow overview, official subscription quota, phase timing breakdown, and expandable run history</sub>
      <p></p>
      <img src="docs/dashboard.png" alt="Codex Monitor Dashboard" width="100%" />
    </td>
  </tr>
</table>

---

## Workflow Overview

```mermaid
flowchart LR
    U["User Request (/codex-bridge)"] --> G["Gemini Routes by Deliverable"]
    G -->|"Simple Q&A / minor edits"| D["Gemini Completes Directly"]
    G -->|"writing · Papers / Reports / Slides"| W1["Gemini Writes Draft"] --> W2["GPT Read-Only Review<br/>(Important / Improvements / Optional)"] --> W3["Gemini Decides & Revises<br/>(1–3 rounds max)"] --> OUT["Final Delivery & Checks"]
    G -->|"building · Code / Math / UI / Renders"| B1["Gemini Defines Design & Criteria"] --> B2["Latest GPT Flagship Builds & Self-Tests<br/>(≥ high · Subagents · Bound Folders)"] --> B3["Gemini Inspects Real Output<br/>(Run / Recalculate / Browser Check)"] --> OUT
```

### Starter Prompts

```text
/codex-bridge Draft a 250-word science-board explanation of phased-array ultrasonic rail inspection, then ask GPT (read-only) to audit the physics math and clarity. Decide what to adopt and deliver the final copy.
```

```text
/codex-bridge Design a single-file local A-scan waveform teaching workbench with synthetic data. Hand implementation and self-testing to the latest GPT flagship, verify the live UI in the browser yourself, then deliver.
```

---

## Prerequisites & Installation

1. **Google Antigravity** (Desktop IDE or `agy` CLI)
2. **Codex CLI** installed and authenticated (`codex login status`)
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

> Note: Per Antigravity's plugin specification, `displayName` is **`Antigravity-codex-bridge`** while the lowercase unique manifest `name` and slash command remain **`codex-bridge` / `/codex-bridge`** for concise invocation and full hook/MCP compatibility. Restart Antigravity after installing or upgrading.

### Option 2: Standalone Global Skill

```bash
python scripts/install_global.py --mode skill --force
```

---

## Permissions, Multi-Folder Access & Privacy

- **`writing` mode** is always `read-only` with no network access and no writable sibling folders.
- **`building` mode** defaults to `workspace-write` (offline) and automatically passes other eligible folders bound in the same Antigravity conversation via `--add-dir`. GPT may use subagents within a round for parallel research, implementation, or verification.
- **Permission precedence**: Environment variables (`CODEX_BRIDGE_SANDBOX`, `CODEX_BRIDGE_NETWORK_ACCESS`, `CODEX_BRIDGE_APPROVAL`) → primary workspace `.codex-bridge.json` → user `~/.codex-bridge.json` → built-in defaults. The monitor distinguishes **Requested access** from **Verified access** confirmed by runtime logs.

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

- Keeps filesystem writes bounded to the workspace while allowing sandbox commands to install packages, query public docs, or run localhost tests;
- Sets `prune_generated_images` to `false` so generated image caches in `$CODEX_HOME/generated_images/` are preserved;
- For a specific trusted engineering folder that requires local browser automation or external system tools, place `{"sandbox": "danger-full-access"}` in that folder's `.codex-bridge.json`; to disable network in a sensitive folder, set `{"network_access": false}`.

### Privacy Safeguards

- Hard-blocks real credential assignments (`API_KEY=...`, `Bearer ...`, private keys), private filenames (`.env*`, `.pem`, `.key`, `credentials.json`), and directories containing `.codex-bridge-local-only`.
- Protected research directories (`论文`, `专利`, `manuscripts`, `patents`) require explicit `/codex-bridge` invocation (`sharing=research`).
- Normal discussions about security policies, password validation, or quoted examples pass freely; only explicit local-only directives targeting the current dispatch or AI are blocked.

---

## Diagnostics, Testing & Build

```bash
# Check local Codex CLI, login status, and model catalog
python skills/codex-bridge/scripts/codex_bridge.py doctor

# Run all Python unit tests
python -m unittest discover -s tests -v

# Rebuild offline single-file MCP App UI bundles and run UI tests
cd ui && npm run build && cd ..
node --test ui/tests/render.test.mjs

# Strict Antigravity plugin validation
agy plugin validate --strict .
```

## License

[MIT](LICENSE)
