import { bindStudio } from "./studio";
import { App, applyDocumentTheme, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";
import { renderTaskSwitcher, topbar, emptyBanner, renderConfig, renderOutcomeBadges, renderPhaseBadge, renderQuotaRibbon, renderRunCard,
  renderRunDetailBody, renderStatusBadge, projectOverview, isHistory } from "./components";
import {
  Lang,
  QuotaPayload,
  Snapshot,
  applyThemeFromContext,
  callTitle,
  deriveWorkdirName,
  detectInitialLang,
  displayedWorkflow,
  paint,
  esc,
  fmtDateTime,
  fmtDuration,
} from "./shared";

const app = new App({ name: "Codex Status", version: "6.0.0" }, {});
let lang: Lang = "zh";
let snapshot: Snapshot | null = null;
let picked = "";
let snapshotSyncedAt = Date.now();
let quota: QuotaPayload | null = null;
let loading = false;
let stale = false;
let pollTimer: number | null = null;
let tickTimer: number | null = null;
const openTraces = new Set<string>();
const expandedRecent = new Set<string>();

const TEXT = {
  zh: {
    title: "Codex 状态",
    refresh: "刷新",
    idleHint: "当前空闲 · 派发 Codex 任务后将在此实时显示进展",
    latest: "最近调用",
    earlier: "更早的调用",
  },
  en: {
    title: "Codex Status",
    refresh: "Refresh",
    idleHint: "Idle · Live progress will appear here once a Codex task runs",
    latest: "Latest Run",
    earlier: "History",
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
  const choices = snapshot?.workflows || [];
  if (picked && !choices.some(row => row.task_id === picked)) picked = "";
  const active = (snapshot?.active_calls || []).filter(c => !picked || c.workflow?.id === picked);
  const recent = (snapshot?.recent_calls || []).filter(c => !picked || c.workflow?.id === picked);
  const task = choices.find(row => row.task_id === picked) || displayedWorkflow(snapshot);
  // A closed call stays reachable in history, without a second full-size failure card.
  const historical = !picked && (snapshot?.preflight || (task?.budget_version === 5 && isHistory(task)));
  const latest = historical ? null : recent[0] || null;
  const earlier = historical ? recent : recent.slice(1);

  if (!paint(root, `
    <div class="wrap narrow">
      ${topbar(lang,false,loading)}
      ${renderTaskSwitcher(choices, picked, lang)}
      ${stale && snapshot ? `<div class="connection">${lang==="zh"?"连接中断，显示上次数据":"Offline · Last known data"}</div>` : ""}
      ${projectOverview(task,lang,!!picked,snapshot?.config?.workflow_version,snapshot?.preflight) || (!active.length ? emptyBanner(lang,!snapshot,stale) : "")}
      ${
        active.length > 0
          ? active
              .map((c) => renderRunCard(c, true, liveElapsed(c.elapsed_sec), openTraces.has(c.call_id), lang, task))
              .join("")
          : ""
      }

      ${renderQuotaRibbon(quota,lang)}
      ${
        latest
          ? `<div class="section-hdr"><span>${t.latest}</span></div>
             ${renderRunCard(latest, false, null, openTraces.has(latest.call_id), lang, task)}`
          : ""
      }

      ${
        earlier.length > 0
          ? `<div class="section-hdr"><span>${historical ? (lang === "zh" ? "历史调用" : "Past calls") : t.earlier}</span><span>${earlier.length}</span></div>
             <div class="past-calls">${earlier
               .map((r) => {
                 const open = expandedRecent.has(r.call_id);
                 const wd = deriveWorkdirName(r);
                 const dt = fmtDateTime(r.finished_at || r.started_at, lang);
                 return `
                   <div class="recent-item">
                     <button class="recent-btn" aria-expanded="${open}" data-toggle-recent="${esc(r.call_id)}">
                       <div class="recent-top">
                         <span class="card-title-group">
                           <span class="row-chev">${open ? "▾" : "▸"}</span>
                           ${task && task.task_id === r.workflow?.id ? "" : `<strong class="run-name">${esc(callTitle(r))}</strong>`}
                           ${renderPhaseBadge(task && task.task_id === r.workflow?.id ? { ...r, workflow: { ...r.workflow!, route: undefined } } : r, lang)}
                           ${renderOutcomeBadges(r, lang)}
                         </span>
                         ${renderStatusBadge(r, false, null, lang)}
                       </div>
                       <div class="recent-chips">
                         <span class="c-chip model">${esc(r.model || "—")} · ${esc(r.effort || "—")}</span>
                         ${wd ? `<span class="c-chip dir">${esc(wd)}</span>` : ""}
                         <span class="c-chip time">${esc(dt)}</span>
                       </div>
                     </button>
                     ${
                       open
                         ? `<div class="recent-body">${renderRunDetailBody(r, false, openTraces.has(r.call_id), lang, task)}</div>`
                         : ""
                     }
                   </div>`;
               })
               .join("")}</div>`
          : ""
      }

      ${renderConfig(snapshot?.config, lang)}
    </div>
  `)) return;

  bindStudio(root,lang,async task_id=>{
    const result = await app.callServerTool({name:"codex_bridge_app_end_iterations",arguments:{task_id}});
    if (result.isError || !result.structuredContent?.ok) throw Error("Could not end iterations");
    await refreshSnapshot();
  }, async task_id=>{
    const response = await app.callServerTool({name:"codex_bridge_app_preview",arguments:{task_id}});
    if (response.isError || !response.structuredContent) throw Error("No preview");
    return response.structuredContent;
  });
  document.getElementById("task-picker")?.addEventListener("change", (event) => {
    picked = (event.target as HTMLSelectElement).value;
    render();
  });
  document.getElementById("task-follow")?.addEventListener("click", () => { picked = ""; render(); });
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
      // The latest result can move to a collapsed row on the next poll.
      if (latest?.call_id === id || active.some(call => call.call_id === id)) {
        if (openTraces.has(id)) expandedRecent.add(id);
        else expandedRecent.delete(id);
      }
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
    stale = !res?.structuredContent;
    if (res?.structuredContent) {
      snapshot = res.structuredContent as unknown as Snapshot;
      snapshotSyncedAt = Date.now();
    }
  } catch {
    stale = true;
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
    } else {
      quota = {available:false,ok:false,mode:"unavailable",windows:[]};
    }
    render();
  } catch {
    quota = { available: false, ok: false, mode: "unavailable", windows: [] };
    render();
  }
}

async function refreshAll(forceQuota: boolean): Promise<void> {
  await Promise.all([refreshSnapshot(), refreshQuota(forceQuota)]);
}

function schedulePoll(): void {
  if (pollTimer !== null) window.clearTimeout(pollTimer);
  const hasActive = (snapshot?.active_calls?.length || 0) > 0 || displayedWorkflow(snapshot)?.running;
  const delay = hasActive ? 1800 : 5000;
  if (document.hidden) return;
  pollTimer = window.setTimeout(() => {
    if (!document.hidden) void refreshSnapshot();
  }, delay);
}

function startElapsedTicker(): void {
  if (tickTimer !== null) window.clearInterval(tickTimer);
  tickTimer = window.setInterval(() => {
    if (document.hidden || !snapshot?.active_calls?.length) return;
    const active = new Map(snapshot.active_calls.map(c => [c.call_id, c.elapsed_sec]));
    document.getElementById("root")?.querySelectorAll<HTMLElement>("[data-live-elapsed]").forEach(node => {
      const id = node.dataset.liveElapsed!;
      if (!active.has(id)) return;
      const time = fmtDuration(liveElapsed(active.get(id)));
      if (time !== node.textContent) node.textContent = time;
    });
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
  document.addEventListener?.("visibilitychange", () => {
    if (!document.hidden) void refreshSnapshot();
  });
  window.setInterval(() => { if (!document.hidden && (!quota?.available || quota.stale)) void refreshQuota(false); }, 15000);
  window.setInterval(() => { if (!document.hidden && quota?.available && !quota.stale) void refreshQuota(false); }, 60000);
  await refreshAll(false);
}

void boot();
