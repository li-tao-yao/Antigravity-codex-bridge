import { App, applyDocumentTheme, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";
import {
  CallRecord,
  Lang,
  Snapshot,
  applyThemeFromContext,
  detectInitialLang,
  esc,
  fmtDuration,
  fmtPhaseLabel,
  fmtShortTime,
  fmtTokens,
} from "./shared";

const app = new App({ name: "Codex Status", version: "2.1.0" }, {});
let lang: Lang = "zh";
let snapshot: Snapshot | null = null;
let loading = false;
let pollTimer: number | null = null;

const TEXT = {
  zh: {
    title: "Codex 执行状态",
    refresh: "刷新",
    running: "运行中",
    completed: "已完成",
    failed: "失败",
    idle: "空闲",
    noActive: "当前没有运行中的 Codex 任务。",
    latest: "最近一次执行",
    steps: "执行步骤",
    files: "变更文件",
    cacheMode: "会话模式",
    ephemeralOn: "单次不留存",
    ephemeralOff: "可续聊",
    tokens: "Token",
  },
  en: {
    title: "Codex Status",
    refresh: "Refresh",
    running: "Running",
    completed: "Done",
    failed: "Failed",
    idle: "Idle",
    noActive: "No active Codex task right now.",
    latest: "Latest Completed Run",
    steps: "Steps",
    files: "Changed Files",
    cacheMode: "Session",
    ephemeralOn: "Ephemeral",
    ephemeralOff: "Resumable",
    tokens: "Tokens",
  },
};

function renderCallCard(call: CallRecord, isActive: boolean): string {
  const t = TEXT[lang];
  const badgeCls = isActive ? "running" : call.ok ? "ok" : "err";
  const badgeLbl = isActive ? t.running : call.ok ? t.completed : t.failed;
  const elapsed = isActive ? fmtDuration(call.elapsed_sec) : fmtDuration(call.duration_sec);
  const steps = (call.steps || []).slice(-8);
  const files = call.changed_files || [];
  const totalTok = call.usage
    ? fmtTokens((call.usage.input_tokens || 0) + (call.usage.output_tokens || 0))
    : null;
  const phaseLbl = fmtPhaseLabel(call.phase, call.mode, call.revision_round, lang);

  return `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">${esc(call.alias || call.call_id)}</div>
        <span class="badge ${badgeCls}"><span class="dot"></span>${esc(badgeLbl)} · ${esc(elapsed)}</span>
      </div>
      <div class="meta-row">
        <span class="badge muted">${esc(phaseLbl)}</span>
        <span class="mono">${esc(call.model)} / ${esc(call.effort)}</span>
        <span>${esc(call.sandbox || "")}</span>
        <span>${call.ephemeral ? t.ephemeralOn : t.ephemeralOff}</span>
        ${totalTok ? `<span>${t.tokens}: ${esc(totalTok)}</span>` : ""}
      </div>
      <div class="bar-track" style="margin-bottom:8px;">
        ${
          isActive
            ? `<div class="bar-fill indeterminate"></div>`
            : `<div class="bar-fill ${call.ok ? "ok" : "err"}" style="width:100%;"></div>`
        }
      </div>
      ${
        isActive && call.current_step
          ? `<div style="font-size:12px;margin-bottom:6px;">${esc(call.current_step)}</div>`
          : ""
      }
      ${
        !isActive && call.conclusion
          ? `<div style="font-size:12px;margin-bottom:6px;">${esc(call.conclusion)}</div>`
          : ""
      }
      ${call.error ? `<div class="err-text">${esc(call.error)}</div>` : ""}
      ${
        steps.length > 0
          ? `<div class="muted" style="font-size:11px;margin-top:6px;">${t.steps} (${steps.length})</div>
             <ul class="steps">
               ${steps
                 .map(
                   (s) =>
                     `<li><span class="step-time mono">${esc(fmtShortTime(s.ts))}</span><span class="step-text">${esc(s.label)}</span></li>`
                 )
                 .join("")}
             </ul>`
          : ""
      }
      ${
        files.length > 0
          ? `<div class="muted" style="font-size:11px;margin-top:8px;">${t.files} (${files.length})</div>
             <div class="files">
               ${files
                 .slice(0, 12)
                 .map((f) => `<span class="file-chip mono">${esc(f.status)} ${esc(f.path)}</span>`)
                 .join("")}
             </div>`
          : ""
      }
    </div>
  `;
}

function render(): void {
  const root = document.getElementById("root");
  if (!root) return;
  const t = TEXT[lang];
  const active = snapshot?.active_calls || [];
  const latest = snapshot?.recent_calls?.[0] || null;
  const cfg = snapshot?.config;

  root.innerHTML = `
    <div class="wrap narrow">
      <div class="topbar">
        <div class="title">
          <span>${t.title}</span>
          <span class="badge ${active.length ? "running" : "muted"}">
            <span class="dot"></span>${active.length ? `${active.length} ${t.running}` : t.idle}
          </span>
        </div>
        <div class="actions">
          <button class="btn" id="btn-lang">${lang === "zh" ? "EN" : "中文"}</button>
          <button class="btn" id="btn-refresh" ${loading ? "disabled" : ""}>${t.refresh}</button>
        </div>
      </div>

      ${
        active.length > 0
          ? active.map((c) => renderCallCard(c, true)).join("")
          : `<div class="card"><div class="empty">${t.noActive}</div></div>`
      }

      ${
        latest
          ? `<div class="muted" style="font-size:11.5px;margin:10px 2px 6px;">${t.latest}</div>${renderCallCard(latest, false)}`
          : ""
      }

      ${
        cfg
          ? `<div class="meta-row" style="margin-top:8px;padding:0 2px;">
               <span>${t.cacheMode}: ${cfg.ephemeral ? t.ephemeralOn : t.ephemeralOff}</span>
               <span class="mono">${esc(cfg.model)} / ${esc(cfg.effort)}</span>
             </div>`
          : ""
      }
    </div>
  `;

  document.getElementById("btn-lang")?.addEventListener("click", () => {
    lang = lang === "zh" ? "en" : "zh";
    render();
  });
  document.getElementById("btn-refresh")?.addEventListener("click", () => {
    void refreshSnapshot();
  });
}

async function refreshSnapshot(): Promise<void> {
  if (loading) return;
  loading = true;
  render();
  try {
    const res = await app.callServerTool({
      name: "codex_bridge_app_snapshot",
      arguments: { limit: 10 },
    });
    if (res?.structuredContent) {
      snapshot = res.structuredContent as unknown as Snapshot;
    }
  } catch {
    // Keep last snapshot on transient cancellation
  } finally {
    loading = false;
    render();
  }
}

function schedulePoll(): void {
  if (pollTimer !== null) window.clearInterval(pollTimer);
  pollTimer = window.setInterval(() => {
    void refreshSnapshot();
  }, 2500);
}

app.ontoolresult = (result) => {
  if (result?.structuredContent) {
    snapshot = result.structuredContent as unknown as Snapshot;
    render();
  }
};

app.onhostcontextchanged = (ctx) => {
  if (ctx.theme) {
    applyDocumentTheme(ctx.theme);
    document.documentElement.setAttribute("data-theme", ctx.theme);
  }
  if (ctx.styles?.variables) {
    applyHostStyleVariables(ctx.styles.variables);
  }
};

async function boot(): Promise<void> {
  render();
  await app.connect();
  applyThemeFromContext(app);
  lang = detectInitialLang(app);
  render();
  await refreshSnapshot();
  schedulePoll();
}

void boot();
