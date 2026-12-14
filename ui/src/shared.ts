import type { StudioFields } from "./studio";
import { App, applyDocumentTheme, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";

export type Lang = "zh" | "en";

export interface Access {
  sandbox: "read-only" | "workspace-write" | "danger-full-access";
  network_access?: boolean;
  additional_count?: number;
  confirmed?: boolean;
}

export function permissionLabel(access: Access, lang: Lang, review: boolean) {
  const zh = lang === "zh";
  if (access.sandbox === "read-only") return review ? (zh ? "只读审阅" : "Read-only review") : (zh ? "只读" : "Read only");
  if (access.sandbox === "danger-full-access") return zh ? "完全本地访问" : "Full local access";
  if (access.sandbox !== "workspace-write") return zh ? "权限待核对" : "Access unknown";
  return access.network_access ? (zh ? "工作区写入 + 联网" : "Workspace write + network") : (zh ? "工作区写入" : "Workspace write");
}

export interface StepItem {
  ts?: string;
  kind?: string;
  label: string;
}

export interface FileChange {
  path: string;
  status: string;
}

export interface CallMetrics {
  reasoning_steps?: number;
  commands_run?: number;
  commands_failed?: number;
  files_touched?: number;
  tool_calls?: number;
  web_searches?: number;
  images_generated?: number;
}

export interface KeyMetric {
  name: string;
  value: string;
  unit?: string;
  note?: string;
}

export interface VerificationSummary {
  verified?: boolean;
  method?: string;
  outcome?: string;
}

export interface ReviewSummary {
  verdict?: string;
  blocking_count?: number;
  advisory_count?: number;
  checked_count?: number;
}

export type Route = "build" | "write" | "direct";
export type PauseKind = "privacy" | "limit" | "interrupted" | "manual";
export type TeamStage = "start" | "agree" | "work" | "verify" | "audit" | "finish" | "complete" | "paused" | "direct" | "decide" | "working" | "interrupted" | "cancelled";

export interface WorkflowSummary extends StudioFields {
  assessments?: number;
  budget_version?: number;
  repairs?: number;
  repair_limit?: number;
  repair_pending?: boolean;
  blockers?: string[];
  fix_hints?: string[];
  archived?: boolean;
  assessed?: boolean;
  task_id: string;
  workdir_name: string;
  route: Route;
  stage: TeamStage;
  dual_approved: boolean;
  running: boolean;
  running_phase?: string | null;
  limit_reached?: boolean;
  pause_kind?: PauseKind;
  problem_zh?: string | null;
  user_steps?: string[];
  check_step?: number | null;
  reads_count?: number;
  goal: string;
  goal_detail?: string;
  discussions: number;
  discussion_limit: number;
  audits: number;
  audit_limit: number;
  models: {
    worker?: string | null;
    work_effort?: string | null;
    reviewer?: string | null;
    review_effort?: string | null;
    effort_source?: string | null;
    reason?: string | null;
  };
  criteria_count: number;
  outputs: string[];
  outputs_count?: number;
  problem?: string | null;
  blocking_count: number;
  advisory_count: number;
  next: string;
  next_zh?: string;
  updated_at: string;
  paused_phase?: string | null;
}

export interface CallRecord {
  call_id: string;
  workflow?: {
    permissions?: Access;
    id?: string;
    stage: "review" | "consult" | "plan" | "work" | "audit";
    round: number;
    budget_version?: number;
    repair_round?: number;
    repair_limit?: number;
    limit: number;
    goal: string;
    selection_reason: string;
    recorded_stage?: string;
    route?: Route;
    audits?: number;
    audit_limit?: number;
    audit_round?: number | null;
    dual_approved?: boolean;
    problem?: string | null;
    problem_zh?: string | null;
    pause_kind?: PauseKind;
    criteria_count?: number;
    outputs_count?: number;
  };
  mode?: string;
  phase?: string;
  revision_round?: number | null;
  alias?: string;
  workdir?: string;
  workdir_name?: string;
  model?: string;
  effort?: string;
  sandbox?: string;
  ephemeral?: boolean;
  session_id?: string | null;
  ok?: boolean;
  status?: string;
  activity?: string;
  timeout_reason?: string | null;
  started_at?: string;
  started_at_ts?: number;
  finished_at?: string;
  elapsed_sec?: number;
  duration_sec?: number;
  total_sec?: number;
  snapshot_sec?: number;
  current_step?: string;
  prompt_summary?: string;
  prompt_preview?: string;
  latest_thought?: string | null;
  current_command?: string | null;
  last_command?: { command?: string; exit_code?: number | null } | null;
  metrics?: CallMetrics;
  verification?: VerificationSummary | null;
  key_metrics?: KeyMetric[];
  review_summary?: ReviewSummary | null;
  steps?: StepItem[];
  changed_files?: FileChange[];
  usage?: {
    input_tokens?: number;
    cached_input_tokens?: number;
    output_tokens?: number;
  } | null;
  conclusion?: string;
  error?: string | null;
}

export interface Snapshot {
  preflight?: { code: "preparing" | "checking" | "waiting" | "user" | "draft" | "workspace" | "context" | "request" | "catalog" | "not_sent"; at: number } | null;
  telemetry_dir: string;
  workflows?: WorkflowSummary[];
  active_calls: CallRecord[];
  recent_calls: CallRecord[];
  summary: {
    total_calls: number;
    succeeded: number;
    failed: number;
    active_count: number;
    total_input_tokens: number;
    total_cached_input_tokens: number;
    total_output_tokens: number;
    total_commands?: number;
    total_files_changed?: number;
    by_model: Record<string, number>;
  };
  config?: {
    workflow_version?: number;
    model: string;
    effort: string;
    review_model?: string;
    review_effort?: string;
    max_review_rounds?: number;
    budget_version?: number;
    discussion_limit?: number;
    repair_limit?: number;
    audit_limit?: number;
    min_work_effort?: string;
    idle_timeout?: number;
    sandbox: string;
    ephemeral: boolean;
    prune_generated_images: boolean;
    auth_guard: string;
    state_dir: string;
    codex_home: string;
  };
  cache_footprint?: {
    sessions: { files: number; bytes: number };
    sqlite?: { files: number; bytes: number };
    generated_images: { files: number; bytes: number };
    total_bytes: number;
  };
}

export interface QuotaWindow {
  label: string;
  used_percent: number;
  remaining_percent: number;
  window_minutes: number;
  resets_at?: number | null;
  resets_at_local?: string | null;
}

// This is a global monitor. A different conversation's last completed task must
// never stand in for a live call that has no matching summary.
export function displayedWorkflow(snapshot: Snapshot | null): WorkflowSummary | undefined {
  const tasks = snapshot?.workflows || [];
  const calls = snapshot?.active_calls || [];
  const current = tasks.find(task => task.running && calls.some(c => c.workflow?.id === task.task_id))
    || tasks.find(task => task.running);
  return current || (calls.length ? undefined : tasks[0]);
}

// Keep the user's disclosures open across elapsed-time and host refreshes.
// Both views replace their content on a new snapshot. Keep the visible step
// per call when the server rolls the history window, even at fractional zoom.
function rememberTraces(root: HTMLElement) {
  const positions = new Map<string, {
    top: number; bottom: boolean; focus: boolean;
    ts?: string; label?: string | null; offset: number;
  }>();
  root.querySelectorAll<HTMLElement>("[data-trace-id]").forEach(box => {
    const top = box.scrollTop;
    const max = box.scrollHeight - box.clientHeight;
    const row = Array.from(box.querySelectorAll("li")).find(li => li.offsetTop + li.offsetHeight > top);
    positions.set(box.dataset.traceId!, {
      top, bottom: max > 0 && max - top <= 2, focus: document.activeElement === box,
      ts: row?.dataset.ts, label: row?.textContent, offset: (row?.offsetTop ?? 0) - top,
    });
  });
  return () => {
    if (!positions.size) return;
    root.querySelectorAll<HTMLElement>("[data-trace-id]").forEach(box => {
      const prev = positions.get(box.dataset.traceId!);
      if (!prev) return;
      const row = Array.from(box.querySelectorAll("li")).find(li =>
        li.dataset.ts === prev.ts && li.textContent === prev.label);
      box.scrollTop = prev.bottom ? box.scrollHeight : row ? row.offsetTop - prev.offset : prev.top;
      if (prev.focus) box.focus({ preventScroll: true });
    });
  };
}

const lastMarkup = new WeakMap<HTMLElement, string>();
export function paint(root: HTMLElement, html: string): boolean {
  if (lastMarkup.get(root) === html) return false;
  lastMarkup.set(root, html);
  const open = new Set(Array.from(root.querySelectorAll<HTMLDetailsElement>("details[open]"), item => item.dataset.key));
  const focus = document.activeElement;
  const focusKey = focus?.closest("details")?.dataset.key;
  const restoreTraces = rememberTraces(root);
  root.innerHTML = html;
  root.querySelectorAll<HTMLDetailsElement>("details").forEach(detail => {
    detail.open = open.has(detail.dataset.key);
    if (focusKey && focusKey === detail.dataset.key) detail.querySelector("summary")?.focus({ preventScroll: true });
  });
  restoreTraces();
  if (focus?.id) document.getElementById(focus.id)?.focus({ preventScroll: true });
  return true;
}

export interface QuotaPayload {
  reason_code?: string;
  stale?: boolean;
  ok: boolean;
  available: boolean;
  mode: string;
  reason?: string;
  plan_type?: string | null;
  ordinary_usage_allowed?: boolean | null;
  windows: QuotaWindow[];
  reset_credits_available?: number;
  fetched_at_local?: string;
}

export function esc(text: unknown): string {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function fmtBytes(bytes: number | undefined): string {
  const b = Number(bytes || 0);
  if (b >= 1024 * 1024 * 1024) return `${(b / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  if (b >= 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(2)} MB`;
  if (b >= 1024) return `${(b / 1024).toFixed(1)} KB`;
  return `${b} B`;
}

export function fmtTokens(n: number | undefined): string {
  const v = Number(n || 0);
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(2)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(1)}K`;
  return String(v);
}

export function fmtDuration(sec: number | undefined): string {
  const raw = Math.max(0, Number(sec || 0));
  const s = raw >= 10 ? Math.round(raw) : raw;
  if (s >= 3600) {
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    return `${h}h ${m}m`;
  }
  if (s >= 60) {
    const m = Math.floor(s / 60);
    const r = Math.round(s % 60);
    return `${m}m ${r}s`;
  }
  return `${s.toFixed(s < 10 ? 1 : 0)}s`;
}

export function fmtShortTime(iso: string | undefined): string {
  if (!iso) return "";
  const m = iso.match(/T(\d{2}:\d{2}:\d{2})/);
  return m ? m[1] : iso.slice(0, 19);
}

/** Format ISO timestamp as human-friendly Month/Day + Hour:Min (e.g. `12月11日 16:49` or `Dec 11, 16:49`). */
export function fmtDateTime(iso: string | undefined, lang: Lang): string {
  if (!iso) return "—";
  const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
  if (!m) return iso.slice(0, 16);
  const month = Number(m[2]);
  const day = Number(m[3]);
  const hhmm = `${m[4]}:${m[5]}`;
  if (lang === "zh") {
    return `${month}月${day}日 ${hhmm}`;
  }
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${months[Math.max(0, Math.min(11, month - 1))]} ${day}, ${hhmm}`;
}

export function fmtCompactDateTime(iso: string | undefined): string {
  if (!iso) return "—";
  const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
  if (!m) return iso.slice(0, 16);
  return `${Number(m[2])}/${Number(m[3])} ${m[4]}:${m[5]}`;
}

export function fmtResetCountdown(resetsAt: number | null | undefined, lang: Lang): string {
  if (!resetsAt) return "";
  const diffSec = Math.max(0, Math.floor(resetsAt - Date.now() / 1000));
  const days = Math.floor(diffSec / 86400);
  const hours = Math.floor((diffSec % 86400) / 3600);
  const mins = Math.floor((diffSec % 3600) / 60);
  if (lang === "zh") {
    if (days > 0) return `${days}天${hours}小时后重置`;
    if (hours > 0) return `${hours}小时${mins}分后重置`;
    return `${mins}分钟后重置`;
  }
  if (days > 0) return `resets in ${days}d ${hours}h`;
  if (hours > 0) return `resets in ${hours}h ${mins}m`;
  return `resets in ${mins}m`;
}

export function normalizePhase(call: CallRecord): "implement" | "revise" | "review" | "explore" {
  if (call.workflow?.stage && call.workflow.stage !== "work") return "review";
  const p = call.phase;
  if (p === "revise" || p === "review" || p === "explore" || p === "implement") return p;
  if (call.mode === "resume") return "revise";
  if (call.mode === "review") return "review";
  if (call.mode === "fork") return "explore";
  return "implement";
}

export function callTitle(call: CallRecord): string {
  return call.workflow?.goal || call.alias || call.call_id;
}

export function isTimedOutCall(call: CallRecord): boolean {
  if (call.status === "timed_out" || Boolean(call.timeout_reason)) return true;
  const err = (call.error || "").toLowerCase();
  return !call.ok && (err.includes("timed out") || err.includes("code 124") || err.includes("stalled"));
}

export function fmtPhaseLabel(
  phase: string | undefined,
  mode: string | undefined,
  revisionRound: number | null | undefined,
  lang: Lang
): string {
  const key = phase || (mode === "resume" ? "revise" : mode === "fork" ? "explore" : mode === "review" ? "review" : "implement");
  if (lang === "zh") {
    if (key === "revise") return revisionRound ? `修改 #${revisionRound}` : "修改";
    if (key === "review") return "只读审查";
    if (key === "explore") return "分支";
    return "执行";
  }
  if (key === "revise") return revisionRound ? `Revise #${revisionRound}` : "Revise";
  if (key === "review") return "Review";
  if (key === "explore") return "Fork";
  return "Run";
}

export function fmtActivityLabel(activity: string | undefined, lang: Lang): string {
  const mapZh: Record<string, string> = {
    starting: "启动中",
    thinking: "分析思考",
    command: "运行脚本",
    editing: "编辑文件",
    searching: "联网检索",
    tool: "调用工具",
    image: "生成图像",
    writing: "整理结论",
    finishing: "收尾中",
    error: "遇到异常",
  };
  const mapEn: Record<string, string> = {
    starting: "Starting",
    thinking: "Thinking",
    command: "Running",
    editing: "Editing",
    searching: "Searching",
    tool: "Tool",
    image: "Imaging",
    writing: "Summarizing",
    finishing: "Finishing",
    error: "Error",
  };
  const key = activity || "thinking";
  return lang === "zh" ? mapZh[key] || "运行中" : mapEn[key] || "Running";
}

/** Clean noisy raw PowerShell/inline-Python step strings (including older telemetry records) into readable user steps. */
export function humanizeSteps(steps: StepItem[] | undefined, lang: Lang): StepItem[] {
  if (!steps || steps.length === 0) return [];
  const out: StepItem[] = [];
  for (const s of steps) {
    const kind = s.kind || "step";
    let label = (s.label || "").trim();
    if (!label) continue;

    // Skip raw pre-execution duplicate `$ ...` entries if next step reports its completion
    if (kind === "command" && (label.includes("$OutputEncoding") || label.includes("pwsh.exe") || label.length > 90)) {
      continue;
    }

    if (label.includes("$OutputEncoding") || label.includes("@'") || label.includes('@"') || label.includes("from pathlib import")) {
      const failed = kind === "command_err" || label.startsWith("✕");
      label = lang === "zh"
        ? (failed ? "✕ 运行内联 Python 脚本失败" : "✓ 运行 Python 数据/文件分析脚本")
        : (failed ? "✕ Inline Python script failed" : "✓ Ran inline Python analysis script");
    } else if (label === "Session initialized") {
      label = lang === "zh" ? "建立 Codex 会话" : label;
    } else if (label === "Dispatched to local Codex") {
      label = lang === "zh" ? "派发至本地 Codex" : label;
    } else if (label === "Analyzing task") {
      label = lang === "zh" ? "开始分析任务目标" : label;
    } else if (label === "Preparing structured report") {
      label = lang === "zh" ? "整理结构化结果" : label;
    } else if (label === "Turn completed") {
      label = lang === "zh" ? "本轮执行结束" : label;
    }

    if (out.length > 0 && out[out.length - 1].label === label && out[out.length - 1].ts === s.ts) {
      continue;
    }
    out.push({ ts: s.ts, kind, label });
  }
  return out;
}

export function deriveWorkdirName(call: CallRecord): string {
  if (call.workdir_name) return call.workdir_name;
  if (!call.workdir) return "";
  const parts = call.workdir.replace(/\\/g, "/").replace(/\/+$/, "").split("/");
  return parts[parts.length - 1] || call.workdir;
}

export function deriveMetrics(call: CallRecord): Required<CallMetrics> {
  const m = call.metrics || {};
  const steps = call.steps || [];
  const files = call.changed_files || [];
  const reasoning = m.reasoning_steps ?? steps.filter((s) => s.kind === "thinking").length;
  const commands = m.commands_run ?? steps.filter((s) => s.kind === "command_ok" || s.kind === "command_err").length;
  const failed = m.commands_failed ?? steps.filter((s) => s.kind === "command_err").length;
  const touched = Math.max(m.files_touched ?? 0, files.length);
  const tools = m.tool_calls ?? steps.filter((s) => s.kind === "tool").length;
  const searches = m.web_searches ?? steps.filter((s) => s.kind === "search").length;
  const images = m.images_generated ?? steps.filter((s) => s.kind === "image").length;
  return {
    reasoning_steps: reasoning,
    commands_run: commands,
    commands_failed: failed,
    files_touched: touched,
    tool_calls: tools,
    web_searches: searches,
    images_generated: images,
  };
}

export function barTone(usedPercent: number): string {
  if (usedPercent >= 88) return "err";
  if (usedPercent >= 68) return "warn";
  return "ok";
}

export function applyThemeFromContext(app: App): void {
  const ctx = app.getHostContext();
  if (!ctx) return;
  if (ctx.theme) {
    applyDocumentTheme(ctx.theme);
    document.documentElement.setAttribute("data-theme", ctx.theme);
  }
  if (ctx.styles?.variables) {
    applyHostStyleVariables(ctx.styles.variables);
  }
}

export function detectInitialLang(app: App): Lang {
  const locale = app.getHostContext()?.locale || navigator.language || "zh";
  return locale.toLowerCase().startsWith("zh") ? "zh" : "en";
}
