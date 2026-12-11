import { App, applyDocumentTheme, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";
import { renderPhaseBadge, renderQuotaRibbon, renderRunCard, renderRunDetailBody } from "./components";
import {
  Lang,
  QuotaPayload,
  Snapshot,
  applyThemeFromContext,
  detectInitialLang,
  esc,
  fmtDuration,
  fmtShortTime,
} from "./shared";

const app = new App({ name: "Codex Status", version: "2.2.0" }, {});
let lang: Lang = "zh";
let snapshot: Snapshot | null = null;
let snapshotSyncedAt = Date.now();
let quota: QuotaPayload | null = null;
let loading = false;
let pollTimer: number | null = null;
let tickTimer: number | null = null;
const expandedSteps = new Set<string>();
const expandedRecent = new Set<string>();

const TEXT = {
  zh: {
    title: "Codex 状态",
    refresh: "刷新",
    running: "运行中",
    idle: "空闲",
    noActive: "当前没有运行中的 Codex 任务。派发新任务后，这里会实时显示思考摘要、命令执行与文件改动。",
    latest: "最近完成",
    earlier: "更早记录",
    ok: "完成",
    fail: "失败",
    session: "会话",
    resumable: "可续聊",
    ephemeral: "单次",
  },
  en: {
    title: "Codex Console",
    refresh: "Refresh",
    running: "Active",
    idle: "Idle",
    noActive: "No active Codex task. Live thoughts, shell commands, and touched files will stream here once dispatched.",
    latest: "Latest Completed",
    earlier: "Earlier Runs",
    ok: "Done",
    fail: "Failed",
    session: "Session",
    resumable: "Resumable",
    ephemeral: "One-off",
  },
};

function liveElapsed(baseElapsed: number | undefined): number {
  const delta = Math.max(0, (Date.now() - snapshotSyncedAt) / 1000);
  return Math.round(((baseElapsed || 0) + delta) * 10) / 10;
}

function render(): void {
  const root = document.getElementById("root");
  if (!root) return;
  const t = TEXT[lang];
  const active = snapshot?.active_calls || [];
  const recent = snapshot?.recent_calls || [];
  const latest = recent[0] || null;
  const earlier = recent.slice(1, 5);
  const cfg = snapshot?.config;

  root.innerHTML = `
    <div class="wrap narrow">
      <div class="topbar">
        <div class="brand">
          <span class="brand-mark">CB</span>
          <span class="title">${t.title}</span>
          <span class="badge ${active.length ? "running" : "muted"}">
            <span class="dot"></span>${active.length ? `${active.length} ${t.running}` : t.idle}
          </span>
        </div>
        <div class="actions">
          <button class="btn" id="btn-lang">${lang === "zh" ? "EN" : "中文"}</button>
          <button class="btn" id="btn-refresh" ${loading ? "disabled" : ""}>${t.refresh}</button>
        </div>
      </div>

      ${renderQuotaRibbon(quota, lang)}

      ${
        active.length > 0
          ? active
              .map((c) => renderRunCard(c, true, liveElapsed(c.elapsed_sec), expandedSteps.has(c.call_id), lang))
              .join("")
          : `<div class="card"><div class="empty">${t.noActive}</div></div>`
      }

      ${
        latest
          ? `<div class="section-hdr"><span>${t.latest}</span><span class="mono">${esc(fmtShortTime(latest.finished_at || latest.started_at))}</span></div>
             ${renderRunCard(latest, false, null, expandedSteps.has(latest.call_id), lang)}`
          : ""
      }

      ${
        earlier.length > 0
          ? `<div class="section-hdr"><span>${t.earlier}</span><span>${earlier.length}</span></div>
             ${earlier
               .map((r) => {
                 const open = expandedRecent.has(r.call_id);
                 return `
                   <div class="recent-item">
                     <button class="recent-btn" data-toggle-recent="${esc(r.call_id)}">
                       <span class="card-title-group">
                         <span class="row-chev">${open ? "▾" : "▸"}</span>
                         <strong style="font-size:12px;">${esc(r.alias || r.call_id)}</strong>
                         ${renderPhaseBadge(r, lang)}
                       </span>
                       <span class="badge ${r.ok ? "ok" : "err"} num">${r.ok ? t.ok : t.fail} · ${fmtDuration(r.duration_sec)}</span>
                     </button>
                     ${
                       open
                         ? `<div class="recent-body">${renderRunDetailBody(r, false, expandedSteps.has(r.call_id), lang)}</div>`
                         : ""
                     }
                   </div>`;
               })
               .join("")}`
          : ""
      }

      ${
        cfg
          ? `<div class="meta-pills" style="margin-top:10px;">
               <span class="meta-pill">${t.session}: ${cfg.ephemeral ? t.ephemeral : t.resumable}</span>
               <span class="meta-pill mono">${esc(cfg.model)} · ${esc(cfg.effort)}</span>
               ${cfg.review_model ? `<span class="meta-pill mono">review: ${esc(cfg.review_model)}</span>` : ""}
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
    void refreshAll(true);
  });
  root.querySelectorAll<HTMLButtonElement>("[data-toggle-steps]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.toggleSteps || "";
      if (!id) return;
      if (expandedSteps.has(id)) expandedSteps.delete(id);
      else expandedSteps.add(id);
      render();
    });
  });
  root.querySelectorAll<HTMLButtonElement>("[data-toggle-recent]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.toggleRecent || "";
      if (!id) return;
      if (expandedRecent.has(id)) expandedRecent.delete(id);
      else expandedRecent.add(id);
      render();
    });
  });
}

async function refreshSnapshot(): Promise<void> {
  if (loading) return;
  loading = true;
  try {
    const res = await app.callServerTool({
      name: "codex_bridge_app_snapshot",
      arguments: { limit: 10 },
    });
    if (res?.structuredContent) {
      snapshot = res.structuredContent as unknown as Snapshot;
      snapshotSyncedAt = Date.now();
    }
  } catch {
    // Keep last snapshot on transient cancellation
  } finally {
    loading = false;
    schedulePoll();
    render();
  }
}

async function refreshQuota(force: boolean): Promise<void> {
  try {
    const res = await app.callServerTool({
      name: "codex_bridge_app_quota",
      arguments: { force },
    });
    if (res?.structuredContent) {
      quota = res.structuredContent as unknown as QuotaPayload;
      render();
    }
  } catch {
    // Keep previous quota on transient error
  }
}

async function refreshAll(forceQuota: boolean): Promise<void> {
  await Promise.all([refreshSnapshot(), refreshQuota(forceQuota)]);
}

function schedulePoll(): void {
  if (pollTimer !== null) window.clearTimeout(pollTimer);
  const hasActive = (snapshot?.active_calls?.length || 0) > 0;
  const delay = hasActive ? 1800 : 5000;
  pollTimer = window.setTimeout(() => {
    void refreshSnapshot();
  }, delay);
}

function startElapsedTicker(): void {
  if (tickTimer !== null) window.clearInterval(tickTimer);
  tickTimer = window.setInterval(() => {
    if ((snapshot?.active_calls?.length || 0) > 0) {
      render();
    }
  }, 1000);
}

app.ontoolresult = (result) => {
  if (result?.structuredContent) {
    snapshot = result.structuredContent as unknown as Snapshot;
    snapshotSyncedAt = Date.now();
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
  startElapsedTicker();
  await refreshAll(false);
}

void boot();
