import { bindStudio } from "./studio";
import { App, applyDocumentTheme, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";
import { renderTaskSwitcher, topbar, icon, emptyBanner, renderTiming, renderQuotaRibbon, renderConfig, renderOutcomeBadges, renderPhaseBadge, renderRunCard, renderRunDetailBody, renderStatusBadge, projectOverview } from "./components";
import {
  CallRecord,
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
  fmtBytes,
  fmtDateTime,
  fmtTokens,
  isTimedOutCall,
  normalizePhase,
} from "./shared";

const app = new App({ name: "Codex Monitor", version: "5.0.0" }, {});
let lang: Lang = "zh";
let snapshot: Snapshot | null = null;
let picked = "";
let snapshotSyncedAt = Date.now();
let quota: QuotaPayload | null = null;
let busy = false;
let stale = false;
let confirmClear = false;
let filterTab: "all" | "implement" | "revise" | "review" | "issue" = "all";
const expandedCalls = new Set<string>();
const openTraces = new Set<string>();

const TEXT = {
  zh: {
    title: "Codex Monitor · 协作与额度看板",
    refresh: "刷新",
    clear: "清空历史",
    quotaTitle: "官方订阅额度",
    quotaLoading: "正在读取官方配额…",
    plan: "套餐",
    resetCredits: "重置次数",
    remaining: "剩余",
    used: "已用",
    totalCalls: "累计调用",
    successRate: "调用正常返回率",
    tokens: "累计 Token",
    cacheHit: "缓存命中",
    workload: "累计产出",
    filesLbl: "文件改动",
    cmdsLbl: "执行步数",
    codexCache: "Codex 本地缓存",
    sessionsLbl: "会话",
    sqliteLbl: "库",
    imagesLbl: "生图",
    activeTitle: "正在运行",
    historyTitle: "调用记录",
    emptyHistory: "暂无任务记录。使用 /antigravity-codex-bridge 执行任务后会自动出现在这里。",
    emptyFilter: "当前筛选下没有记录。",
    tabAll: "全部",
    tabImpl: "执行",
    tabRevise: "修改",
    tabReview: "审查",
    tabIssue: "退回与异常",
    colTime: "时间",
    colTask: "任务 / 工作目录",
    colModel: "模型 / 强度",
    colFiles: "产出文件",
    colStatus: "状态 / 耗时",
    running: "运行中",
  },
  en: {
    title: "Codex Monitor · Workflow & Quota",
    refresh: "Refresh",
    clear: "Clear History",
    quotaTitle: "Official Subscription Quota",
    quotaLoading: "Loading official quota…",
    plan: "Plan",
    resetCredits: "Resets",
    remaining: "remaining",
    used: "used",
    totalCalls: "Total Runs",
    successRate: "Call response rate",
    tokens: "Total Tokens",
    cacheHit: "Cache Hit",
    workload: "Output",
    filesLbl: "files changed",
    cmdsLbl: "steps",
    codexCache: "Codex Local Cache",
    sessionsLbl: "sessions",
    sqliteLbl: "db",
    imagesLbl: "images",
    activeTitle: "Active Tasks",
    historyTitle: "Call history",
    emptyHistory: "No recorded runs yet. Tasks launched via /antigravity-codex-bridge will appear here.",
    emptyFilter: "No matching runs for this filter.",
    tabAll: "All",
    tabImpl: "Run",
    tabRevise: "Revise",
    tabReview: "Review",
    tabIssue: "Changes & errors",
    colTime: "Date & Time",
    colTask: "Task / Workspace",
    colModel: "Model / Effort",
    colFiles: "Files",
    colStatus: "Status / Duration",
    running: "Active",
  },
};

function renderOverviewStats(): string {
  const t = TEXT[lang], s = snapshot?.summary, cf = snapshot?.cache_footprint;
  const total = s?.total_calls || 0;
  const input = s?.total_input_tokens || 0;
  const rate = total ? Math.round((s?.succeeded || 0)*100/total)+"%" : "—";
  const hit = input ? Math.round((s?.total_cached_input_tokens || 0)*100/input)+"%" : "—";
  const models = Object.entries(s?.by_model || {}).sort((a,b)=>b[1]-a[1]);
  const stats = [
    [t.totalCalls, s ? String(total) : "—", t.successRate+" "+rate],
    [t.tokens, s ? fmtTokens(input+(s.total_output_tokens||0)) : "—", t.cacheHit+" "+hit],
    [t.filesLbl, s ? String(s.total_files_changed||0) : "—", t.cmdsLbl+" "+(s?.total_commands ?? "—")],
    [t.codexCache, cf ? fmtBytes(cf.total_bytes) : "—", t.sessionsLbl+" "+(cf ? fmtBytes(cf.sessions?.bytes) : "—")],
  ];
  return `<section class="stats"><div class="totals">${stats.map(([name,note,caption])=>`<div>
    <span>${esc(name)}</span><strong>${esc(note)}</strong><small>${esc(caption)}</small></div>`).join("")}</div>
    ${picked ? `<small class="global-label">${lang==="zh"?"累计数据与订阅额度覆盖全部任务，下方耗时和记录仅含所选任务。":"Totals and quota are global. Time and history reflect the selected task."}</small>` : ""}
    <div class="details-grid">${renderQuotaRibbon(quota,lang)}${renderTiming((snapshot?.recent_calls||[]).filter(c=> !picked || c.workflow?.id===picked),lang)}</div>
    ${models.length || cf ? `<details class="breakdown" data-key="usage"><summary>${lang==="zh"?"模型分布与缓存明细":"Model and cache details"}${icon("chevron")}</summary>
      <div>${models.map(([name,n])=>`<span>${esc(name)} × ${esc(n)}</span>`).join("")}
      ${cf ? `<span>${t.sqliteLbl} ${fmtBytes(cf.sqlite?.bytes)} · ${t.imagesLbl} ${fmtBytes(cf.generated_images?.bytes)}</span>`:""}</div></details>`:""}
  </section>`;
}

function matchesFilter(r: CallRecord): boolean {
  if (filterTab === "all") return true;
  if (filterTab === "issue") return !r.ok || isTimedOutCall(r) || r.status === "blocked"
    || r.review_summary?.verdict === "request_changes" || r.workflow?.recorded_stage === "paused";
  return normalizePhase(r) === filterTab;
}

function liveElapsed(baseElapsed: number | undefined): number {
  const delta = Math.max(0, (Date.now() - snapshotSyncedAt) / 1000);
  return Math.round(((baseElapsed || 0) + delta) * 10) / 10;
}

function render(): void {
  const root = document.getElementById("root");
  if (!root) return;
  const t = TEXT[lang];
  const cfg = snapshot?.config;
  const choices = snapshot?.workflows || [];
  if (picked && !choices.some(row => row.task_id === picked)) picked = "";
  const active = (snapshot?.active_calls || []).filter(c => !picked || c.workflow?.id === picked);
  const recent = (snapshot?.recent_calls || []).filter(c => !picked || c.workflow?.id === picked);
  const task = choices.find(row => row.task_id === picked) || displayedWorkflow(snapshot);
  const filtered = recent.filter(matchesFilter);

  if (!paint(root, `
    <div class="wrap monitor">
      ${topbar(lang,true,busy)}
      ${renderTaskSwitcher(choices, picked, lang)}
      ${stale && snapshot ? `<div class="connection">${lang==="zh"?"连接中断，显示上次数据":"Offline · Last known data"}</div>` : ""}
      <div class="summary-grid">
        ${projectOverview(task,lang,!!picked,snapshot?.config?.workflow_version,snapshot?.preflight) || (!active.length ? emptyBanner(lang,!snapshot,stale) : "")}
        ${renderOverviewStats()}
      </div>

      ${
        active.length > 0
          ? `<div class="section-hdr"><span>${t.activeTitle}</span><span>${active.length}</span></div>
             ${active
               .map((c) => renderRunCard(c, true, liveElapsed(c.elapsed_sec), openTraces.has(c.call_id), lang, task))
               .join("")}`
          : ""
      }

      <div class="card history">
        <div class="card-hdr">
          <div class="card-title">${t.historyTitle} <small>${filtered.length}</small></div>
          <div class="tabs">
            ${(
              [
                ["all", t.tabAll],
                ["implement", t.tabImpl],
                ["revise", t.tabRevise],
                ["review", t.tabReview],
                ["issue", t.tabIssue],
              ] as const
            )
              .map(
                ([key, label]) =>
                  `<button class="tab-btn ${filterTab === key ? "active" : ""}" aria-pressed="${filterTab === key}" data-filter="${key}">${label}</button>`
              )
              .join("")}
          </div>
        </div>

        ${
          recent.length === 0
            ? `<div class="empty">${t.emptyHistory}</div>`
            : filtered.length === 0
              ? `<div class="empty">${t.emptyFilter}</div>`
              : `<div class="table-wrap">
                   <table>
                     <thead>
                       <tr>
                         <th>${t.colTime}</th>
                         <th>${t.colTask}</th>
                         <th>${t.colModel}</th>
                         <th>${t.colFiles}</th>
                         <th>${t.colStatus}</th>
                       </tr>
                     </thead>
                     <tbody>
                       ${filtered
                         .map((r) => {
                           const isOpen = expandedCalls.has(r.call_id);
                           const wd = deriveWorkdirName(r);
                           const dt = fmtDateTime(r.finished_at || r.started_at, lang);
                           const fcnt = (r.changed_files || []).length;
                           return `
                             <tr tabindex="0" aria-expanded="${isOpen}" class="data-row ${isOpen ? "selected" : ""}" data-select-call="${esc(r.call_id)}">
                               <td><span class="c-chip time">${esc(dt)}</span></td>
                               <td>
                                 <div class="card-title-group">
                                   <span class="row-chev">${isOpen ? "▾" : "▸"}</span>
                                   ${task && task.task_id === r.workflow?.id ? "" : `<strong class="run-name">${esc(callTitle(r))}</strong>`}
                                   ${renderPhaseBadge(r, lang)}
                                   ${wd ? `<span class="c-chip dir">${esc(wd)}</span>` : ""}
                                 </div>
                               </td>
                               <td><span class="c-chip model">${esc(r.model)} · ${esc(r.effort)}</span></td>
                               <td class="mono num muted">${fcnt}</td>
                               <td>
                                 <div class="card-title-group">
                                   ${renderStatusBadge(r, false, null, lang)}
                                   ${renderOutcomeBadges(r, lang)}
                                 </div>
                               </td>
                             </tr>
                             ${
                               isOpen
                                 ? `<tr class="detail-row"><td colspan="5"><div class="detail-panel">${renderRunDetailBody(r, false, openTraces.has(r.call_id), lang, task)}</div></td></tr>`
                                 : ""
                             }`;
                         })
                         .join("")}
                     </tbody>
                   </table>
                 </div>`
        }
      </div>

      ${renderConfig(cfg, lang)}
      <footer class="clear-area">${confirmClear ? `<span>${lang==="zh"?"清空本地调用记录？协作记录和文件保留。":"Clear local call history? Files and workflows are kept."}</span>
      <button class="btn" id="btn-cancel">${lang==="zh"?"取消":"Cancel"}</button>` : ""}
      <button class="btn danger" id="btn-clear" ${busy || !!picked?"disabled":""}>${icon("bin")}${confirmClear?(lang==="zh"?"确认清空":"Confirm"):t.clear}</button></footer>
    </div>
  `)) return;

  bindStudio(root,lang,async task_id=>{
    const result = await app.callServerTool({name:"codex_bridge_app_end_iterations",arguments:{task_id}});
    if (result.isError || !result.structuredContent?.ok) throw Error("Could not end iterations");
    await refreshAll(false);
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
  document.getElementById("btn-clear")?.addEventListener("click", () => {
    if (!confirmClear) { confirmClear=true; render(); return; }
    confirmClear=false;
    void clearHistory();
  });
  document.getElementById("btn-cancel")?.addEventListener("click",()=>{confirmClear=false;render();});
  root.querySelectorAll<HTMLButtonElement>("[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      filterTab = (btn.dataset.filter as typeof filterTab) || "all";
      render();
    });
  });
  root.querySelectorAll<HTMLTableRowElement>("[data-select-call]").forEach((row) => {
    row.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") {ev.preventDefault();row.click();} });
    row.addEventListener("click", () => {
      const id = row.dataset.selectCall || "";
      if (expandedCalls.has(id)) expandedCalls.delete(id);
      else expandedCalls.add(id);
      render();
    });
  });
  root.querySelectorAll<HTMLButtonElement>("[data-toggle-trace]").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const id = btn.dataset.toggleTrace || "";
      if (!id) return;
      if (openTraces.has(id)) openTraces.delete(id);
      else openTraces.add(id);
      // Keep a running trace open when its card moves to history.
      if (active.some(call => call.call_id === id)) {
        if (openTraces.has(id)) expandedCalls.add(id);
        else expandedCalls.delete(id);
      }
      render();
    });
  });
}

async function refreshAll(forceQuota: boolean): Promise<void> {
  if (busy) return;
  busy = true;
  if (forceQuota) render();
  try {
    const quotaRes = app.callServerTool({ name: "codex_bridge_app_quota", arguments: { force: forceQuota } }).catch(() => null);
    const snapRes = await app.callServerTool({ name: "codex_bridge_app_snapshot", arguments: { limit: 40 } });
    stale = !snapRes?.structuredContent;
    if (snapRes?.structuredContent) {
      snapshot = snapRes.structuredContent as unknown as Snapshot;
      snapshotSyncedAt = Date.now();
      render();
    }
    quota = (await quotaRes)?.structuredContent as unknown as QuotaPayload || { available: false, ok: false, mode: "unavailable", windows: [] };
  } catch {
    stale = true;
  } finally {
    busy = false;
    render();
  }
}

async function clearHistory(): Promise<void> {
  if (busy) return;
  busy = true;
  render();
  try {
    await app.callServerTool({ name: "codex_bridge_app_clear_history", arguments: {} });
    expandedCalls.clear();
    openTraces.clear();
    const snapRes = await app.callServerTool({ name: "codex_bridge_app_snapshot", arguments: { limit: 40 } });
    if (snapRes?.structuredContent) {
      snapshot = snapRes.structuredContent as unknown as Snapshot;
      snapshotSyncedAt = Date.now();
    }
  } finally {
    busy = false;
    render();
  }
}

app.ontoolresult = (result) => {
  const sc = result?.structuredContent as { snapshot?: Snapshot; quota?: QuotaPayload } | undefined;
  if (sc?.snapshot) {
    snapshot = sc.snapshot;
    snapshotSyncedAt = Date.now();
  }
  if (sc?.quota) quota = sc.quota;
  render();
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
  await refreshAll(false);
  window.setInterval(() => { if (!document.hidden && !confirmClear) void refreshAll(false); }, 20000);
}

void boot();
