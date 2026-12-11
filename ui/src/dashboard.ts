import { App, applyDocumentTheme, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";
import { renderOutcomeBadges, renderPhaseBadge, renderRunCard, renderRunDetailBody, renderStatusBadge } from "./components";
import {
  CallRecord,
  Lang,
  QuotaPayload,
  Snapshot,
  applyThemeFromContext,
  barTone,
  deriveWorkdirName,
  detectInitialLang,
  esc,
  fmtBytes,
  fmtDateTime,
  fmtResetCountdown,
  fmtTokens,
  isTimedOutCall,
  normalizePhase,
} from "./shared";

const app = new App({ name: "Codex Monitor", version: "2.3.0" }, {});
let lang: Lang = "zh";
let snapshot: Snapshot | null = null;
let snapshotSyncedAt = Date.now();
let quota: QuotaPayload | null = null;
let busy = false;
let filterTab: "all" | "implement" | "revise" | "review" | "issue" = "all";
let selectedCallId: string | null = null;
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
    successRate: "成功率",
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
    historyTitle: "任务记录（点击展开详情）",
    emptyHistory: "暂无任务记录。使用 /codex-bridge 执行任务后会自动出现在这里。",
    emptyFilter: "当前筛选下没有记录。",
    tabAll: "全部",
    tabImpl: "执行",
    tabRevise: "修改",
    tabReview: "审查",
    tabIssue: "超时/异常",
    colTime: "时间",
    colTask: "任务 / 工作目录",
    colModel: "模型 / 强度",
    colFiles: "产出文件",
    colStatus: "状态 / 耗时",
    running: "运行中",
    configTitle: "本机生效配置",
    sessionResumable: "可续聊",
    sessionEphemeral: "单次不留存",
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
    successRate: "Success",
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
    historyTitle: "Run History (click to inspect)",
    emptyHistory: "No recorded runs yet. Tasks launched via /codex-bridge will appear here.",
    emptyFilter: "No matching runs for this filter.",
    tabAll: "All",
    tabImpl: "Run",
    tabRevise: "Revise",
    tabReview: "Review",
    tabIssue: "Timeout/Fail",
    colTime: "Date & Time",
    colTask: "Task / Workspace",
    colModel: "Model / Effort",
    colFiles: "Files",
    colStatus: "Status / Duration",
    running: "Active",
    configTitle: "Effective Local Config",
    sessionResumable: "Resumable",
    sessionEphemeral: "One-off",
  },
};

function renderQuotaCard(): string {
  const t = TEXT[lang];
  if (!quota) {
    return `<div class="card" style="margin-bottom:0;"><div class="card-title">${t.quotaTitle}</div><div class="muted" style="margin-top:8px;">${t.quotaLoading}</div></div>`;
  }
  if (!quota.available || !quota.windows?.length) {
    return `
      <div class="card" style="margin-bottom:0;">
        <div class="card-hdr">
          <div class="card-title">${t.quotaTitle}</div>
          <span class="badge muted">${esc(quota.mode)}</span>
        </div>
        <div class="muted">${esc(quota.reason || "Unavailable")}</div>
      </div>`;
  }

  const primary = quota.windows[0];
  const secondary = quota.windows.slice(1);
  const countdown = fmtResetCountdown(primary.resets_at, lang);
  const byModel = Object.entries(snapshot?.summary?.by_model || {}).sort((a, b) => b[1] - a[1]);

  return `
    <div class="card" style="margin-bottom:0;display:flex;flex-direction:column;justify-content:space-between;gap:8px;">
      <div class="card-hdr" style="margin-bottom:0;">
        <div class="card-title">${t.quotaTitle}</div>
        <div class="actions">
          ${quota.plan_type ? `<span class="badge ok">${t.plan}: ${esc(quota.plan_type)}</span>` : ""}
          ${quota.reset_credits_available ? `<span class="badge muted">${t.resetCredits}: ${quota.reset_credits_available}</span>` : ""}
        </div>
      </div>

      <div>
        <div style="display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:4px 10px;margin-bottom:7px;">
          <div>
            <span class="quota-big">${primary.remaining_percent}%</span>
            <span class="muted" style="font-size:12px;margin-left:4px;">${t.remaining} · ${esc(primary.label)}</span>
          </div>
          <span class="muted num" style="font-size:11.5px;">${primary.used_percent}% ${t.used}${countdown ? ` · ${esc(countdown)}` : ""}</span>
        </div>
        <div class="bar-track">
          <div class="bar-fill ${barTone(primary.used_percent)}" style="width:${primary.used_percent}%;"></div>
        </div>
      </div>

      ${secondary
        .map((w) => {
          const cd = fmtResetCountdown(w.resets_at, lang);
          return `
            <div>
              <div style="display:flex;justify-content:space-between;font-size:11.5px;margin-bottom:4px;">
                <strong>${esc(w.label)}</strong>
                <span class="num"><strong>${w.remaining_percent}%</strong> ${t.remaining}${cd ? ` · ${esc(cd)}` : ""}</span>
              </div>
              <div class="bar-track slim">
                <div class="bar-fill ${barTone(w.used_percent)}" style="width:${w.used_percent}%;"></div>
              </div>
            </div>`;
        })
        .join("")}

      ${
        byModel.length > 0
          ? `<div class="quota-foot">
               ${byModel
                 .slice(0, 4)
                 .map(([m, cnt]) => `<span class="c-chip model">${esc(m)} × ${cnt}</span>`)
                 .join("")}
             </div>`
          : ""
      }
    </div>
  `;
}

function matchesFilter(r: CallRecord): boolean {
  if (filterTab === "all") return true;
  if (filterTab === "issue") return !r.ok || isTimedOutCall(r);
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
  const s = snapshot?.summary;
  const cf = snapshot?.cache_footprint;
  const cfg = snapshot?.config;
  const active = snapshot?.active_calls || [];
  const recent = snapshot?.recent_calls || [];
  const filtered = recent.filter(matchesFilter);

  const totalCalls = s?.total_calls || 0;
  const succRate = totalCalls > 0 ? `${Math.round(((s?.succeeded || 0) / totalCalls) * 100)}%` : "—";
  const inTok = s?.total_input_tokens || 0;
  const outTok = s?.total_output_tokens || 0;
  const cacheRate = inTok > 0 ? `${Math.round(((s?.total_cached_input_tokens || 0) / inTok) * 100)}%` : "—";

  root.innerHTML = `
    <div class="wrap">
      <div class="topbar">
        <div class="brand">
          <span class="brand-mark">CB</span>
          <span class="title">${t.title}</span>
          ${active.length ? `<span class="badge running"><span class="dot"></span>${active.length} ${t.running}</span>` : ""}
        </div>
        <div class="actions">
          <button class="btn" id="btn-lang">${lang === "zh" ? "EN" : "中文"}</button>
          <button class="btn" id="btn-refresh" ${busy ? "disabled" : ""}>${t.refresh}</button>
          <button class="btn danger" id="btn-clear" ${busy ? "disabled" : ""}>${t.clear}</button>
        </div>
      </div>

      <div class="hero-split">
        ${renderQuotaCard()}
        <div class="kpi-grid">
          <div class="stat-box">
            <div class="stat-lbl">${t.totalCalls}</div>
            <div class="stat-val">${totalCalls}</div>
            <div class="stat-sub">${t.successRate}: ${succRate}</div>
          </div>
          <div class="stat-box">
            <div class="stat-lbl">${t.tokens}</div>
            <div class="stat-val">${fmtTokens(inTok + outTok)}</div>
            <div class="stat-sub">${t.cacheHit}: ${cacheRate}</div>
          </div>
          <div class="stat-box">
            <div class="stat-lbl">${t.workload}</div>
            <div class="stat-val">${s?.total_files_changed || 0} <span class="muted" style="font-size:12px;font-weight:500;">${t.filesLbl}</span></div>
            <div class="stat-sub">${t.cmdsLbl}: ${s?.total_commands || 0}</div>
          </div>
          <div class="stat-box">
            <div class="stat-lbl">${t.codexCache}</div>
            <div class="stat-val">${fmtBytes(cf?.total_bytes)}</div>
            <div class="stat-sub">${t.sessionsLbl} ${fmtBytes(cf?.sessions.bytes)} · ${t.sqliteLbl} ${fmtBytes(cf?.sqlite?.bytes)} · ${t.imagesLbl} ${fmtBytes(cf?.generated_images.bytes)}</div>
          </div>
        </div>
      </div>

      ${
        active.length > 0
          ? `<div class="section-hdr"><span>${t.activeTitle}</span><span>${active.length}</span></div>
             ${active
               .map((c) => renderRunCard(c, true, liveElapsed(c.elapsed_sec), openTraces.has(c.call_id), lang))
               .join("")}`
          : ""
      }

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">${t.historyTitle}</div>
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
                  `<button class="tab-btn ${filterTab === key ? "active" : ""}" data-filter="${key}">${label}</button>`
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
                           const isOpen = selectedCallId === r.call_id;
                           const wd = deriveWorkdirName(r);
                           const dt = fmtDateTime(r.finished_at || r.started_at, lang);
                           const fcnt = (r.changed_files || []).length;
                           return `
                             <tr class="data-row ${isOpen ? "selected" : ""}" data-select-call="${esc(r.call_id)}">
                               <td><span class="c-chip time">${esc(dt)}</span></td>
                               <td>
                                 <div class="card-title-group">
                                   <span class="row-chev">${isOpen ? "▾" : "▸"}</span>
                                   <strong>${esc(r.alias || r.call_id)}</strong>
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
                                 ? `<tr class="detail-row"><td colspan="5"><div class="detail-panel">${renderRunDetailBody(r, false, openTraces.has(r.call_id), lang)}</div></td></tr>`
                                 : ""
                             }`;
                         })
                         .join("")}
                     </tbody>
                   </table>
                 </div>`
        }
      </div>

      ${
        cfg
          ? `<div class="card" style="padding:11px 14px;">
               <div class="card-hdr" style="margin-bottom:7px;">
                 <div class="card-title" style="font-size:12px;">${t.configTitle}</div>
                 <span class="badge ${cfg.ephemeral ? "warn" : "ok"}">${cfg.ephemeral ? t.sessionEphemeral : t.sessionResumable}</span>
               </div>
               <div class="files">
                 <span class="c-chip model">exec: ${esc(cfg.model)} · ${esc(cfg.effort)}</span>
                 ${cfg.review_model ? `<span class="c-chip model">review: ${esc(cfg.review_model)} · ${esc(cfg.review_effort || cfg.effort)}</span>` : ""}
                 <span class="c-chip dir">sandbox=${esc(cfg.sandbox)}</span>
                 <span class="c-chip time">idle_timeout=${esc(cfg.idle_timeout ?? 600)}s · max_rounds=${esc(cfg.max_review_rounds ?? 2)}</span>
               </div>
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
  document.getElementById("btn-clear")?.addEventListener("click", () => {
    void clearHistory();
  });
  root.querySelectorAll<HTMLButtonElement>("[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      filterTab = (btn.dataset.filter as typeof filterTab) || "all";
      render();
    });
  });
  root.querySelectorAll<HTMLTableRowElement>("[data-select-call]").forEach((row) => {
    row.addEventListener("click", () => {
      const id = row.dataset.selectCall || "";
      selectedCallId = selectedCallId === id ? null : id;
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
      render();
    });
  });
}

async function refreshAll(forceQuota: boolean): Promise<void> {
  if (busy) return;
  busy = true;
  render();
  try {
    const [snapRes, quotaRes] = await Promise.all([
      app.callServerTool({ name: "codex_bridge_app_snapshot", arguments: { limit: 40 } }),
      app.callServerTool({ name: "codex_bridge_app_quota", arguments: { force: forceQuota } }),
    ]);
    if (snapRes?.structuredContent) {
      snapshot = snapRes.structuredContent as unknown as Snapshot;
      snapshotSyncedAt = Date.now();
    }
    if (quotaRes?.structuredContent) quota = quotaRes.structuredContent as unknown as QuotaPayload;
  } catch {
    // Keep existing data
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
    selectedCallId = null;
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
}

void boot();
