import {
  CallRecord,
  FileChange,
  Lang,
  QuotaPayload,
  barTone,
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

export function renderQuotaRibbon(quota: QuotaPayload | null, lang: Lang): string {
  const t = L[lang];
  if (!quota) {
    return `<div class="quota-ribbon"><div class="quota-ribbon-top"><span class="muted">${t.quotaLoading}</span></div><div class="bar-track slim"><div class="bar-fill indeterminate"></div></div></div>`;
  }
  if (!quota.available || !quota.windows?.length) {
    return "";
  }
  const primary = quota.windows[0];
  const countdown = fmtResetCountdown(primary.resets_at, lang);
  return `
    <div class="quota-ribbon">
      <div class="quota-ribbon-top">
        <span><strong>${esc(primary.label)}</strong>${quota.plan_type ? ` <span class="badge ok" style="margin-left:4px;padding:1px 6px;font-size:10px;">${esc(quota.plan_type)}</span>` : ""}</span>
        <span class="num"><span class="quota-pct">${primary.remaining_percent}%</span> <span class="muted">${t.remaining}${countdown ? ` · ${esc(countdown)}` : ""}</span></span>
      </div>
      <div class="bar-track slim">
        <div class="bar-fill ${barTone(primary.used_percent)}" style="width:${primary.used_percent}%;"></div>
      </div>
    </div>
  `;
}

export function renderInfoBlocks(call: CallRecord, lang: Lang): string {
  const t = L[lang];
  const wdName = deriveWorkdirName(call) || "—";
  const when = fmtDateTime(call.finished_at || call.started_at, lang);
  const modelText = `${call.model || "default"} · ${call.effort || "default"}`;
  const sessionTag = call.ephemeral ? t.ephemeral : t.resumable;

  return `
    <div class="info-blocks">
      <div class="info-block info-model" title="${esc(modelText)}">
        <div class="info-block-hdr">${ICO_MODEL}<span>${t.lblModel}</span></div>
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
          <span class="info-dir-meta">${esc(sessionTag)}</span>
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
    return `<span class="badge running num"><span class="dot"></span>${esc(fmtActivityLabel(call.activity, lang))} · ${esc(dur)}</span>`;
  }
  const dur = fmtDuration(call.duration_sec);
  if (call.ok) {
    return `<span class="badge ok num"><span class="dot"></span>${t.done} · ${esc(dur)}</span>`;
  }
  if (isTimedOutCall(call)) {
    return `<span class="badge warn num"><span class="dot"></span>${t.timedOut} · ${esc(dur)}</span>`;
  }
  return `<span class="badge err num"><span class="dot"></span>${t.failed} · ${esc(dur)}</span>`;
}

export function renderOutcomeBadges(call: CallRecord, lang: Lang): string {
  const t = L[lang];
  const parts: string[] = [];
  if (call.review_summary?.verdict) {
    const approved = call.review_summary.verdict === "approve";
    const blk = call.review_summary.blocking_count || 0;
    const adv = call.review_summary.advisory_count || 0;
    parts.push(
      `<span class="badge ${approved ? "ok" : "warn"}">${approved ? t.reviewOk : `${t.reviewChanges} (${blk} ${t.blocking})`}</span>`
    );
    if (adv > 0) parts.push(`<span class="badge muted">${adv} ${t.advisory}</span>`);
  } else if (call.verification && typeof call.verification.verified === "boolean") {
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
  lang: Lang
): string {
  const t = L[lang];
  const metrics = deriveMetrics(call);
  const objective = (call.prompt_summary || call.prompt_preview || "").trim();
  const files = call.changed_files || [];
  const cleanSteps = humanizeSteps(call.steps, lang);
  const timedOut = !isActive && isTimedOutCall(call);
  const inTok = call.usage?.input_tokens || 0;
  const outTok = call.usage?.output_tokens || 0;
  const totalTok = inTok + outTok;

  const liveHeadline = call.latest_thought || call.current_step || fmtActivityLabel(call.activity, lang);

  return `
    ${renderInfoBlocks(call, lang)}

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

    <div class="card-footer">
      <div class="footer-stats">
        <span>${t.statThought} ${metrics.reasoning_steps}</span>
        <span>${t.statOps} ${metrics.commands_run}</span>
        <span>${t.statFiles} ${metrics.files_touched}</span>
        ${totalTok > 0 ? `<span class="mono">${t.tokens} ${fmtTokens(totalTok)}</span>` : ""}
      </div>
      ${
        cleanSteps.length > 0
          ? `<button class="btn subtle" data-toggle-trace="${esc(call.call_id)}">${traceOpen ? t.hideTrace : `${t.showTrace} (${cleanSteps.length})`}</button>`
          : ""
      }
    </div>

    ${
      traceOpen && cleanSteps.length > 0
        ? `<div class="trace-box">
             <ul class="timeline">
               ${cleanSteps
                 .slice(-18)
                 .map(
                   (s) =>
                     `<li class="k-${esc(s.kind || "step")}"><span class="step-time">${esc(fmtShortTime(s.ts))}</span><span class="step-text">${esc(s.label)}</span></li>`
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
  lang: Lang
): string {
  return `
    <div class="card ${isActive ? "active-card" : ""}">
      <div class="card-hdr">
        <div class="card-title-group">
          <span class="card-title">${esc(call.alias || call.call_id)}</span>
          ${renderPhaseBadge(call, lang)}
          ${!isActive ? renderOutcomeBadges(call, lang) : ""}
        </div>
        ${renderStatusBadge(call, isActive, elapsedOverride, lang)}
      </div>
      ${renderRunDetailBody(call, isActive, traceOpen, lang)}
    </div>
  `;
}
