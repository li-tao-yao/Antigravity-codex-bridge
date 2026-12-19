import { Access, esc, fmtDateTime, fmtDuration, Lang, permissionLabel, WorkflowSummary } from "./shared";

type Choices = {accepted?: string[], declined?: string[], notes?: string[]};
type IssueDecision = {id: string; status: "resolved" | "declined" | "remaining"; reason?: string};
export interface Edition {
  attachments?: string[]; important_changes?: string[]; issue_resolutions?: IssueDecision[];
  models?: WorkflowSummary["models"]; decision_reason?: string;
  permissions?: Access;
  round: number; summary: string; duration?: number; ready?: boolean;
  important: string[]; improvements: string[]; optional: string[]; checks: string[];
  changes?: { path: string; status: string }[]; decisions?: Choices;
}
export interface StudioFields {
  attachments?: string[]; issue_resolutions?: IssueDecision[];
  next_exchange?: string; monitor_warning?: string; decision_reason?: string;
  permissions?: Access;
  history?: Edition[]; format?: string; summary?: string; round?: number; limit?: number;
  additional_problems?: string[]; resolution?: string; remaining?: string[]; review_pending?: string[]; important_files?: string[]; checks?: string[]; decisions?: Choices;
  selected_round?: number; outcome?: string; can_stop?: boolean; stop_requested?: boolean;
}

type Icon = typeof import("./components").icon;

function effortOrigin(source: string | null | undefined, lang: Lang) {
  const names: Record<string, [string,string]> = {
    gemini: ["Gemini 自选","Gemini choice"], user: ["用户指定","User choice"],
    inherited: ["沿用上轮","Inherited"], minimum: ["执行下限","Build minimum"],
    complexity: ["按 Gemini 难度判断换算","From Gemini’s complexity rating"],
    fallback: ["插件兜底","Fallback"]
  };
  return source && Object.hasOwn(names,source) ? names[source][lang === "zh" ? 0 : 1] : "";
}

function telemetry(task: WorkflowSummary, lang: Lang, icon: Icon) {
  if (task.route === "direct") return "";
  const zh = lang === "zh", write = task.route === "write";
  const models = task.models || {};
  // Older snapshots can store the active model in only one of the two slots.
  const review = write ? !!models.reviewer || !models.worker : !models.worker && !!models.reviewer;
  const model = review ? models.reviewer : models.worker;
  const effort = review ? models.review_effort : models.work_effort;
  const origin = effortOrigin(models.effort_source,lang);
  const history = task.history || [];
  const timed = history.length && history.every(row => Number.isFinite(row.duration) && row.duration! >= 0);
  const duration = timed ? fmtDuration(history.reduce((sum, row) => sum + row.duration!, 0)) : "—";
  const access = task.permissions;
  const count = Number(access?.additional_count) || 0;
  const scope = access?.sandbox === "danger-full-access" ? "full"
    : access?.sandbox === "workspace-write" ? access.network_access ? "network" : "write" : "read";
  return `<div class="studio-telemetry">
    <section class="studio-model">
      <h3>${icon("chip")}${write ? (zh?"审阅模型":"Review model") : (zh?"执行模型":"Build model")}</h3>
      <div class="studio-model-value"><strong>${esc(model || "GPT")}</strong>
        ${effort ? `<span class="studio-effort" data-effort="${esc(effort)}">${esc(effort)}</span>` : ""}</div>
      ${origin ? `<span class="studio-duration">${esc(origin)}</span>` : ""}
      <span class="studio-duration">${icon("clock")}${zh?"GPT 用时":"GPT time"} ${esc(duration)}</span>
    </section>
    ${access ? `<section class="studio-access" data-scope="${scope}">
      <h3>${icon("shield")}${access.confirmed ? (zh?"实际权限":"Verified access") : (zh?"派工权限":"Requested access")}
        ${access.confirmed ? icon("done") : ""}</h3>
      <strong>${permissionLabel(access, lang, write)}</strong>
      ${count > 0 ? `<span class="studio-folders">${icon("folder")}${zh?`另含 ${count} 个绑定目录`:`+${count} bound folder${count === 1 ? "" : "s"}`}</span>` : ""}
    </section>` : ""}
  </div>`;
}

function filePath(path: string) {
  const split = Math.max(path.lastIndexOf("/"), path.lastIndexOf("\\")) + 1;
  return `<code>${esc(path.slice(0, split))}<b>${esc(path.slice(split))}</b></code>`;
}

export function renderStudio(task: WorkflowSummary, lang: Lang, icon: Icon) {
  const pick = (zh: string, en: string) => lang === "zh" ? zh : en;
  const write = task.route === "write", direct = task.route === "direct";
  const done = task.stage === "complete" || direct;
  const waiting = task.stage === "interrupted", stopped = task.stage === "cancelled";
  const history = task.history || [], latest = history[history.length-1];
  const state = stopped ? "ended" : waiting ? "interrupted"
    : done ? (task.outcome === "attention" || task.outcome === "unchecked" ? "attention" : "delivered")
    : task.running ? "running" : "decide";
  const titles = {
    ended: pick("已结束","Ended"), interrupted: pick("调用中断","Interrupted"),
    attention: task.outcome === "unchecked" ? pick("版本已保留 · 待核实","Saved · check pending") : pick("有待确认项","Needs attention"),
    delivered: pick("已交付","Delivered"),
    running: write ? pick("GPT 正在审阅","GPT reviewing") : pick("GPT 正在实现","GPT building"),
    decide: write ? pick("Gemini 正在取舍","Gemini deciding") : pick("等待 Gemini 实测","Gemini to test"),
  };
  const noResult = !direct && !history.length && (done || waiting) && !task.round;
  const title = noResult ? (done ? pick("Gemini 单独收尾","Gemini only") : pick("GPT 未返回成果","No GPT result"))
    : task.stop_requested && !done && !waiting && !stopped ? pick("本轮后结束","Ending after this round") : titles[state];
  const mode = direct ? pick("直接处理","Direct") : write ? pick("严谨写作","Writing") : pick("技术实施","Build");
  const stops = write ? [pick("初稿","Draft"),pick("审阅","Feedback"),pick("修订","Revise"),pick("交付","Deliver")]
    : [pick("设计","Design"),pick("实现","Build"),pick("实测","Test"),pick("交付","Deliver")];
  const current = done ? 3 : task.running || waiting ? 1 : 2;
  const key = esc(task.task_id);
  const count = (n: number) => `<span class="studio-count">${esc(n)}</span>`;
  function points(label: string, list: string[] = [], tone = "") {
    if (!list.length) return "";
    const mark = tone === "chosen" ? "done" : tone === "kept" ? "restore"
      : tone === "attention" || tone === "alert" ? "warning" : "info";
    return `<section class="studio-points ${tone}"><h3>${icon(mark)}${label}${count(list.length)}</h3>
      <ul>${list.map(item => `<li>${esc(item)}</li>`).join("")}</ul></section>`;
  }
  function choices(row?: Choices) {
    const cards = points(pick("采纳","Applied"), row?.accepted, "chosen")
      + points(pick("保留原方案","Kept original"), row?.declined, "kept")
      + points(pick("取舍说明","Decision notes"), row?.notes);
    return cards ? `<div class="studio-decisions">${cards}</div>` : "";
  }
  function resolutions(rows: IssueDecision[] = []) {
    const status = {resolved:pick("已解决","Resolved"),declined:pick("不采纳","Declined"),remaining:pick("留项","Open")};
    return points(pick("逐项处置","Issue decisions"),rows.map(row =>
      [row.id,status[row.status],row.reason].filter(Boolean).join(" · ")));
  }
  const marks = {brief:"file", checks:"inspect", feedback:"pen", files:"folder", attachments:"folder", versions:"layers"} as const;
  function fold(id: keyof typeof marks, label: string, total: number, content: string) {
    return content ? `<details data-key="studio-${key}-${id}">
      <summary>${icon(marks[id])}${label}${count(total)}${icon("chevron")}</summary>
      <div class="studio-detail">${content}</div></details>` : "";
  }
  function changes(rows: Edition["changes"] = []) {
    if (!rows.length) return "";
    return `<section class="studio-changes"><h3>${icon("swap")}${pick("文件变化","Changes")}${count(rows.length)}</h3>
      ${rows.map(({path, status}) => {
        const kind = status === "new" ? "added" : status;
        const label = kind === "added" ? pick("新增","Added") : kind === "deleted" ? pick("删除","Deleted")
          : kind === "modified" ? pick("修改","Modified") : pick("改动", status);
        return `<div><span data-change="${esc(kind)}">${esc(label)}</span>${filePath(path)}</div>`;
      }).join("")}</section>`;
  }
  const versions = history.slice().reverse().map(row => `<article>
    <div class="studio-version">
      <b>${esc(pick("第 "+row.round+" 版","Version "+row.round))}</b>
      ${row.round === task.selected_round ? `<strong>${icon("done")}${pick("交付选用","Selected")}</strong>` : ""}
      ${typeof row.duration === "number" ? `<small>${icon("clock")}${esc(fmtDuration(row.duration))}</small>` : ""}
    </div>
    ${row.models?.effort_source ? `<p>${esc([row.models.worker || row.models.reviewer,
      row.models.work_effort || row.models.review_effort,effortOrigin(row.models.effort_source,lang),
      row.models.reason].filter(Boolean).join(" · "))}</p>` : ""}
    ${row.decision_reason ? `<p>${esc(row.decision_reason)}</p>` : ""}
    <p>${esc(row.summary)}</p>
    ${choices(row.decisions)}
    ${resolutions(row.issue_resolutions)}
    ${points(pick("主要修改与取舍","Changes and trade-offs"),row.important_changes)}
    ${points(pick("本轮附件","Round attachments"),row.attachments)}
    ${points(pick("当时的重要问题","Important at this point"),row.important,"attention")}
    ${points(pick("GPT 的检查","GPT checks"),row.checks)}
    ${changes(row.changes)}
  </article>`).join("");
  const files = task.outputs || [];
  const attachments = task.attachments || [];
  const fileList = (names: string[]) => names.length ?
    `<div class="studio-files">${names.map(f => `<div>${icon("file")}${filePath(f)}</div>`).join("")}</div>` : "";
  const feedback = points(pick("改进建议","Improvements"), latest?.improvements)
    + points(pick("可选优化","Optional"),latest?.optional);
  const checks = points(pick("Gemini 实测","Gemini checks"),task.checks,"chosen")
    + (task.resolution ? points(pick("处理依据","Resolution"),[task.resolution],"chosen") : "");
  const summary = task.summary || latest?.summary;
  const fallback = direct ? pick("Gemini 直接处理。","Handled by Gemini.")
    : write ? pick("Gemini 主创，GPT 检查关键问题。","Gemini creates, GPT checks.")
    : pick("GPT 设计、实现并自测，Gemini 独立验收。","GPT designs, builds and tests. Gemini verifies.");
  const preview = history.length || files.length ? `<button data-preview="${key}">${icon("preview")}${pick("查看当前成果","Preview")}</button>` : "";
  return `<section class="studio" data-state="${state}">
    <header>
      <div class="studio-status">
        <b><i></i>${title}</b><span class="studio-mode">${mode}</span>
        <span class="studio-round">${noResult ? pick("GPT 未完成首轮","First round incomplete") : direct ? "Gemini" : esc(done || stopped ? pick(`共 ${task.round || 0} 轮`,`${task.round || 0} round${task.round === 1 ? "" : "s"}`) : pick(`第 ${task.round || 0} 轮 · 最多 ${task.limit ?? "—"} 轮`,`Round ${task.round || 0} · Max ${task.limit ?? "—"}`))}</span>
      </div>
      <h2 title="${esc(task.goal)}">${esc(task.goal || task.format)}</h2>
      <div class="studio-meta">
        ${task.format ? `<span class="studio-format">${esc(task.format)}</span>` : ""}
        ${task.workdir_name ? `<span>${icon("folder")}${esc(task.workdir_name)}</span>` : ""}
        ${task.updated_at ? `<time>${icon("clock")}${esc(fmtDateTime(task.updated_at,lang))}</time>` : ""}
      </div>
      ${direct || noResult ? "" : `<ol>${stops.map((name,i) => `<li class="${i<current || done?"past":i===current?"here":""}" ${i===current?'aria-current="step"':""}><i></i>${name}</li>`).join("")}</ol>`}
    </header>
    <div class="studio-body">
      ${telemetry(task, lang, icon)}
      <section class="studio-result-card">
        <div class="studio-actions">
          <h3>${icon(state==="delivered"?"done":"layers")}${done?pick("交付说明","Result"):task.running?pick("当前进度","Progress"):pick("本轮成果","Current result")}</h3>
          ${preview}
        </div>
        <p>${summary ? (task.running?pick("上一版　","Previous · "):"") + esc(summary) : fallback}</p>
      </section>
      ${!direct && task.models?.effort_source && task.models.reason ? points(pick("选档依据","Effort rationale"),[task.models.reason]) : ""}
      ${!direct && task.decision_reason ? points(done ? pick("收尾依据","Why finish") : pick("本次取舍","Why this exchange"),[task.decision_reason]) : ""}
      ${task.next_exchange && !done && !waiting ? points(pick("交给 Gemini","Next for Gemini"),[task.next_exchange]) : ""}
      ${task.monitor_warning ? points(pick("进度记录","Monitor"),[task.monitor_warning]) : ""}
      ${task.problem ? points(pick("异常提示","Issue"),[task.problem,...(task.additional_problems || [])],"alert") : ""}
      ${points(pick("需要关注","Needs attention"),(task.remaining || latest?.important || []).filter(v=>v!==task.problem),"attention")}
      ${points(pick("GPT 另提 · 待核对","Additional GPT concerns"),task.review_pending,"attention")}
      ${points(pick("重要文件变动","Important changes"),task.important_files,"attention")}
      ${choices(task.decisions)}
      ${resolutions(task.issue_resolutions)}
      ${task.goal.length > 28 ? fold("brief",pick("任务要求","Brief"),1,`<p>${esc(task.goal)}</p>`) : ""}
      ${fold("checks",pick("验证与依据","Checks & reasoning"),(task.checks?.length || 0) + Number(!!task.resolution),checks)}
      ${fold("feedback",pick("GPT 的建议","GPT suggestions"),(latest?.improvements?.length || 0)+(latest?.optional?.length || 0),feedback)}
      ${fold("files",pick("成果文件","Deliverables"),task.outputs_count ?? files.length,fileList(files))}
      ${fold("attachments",pick("辅助附件","Supporting files"),attachments.length,fileList(attachments))}
      ${fold("versions",pick("版本与取舍记录","Versions & choices"),history.length,versions)}
      ${!direct && task.can_stop && !task.archived ? `<footer><button data-end-task="${key}">${icon("stop")}${pick("本轮后结束","End after round")}</button></footer>` : ""}
    </div></section>`;
}

export function bindStudio(root: HTMLElement, lang: Lang, send: (id:string)=>Promise<void>,
                           preview: (id:string)=>Promise<Record<string,unknown>>) {
  root.querySelectorAll<HTMLButtonElement>("[data-preview]").forEach(button=>{
    button.addEventListener("click",async()=>{
      const zh = lang==="zh";
      const modal = document.createElement("dialog");
      modal.className = "studio-dialog";
      modal.innerHTML = `<form method="dialog"><b>${zh?"成果预览":"Preview"}</b><button>${zh?"关闭":"Close"}</button></form><section></section>`;
      document.body.appendChild(modal);
      modal.addEventListener("close",()=>modal.remove(),{once:true});
      modal.showModal();
      const body = modal.querySelector("section")!;
      body.textContent = zh?"正在获取当前版本…":"Opening version…";
      try {
        const data = await preview(button.dataset.preview!);
        const files = Array.isArray(data.files) ? data.files : [];
        const handoffs = Array.isArray(data.handoffs) ? data.handoffs : [];
        body.innerHTML = `<p>${esc(data.text || data.summary || (zh?"尚未返回内容":"No result yet"))}</p>
          ${data.truncated?`<small>${zh?"内容较长，完整版本见对话。":"See conversation for full text."}</small>`:""}
          ${files.length?`<h3>${zh?"工作区文件 · 可复制路径":"Workspace files · copy path"}</h3>`:""}
          ${files.map(f=>`<code>${esc(f)}</code>`).join("")}
          ${handoffs.length?`<h3>${zh?"双方交接文档 · 可复制路径":"Handoff documents"}</h3>`:""}
          ${handoffs.map(f=>`<code>${esc(f)}</code>`).join("")}`;
      } catch {
        body.textContent = zh?"暂时无法获取。请在当前对话查看文件。":"Please check the conversation for files.";
      }
    });
  });

  root.querySelectorAll<HTMLButtonElement>("[data-end-task]").forEach(button=>{
    button.addEventListener("click",async()=>{
      button.disabled = true;
      try {
        await send(button.dataset.endTask!);
        button.textContent = lang==="zh"?"已要求收尾":"Ending requested";
      } catch {
        button.textContent = lang==="zh"?"未成功 · 重试":"Retry";
        button.disabled = false;
      }
    });
  });
}
