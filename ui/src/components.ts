import {
  CallRecord,
  FileChange,
  Lang,
  QuotaPayload,
  StepItem,
  barTone,
  deriveMetrics,
  deriveWorkdirName,
  esc,
  fmtActivityLabel,
  fmtDuration,
  fmtPhaseLabel,
  fmtResetCountdown,
  fmtShortTime,
  fmtTokens,
  normalizePhase,
} from "./shared";

const L = {
  zh: {
    done: "已完成",
    failed: "失败",
    verified: "已验证",
    unverified: "未验证",
    reviewOk: "审查通过",
    reviewChanges: "需修改",
    blocking: "阻断",
    advisory: "建议",
    thought: "思路",
    runningCmd: "执行中",
    lastCmd: "最近命令",
    cntThought: "思考",
    cntCmd: "命令",
    cntFile: "文件",
    cntExtra: "工具/检索",
    filesTitle: "涉及文件",
    stepsTitle: "执行轨迹",
    expandAll: "展开全部",
    collapse: "收起",
    resumable: "可续聊",
    ephemeral: "单次",
    tokens: "Token",
    cache: "缓存命中",
    quotaLbl: "官方额度",
    quotaLoading: "额度读取中…",
    remaining: "剩余",
    used: "已用",
    failShort: "错",
  },
  en: {
    done: "Done",
    failed: "Failed",
    verified: "Verified",
    unverified: "Unverified",
    reviewOk: "Approved",
    reviewChanges: "Changes",
    blocking: "blocking",
    advisory: "advisory",
    thought: "Thought",
    runningCmd: "Running",
    lastCmd: "Last cmd",
    cntThought: "Thoughts",
    cntCmd: "Commands",
    cntFile: "Files",
    cntExtra: "Tools/Web",
    filesTitle: "Files",
    stepsTitle: "Activity",
    expandAll: "Show all",
    collapse: "Less",
    resumable: "Resumable",
    ephemeral: "One-off",
    tokens: "Tokens",
    cache: "cached",
    quotaLbl: "Quota",
    quotaLoading: "Loading quota…",
    remaining: "left",
    used: "used",
    failShort: "err",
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
        <span><strong>${esc(primary.label)}</strong>${quota.plan_type ? ` <span class="muted">· ${esc(quota.plan_type)}</span>` : ""}</span>
        <span class="num"><strong>${primary.remaining_percent}%</strong> ${t.remaining}${countdown ? ` <span class="muted">· ${esc(countdown)}</span>` : ""}</span>
      </div>
      <div class="bar-track slim">
        <div class="bar-fill ${barTone(primary.used_percent)}" style="width:${primary.used_percent}%;"></div>
      </div>
    </div>
  `;
}

export function renderFileChips(files: FileChange[], maxItems = 14): string {
  if (!files || files.length === 0) return "";
  const shown = files.slice(0, maxItems);
  const extra = files.length - shown.length;
  return `
    <div class="files">
      ${shown
        .map((f) => {
          const st = (f.status || "").toLowerCase();
          const flagCls = st.includes("add") || st === "??" || st === "a" ? "add" : st.includes("del") || st === "d" ? "del" : "mod";
          const flagTxt = flagCls === "add" ? "A" : flagCls === "del" ? "D" : "M";
          return `<span class="file-chip" title="${esc(f.path)}"><span class="file-flag ${flagCls}">${flagTxt}</span><span>${esc(f.path)}</span></span>`;
        })
        .join("")}
      ${extra > 0 ? `<span class="file-chip muted">+${extra}</span>` : ""}
    </div>
  `;
}

export function renderTimeline(
  steps: StepItem[],
  callId: string,
  expanded: boolean,
  lang: Lang,
  defaultVisible = 6
): string {
  if (!steps || steps.length === 0) return "";
  const t = L[lang];
  const canToggle = steps.length > defaultVisible;
  const visible = expanded ? steps : steps.slice(-defaultVisible);
  return `
    <div class="timeline-hdr">
      <span>${t.stepsTitle} (${steps.length})</span>
      ${
        canToggle
          ? `<button class="btn ghost" data-toggle-steps="${esc(callId)}">${expanded ? t.collapse : `${t.expandAll} (${steps.length})`}</button>`
          : ""
      }
    </div>
    <ul class="timeline">
      ${visible
        .map(
          (s) =>
            `<li class="k-${esc(s.kind || "step")}"><span class="step-time">${esc(fmtShortTime(s.ts))}</span><span class="step-text">${esc(s.label)}</span></li>`
        )
        .join("")}
    </ul>
  `;
}

export function renderPhaseBadge(call: CallRecord, lang: Lang): string {
  const phase = normalizePhase(call);
  const cls = phase === "revise" ? "warn" : phase === "review" ? "violet" : "muted";
  return `<span class="badge ${cls}">${esc(fmtPhaseLabel(call.phase, call.mode, call.revision_round, lang))}</span>`;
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
    if (adv > 0) {
      parts.push(`<span class="badge muted">${adv} ${t.advisory}</span>`);
    }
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
  stepsExpanded: boolean,
  lang: Lang
): string {
  const t = L[lang];
  const metrics = deriveMetrics(call);
  const wdName = deriveWorkdirName(call);
  const objective = (call.prompt_summary || call.prompt_preview || "").trim();
  const files = call.changed_files || [];
  const steps = call.steps || [];
  const inTok = call.usage?.input_tokens || 0;
  const cachedTok = call.usage?.cached_input_tokens || 0;
  const outTok = call.usage?.output_tokens || 0;
  const totalTok = inTok + outTok;
  const cachePct = inTok > 0 ? Math.round((cachedTok / inTok) * 100) : null;
  const extraTools = metrics.tool_calls + metrics.web_searches + metrics.images_generated;

  const hasSpotlight = Boolean(
    call.latest_thought || call.current_command || call.last_command?.command || (isActive && call.current_step)
  );

  return `
    ${objective ? `<div class="objective" title="${esc(objective)}">${esc(objective)}</div>` : ""}

    <div class="meta-pills">
      <span class="meta-pill mono">${esc(call.model || "—")} · ${esc(call.effort || "—")}</span>
      ${wdName ? `<span class="meta-pill mono" title="${esc(call.workdir || wdName)}">${esc(wdName)}</span>` : ""}
      ${call.sandbox ? `<span class="meta-pill">${esc(call.sandbox)}</span>` : ""}
      <span class="meta-pill">${call.ephemeral ? t.ephemeral : t.resumable}</span>
      ${
        totalTok > 0
          ? `<span class="meta-pill mono num">${t.tokens} ${fmtTokens(totalTok)}${cachePct !== null ? ` · ${cachePct}% ${t.cache}` : ""}</span>`
          : ""
      }
    </div>

    ${
      isActive
        ? `<div class="bar-track" style="margin-bottom:8px;"><div class="bar-fill indeterminate"></div></div>`
        : ""
    }

    ${
      hasSpotlight && isActive
        ? `<div class="spotlight">
             ${
               call.latest_thought
                 ? `<div class="spot-row"><span class="spot-tag thinking">${t.thought}</span><span class="spot-text">${esc(call.latest_thought)}</span></div>`
                 : call.current_step
                   ? `<div class="spot-row"><span class="spot-tag thinking">${t.thought}</span><span class="spot-text">${esc(call.current_step)}</span></div>`
                   : ""
             }
             ${
               call.current_command
                 ? `<div class="spot-block">
                      <div class="spot-block-hdr"><span class="spot-tag cmd">${t.runningCmd}</span></div>
                      <div class="cmd-strip">$ ${esc(call.current_command)}</div>
                    </div>`
                 : call.last_command?.command
                   ? `<div class="spot-block">
                        <div class="spot-block-hdr"><span class="spot-tag ${call.last_command.exit_code && call.last_command.exit_code !== 0 ? "err" : "ok"}">${t.lastCmd}${typeof call.last_command.exit_code === "number" ? ` · exit ${call.last_command.exit_code}` : ""}</span></div>
                        <div class="cmd-strip">${esc(call.last_command.command)}</div>
                      </div>`
                   : ""
             }
           </div>`
        : ""
    }

    <div class="counter-strip">
      <div class="counter-cell">
        <div class="counter-lbl">${t.cntThought}</div>
        <div class="counter-val">${metrics.reasoning_steps}</div>
      </div>
      <div class="counter-cell">
        <div class="counter-lbl">${t.cntCmd}</div>
        <div class="counter-val">${metrics.commands_run}${metrics.commands_failed > 0 ? `<span class="counter-sub">(${metrics.commands_failed}${t.failShort})</span>` : ""}</div>
      </div>
      <div class="counter-cell">
        <div class="counter-lbl">${t.cntFile}</div>
        <div class="counter-val">${metrics.files_touched}</div>
      </div>
      <div class="counter-cell">
        <div class="counter-lbl">${t.cntExtra}</div>
        <div class="counter-val">${extraTools}</div>
      </div>
    </div>

    ${!isActive && call.conclusion ? `<div class="conclusion-box">${esc(call.conclusion)}</div>` : ""}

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

    ${call.error ? `<div class="err-text">${esc(call.error)}</div>` : ""}

    ${
      files.length > 0
        ? `<div class="muted" style="font-size:11px;margin-top:8px;">${t.filesTitle} (${files.length})</div>${renderFileChips(files)}`
        : ""
    }

    ${renderTimeline(steps, call.call_id, stepsExpanded, lang, isActive ? 7 : 5)}
  `;
}

export function renderRunCard(
  call: CallRecord,
  isActive: boolean,
  elapsedOverride: number | null,
  stepsExpanded: boolean,
  lang: Lang
): string {
  const t = L[lang];
  const badgeCls = isActive ? "running" : call.ok ? "ok" : "err";
  const badgeLbl = isActive ? fmtActivityLabel(call.activity, lang) : call.ok ? t.done : t.failed;
  const dur = isActive
    ? fmtDuration(elapsedOverride !== null ? elapsedOverride : call.elapsed_sec)
    : fmtDuration(call.duration_sec);

  return `
    <div class="card ${isActive ? "active-card" : ""}">
      <div class="card-hdr">
        <div class="card-title-group">
          <span class="card-title">${esc(call.alias || call.call_id)}</span>
          ${renderPhaseBadge(call, lang)}
          ${!isActive ? renderOutcomeBadges(call, lang) : ""}
        </div>
        <span class="badge ${badgeCls} num"><span class="dot"></span>${esc(badgeLbl)} · ${esc(dur)}</span>
      </div>
      ${renderRunDetailBody(call, isActive, stepsExpanded, lang)}
    </div>
  `;
}
