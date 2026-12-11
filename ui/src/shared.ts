import { App, applyDocumentTheme, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";

export type Lang = "zh" | "en";

export interface StepItem {
  ts?: string;
  kind?: string;
  label: string;
}

export interface FileChange {
  path: string;
  status: string;
}

export interface CallRecord {
  call_id: string;
  mode?: string;
  phase?: string;
  revision_round?: number | null;
  alias?: string;
  workdir?: string;
  model?: string;
  effort?: string;
  sandbox?: string;
  ephemeral?: boolean;
  session_id?: string | null;
  ok?: boolean;
  status?: string;
  started_at?: string;
  finished_at?: string;
  elapsed_sec?: number;
  duration_sec?: number;
  current_step?: string;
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
  telemetry_dir: string;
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
    by_model: Record<string, number>;
  };
  config?: {
    model: string;
    effort: string;
    review_model?: string;
    review_effort?: string;
    max_review_rounds?: number;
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

export interface QuotaPayload {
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
  const s = Math.max(0, Number(sec || 0));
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

export function fmtResetCountdown(resetsAt: number | null | undefined, lang: Lang): string {
  if (!resetsAt) return "";
  const diffSec = Math.max(0, Math.floor(resetsAt - Date.now() / 1000));
  const days = Math.floor(diffSec / 86400);
  const hours = Math.floor((diffSec % 86400) / 3600);
  const mins = Math.floor((diffSec % 3600) / 60);
  if (lang === "zh") {
    if (days > 0) return `${days}天 ${hours}小时后重置`;
    if (hours > 0) return `${hours}小时 ${mins}分钟后重置`;
    return `${mins}分钟后重置`;
  }
  if (days > 0) return `resets in ${days}d ${hours}h`;
  if (hours > 0) return `resets in ${hours}h ${mins}m`;
  return `resets in ${mins}m`;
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

export function detectInitialLang(app: App): Lang {
  const locale = app.getHostContext()?.locale || navigator.language || "zh";
  return locale.toLowerCase().startsWith("zh") ? "zh" : "en";
}
