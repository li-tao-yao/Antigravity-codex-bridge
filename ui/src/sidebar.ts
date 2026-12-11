import { App, applyDocumentTheme, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";
import { renderPhaseBadge, renderQuotaRibbon, renderRunCard, renderRunDetailBody, renderStatusBadge } from "./components";
import {
  Lang,
  QuotaPayload,
  Snapshot,
  applyThemeFromContext,
  deriveWorkdirName,
  detectInitialLang,
  esc,
  fmtDateTime,
} from "./shared";

const app = new App({ name: "Codex Status", version: "2.4.1" }, {});
let lang: Lang = "zh";
let snapshot: Snapshot | null = null;
let snapshotSyncedAt = Date.now();
let quota: QuotaPayload | null = null;
let loading = false;
let pollTimer: number | null = null;
let tickTimer: number | null = null;
const openTraces = new Set<string>();
const expandedRecent = new Set<string>();

const TEXT = {
  zh: {
    title: "Codex 状态",
    refresh: "刷新",
    running: "运行中",
    idle: "空闲",
    idleHint: "当前空闲 · 派发 Codex 任务后将在此实时显示进展",
    latest: "最近完成",
    earlier: "历史记录",
    session: "会话",
    resumable: "可续聊",
    ephemeral: "单次",
  },
  en: {
    title: "Codex Status",
    refresh: "Refresh",
    running: "Active",
    idle: "Idle",
    idleHint: "Idle · Live progress will appear here once a Codex task runs",
    latest: "Latest Run",
    earlier: "History",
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
  const earlier = recent.slice(1, 6);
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
              .map((c) => renderRunCard(c, true, liveElapsed(c.elapsed_sec), openTraces.has(c.call_id), lang))
              .join("")
          : `<div class="idle-strip"><span class="dot" style="color:var(--ok);"></span><span>${t.idleHint}</span></div>`
      }

      ${
        latest
          ? `<div class="section-hdr"><span>${t.latest}</span></div>
             ${renderRunCard(latest, false, null, openTraces.has(latest.call_id), lang)}`
          : ""
      }

      ${
        earlier.length > 0
          ? `<div class="section-hdr"><span>${t.earlier}</span><span>${earlier.length}</span></div>
             ${earlier
               .map((r) => {
                 const open = expandedRecent.has(r.call_id);
                 const wd = deriveWorkdirName(r);
                 const dt = fmtDateTime(r.finished_at || r.started_at, lang);
                 return `
                   <div class="recent-item">
                     <button class="recent-btn" data-toggle-recent="${esc(r.call_id)}">
                       <div class="recent-top">
                         <span class="card-title-group">
                           <span class="row-chev">${open ? "▾" : "▸"}</span>
                           <strong style="font-size:12px;">${esc(r.alias || r.call_id)}</strong>
                           ${renderPhaseBadge(r, lang)}
                         </span>
                         ${renderStatusBadge(r, false, null, lang)}
                       </div>
                       <div class="recent-chips">
                         <span class="c-chip model">${esc(r.model || "—")}</span>
                         ${wd ? `<span class="c-chip dir">${esc(wd)}</span>` : ""}
                         <span class="c-chip time">${esc(dt)}</span>
                       </div>
                     </button>
                     ${
                       open
                         ? `<div class="recent-body">${renderRunDetailBody(r, false, openTraces.has(r.call_id), lang)}</div>`
                         : ""
                     }
                   </div>`;
               })
               .join("")}`
          : ""
      }

      ${
        cfg
          ? `<div class="files" style="margin-top:10px;">
               <span class="c-chip model">${esc(cfg.model)} · ${esc(cfg.effort)}</span>
               <span class="c-chip dir">${t.session}: ${cfg.ephemeral ? t.ephemeral : t.resumable}</span>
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
  root.querySelectorAll<HTMLButtonElement>("[data-toggle-trace]").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const id = btn.dataset.toggleTrace || "";
      if (!id) return;
      if (openTraces.has(id)) openTraces.delete(id);
      else openTraces.add(id);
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
      arguments: { limit: 12 },
    });
    if (res?.structuredContent) {
      snapshot = res.structuredContent as unknown as Snapshot;
      snapshotSyncedAt = Date.now();
    }
  } catch {
    // Keep last snapshot on transient error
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
    // Keep previous quota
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
