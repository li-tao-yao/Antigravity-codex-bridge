import { App, applyDocumentTheme, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";
import {
  Lang,
  QuotaPayload,
  Snapshot,
  applyThemeFromContext,
  detectInitialLang,
  esc,
  fmtBytes,
  fmtDuration,
  fmtPhaseLabel,
  fmtResetCountdown,
  fmtShortTime,
  fmtTokens,
} from "./shared";

const app = new App({ name: "Codex Monitor", version: "2.1.0" }, {});
let lang: Lang = "zh";
let snapshot: Snapshot | null = null;
let quota: QuotaPayload | null = null;
let busy = false;

const TEXT = {
  zh: {
    title: "Codex Monitor · 配额与调用看板",
    refresh: "刷新配额与统计",
    clear: "清空历史记录",
    quotaTitle: "官方订阅额度",
    quotaLoading: "正在读取官方配额...",
    plan: "订阅档位",
    resetCredits: "可用重置次数",
    remaining: "剩余",
    used: "已用",
    totalCalls: "累计调用",
    successRate: "成功率",
    tokens: "累计 Token",
    cacheHit: "输入缓存命中",
    codexCache: "Codex 本地缓存",
    sessionsLbl: "会话",
    sqliteLbl: "数据库",
    imagesLbl: "生图",
    activeTitle: "当前运行中",
    historyTitle: "最近调用记录",
    emptyHistory: "暂无调用记录。使用 /codex-bridge 执行任务后会自动出现在这里。",
    colTime: "时间",
    colAlias: "任务 / 阶段",
    colModel: "模型 / 强度",
    colDur: "耗时",
    colFiles: "变更文件",
    colStatus: "状态",
    ok: "成功",
    fail: "失败",
    running: "运行中",
    configTitle: "本机生效配置",
    sessionResumable: "可续聊",
    sessionEphemeral: "单次不留存",
  },
  en: {
    title: "Codex Monitor · Quota & Telemetry",
    refresh: "Refresh",
    clear: "Clear History",
    quotaTitle: "Official Subscription Quota",
    quotaLoading: "Loading official quota...",
    plan: "Plan",
    resetCredits: "Reset credits",
    remaining: "remaining",
    used: "used",
    totalCalls: "Total Calls",
    successRate: "Success Rate",
    tokens: "Total Tokens",
    cacheHit: "Input Cache Hit",
    codexCache: "Codex Local Cache",
    sessionsLbl: "sessions",
    sqliteLbl: "sqlite",
    imagesLbl: "images",
    activeTitle: "Active Tasks",
    historyTitle: "Recent Runs",
    emptyHistory: "No recorded runs yet. Tasks launched via /codex-bridge will appear here.",
    colTime: "Time",
    colAlias: "Task / Phase",
    colModel: "Model / Effort",
    colDur: "Duration",
    colFiles: "Files",
    colStatus: "Status",
    ok: "OK",
    fail: "Failed",
    running: "Running",
    configTitle: "Effective Local Config",
    sessionResumable: "Resumable",
    sessionEphemeral: "Ephemeral",
  },
};

function barTone(usedPercent: number): string {
  if (usedPercent >= 90) return "err";
  if (usedPercent >= 70) return "warn";
  return "ok";
}

function renderQuotaSection(): string {
  const t = TEXT[lang];
  if (!quota) {
    return `<div class="card"><div class="card-title">${t.quotaTitle}</div><div class="muted" style="margin-top:6px;">${t.quotaLoading}</div></div>`;
  }
  if (!quota.available) {
    return `
      <div class="card">
        <div class="card-hdr">
          <div class="card-title">${t.quotaTitle}</div>
          <span class="badge muted">${esc(quota.mode)}</span>
        </div>
        <div class="muted">${esc(quota.reason || "Unavailable")}</div>
      </div>`;
  }

  const bars = (quota.windows || [])
    .map((w) => {
      const countdown = fmtResetCountdown(w.resets_at, lang);
      return `
        <div style="margin-top:10px;">
          <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px;font-size:12px;">
            <strong>${esc(w.label)}</strong>
            <span><strong>${w.remaining_percent}%</strong> ${t.remaining} (${w.used_percent}% ${t.used}${countdown ? ` · ${esc(countdown)}` : ""})</span>
          </div>
          <div class="bar-track">
            <div class="bar-fill ${barTone(w.used_percent)}" style="width:${w.used_percent}%;"></div>
          </div>
        </div>
      `;
    })
    .join("");

  return `
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">${t.quotaTitle}</div>
        <div class="actions">
          ${quota.plan_type ? `<span class="badge ok">${t.plan}: ${esc(quota.plan_type)}</span>` : ""}
          ${
            quota.reset_credits_available
              ? `<span class="badge muted">${t.resetCredits}: ${quota.reset_credits_available}</span>`
              : ""
          }
        </div>
      </div>
      ${bars}
    </div>
  `;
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

  const totalCalls = s?.total_calls || 0;
  const succRate = totalCalls > 0 ? `${Math.round(((s?.succeeded || 0) / totalCalls) * 100)}%` : "—";
  const inTok = s?.total_input_tokens || 0;
  const outTok = s?.total_output_tokens || 0;
  const cacheRate = inTok > 0 ? `${Math.round(((s?.total_cached_input_tokens || 0) / inTok) * 100)}%` : "—";

  root.innerHTML = `
    <div class="wrap">
      <div class="topbar">
        <div class="title">${t.title}</div>
        <div class="actions">
          <button class="btn" id="btn-lang">${lang === "zh" ? "EN" : "中文"}</button>
          <button class="btn" id="btn-refresh" ${busy ? "disabled" : ""}>${t.refresh}</button>
          <button class="btn danger" id="btn-clear" ${busy ? "disabled" : ""}>${t.clear}</button>
        </div>
      </div>

      ${renderQuotaSection()}

      <div class="grid">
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
          <div class="stat-lbl">${t.codexCache}</div>
          <div class="stat-val">${fmtBytes(cf?.total_bytes)}</div>
          <div class="stat-sub">${t.sessionsLbl}: ${fmtBytes(cf?.sessions.bytes)} · ${t.sqliteLbl}: ${fmtBytes(cf?.sqlite?.bytes)} · ${t.imagesLbl}: ${fmtBytes(cf?.generated_images.bytes)}</div>
        </div>
      </div>

      ${
        active.length > 0
          ? `<div class="card">
               <div class="card-hdr">
                 <div class="card-title">${t.activeTitle}</div>
                 <span class="badge running"><span class="dot"></span>${active.length} ${t.running}</span>
               </div>
               ${active
                 .map(
                   (c) => `
                   <div style="padding:6px 0;border-top:1px dashed var(--border);">
                     <div style="display:flex;justify-content:space-between;font-size:12px;">
                       <span><strong>${esc(c.alias || c.call_id)}</strong> <span class="badge muted" style="margin-left:4px;">${esc(fmtPhaseLabel(c.phase, c.mode, c.revision_round, lang))}</span></span>
                       <span class="mono muted">${esc(c.model)} / ${esc(c.effort)} · ${fmtDuration(c.elapsed_sec)}</span>
                     </div>
                     <div class="muted" style="font-size:12px;margin:4px 0;">${esc(c.current_step || "")}</div>
                     <div class="bar-track"><div class="bar-fill indeterminate"></div></div>
                   </div>`
                 )
                 .join("")}
             </div>`
          : ""
      }

      <div class="card">
        <div class="card-hdr">
          <div class="card-title">${t.historyTitle}</div>
          <span class="muted" style="font-size:11.5px;">${recent.length}</span>
        </div>
        ${
          recent.length === 0
            ? `<div class="empty">${t.emptyHistory}</div>`
            : `<div class="table-wrap">
                 <table>
                   <thead>
                     <tr>
                       <th>${t.colTime}</th>
                       <th>${t.colAlias}</th>
                       <th>${t.colModel}</th>
                       <th>${t.colDur}</th>
                       <th>${t.colFiles}</th>
                       <th>${t.colStatus}</th>
                     </tr>
                   </thead>
                   <tbody>
                     ${recent
                       .map(
                         (r) => `
                         <tr>
                           <td class="mono muted">${esc(fmtShortTime(r.finished_at || r.started_at))}</td>
                           <td><strong>${esc(r.alias || r.call_id)}</strong> <span class="badge muted" style="margin-left:4px;">${esc(fmtPhaseLabel(r.phase, r.mode, r.revision_round, lang))}</span></td>
                           <td class="mono">${esc(r.model)} / ${esc(r.effort)}</td>
                           <td class="mono">${fmtDuration(r.duration_sec)}</td>
                           <td class="mono">${(r.changed_files || []).length}</td>
                           <td><span class="badge ${r.ok ? "ok" : "err"}">${r.ok ? t.ok : t.fail}</span></td>
                         </tr>`
                       )
                       .join("")}
                   </tbody>
                 </table>
               </div>`
        }
      </div>

      ${
        cfg
          ? `<div class="card">
               <div class="card-title" style="margin-bottom:6px;">${t.configTitle}</div>
               <div class="meta-row" style="margin-bottom:0;">
                 <span class="mono">exec=${esc(cfg.model)}/${esc(cfg.effort)}</span>
                 ${cfg.review_model ? `<span class="mono">review=${esc(cfg.review_model)}/${esc(cfg.review_effort || cfg.effort)}</span>` : ""}
                 <span class="mono">max_rounds=${esc(cfg.max_review_rounds ?? 2)}</span>
                 <span class="mono">sandbox=${esc(cfg.sandbox)}</span>
                 <span>${cfg.ephemeral ? t.sessionEphemeral : t.sessionResumable}</span>
                 <span class="mono">prune_images=${String(cfg.prune_generated_images)}</span>
                 <span class="mono">auth=${esc(cfg.auth_guard)}</span>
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
    if (snapRes?.structuredContent) snapshot = snapRes.structuredContent as unknown as Snapshot;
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
    const snapRes = await app.callServerTool({ name: "codex_bridge_app_snapshot", arguments: { limit: 40 } });
    if (snapRes?.structuredContent) snapshot = snapRes.structuredContent as unknown as Snapshot;
  } finally {
    busy = false;
    render();
  }
}

app.ontoolresult = (result) => {
  const sc = result?.structuredContent as { snapshot?: Snapshot; quota?: QuotaPayload } | undefined;
  if (sc?.snapshot) snapshot = sc.snapshot;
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
