<div align="center">

# Antigravity-codex-bridge

**Gemini-Led Dual-Model Collaboration Plugin for Google Antigravity (v5.0)**<br/>
*Gemini directs, verifies, and delivers; GPT provides read-only peer review or latest-flagship execution in 1–3 rounds.*

[简体中文](README.md) · **English** · [Skill Guide](skills/antigravity-codex-bridge/SKILL.md) · [Protocol Contract](skills/antigravity-codex-bridge/references/prompt_contract.md)

`v5.0.0` · `Python 3.10+` · `Zero Runtime Dependencies` · `MIT License`

</div>

---

## Why v5.0?

Multi-agent setups often burn time on pre-flight committees, plan voting, and models reviewing themselves. **Antigravity-codex-bridge v5.0** keeps collaboration centered on the actual deliverable:

- **Clear division of labor**: Gemini handles simple edits directly; drafts, papers, and proposals use **read-only review (`writing`)**; code, calculations, UIs, and simulations go straight to **latest-flagship implementation (`building`)** — with zero blind pre-assessments or GPT-reviews-GPT loops.
- **One session, crisp finish**: Each task reuses a single resumable Codex session, typically finishing in **1–2 rounds** (hard cap: **3 rounds**), and can deliver early whenever the result is ready.
- **Automatic latest flagship & dynamic effort**: `building` dynamically resolves the newest GPT flagship from your local Codex model catalog (minimum `high`, scaling up to `xhigh` / `max` / `ultra` / `persistent` for complex tasks). Gemini selects the reviewer model and effort per task.
- **High-clarity visual monitor**: Ships zero-dependency single-file MCP Apps views — **Codex Status** (right sidebar) and **Codex Monitor** (full dashboard) — putting model/effort, verified permissions, delivery summary, attention alerts, and accepted/declined decisions right at the top.
- **Open workflow with practical guardrails**: All bound folders (including research, manuscript, and patent folders) work out of the box via natural language or `/antigravity-codex-bridge`, with per-directory permission overrides and multi-folder `--add-dir` context. Prompts strictly prohibit uploading workspace content to external services or publishing, while hard blocks target real credentials, private files, manual `.codex-bridge-local-only` markers, and explicit AI-targeted opt-outs.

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
    U["User Request (/antigravity-codex-bridge)"] --> G["Gemini Routes by Deliverable"]
    G -->|"Simple Q&A / minor edits"| D["Gemini Completes Directly"]
    G -->|"writing · Papers / Reports / Slides"| W1["Gemini Writes Draft"] --> W2["GPT Read-Only Review<br/>(Important / Improvements / Optional)"] --> W3["Gemini Decides & Revises<br/>(1–3 rounds max)"] --> OUT["Final Delivery & Checks"]
    G -->|"building · Code / Math / UI / Renders"| B1["Gemini Defines Design & Criteria"] --> B2["Latest GPT Flagship Builds & Self-Tests<br/>(≥ high · Subagents · Bound Folders)"] --> B3["Gemini Inspects Real Output<br/>(Run / Recalculate / Browser Check)"] --> OUT
```

### Starter Prompts

```text
/antigravity-codex-bridge Draft a 250-word science-board explanation of phased-array ultrasonic rail inspection, then ask GPT (read-only) to audit the physics math and clarity. Decide what to adopt and deliver the final copy.
```

```text
/antigravity-codex-bridge Design a single-file local A-scan waveform teaching workbench with synthetic data. Hand implementation and self-testing to the latest GPT flagship, verify the live UI in the browser yourself, then deliver.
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

> Note: Per Antigravity's plugin specification, `displayName` is **`Antigravity-codex-bridge`** and the slash command is **`/antigravity-codex-bridge`** (hooks and research opt-in also remain backward-compatible with legacy `/codex-bridge`), while the unique manifest `name` and install folder stay **`codex-bridge`** for seamless hook/MCP compatibility. Restart Antigravity after installing or upgrading.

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

### Safety Guardrails

- Hard-blocks real credential assignments (`API_KEY=...`, `Bearer ...`, private keys), private filenames (`.env*`, `.pem`, `.key`, `credentials.json`), and directories manually marked with `.codex-bridge-local-only`.
- All bound workspaces (including research/manuscript/patent directories) are open by default for both natural-language requests and `/antigravity-codex-bridge`; place an empty `.codex-bridge-local-only` file in any folder you want to lock strictly local.
- Prompts strictly forbid uploading workspace files/data to the internet or third-party services, `git push`, or publishing; general notes like "keep confidential" or "do not upload to the web" do not false-block Codex, and only explicit local-only or AI-targeted opt-outs (e.g. "do not send to GPT", "keep this local only") are blocked.

---

## Diagnostics, Testing & Build

```bash
# Check local Codex CLI, login status, and model catalog
python skills/antigravity-codex-bridge/scripts/codex_bridge.py doctor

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
