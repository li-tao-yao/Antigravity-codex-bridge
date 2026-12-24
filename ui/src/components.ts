import { renderStudio } from "./studio";
import {
  CallRecord,
  FileChange,
  Lang,
  PauseKind,
  QuotaPayload,
  Route,
  Snapshot,
  TeamStage,
  WorkflowSummary,
  barTone,
  callTitle,
  deriveMetrics,
  deriveWorkdirName,
  esc,
  fmtActivityLabel,
  fmtDateTime,
  fmtDuration,
  fmtPhaseLabel,
  fmtResetCountdown,
  fmtShortTime,
  fmtTokens,
  humanizeSteps,
  isTimedOutCall,
  normalizePhase,
  permissionLabel,
} from "./shared";

const ICO_MODEL = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="8" height="8" rx="1.5"/><path d="M6.5 1.5v2.5M9.5 1.5v2.5M6.5 12v2.5M9.5 12v2.5M1.5 6.5h2.5M1.5 9.5h2.5M12 6.5h2.5M12 9.5h2.5"/></svg>`;
const ICO_DIR = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M2 4.5A1.5 1.5 0 0 1 3.5 3h3l1.4 1.6h4.6A1.5 1.5 0 0 1 14 6.1v5.4A1.5 1.5 0 0 1 12.5 13h-9A1.5 1.5 0 0 1 2 11.5z"/></svg>`;
const ICO_TIME = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="8" r="6"/><path d="M8 4.8V8l2.2 1.4"/></svg>`;

const L = {
  zh: {
    done: "已完成",
    failed: "失败",
    timedOut: "超时",
    verified: "已验证",
    unverified: "未验证",
    reviewOk: "审查通过",
    reviewChanges: "需修改",
    blocking: "阻断",
    advisory: "建议",
    lblModel: "执行模型",
    lblDir: "工作目录",
    lblTime: "记录时间",
    liveNow: "当前进展",
    liveAction: "正在执行",
    timeoutTitle: "运行超时中止",
    timeoutIdle: "Codex 长时间无响应被看门狗中止",
    timeoutWall: "触发单轮超时上限而中止",
    timeoutSaved: (n: number) => `已有 ${n} 个产物文件写入工作区，可直接检查或续聊收尾。`,
    timeoutNoFile: "尚未生成最终报告，可通过续聊继续或拆分任务重跑。",
    errTitle: "执行遇到异常",
    filesTitle: "产出与改动文件",
    fileAdd: "新增",
    fileMod: "修改",
    fileDel: "删除",
    resumable: "可续聊",
    ephemeral: "单次",
    statThought: "思考",
    statOps: "步骤",
    statFiles: "文件",
    tokens: "Token",
    showTrace: "查看过程明细",
    hideTrace: "收起过程明细",
    quotaLoading: "额度读取中…",
    remaining: "剩余",
  },
  en: {
    done: "Done",
    failed: "Failed",
    timedOut: "Timed out",
    verified: "Verified",
    unverified: "Unverified",
    reviewOk: "Approved",
    reviewChanges: "Changes",
    blocking: "blocking",
    advisory: "advisory",
    lblModel: "Model",
    lblDir: "Workspace",
    lblTime: "Timestamp",
    liveNow: "Live Progress",
    liveAction: "Action",
    timeoutTitle: "Execution timed out",
    timeoutIdle: "Stopped by idle watchdog after no response",
    timeoutWall: "Stopped at wall-clock timeout limit",
    timeoutSaved: (n: number) => `${n} file(s) already saved to workspace; you can inspect them or resume.`,
    timeoutNoFile: "Stopped before returning final report; resume to finish or split into smaller runs.",
    errTitle: "Execution issue",
    filesTitle: "Output Files",
    fileAdd: "Add",
    fileMod: "Mod",
    fileDel: "Del",
    resumable: "Resumable",
    ephemeral: "One-off",
    statThought: "Thoughts",
    statOps: "Steps",
    statFiles: "Files",
    tokens: "Tokens",
    showTrace: "Process details",
    hideTrace: "Hide details",
    quotaLoading: "Loading quota…",
    remaining: "left",
  },
};

const drawings = {
  chip: '<rect x="5" y="5" width="14" height="14" rx="3"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3M9 9h6v6H9z"/>',
  shield: '<path d="m12 3 8 3v5c0 5-4 8-8 10-4-2-8-5-8-10V6z"/>',
  preview: '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  warning: '<path d="m10.3 4-8 14a2 2 0 0 0 1.7 3h16a2 2 0 0 0 1.7-3l-8-14a2 2 0 0 0-3.4 0ZM12 9v5m0 3v.1"/>',
  restore: '<path d="M3 4v6h6M3 10a9 9 0 1 1 2 8m7-11v5l3 2"/>',
  bridge: '<path d="M2 17c4 0 4-10 10-10s6 10 10 10M2 12c5 0 5 7 10 7s5-7 10-7M3 5h2m14 0h2"/>',
  folder: '<path d="M3 7.5V6a2 2 0 0 1 2-2h4l2.5 3H19a2 2 0 0 1 2 2v8a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V7.5ZM3 10h18"/>',
  refresh: '<path d="M20 10a8 8 0 1 0-1.2 6.5M20 4v6h-6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  dot: '<circle cx="12" cy="12" r="4" fill="currentColor" stroke="none"/>',
  stop: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9v6m5-6v6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.1"/>',
  done: '<circle cx="12" cy="12" r="9"/><path d="m7.5 12 3 3 6-6"/>',
  play: '<path d="M4 4v16m5-9v2m5-7v12m5-9v6"/>',
  inspect: '<circle cx="10.5" cy="10.5" r="7"/><path d="m15.5 15.5 5 5m-13-10 2 2 4-4"/>',
  layers: '<path d="m12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5"/>',
  file: '<path d="M6 3h8l5 5v13H5V3Zm7 0v6h6M9 13h6m-6 4h4"/>',
  usage: '<path d="M3 16a9 9 0 1 1 18 0M12 14l4-6M7 19h10"/><circle cx="12" cy="14" r="1.6"/>',
  chevron: '<path d="m7 10 5 5 5-5"/>',
  pen: '<path d="m4 16 12-12a2.8 2.8 0 0 1 4 4L8 20l-5 1Zm10-10 4 4M13 20h7"/>',
  settings: '<path d="M4 8h4m4 0h8m-16 8h9m4 0h3"/><circle cx="10" cy="8" r="2.2"/><circle cx="15" cy="16" r="2.2"/>',
  bin: '<path d="M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15m-8 4v7m4-7v7"/>',
  swap: '<path d="M2 8h18l-4-4M22 16H4l4 4"/>',
};
export function icon(key: keyof typeof drawings) {
  return `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">${drawings[key]}</svg>`;
}

// Two bundles of curves meet at a shared join. They illustrate the two roles,
// independent of task metrics. Geometry is computed once for the offline view.
const currents = (() => {
  const lines = Array.from({length: 24}, (_, i) => {
    const u = i / 23;
    return `<path d="M0 ${133 - u*38} C90 ${210-u*130},124 ${-32+u*176},212 79 S342 ${188-u*228},430 ${45+u*46}" stroke="url(#tide)" stroke-width="${i%6===0?1.35:.7}"/>`;
  }).join("");
  return `<svg class="current-art" aria-hidden="true" viewBox="0 0 420 165" fill="none" preserveAspectRatio="xMidYMid slice">
    <defs><linearGradient id="tide"><stop stop-color="#4acfba" stop-opacity="0"/><stop offset=".37" stop-color="#68eedb" stop-opacity=".48"/><stop offset=".75" stop-color="#aeffce" stop-opacity=".85"/><stop offset="1" stop-color="#62dbdf" stop-opacity=".4"/></linearGradient></defs>
    ${lines}<g stroke="#b8fbe6" stroke-width=".75"><circle cx="212" cy="79" r="13" opacity=".5"/><circle cx="212" cy="79" r="25" opacity=".22"/><circle cx="212" cy="79" r="5" fill="#c1fcee" stroke-width="2.5" stroke="#29867d"/></g>
    <circle cx="325" cy="31" r="2.5" fill="#f3e8b1"/><circle cx="380" cy="116" r="2" fill="#dcf9ed"/>
  </svg>`;
})();

export function topbar(lang: Lang, wide: boolean, busy: boolean): string {
  const zh = lang === "zh";
  const update = zh ? "刷新数据" : "Refresh";
  return `<header class="topbar"><div class="brand"><span class="mark">${icon("bridge")}</span>
      <span>Antigravity-codex-bridge</span><i></i><span class="product-area">${wide ? (zh ? "协作看板" : "Monitor") : (zh ? "状态" : "Status")}</span>
    </div>
    <div class="actions">
      <button class="btn" id="btn-lang" aria-label="${zh ? "Switch to English" : "切换到中文"}">${zh ? "EN" : "中文"}</button>
      <button class="btn reload" id="btn-refresh" title="${update}" aria-label="${update}" ${busy ? "disabled" : ""}>${icon("refresh")}</button>
    </div></header>`;
}

export function emptyBanner(lang: Lang, loading: boolean, offline: boolean): string {
  const zh = lang === "zh";
  return `<section class="flow-mast blank">${currents}
    <div class="mast-line">${icon("bridge")} Antigravity-codex-bridge</div>
    <h2>${offline ? (zh ? "暂时无法读取协作状态" : "Cannot read workflow status") : loading ? (zh ? "正在同步任务" : "Syncing tasks") : (zh ? "等待新任务" : "Ready for a task")}</h2>
    <p>${offline ? (zh ? "请检查 MCP 服务后刷新" : "Check the MCP server and refresh") : (zh ? "使用 /antigravity-codex-bridge 开始协作" : "Start with /antigravity-codex-bridge")}</p></section>`;
}

export function renderQuotaRibbon(quota: QuotaPayload | null, lang: Lang): string {
  const t = L[lang], zh = lang === "zh";
  if (!quota) return `<div class="quota loading">${icon("usage")} ${t.quotaLoading}</div>`;
  if (!quota.available || !quota.windows?.length) {
    const state = quota.reason_code;
    const hint = state === "auth" ? (zh ? "请核对 Codex 登录状态" : "Check Codex sign-in")
      : state === "api_key" ? (zh ? "当前计费方式无订阅窗口" : "No subscription window for this billing mode")
      : (zh ? "查询暂未成功，稍后自动重试。协作可继续。" : "Refresh pending. Tasks can continue.");
    return `<div class="quota loading">${icon("info")} ${zh ? "订阅额度" : "Plan limits"} · ${hint}</div>`;
  }
  const credits = quota.reset_credits_available;
  return `<section class="quota">
    <div class="quota-caption"><strong>${icon("usage")} ${zh ? "订阅额度" : "Plan limits"}</strong>
    ${quota.plan_type ? `<span class="plan">${esc(quota.plan_type)}</span>` : ""}
    ${credits != null ? `<span class="resets">${zh ? "可重置 " + esc(credits) + " 次" : esc(credits) + " resets"}</span>` : ""}</div>
    ${quota.stale ? `<small class="quota-delay">${zh ? "上次成功读取 · 暂未更新" : "Last reading · Offline"} ${esc(quota.fetched_at_local ? fmtDateTime(quota.fetched_at_local,lang) : "")}</small>` : ""}
    <div class="windows">${quota.windows.map(w => {
      const left = Math.max(0, Math.min(100, Number(w.remaining_percent ?? (100-w.used_percent)) || 0));
      const label = zh && w.label === "Weekly (7d)" ? "每周" : esc(w.label);
      return `<div class="window ${barTone(100-left)}">
        <div class="gauge" style="--left:${left}%"><span>${left}%</span></div>
        <div class="window-body">
          <div class="window-meta"><strong>${quota.windows.length === 1 ? (zh ? `${label}额度剩余` : `${label} remaining`) : `${label} · ${t.remaining} ${left}%`}</strong><span>${esc(fmtResetCountdown(w.resets_at,lang))}</span></div>
          <div class="bar-track" role="meter" aria-label="${label} ${t.remaining}" aria-valuenow="${left}" aria-valuemin="0" aria-valuemax="100"><div class="bar-fill" style="width:${left}%"></div></div>
        </div>
      </div>`;
    }).join("")}</div></section>`;
}

function sandboxLabel(sandbox: string | undefined, lang: Lang): string {
  const zh = lang === "zh";
  if (sandbox === "read-only") return zh ? "只读" : "Read only";
  if (sandbox === "workspace-write") return zh ? "可写" : "Writable";
  if (sandbox === "danger-full-access") return zh ? "完全访问" : "Full access";
  return sandbox || "";
}

function routeLabel(route: Route, lang: Lang): string {
  const names = lang === "zh"
    ? { build: "技术实施", write: "严谨写作", direct: "直接处理" }
    : { build: "Build", write: "Writing", direct: "Direct" };
  return names[route] || route;
}

function pauseTitle(kind: PauseKind | undefined, lang: Lang): string {
  const labels = lang === "zh"
    ? { privacy: "内容检查暂停", limit: "已达上限，待裁决", interrupted: "运行中断", manual: "手动暂停" }
    : { privacy: "Content check paused", limit: "Limit reached · Decision needed", interrupted: "Interrupted", manual: "Paused manually" };
  return kind && labels[kind] || (lang === "zh" ? "已暂停" : "Paused");
}

function choice(key: string, reason: string | null | undefined, lang: Lang): string {
  return reason ? `<details class="choice-note" data-key="${esc(key)}">
    <summary>${lang === "zh" ? "Gemini 的选型依据" : "Gemini’s model choice"} ${icon("chevron")}</summary>
    <p>${esc(reason)}</p></details>` : "";
}

function accepted(task: WorkflowSummary): boolean {
  return task.stage === "complete" && task.route !== "direct" && task.dual_approved === true
    && !task.running && !task.limit_reached && !task.problem && !task.problem_zh && !task.blocking_count;
}

export function renderTopStatus(task: WorkflowSummary | undefined, active: number, lang: Lang): string {
  const zh = lang === "zh";
  const waiting: Partial<Record<TeamStage, string>> = zh
    ? { start: "待评估", agree: "待合并方案", work: "待实施", verify: "待 Gemini 复测", audit: "待验收", finish: "待 Gemini 验收" }
    : { start: "Assessing", agree: "Plan pending", work: "Ready to build", verify: "Gemini retest", audit: "Check pending", finish: "Gemini review" };
  const busy = active > 0 || task?.running;
  const pending = task?.budget_version === 5 ? (task.stage === "decide" ? (zh?"等待 Gemini":"Gemini to decide") : null) : task?.stage === "paused" ? pauseTitle(task.pause_kind || (task.limit_reached ? "limit" : undefined), lang)
    : task?.stage === "complete" && !accepted(task) ? (zh ? "双审未确认" : "Approval unconfirmed") : task && waiting[task.stage];
  const label = busy ? `${active ? active + " " : ""}${zh ? "运行中" : "Active"}` : pending || (zh ? "空闲" : "Idle");
  const tone = busy ? "running" : task?.stage === "paused" ? "warn" : pending ? "violet" : "muted";
  return `<span class="badge ${tone}" role="status"><span class="dot"></span>${esc(label)}</span>`;
}

function renderSteps(task: WorkflowSummary, lang: Lang): string {
  const zh = lang === "zh";
  const direct = task.route === "direct";
  const writing = task.route === "write";
  const labels = zh
    ? ["独立评估", "方案核准", direct ? "直接处理" : writing ? "主笔" : "技术实施", "成果复核", "双方验收"]
    : ["Assess", "Plan", direct ? "Direct" : writing ? "Draft" : "Build", "Review", "Accept"];
  const paused = task.stage === "paused";
  const phase = paused ? task.paused_phase || (task.audits ? "audit" : "plan")
    : task.running && task.running_phase ? task.running_phase : task.stage;
  const position: Record<string, number> = {
    consult: 0, start: 0, plan: 1, agree: 1, repair: 1, work: 2, verify: 3, audit: 3, finish: 4, complete: 4, direct: 2,
  };
  const current = writing && phase === "audit" && !task.running && !paused ? 2 : position[phase] ?? 0;
  return `<ol class="flow-steps" aria-label="${zh ? "协作进度" : "Workflow progress"}">
    ${labels.map((label, i) => {
      const state = direct ? (i === 2 ? "current" : "skipped")
        : accepted(task) || i < current ? "done" : i > current ? "pending"
        : paused || phase === "complete" || phase === "verify" ? "paused" : "current";
      const symbol = state === "done" ? "✓" : state === "paused" ? "!" : state === "skipped" ? "–" : i + 1;
      return `<li data-progress-step="${state}" ${i === current && !accepted(task) ? 'aria-current="step"' : ""}>
        <span>${symbol}</span>${label}</li>`;
    }).join("")}
  </ol>`;
}

export function renderTaskSwitcher(tasks: WorkflowSummary[], pinned: string, lang: Lang): string {
  if (tasks.length < 2 && !pinned) return "";
  const zh = lang === "zh";
  const title = zh ? "切换任务" : "Switch task";
  const rows = tasks.map(t => {
    const label = [t.budget_version===5?t.goal.slice(0,28):"", isHistory(t) ? (zh ? "历史" : "Past") : "", t.workdir_name, fmtDateTime(t.updated_at, lang), "#" + t.task_id.slice(-4)].filter(Boolean).join(" · ");
    return `<option value="${esc(t.task_id)}" ${t.task_id === pinned ? "selected" : ""}>${t.running ? "● " : ""}${esc(label)}</option>`;
  }).join("");
  return `<div class="task-switch">
    <label for="task-picker">${icon("layers")}${title}</label>
    <select id="task-picker" aria-label="${title}">
      <option value="">${zh ? "自动跟随 · 全部会话" : "Auto · All conversations"} · ${tasks.length} ${zh ? "项" : "tasks"}</option>${rows}
    </select>
    ${pinned ? `<button class="btn" id="task-follow">${zh ? "恢复跟随" : "Follow latest"}</button>` : ""}
  </div>`;
}

function dispatchNotice(event: Snapshot["preflight"], lang: Lang): string {
  if (!event) return "";
  const zh = lang === "zh";
  const copy = {
    preparing: ["Gemini 正在准备", "正在整理目标和材料，还没有发给 GPT。", "Gemini is preparing", "Organizing the brief. Nothing has been sent to GPT yet."],
    waiting: ["还没收到派工确认", "Gemini 可能仍在本地处理。尚未收到新的派工状态，无需重复提交。", "Still awaiting confirmation", "Gemini may still be working locally. No new dispatch status yet. Do not resubmit."],
    checking: ["正在检查派工条件", "正在核对当前对话、模型和材料。", "Checking the brief", "Checking the conversation, model and materials."],
    user: ["用户原话需要核对", "当前或选中的历史消息含凭据或明确的本地限制。请核对相应消息。", "Check the user message", "Check the current or selected earlier message for credentials or sharing restrictions."],
    draft: ["派工材料需要核对", "请 Gemini 检查草稿、文件名和派工说明中的凭据或本地限制。", "Check the materials", "Ask Gemini to check the draft, filenames and instructions for restricted content."],
    workspace: ["当前工作区仅限本地", "请 Gemini 在本地处理，并说明哪些内容未交给 GPT。", "Local workspace", "Gemini should work locally and identify what GPT has not seen."],
    context: ["需要补充前文", "请 Gemini 补上对应的原话、审查结论或依据文件。", "Context needed", "Ask Gemini to include the relevant request, findings or source file."],
    request: ["派工请求未通过", "请 Gemini 核对任务状态、模型和提交内容，告知具体原因。", "Request not accepted", "Ask Gemini to check task state, model and request details."],
    catalog: ["模型目录暂不可用", "尚未核实可用型号。请 Gemini 重新读取目录，保留原任务和指定档位。", "Model catalog unavailable", "Ask Gemini to refresh the catalog. Keep the task and requested effort."],
    not_sent: ["本轮未调用 GPT", "Gemini 已结束本轮，没有提交协作任务。", "No GPT call", "Gemini finished without submitting a task."],
  };
  const code = event.code;
  if (!Object.prototype.hasOwnProperty.call(copy, code)) return "";
  const pending = code === "waiting" || code === "checking" || code === "preparing";
  const line = copy[code];
  const time = new Date(event.at * 1000).toLocaleTimeString(zh ? "zh-CN" : "en-GB", {hour12:false});
  const state = code === "waiting" ? "decide" : pending ? "running" : "held";
  return `<section class="studio dispatch" data-state="${state}" role="status" aria-live="polite">
    <header><div class="studio-status"><b>${icon(pending?"clock":"warning")}${pending?(zh?"派工准备中":"Preparing"):(zh?"未派工":"Not sent")}</b>
      <span class="studio-round">${zh?"最近请求":"Latest request"} · ${esc(time)}</span></div>
      <h2>${line[zh?0:2]}</h2><div class="studio-meta">${line[zh?1:3]}</div></header>
    ${pending?"":`<footer>${icon("info")}${zh?"这次请求未启动 GPT，未消耗协作轮次。":"No GPT call or round used for this request."}</footer>`}
  </section>`;
}

export function isHistory(task?: WorkflowSummary) {
  if (!task || task.running) return false;
  if (task.archived || task.stage === "cancelled" || task.stage === "direct") return true;
  if (task.stage !== "complete") return false;
  if (task.budget_version !== 5 || task.route === "direct" || !(Number(task.round) >= 1)) return true;
  const age = Date.now() - Date.parse(task.updated_at || "");
  return !(age >= 0 && age < 10 * 60 * 1000);
}

export function projectOverview(task: WorkflowSummary | undefined, lang: Lang, pinned: boolean, version?: number, preflight?: Snapshot['preflight']) {
  const detail = renderWorkflowOverview(task,lang,pinned);
  const notice = !pinned && dispatchNotice(preflight,lang);
  if (notice) return !detail ? notice : `<div class="studio-stack">${notice}${task?.running ? detail :
    `<details class="breakdown" data-key="prior-${esc(task?.task_id)}"><summary>${lang==="zh"?"查看上次任务":"Previous task"}${icon("chevron")}</summary>${detail}</details>`}</div>`;
  const zh = lang === "zh";
  if (task?.budget_version === 5 && isHistory(task) && !pinned) {
    const last = [task.workdir_name,fmtDateTime(task.updated_at,lang)].filter(Boolean).join(" · ");
    const outcome = task.stage === "cancelled" ? (zh?"已取消":"Cancelled") :
      task.route === "direct" ? (zh?"Gemini 直接处理":"Gemini only") :
      !task.round ? (zh?"GPT 未返回成果":"No GPT result") :
      task.outcome === "attention" ? (zh?"留有待核对项":"Has open items") :
      task.outcome === "delivered" ? (zh?"已交付":"Delivered") : (zh?"已结束":"Closed");
    return `<div class="studio-stack"><section class="studio" data-state="ready">
      <header><div class="studio-status"><b>${icon("bridge")}${zh?"协作已就绪":"Ready"}</b>
        <span class="studio-round">${zh?"全部会话":"All conversations"}</span></div>
        <h2>${zh?"暂无正在运行的 GPT 任务":"No GPT task running"}</h2>
        <div class="studio-meta">${zh?"Gemini 单独工作时，这里不会显示 GPT 进度。":"Gemini’s local work has no GPT progress to display."}</div>
      </header></section>
      <details class="breakdown" data-key="history-${esc(task.task_id)}">
        <summary>${zh?"上次任务":"Previous task"} · ${esc(last)} · ${outcome}${icon("chevron")}</summary>${detail}
      </details></div>`;
  }
  if (version !== 5 || pinned || task?.budget_version === 5 || task?.running) return detail;
  return `<div class="studio-stack"><section class="studio" data-state="ready">
    <header><div class="studio-status"><b>${icon("bridge")}${zh?"协作已就绪":"Ready"}</b><span class="studio-round">Bridge 6.0.1</span></div>
      <h2>${zh?"接下来想做什么？":"What are you making?"}</h2>
      <div class="studio-meta">${zh?"在对话中输入 /antigravity-codex-bridge，再说出想要的成果。":"Start with /antigravity-codex-bridge and describe the result."}</div>
    </header>
    <div class="studio-body">
      <div class="studio-modes">
        <section class="kept"><h3>${icon("pen")}${zh?"让 GPT 帮你把关":"Feedback"}<span>${zh?"严谨写作":"Writing"}</span></h3><p>${zh?"Gemini 先创作，GPT 提意见，Gemini 取舍定稿。":"Gemini drafts, GPT advises, Gemini decides."}</p></section>
        <section class="chosen"><h3>${icon("layers")}${zh?"让 GPT 动手实现":"Implementation"}<span>${zh?"技术实施":"Build"}</span></h3><p>${zh?"Gemini 定目标，GPT 设计、实现并自测，Gemini 验收交付。":"Gemini sets the goal. GPT designs, builds and tests. Gemini verifies the result."}</p></section>
      </div>
      <footer>${zh?"每次验看后决定是否继续，最多三轮。":"Decide after each result. Up to three exchanges."}</footer>
    </div></section>
    ${detail?`<details class="breakdown" data-key="legacy-${esc(task?.task_id)}"><summary>${zh?"查看旧版任务记录":"View earlier workflow"}${icon("chevron")}</summary>${detail}</details>`:""}</div>`;
}

export function renderWorkflowOverview(task: WorkflowSummary | undefined, lang: Lang, pinned = false): string {
  if (!task) return "";
  if (task.budget_version === 5) return renderStudio(task,lang,icon);
  const zh = lang === "zh";
  const direct = task.route === "direct";
  const paused = task.stage === "paused";
  const approved = accepted(task);
  const kind = task.pause_kind || (task.limit_reached ? "limit" : undefined);
  const problem = zh ? task.problem_zh || (kind === "privacy" ? "内容检查发现可能含有私密信息，本次未派发。" : task.problem) : task.problem;
  const issue = paused || !!problem || task.blocking_count > 0 || task.stage === "verify" || (task.stage === "complete" && !approved);
  const status = paused ? (kind === "limit" && task.paused_phase === "plan" ? (zh ? "方案待确认" : "Plan on hold") : pauseTitle(kind, lang))
    : direct ? (zh ? "Gemini 直接处理" : "Gemini only")
    : task.running ? (zh ? "运行中" : "Active")
    : approved ? (zh ? (task.route === "write" ? "文稿已双审通过" : "产物已双审通过") : "Deliverable approved")
    : task.stage === "complete" ? (zh ? "双审未确认" : "Approval unconfirmed")
    : task.repair_pending ? (zh ? "待核对返工方案" : "Repair plan pending")
    : task.stage === "verify" ? (zh ? "待 Gemini 复测" : "Gemini retest pending")
    : issue ? (zh ? "有待解决的问题" : "Needs attention")
    : task.stage === "finish" ? (zh ? "待 Gemini 验收" : "Gemini to accept")
    : task.stage === "audit" ? (zh ? "待提交成果复核" : "Review pending")
    : (zh ? "待推进" : "Pending");
  const tone = issue ? "warn" : approved ? "ok" : direct ? "muted" : task.running ? "running" : "violet";
  const outCount = task.outputs_count ?? task.outputs?.length;
  const models = task.models || {};
  const role = (label: string, model?: string | null, effort?: string | null) =>
    `<div>${icon(label.includes("复核") || label.includes("reviewer") ? "inspect" : "layers")}<span>${label}</span><strong>${esc(model || "—")} · ${esc(effort || "—")}</strong></div>`;
  const guidance: Partial<Record<TeamStage, string>> = {
    start: "Gemini 核对目标和边界，提交独立方案。",
    work: "由 GPT 旗舰按已核准的方案实施。",
    audit: "Gemini 逐项核对产物和复测结果，提交 GPT 复核。",
    finish: "Gemini 核对最终版本与复核意见，决定是否交付。",
  };
  const next = !task.running && !approved && !direct && task.stage !== "complete"
    ? (zh ? task.next_zh || (kind === "privacy" ? "请在本地核对材料，仅对可公开的内容恢复协作。" : guidance[task.stage] || task.next) : task.next) : "";
  const proof = [
    task.user_steps?.length ? (zh ? "用户原话 " : "User steps ") + task.user_steps.join(", ") : "",
    task.reads_count != null ? (zh ? "已读 " : "Reads ") + task.reads_count : "",
    task.check_step != null ? (zh ? "复测 #" : "Check #") + task.check_step : "",
  ].filter(Boolean);
  const finalReview = approved ? (zh ? "GPT 已通过 · Gemini 已验收" : "GPT approved · Gemini accepted")
    : task.stage === "finish" && !issue && !task.running ? (zh ? "GPT 已通过 · Gemini 待验收" : "GPT approved · Gemini pending")
    : (zh ? "Gemini 终审与定稿" : "Gemini reviews and delivers");
  const stateText = task.running ? (zh ? "运行中" : "Live") : status;
  const phase = task.running_phase || task.paused_phase || task.stage;
  const goal = esc(task.goal_detail || task.goal || task.workdir_name);
  const headline = `<h2 class="flow-goal">${goal}</h2>`;
  const heading = (task.goal || "").length > 36
    ? `<details class="goal-more" data-key="goal-${esc(task.task_id)}"><summary>${headline}
        <span class="goal-action"><span>${zh ? "展开目标" : "Full goal"}</span><span>${zh ? "收起目标" : "Collapse"}</span>${icon("chevron")}</span>
       </summary></details>` : headline;
  const blockers = kind === "privacy" ? [] : (task.blockers || []);
  const issues = blockers.length ? `<ol class="issues">${blockers.map(item=>`<li>${esc(item)}</li>`).join("")}</ol>
       ${task.blocking_count > blockers.length ? `<small>+${task.blocking_count-blockers.length} ${zh ? "项，详见复核记录" : "more in the review"}</small>` : ""}` : "";
  const fixes = kind === "privacy" ? [] : (task.fix_hints || []);
  const hints = fixes.length ? `<details class="fixes" data-key="fix-${esc(task.task_id)}"><summary>
        ${zh ? "查看修正建议" : "Suggested fixes"} ${icon("chevron")}</summary>
        <ul>${fixes.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>` : "";
  const hero = `<div class="flow-mast" data-state="${tone}">
      ${currents}
      <div class="mast-line">
        <span class="signal ${tone}" role="status">${icon(paused ? "stop" : approved ? "done" : task.running ? "play" : "dot")} ${stateText}</span>
        <span>${task.archived ? (zh ? "历史任务" : "Earlier task") : pinned ? (zh ? "选定任务" : "Selected task") : task.running ? (zh ? "当前协作" : "Current workflow") : (zh ? "最近协作记录" : "Latest workflow")}</span>
      </div>
      ${heading}
      <div class="mast-meta">${icon("folder")}<span>${esc(task.workdir_name)}</span><i></i>
        <span>${esc(routeLabel(task.route,lang))}</span>
        ${task.updated_at ? `<i></i><time title="${esc(task.updated_at)}">${esc(fmtDateTime(task.updated_at,lang))}</time>` : ""}
      </div>
    </div>`;
  const counters = `<div class="flow-counts">
      ${task.budget_version === 2 ? `<span>${zh ? "独立评估" : "Assessment"} ${(task.assessed ?? (task.assessments && task.stage !== "start")) ? "✓" : "—"}</span>` : ""}
      <span>${zh ? "讨论" : "Plans"} ${esc(task.discussions)}/${esc(task.discussion_limit)}${task.budget_version === 1 ? (zh ? "（含评估）" : " (incl. assessment)") : ""}</span>
      ${task.budget_version === 2 ? `<span>${zh ? "返工核对" : "Repair"} ${esc(task.repairs || 0)}/${esc(task.repair_limit || 2)}</span>` : ""}
      <span>${zh ? "复核" : "Reviews"} ${esc(task.audits)}/${esc(task.audit_limit)}</span>
      <span>${zh ? "验收标准" : "Criteria"} ${esc(task.criteria_count)}${zh ? " 项" : ""}</span>
      ${outCount ? `<span>${zh ? (approved ? "产出" : "计划产出") : (approved ? "Outputs" : "Planned")} ${esc(outCount)}${zh ? " 个" : ""}</span>` : ""}
      ${task.advisory_count ? `<span>${esc(task.advisory_count)} ${L[lang].advisory}</span>` : ""}
    </div>`;
  const note = problem || task.blocking_count || next
    ? `<aside class="${issue?"flow-problem":"flow-next"}" role="note">${icon(paused?"stop":"info")}
      <div>${task.blocking_count ? `<strong>${esc(task.blocking_count)} ${L[lang].blocking}</strong>` : ""}
        ${esc(kind === "limit" && task.budget_version === 1 && task.paused_phase === "plan" && zh ? "原方案核对未通过，尚未进入实施。" : (problem || ""))}
        ${issues}${hints}
        ${next ? `<div>${problem ? `<b>${zh ? (paused ? "下一步" : "建议") : "Next"} </b>` : ""}${esc(next)}</div>` : ""}
      </div></aside>` : "";
  const details = `<div class="flow-roles">
      <div>${icon("swap")}<span>${zh ? "主控" : "Lead"}</span><strong>${finalReview}</strong></div>
      ${task.route === "build" ? role(zh ? "GPT 实施" : "GPT worker", models.worker, models.work_effort)
        : `<div>${icon("pen")}<span>${zh ? "主笔" : "Author"}</span><strong>Gemini</strong></div>`}
      ${role(zh ? "GPT 复核" : "GPT reviewer", models.reviewer, models.review_effort)}
    </div>
    ${proof.length ? `<div class="flow-proof">${icon("file")} ${esc(proof.join("  ·  "))}</div>` : ""}
    ${task.outputs?.length ? `<div class="artifact-list">${task.outputs.map(f=>`<span>${esc(f)}</span>`).join("")}${outCount > task.outputs.length ? `<b>+${outCount - task.outputs.length}</b>` : ""}</div>` : ""}
    ${choice("task-" + task.task_id, models.reason, lang)}`;
  return `<section class="workflow-overview" data-phase="${esc(phase)}">
    ${hero}
    ${direct ? "" : `<div class="flow-body">
      ${renderSteps(task,lang)}
      ${approved && /(?:验收|评估|检查|复验|复审|审查|审核|诊断|核查|audit|review|diagnos)/i.test(task.goal || "")
        ? `<p class="scope-note">${icon("info")}${zh ? "双方已签收本次交付物。被检查对象能否发布，请看复审结论。" : "Both reviewers accepted this deliverable. Check the report for the release decision."}</p>` : ""}
      ${note}
      ${counters}
      ${paused ? `<details class="past-task" data-key="past-${esc(task.task_id)}"><summary>
        <span>${zh ? "本次未通过双方验收" : "Not jointly approved"}</span>
        <b>${zh ? "分工与证据" : "Roles and evidence"} ${icon("chevron")}</b></summary>${details}</details>` : details}
    </div>`}
  </section>`;
}

function totalTime(row: CallRecord): number {
  const command = Number.isFinite(row.duration_sec) ? Math.max(0, row.duration_sec!) : 0;
  if (Number.isFinite(row.total_sec) && row.total_sec! >= command) return row.total_sec!;
  // Old records rounded timestamps down to seconds. Ignore sub-second noise.
  if (row.started_at && row.finished_at) {
    const span = (Date.parse(row.finished_at) - Date.parse(row.started_at)) / 1000;
    if (Number.isFinite(span) && span >= command + 1) return span;
  }
  return command;
}

function timingDetail(row: CallRecord, zh: boolean): string {
  const command = row.duration_sec;
  if (!Number.isFinite(command) || command! < 0 || totalTime(row) - command! < 1) return "";
  const items = ["Codex " + fmtDuration(command)];
  const preparation = row.snapshot_sec;
  if (Number.isFinite(preparation) && preparation! >= 1)
    items.push((zh ? "工作区检查 " : "Workspace check ") + fmtDuration(preparation));
  const rest = totalTime(row) - command! - (preparation || 0);
  if (rest >= 1) items.push((zh ? "其他等待与交接 " : "Other overhead ") + fmtDuration(rest));
  return `<div class="usage-line num">${items.map(s=>`<span>${esc(s)}</span>`).join("")}</div>`;
}

export function renderTiming(calls: CallRecord[], lang: Lang): string {
  const zh = lang === "zh";
  const groups = [
    { title: zh ? "独立评估" : "Assessment", value: 0 },
    { title: zh ? "方案讨论" : "Planning", value: 0 },
    { title: zh ? "技术实施" : "Execution", value: 0 },
    { title: zh ? "返工核对" : "Repair plan", value: 0 },
    { title: zh ? "成果复核" : "Review", value: 0 },
    { title: zh ? "其他" : "Other", value: 0 },
  ];
  let count = 0;
  for (const r of calls) {
    const seconds = totalTime(r);
    if (seconds <= 0) continue;
    const stage = r.workflow?.stage;
    const phase = normalizePhase(r);
    const i = stage === "consult" ? 0 : stage === "plan" ? (r.workflow?.repair_round ? 3 : 1)
      : stage === "work" ? 2 : stage === "audit" ? 4
      : phase === "review" ? 4 : phase === "implement" || phase === "revise" ? 2 : 5;
    groups[i].value += seconds;
    count++;
  }
  const total = groups.reduce((n,g)=>n+g.value,0);
  if (!total) return "";
  return `<section class="timing"><h3>${icon("clock")}${zh ? "调用耗时分布" : "Time by phase"}</h3>
    <p>${zh ? "最近 " + count + " 次有耗时记录的调用" : count + " recent timed calls"}</p>
    <div class="time-track">${groups.map((g,i)=>g.value ? `<i class="series-${i}" style="width:${100*g.value/total}%"></i>` : "").join("")}</div>
    <div class="time-keys">${groups.map((g,i)=>g.value ? `<span><i class="series-${i}"></i>${g.title}<b>${fmtDuration(g.value)}</b></span>`:"").join("")}</div>
  </section>`;
}

export function renderConfig(cfg: Snapshot["config"], lang: Lang): string {
  if (!cfg) return "";
  const zh = lang === "zh";
  const discussion = esc(cfg.discussion_limit ?? 3);
  const audit = esc(cfg.audit_limit ?? 2);
  return `<details class="effective-config" data-key="settings"><summary>${icon("settings")} ${zh ? "运行设置" : "Run settings"} ${icon("chevron")}</summary>
    <div class="flow-head">
      <strong>${zh ? "本机生效配置" : "Effective configuration"}</strong>
      <span>${cfg.ephemeral ? L[lang].ephemeral : L[lang].resumable}</span>
    </div>
    <div class="files">
      <span class="c-chip model">${zh ? "最新 GPT 旗舰实施" : "Latest GPT flagship"} · ${esc(cfg.model)} · ≥ ${esc(cfg.min_work_effort ?? "high")}</span>
      <span class="c-chip dir">${zh ? "Gemini 主控、终审与定稿，按任务选择复核模型和推理强度" : "Gemini leads, selects the reviewer and efforts per task, signs off and delivers"}</span>
      <span class="c-chip time">${cfg.workflow_version === 5 ? (zh ? "单会话 · 按需协作，最多三轮" : "One session · up to three exchanges") : zh ? `独立评估单列 · 讨论 ≤ ${discussion} 轮 · 复核 ≤ ${audit} 轮 · 返工核对 ≤ ${esc(cfg.repair_limit ?? 2)} 轮` : `Assessment separate · Discussions ≤ ${discussion} · Reviews ≤ ${audit} · Repairs ≤ ${esc(cfg.repair_limit ?? 2)}`}</span>
      <span class="c-chip" title="${esc(cfg.sandbox)}">${zh ? "默认沙箱" : "Default sandbox"} · ${esc(sandboxLabel(cfg.sandbox, lang))}</span>
    </div>
  </details>`;
}

export function renderInfoBlocks(call: CallRecord, lang: Lang): string {
  const t = L[lang];
  const wdName = deriveWorkdirName(call) || "—";
  const when = fmtDateTime(call.finished_at || call.started_at, lang);
  const modelText = `${call.model || "default"} · ${call.effort || "default"}`;
  const sessionTag = call.ephemeral ? t.ephemeral : call.session_id ? t.resumable : "";
  const permission = call.workflow?.permissions ? permissionLabel(call.workflow.permissions, lang, call.workflow.stage === "review") : sandboxLabel(call.sandbox, lang);
  const modelLabel = call.workflow && call.workflow.stage !== "work"
    ? (lang === "zh" ? "审核模型" : "Reviewer") : t.lblModel;

  return `
    <div class="info-blocks">
      <div class="info-block info-model" title="${esc(modelText)}">
        <div class="info-block-hdr">${ICO_MODEL}<span>${modelLabel}</span></div>
        <div class="info-block-val">${esc(modelText)}</div>
      </div>
      <div class="info-block info-time" title="${esc(call.finished_at || call.started_at || "")}">
        <div class="info-block-hdr">${ICO_TIME}<span>${t.lblTime}</span></div>
        <div class="info-block-val">${esc(when)}</div>
      </div>
      <div class="info-block info-dir span-full" title="${esc(call.workdir || wdName)}">
        <div class="info-block-hdr">${ICO_DIR}<span>${t.lblDir}</span></div>
        <div class="info-block-row">
          <span class="info-block-val">${esc(wdName)}</span>
          <span class="info-dir-meta">${permission ? `<b>${esc(permission)}</b>${sessionTag ? " · " : ""}` : ""}${esc(sessionTag)}</span>
        </div>
      </div>
    </div>
  `;
}

export function renderFileChips(files: FileChange[], lang: Lang, maxItems = 12): string {
  if (!files || files.length === 0) return "";
  const t = L[lang];
  const shown = files.slice(0, maxItems);
  const extra = files.length - shown.length;
  return `
    <div class="files-section">
      <div class="files-lbl">${t.filesTitle} (${files.length})</div>
      <div class="files">
        ${shown
          .map((f) => {
            const st = (f.status || "").toLowerCase();
            const flagCls = st.includes("add") || st === "??" || st === "a" ? "add" : st.includes("del") || st === "d" ? "del" : "mod";
            const flagTxt = flagCls === "add" ? t.fileAdd : flagCls === "del" ? t.fileDel : t.fileMod;
            return `<span class="file-chip" title="${esc(f.path)}"><span class="file-flag ${flagCls}">${flagTxt}</span><span>${esc(f.path)}</span></span>`;
          })
          .join("")}
        ${extra > 0 ? `<span class="file-chip muted">+${extra}</span>` : ""}
      </div>
    </div>
  `;
}

export function renderPhaseBadge(call: CallRecord, lang: Lang): string {
  const flow = call.workflow;
  if (flow) {
    if (flow.budget_version === 5) return `<span class="badge muted">${flow.stage==="work"?(lang==="zh"?"实现":"Build"):(lang==="zh"?"审阅":"Feedback")} · ${esc(flow.round)}/${esc(flow.limit)}</span>`;
    const phases = lang === "zh"
      ? { review: "审阅", consult: "独立评估", plan: "方案复核", work: "技术实施", audit: "成果审核" }
      : { review: "Feedback", consult: "Independent proposal", plan: "Plan review", work: "Implementation", audit: "Final review" };
    const discussion = (flow.stage === "consult" && flow.budget_version !== 2) || flow.stage === "plan";
    if (flow.repair_round && flow.stage === "plan") return `<span class="badge violet">${lang === "zh" ? "返工核对" : "Repair review"} ${esc(flow.repair_round)}/${esc(flow.repair_limit ?? 2)}</span>`;
    const round = discussion ? ` ${flow.round}/${flow.limit}`
      : flow.stage === "audit" && (flow.audit_round || flow.audits)
        ? ` ${flow.audit_round || flow.audits}/${flow.audit_limit ?? 2}` : "";
    const route = flow.route && flow.stage !== "work" ? `<span class="route-mark">${esc(routeLabel(flow.route, lang))}</span>` : "";
    const tone = flow.stage === "work" ? "running" : "violet";
    return `<span class="badge ${tone}">${esc(phases[flow.stage])}${esc(round)}</span>${route}`;
  }
  const phase = normalizePhase(call);
  const cls = phase === "revise" ? "warn" : phase === "review" ? "violet" : "muted";
  return `<span class="badge ${cls}">${esc(fmtPhaseLabel(call.phase, call.mode, call.revision_round, lang))}</span>`;
}

export function renderStatusBadge(
  call: CallRecord,
  isActive: boolean,
  elapsedOverride: number | null,
  lang: Lang
): string {
  const t = L[lang];
  if (isActive) {
    const dur = fmtDuration(elapsedOverride !== null ? elapsedOverride : call.elapsed_sec);
    return `<span class="badge running num"><span class="dot"></span>${esc(fmtActivityLabel(call.activity, lang))} · <span data-live-elapsed="${esc(call.call_id)}">${esc(dur)}</span></span>`;
  }
  const dur = fmtDuration(totalTime(call));
  if (isTimedOutCall(call)) {
    return `<span class="badge warn num"><span class="dot"></span>${t.timedOut} · ${esc(dur)}</span>`;
  }
  if (returned(call)) {
    return `<span class="badge num warn">${lang === "zh" ? "已退回" : "Returned"} · ${esc(dur)}</span>`;
  }
  if (call.workflow && call.ok) {
    return `<span class="badge num muted">${lang === "zh" ? "已回复" : "Responded"} · ${esc(dur)}</span>`;
  }
  if (call.ok) {
    return `<span class="badge ok num"><span class="dot"></span>${t.done} · ${esc(dur)}</span>`;
  }
  return `<span class="badge err num"><span class="dot"></span>${t.failed} · ${esc(dur)}</span>`;
}

function returned(call: CallRecord): boolean {
  return call.status === "blocked" || call.review_summary?.verdict === "request_changes"
    || !!call.review_summary?.blocking_count;
}

export function renderOutcomeBadges(call: CallRecord, lang: Lang): string {
  const t = L[lang];
  const parts: string[] = [];
  if (call.workflow?.budget_version === 5) return "";
  const state = call.workflow?.recorded_stage;
  if (state === "complete" && call.workflow?.dual_approved === true && !call.workflow.problem
      && call.workflow.route !== "direct" && !returned(call) && call.ok !== false && !isTimedOutCall(call)) {
    parts.push(`<span class="badge ok">${lang === "zh" ? "产物已双审" : "Deliverable approved"}</span>`);
  }
  if (state === "paused") {
    parts.push(`<span class="badge warn">${pauseTitle(call.workflow?.pause_kind, lang)}</span>`);
  }
  if (state === "verify") {
    parts.push(`<span class="badge warn">${lang === "zh" ? "待 Gemini 复测" : "Gemini retest pending"}</span>`);
  }
  if (state === "audit") {
    parts.push(`<span class="badge violet">${lang === "zh" ? "待提交成果复核" : "Review pending"}</span>`);
  }
  if (state === "finish") {
    parts.push(`<span class="badge violet">${lang === "zh" ? "待 Gemini 验收" : "Gemini to inspect"}</span>`);
  }
  if (call.review_summary?.verdict) {
    const approved = call.review_summary.verdict === "approve" && !returned(call);
    const blk = call.review_summary.blocking_count || 0;
    const adv = call.review_summary.advisory_count || 0;
    parts.push(
      `<span class="badge ${approved ? "ok" : "warn"}">${call.workflow ? "GPT " : ""}${approved ? t.reviewOk : `${t.reviewChanges} (${esc(blk)} ${t.blocking})`}</span>`
    );
    if (adv > 0) parts.push(`<span class="badge muted">${esc(adv)} ${t.advisory}</span>`);
  }
  if (call.verification && typeof call.verification.verified === "boolean") {
    parts.push(
      `<span class="badge ${call.verification.verified ? "ok" : "warn"}">${call.verification.verified ? t.verified : t.unverified}</span>`
    );
  }
  return parts.join("");
}

export function renderRunDetailBody(
  call: CallRecord,
  isActive: boolean,
  traceOpen: boolean,
  lang: Lang,
  task?: WorkflowSummary
): string {
  const t = L[lang];
  const metrics = deriveMetrics(call);
  const objective = call.workflow ? "" : (call.prompt_summary || call.prompt_preview || "").trim();
  const same = task && task.task_id === call.workflow?.id;
  const reason = same && task.models?.reason === call.workflow?.selection_reason ? null : call.workflow?.selection_reason;
  const paused = !same && call.workflow?.recorded_stage === "paused" &&
    (lang === "zh" && (call.workflow.problem_zh || (call.workflow.pause_kind === "privacy" && "内容可能涉及私密信息，未派发。")) || call.workflow.problem);
  const files = call.changed_files || [];
  const cleanSteps = humanizeSteps(call.steps, lang);
  const timedOut = !isActive && isTimedOutCall(call);
  const { input_tokens: input, output_tokens: output, cached_input_tokens: cached } = call.usage || {};
  const hasUsage = input != null || output != null || cached != null;
  const count = (n?: number) => n == null ? "—" : esc(n);
  const zh = lang === "zh";

  const liveHeadline = call.current_step || fmtActivityLabel(call.activity, lang);

  return `
    ${paused ? `<div class="flow-problem" role="note"><strong>${lang === "zh" ? "协作暂停" : "Paused"}</strong> ${esc(paused)}</div>` : ""}
    ${renderInfoBlocks(call, lang)}

    ${choice("call-" + call.call_id, reason, lang)}

    ${objective ? `<div class="objective" title="${esc(objective)}">${esc(objective)}</div>` : ""}

    ${
      isActive
        ? `<div class="live-focus">
             <div class="live-focus-lbl">
               <span>${t.liveNow}</span>
               <span>${esc(fmtActivityLabel(call.activity, lang))}</span>
             </div>
             <div class="live-focus-text">${esc(liveHeadline)}</div>
             ${
               call.current_command
                 ? `<div class="live-focus-sub"><span class="badge violet" style="padding:1px 6px;font-size:10px;">${t.liveAction}</span><span>${esc(call.current_command)}</span></div>`
                 : ""
             }
             <div class="bar-track slim" style="margin-top:8px;"><div class="bar-fill indeterminate"></div></div>
           </div>`
        : ""
    }

    ${
      !isActive && call.ok && call.conclusion
        ? `<div class="outcome-box">${esc(call.conclusion)}</div>`
        : ""
    }

    ${
      timedOut
        ? `<div class="outcome-box warn">
             <div class="outcome-title">${t.timeoutTitle}</div>
             <div>${call.timeout_reason === "idle_stall" ? t.timeoutIdle : t.timeoutWall} · ${files.length > 0 ? t.timeoutSaved(files.length) : t.timeoutNoFile}</div>
           </div>`
        : !isActive && !call.ok && call.error
          ? `<div class="outcome-box err">
               <div class="outcome-title">${t.errTitle}</div>
               <div>${esc(call.error.split("\n")[0])}</div>
             </div>`
          : ""
    }

    ${
      !isActive && call.key_metrics && call.key_metrics.length > 0
        ? `<div class="kv-grid">
             ${call.key_metrics
               .slice(0, 4)
               .map(
                 (m) =>
                   `<span class="kv-chip" title="${esc(m.note || "")}"><span class="kv-name">${esc(m.name)}</span><span class="kv-val">${esc(m.value)}${m.unit ? ` ${esc(m.unit)}` : ""}</span></span>`
               )
               .join("")}
           </div>`
        : ""
    }

    ${renderFileChips(files, lang)}

    ${!isActive ? timingDetail(call, zh) : ""}
    ${hasUsage ? `<div class="usage-line num">
      <strong>${t.tokens} ${input != null && output != null ? fmtTokens(input + output) : "—"}</strong>
      <span>${zh ? "输入" : "Input"} ${count(input)}${cached != null ? ` (${zh ? "含缓存" : "incl. cached"} ${count(cached)})` : ""}</span>
      <span>${zh ? "输出" : "Output"} ${count(output)}</span>
    </div>` : ""}
    <div class="card-footer">
      <div class="footer-stats">
        <span>${t.statThought} ${metrics.reasoning_steps}</span>
        <span>${t.statOps} ${metrics.commands_run}</span>
        <span>${t.statFiles} ${metrics.files_touched}</span>
        ${!hasUsage && !isActive ? `<span>${zh ? "用量未上报" : "Usage unavailable"}</span>` : ""}
      </div>
      ${
        cleanSteps.length > 0
          ? `<button class="btn subtle" data-toggle-trace="${esc(call.call_id)}">${traceOpen ? t.hideTrace : `${t.showTrace} (${cleanSteps.length})`}</button>`
          : ""
      }
    </div>

    ${
      traceOpen && cleanSteps.length > 0
        ? `<div class="trace-box" data-trace-id="${esc(call.call_id)}" tabindex="0">
             <ul class="timeline">
               ${cleanSteps
                 .map(
                   (s) =>
                     `<li data-ts="${esc(s.ts)}" class="k-${esc(s.kind || "step")}"><span class="step-time">${esc(fmtShortTime(s.ts))}</span><span class="step-text">${esc(s.label)}</span></li>`
                 )
                 .join("")}
             </ul>
           </div>`
        : ""
    }
  `;
}

export function renderRunCard(
  call: CallRecord,
  isActive: boolean,
  elapsedOverride: number | null,
  traceOpen: boolean,
  lang: Lang,
  task?: WorkflowSummary
): string {
  const same = task && task.task_id === call.workflow?.id;
  const row = same && call.workflow
    ? { ...call, workflow: { ...call.workflow, recorded_stage: undefined, route: undefined } }
    : call;
  return `
    <div class="card ${isActive ? "active-card" : ""}">
      <div class="card-hdr">
        <div class="card-title-group">
          ${same ? "" : `<span class="card-title">${esc(callTitle(call))}</span>`}
          ${renderPhaseBadge(row, lang)}
          ${!isActive ? renderOutcomeBadges(row, lang) : ""}
        </div>
        ${renderStatusBadge(call, isActive, elapsedOverride, lang)}
      </div>
      ${renderRunDetailBody(call, isActive, traceOpen, lang, task)}
    </div>
  `;
}
