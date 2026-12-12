// Exercise the same TypeScript renderers as both MCP views, without an MCP host or network.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import { build } from "esbuild";
import { fileURLToPath } from "node:url";

const { outputFiles } = await build({
  entryPoints: [fileURLToPath(new URL("../src/components.ts", import.meta.url))],
  bundle: true, write: false, format: "esm", platform: "node", target: "es2020",
});
const ui = await import("data:text/javascript;base64," + Buffer.from(outputFiles[0].contents).toString("base64"));
const flow = {
  stage: "audit", route: "build", audit_round: 1, audit_limit: 2, recorded_stage: "paused",
  problem: "no <proof>", round: 2, limit: 3,
};
const task = {
  task_id: "1", goal: "A < B", workdir_name: "demo", stage: "paused", route: "build",
  dual_approved: false, running: false, discussions: 3, discussion_limit: 3, audits: 1, audit_limit: 2,
  criteria_count: 4, outputs: ["a.py", "b.py"], outputs_count: 12, blocking_count: 1, advisory_count: 2,
  problem: "bad <evidence>", next: "check the source", paused_phase: "audit",
  models: { worker: "astra", work_effort: "high", reviewer: "sol", review_effort: "medium", reason: "speed & scope" },
};
const call = {
  workflow: flow, sandbox: "read-only", review_summary: { verdict: "request_changes", blocking_count: 2, advisory_count: 3 },
};

test("all windows, countdown, including zero credits", () => {
  const quota = { available: true, reset_credits_available: 0, windows: ["5h","7d","30d"].map((label, i) => ({
    label, remaining_percent: 70 - i, used_percent: 30 + i, resets_at: Date.now() / 1000 + 500,
  })) };
  const html = ui.renderQuotaRibbon(quota, "zh");
  for (const text of ["5h", "7d", "30d", "70%", "69%", "68%", "后重置", "重置 0 次"]) assert.ok(html.includes(text), text);
  assert.equal((html.match(/bar-track/g) || []).length, 3);
  assert.match(html,/aria-valuenow="70"/);
  assert.match(html,/width:70%/);
  assert.match(ui.renderQuotaRibbon({ ...quota, reset_credits_available: 2 }, "en"), /2 resets/);
});

test("recorded state does not replace the actual outcome or verification", () => {
  const badges = ui.renderOutcomeBadges(call, "zh");
  for (const label of ["已暂停", "需修改 (2 阻断)", "3 建议"]) assert.ok(badges.includes(label), label);
  const accepted = ui.renderOutcomeBadges({ workflow: { ...flow, problem: null, recorded_stage: "complete", dual_approved: true },
    review_summary: { verdict: "approve" } }, "zh");
  assert.match(accepted, /产物已双审.*审查通过/);
  for (const verified of [true, false]) {
    const html = ui.renderOutcomeBadges({ workflow: { ...flow, problem: null, recorded_stage: "finish" }, verification: { verified } }, "zh");
    assert.match(html, /待 Gemini 验收/);
    assert.ok(html.includes(verified ? "已验证" : "未验证"));
  }
});

test("missing approval, blockers and pauses cannot become joint acceptance", () => {
  const complete = { recorded_stage: "complete", stage: "audit" };
  for (const record of [{ workflow: complete }, { workflow: { ...complete, dual_approved: true }, status: "blocked" },
    { ...call, workflow: { ...complete, dual_approved: true } }]) {
    assert.doesNotMatch(ui.renderOutcomeBadges(record, "zh"), /产物已双审/);
  }
  for (const stage of ["paused", "complete", "agree"]) {
    const html = ui.renderWorkflowOverview({ ...task, stage, dual_approved: true }, "zh");
    assert.doesNotMatch(html, /已双审通过/);
    assert.ok((html.match(/data-progress-step="done"/g) || []).length < 5);
  }
  assert.doesNotMatch(ui.renderStatusBadge({ ok: true, status: "blocked" }, false, null, "zh"), /已完成/);
  assert.doesNotMatch(ui.renderOutcomeBadges({ workflow: { recorded_stage: "audit" } }, "zh"), /待 Gemini 验收/);
});

test("review evidence, origin, pending host check and in-flight round stay distinct", () => {
  const pending = { ...task, stage: "verify", user_steps: ["U0", "U57"], check_step: 0, reads_count: 2 };
  const html = ui.renderWorkflowOverview(pending, "zh");
  for (const label of ["待 Gemini 复测", "U0", "U57", "已读 2", "复测 #0", "终审与定稿"]) assert.ok(html.includes(label), label);
  const running = ui.renderWorkflowOverview({ ...pending, running: true, running_phase: "consult" }, "en");
  assert.match(running, /data-progress-step="current" aria-current="step">\s*<span>1/);
  assert.doesNotMatch(running, /data-progress-step="done"/);
});

test("call usage distinguishes reported zeroes from missing data and never adds cached tokens twice", () => {
  const html = ui.renderRunDetailBody({ usage: { input_tokens: 150, cached_input_tokens: 70, output_tokens: 0 } }, false, false, "zh");
  for (const label of ["Token 150", "输入 150", "缓存 70", "输出 0"]) assert.ok(html.includes(label), label);
  assert.match(ui.renderRunDetailBody({}, false, false, "zh"), /用量未上报/);
  assert.doesNotMatch(ui.renderQuotaRibbon({ available: false, reason: "<offline>" }, "zh"), /offline/);
});

test("call details include route, audit ordinal, sandbox, session and escaped problem", () => {
  const phase = ui.renderPhaseBadge(call, "zh");
  assert.match(phase, /成果审核 1\/2/);
  assert.match(phase, /技术实施/);
  assert.match(ui.renderInfoBlocks(call, "zh"), /只读/);
  const writable = ui.renderInfoBlocks({ ...call, ephemeral: true, sandbox: "workspace-write" }, "zh");
  assert.match(writable, /可写/);
  assert.match(writable, /单次/);
  const html = ui.renderRunDetailBody(call, false, false, "zh");
  assert.ok(html.includes("no &lt;proof&gt;"));
  assert.doesNotMatch(html, /<proof>/);
});

test("top status does not report idle between calls", () => {
  for (const [stage, text] of Object.entries({ agree: "待合并方案", work: "待实施", audit: "待验收",
                                              finish: "待 Gemini 验收", paused: "已暂停" })) {
    assert.ok(ui.renderTopStatus({ ...task, stage }, 0, "zh").includes(text), stage);
  }
  assert.match(ui.renderTopStatus(undefined, 0, "zh"), /空闲/);
  assert.match(ui.renderTopStatus(task, 1, "zh"), /运行中/);
  assert.match(ui.renderTopStatus({ ...task, running: true, stage: "start" }, 0, "zh"), /运行中/);
});

test("overview shows five steps, counts, actual models, blockers and suggested action", () => {
  const html = ui.renderWorkflowOverview(task, "zh");
  for (const text of ["技术实施", "已暂停", "独立评估", "方案核准", "成果复核", "双方验收",
    "讨论 3/3", "复核 1/2", "验收标准 4 项", "产出 12", "astra · high", "sol · medium",
    "speed &amp; scope", "bad &lt;evidence&gt;", "check the source", "1 阻断", "2 建议"]) {
    assert.ok(html.includes(text), text);
  }
  assert.equal((html.match(/data-progress-step/g) || []).length, 5);
  assert.match(html, /data-progress-step="paused"/);
  assert.doesNotMatch(html, /<evidence>/);
  const done = { ...task, problem: null, stage: "complete", blocking_count: 0, dual_approved: true };
  const accepted = ui.renderWorkflowOverview(done, "zh");
  assert.match(accepted, /已双审通过/);
  assert.equal((accepted.match(/data-progress-step="done"/g) || []).length, 5);
  const writing = ui.renderWorkflowOverview({ ...done, route: "write", stage: "finish", dual_approved: false }, "zh");
  assert.match(writing, /严谨写作/);
  assert.match(writing, /主笔/);
  assert.doesNotMatch(writing, /astra/);
  const direct = ui.renderWorkflowOverview({ ...done, route: "direct", stage: "direct", dual_approved: false }, "zh");
  assert.match(direct, /直接处理/);
  assert.doesNotMatch(direct, /已双审通过|astra|sol · medium/);
  assert.equal(ui.renderWorkflowOverview(undefined, "zh"), "");
});

test("sidebar and dashboard use one effective configuration", () => {
  const config = { model: "test", sandbox: "workspace-write", ephemeral: false, discussion_limit: 3, audit_limit: 2 };
  const html = ui.renderConfig(config, "zh");
  for (const text of ["按任务选择复核模型和推理强度", "讨论 ≤ 3 轮 · 复核 ≤ 2 轮", "可写", "可续聊", "≥ high"])
    assert.ok(html.includes(text), text);
});

// Exercise the published IIFE, including the real SDK's initialize/tools/call exchange.
// No browser, subscriber account or host files are needed for this smoke test.
async function mount(view, theme) {
  const html = readFileSync(new URL("../dist/" + view + ".html", import.meta.url), "utf8");
  const script = html.slice(html.lastIndexOf("<script>") + 8, html.lastIndexOf("</script>"));
  const listeners = {}, buttons = {}, attrs = {};
  const root = { innerHTML: "", querySelectorAll: () => [] };
  const bounds = () => ({ width: 320, height: 760 });
  const doc = {
    documentElement: { style: {}, setAttribute(k, value) { attrs[k] = value; }, getBoundingClientRect: bounds },
    body: { getBoundingClientRect: bounds },
    getElementById: (id) => id === "root" ? root : { addEventListener(name, fn) { buttons[id] = fn; } },
  };
  const snapshot = {
    workflows: [{ ...task }], active_calls: [], recent_calls: [{ ...call, call_id: "one", ok: true }],
    config: { model: "astra", sandbox: "read-only", ephemeral: false },
  };
  const quota = { available: true, reset_credits_available: 1, windows: ["5h", "7d"].map(
    label => ({ label, used_percent: 10, remaining_percent: 90 })) };
  const parent = {
    postMessage(msg) {
      if (msg.id == null) return;
      const result = msg.method === "ui/initialize" ? {
        protocolVersion: msg.params.protocolVersion, hostInfo: { name: "fixture", version: "1" },
        hostCapabilities: { serverTools: {} }, hostContext: { theme, locale: "zh-CN", displayMode: "inline" },
      } : { content: [], structuredContent: msg.params.name === "codex_bridge_app_quota" ? quota : snapshot };
      setImmediate(() => listeners.message({ source: parent, data: { jsonrpc: "2.0", id: msg.id, result } }));
    },
  };
  const ctx = {
    parent, top: parent, document: doc, navigator: { language: "zh" },
    addEventListener(k, f) { listeners[k] = f; }, removeEventListener() {},
    setInterval() {}, clearInterval() {}, setTimeout() {}, clearTimeout() {},
    ResizeObserver: class { observe() {} }, requestAnimationFrame: (f) => f(),
    URL, URLSearchParams, performance, TextEncoder, TextDecoder, AbortController, Event, EventTarget,
  };
  ctx.window = ctx;
  ctx.self = ctx;
  runInNewContext(script, ctx, { filename: view + ".html", timeout: 3000 });
  const flush = async () => {
    for (let i = 0; i < 5; i++) await new Promise(resolve => setImmediate(resolve));
  };
  await flush();
  assert.equal(attrs["data-theme"], theme);
  assert.match(root.innerHTML, /默认沙箱 · 只读/);
  assert.match(root.innerHTML, /成果审核 1\/2/);
  assert.match(root.innerHTML, /需修改 \(2 阻断\)/);
  assert.match(root.innerHTML, /7d/);
  return { root, buttons, snapshot, flush };
}

test("built sidebar refreshes pending state, theme, labels and language without a running call", async () => {
  const { root, buttons, snapshot, flush } = await mount("sidebar", "dark");
  assert.match(root.innerHTML, /已暂停/);
  assert.doesNotMatch(root.innerHTML, /当前空闲/);
  snapshot.workflows = [{ ...task, stage: "finish", problem: null, blocking_count: 0 }];
  buttons["btn-refresh"]();
  await flush();
  assert.match(root.innerHTML, /待 Gemini 验收/);
  buttons["btn-lang"]();
  assert.match(root.innerHTML, /Latest workflow/);
  assert.match(root.innerHTML, /Gemini to accept/);
});

test("built dashboard shows the same review badges and effective config in light mode", async () => {
  const { root } = await mount("dashboard", "light");
  assert.match(root.innerHTML, /最近协作/);
  assert.match(root.innerHTML, /bad &lt;evidence&gt;/);
  assert.match(root.innerHTML, /讨论 ≤ 3 轮 · 复核 ≤ 2 轮/);
});

test("a past privacy pause is collapsible and distinct from reaching the round limit", async () => {
  const { root, buttons, snapshot, flush } = await mount("sidebar", "light");
  const paused = { ...task, pause_kind: "privacy", problem: "Potential private material.", problem_zh: "检查到私密信息",
    next_zh: "仅在本地处理", goal: "本轮任务目标" };
  snapshot.workflows = [paused];
  snapshot.recent_calls[0].workflow = { ...flow, id: task.task_id, goal: paused.goal, problem: paused.problem,
    pause_kind: "privacy", selection_reason: task.models.reason };
  buttons["btn-refresh"]();
  await flush();
  assert.match(root.innerHTML, /<details class="past-task" data-key="past-1"><summary>/);
  for (const text of ["本轮任务目标", "内容检查暂停", "检查到私密信息", "仅在本地处理", "speed &amp; scope", "Gemini 的选型依据"]) {
    assert.equal(root.innerHTML.split(text).length, 2, text);
  }
  assert.doesNotMatch(root.innerHTML, /待裁决|Potential private|当前协作/);
  for (const [pause_kind, label] of [["limit", "待裁决"], ["interrupted", "运行中断"], ["manual", "手动暂停"]]) {
    assert.ok(ui.renderWorkflowOverview({ ...task, pause_kind }, "zh").includes(label));
  }
});

test("a completed task never displaces a live workflow, or appears as an unrelated call's task", async () => {
  const { root, buttons, snapshot, flush } = await mount("sidebar", "light");
  const previous = { ...task, goal: "Old goal", stage: "complete", problem: null, blocking_count: 0, dual_approved: true };
  const active = { ...task, goal: "New goal", stage: "start", running_phase: "consult", running: true, task_id: "2" };
  snapshot.workflows = [previous, active];
  buttons["btn-refresh"]();
  await flush();
  assert.match(root.innerHTML, /New goal/);
  assert.doesNotMatch(root.innerHTML, /Old goal|已双审通过/);
  snapshot.workflows = [previous];
  snapshot.active_calls = [{ call_id: "other" }];
  buttons["btn-refresh"]();
  await flush();
  assert.doesNotMatch(root.innerHTML, /Old goal|已双审通过/);
});

test("time chart separates plan, implementation and review, ignoring missing durations", () => {
  const record = (stage, duration_sec) => ({ workflow: { stage }, duration_sec });
  const html = ui.renderTiming([record("consult", 1), record("plan", 1), record("work", 5),
    record("audit", 3), record("audit", 0), record("work", -1), record("plan", undefined)], "zh");
  for (const label of ["最近 4 次", "width:10%", "width:50%", "width:30%", "独立评估", "方案讨论", "技术实施", "成果复核"])
    assert.ok(html.includes(label), label);
  assert.equal(ui.renderTiming([], "en"), "");
});

test("single quota ring shows the remaining value once and labels its period", () => {
  const html = ui.renderQuotaRibbon({ available: true, windows: [{ label: "Weekly (7d)", remaining_percent: 82 }] }, "zh");
  assert.ok(html.includes("每周额度剩余"));
  assert.equal((html.match(/>82%</g) || []).length, 1);
  assert.doesNotMatch(html, /剩余 82%/);
});

test("bounded full title, separate rounds, real blocker previews and overflow count", () => {
  const html = ui.renderWorkflowOverview({...task, budget_version:2, assessments:1, repairs:1,
    goal:"长标题".repeat(35), blockers:["Check lag <test>"], pause_kind:"limit", paused_phase:"plan"},"zh");
  for (const label of ["goal-more","展开目标","方案待确认","Check lag &lt;test&gt;","独立评估 ✓","返工核对 1/2","+10"]) assert.ok(html.includes(label), label);
  assert.doesNotMatch(html, /<test>/);
  assert.doesNotMatch(ui.renderPhaseBadge({workflow:{stage:"consult",budget_version:2,round:0,limit:3}}, "zh"), /0\/3/);
  assert.match(ui.renderPhaseBadge({workflow:{stage:"plan",repair_round:1}}, "zh"), /返工核对 1\/2/);
});

test("quota failures do not expose internal service details, expired data has a visible label", () => {
  const hint = ui.renderQuotaRibbon({ available:false, reason:"-32603 invalid endpoint" }, "zh");
  assert.doesNotMatch(hint,/32603|endpoint/);
  assert.match(hint,/重试/);
  assert.match(ui.renderQuotaRibbon({ available:true, stale:true, windows:[{label:"7d",remaining_percent:36}] }, "zh"),/上次成功读取/);
});

test("both views can pin a task and automatically recover when it expires", async () => {
  for (const name of ["sidebar","dashboard"]) {
    const { root, buttons, snapshot, flush } = await mount(name,"light");
    snapshot.workflows = [task, {...task,task_id:"other",goal:"Pinned demo"}];
    buttons["btn-refresh"](); await flush();
    assert.match(root.innerHTML,/task-picker/);
    buttons["task-picker"]({target:{value:"other"}});
    assert.match(root.innerHTML,/Pinned demo/);
    assert.match(root.innerHTML,/恢复跟随/);
    snapshot.workflows=[task]; buttons["btn-refresh"](); await flush();
    assert.doesNotMatch(root.innerHTML,/Pinned demo|恢复跟随/);
  }
});
test("legacy counters, earlier tasks and repair hints stay explicit; privacy pauses hide both fields", () => {
  const history = {...task, archived:true, budget_version:1, fix_hints:["Try <counterexample>"],blockers:["blocked"]};
  const view = ui.renderWorkflowOverview(history,"zh",true);
  for (const value of ["历史任务","含评估","查看修正建议","Try &lt;counterexample&gt;"]) assert.ok(view.includes(value),value);
  assert.doesNotMatch(ui.renderWorkflowOverview({...history,pause_kind:"privacy"},"zh"),/Try|counterexample|blocked/);
  const live=ui.renderWorkflowOverview({...task,budget_version:2,assessments:1,assessed:false,stage:"start",running:true},"zh");
  assert.doesNotMatch(live,/独立评估 ✓/);
});
test("a signed review is distinguished from a release decision and repairs have separate timing", () => {
  const approved = { ...task, goal:"复审当前组件",stage:"complete",dual_approved:true,blocking_count:0,problem:null };
  assert.match(ui.renderWorkflowOverview(approved,"zh"),/请看复审结论/);
  const chart=ui.renderTiming([{duration_sec:20,workflow:{stage:"plan",repair_round:1}},
    {duration_sec:60,workflow:{stage:"consult"}}],"zh");
  assert.match(chart,/返工核对/);
  assert.match(chart,/独立评估/);
  assert.doesNotMatch(chart,/方案讨论/);
});

test("use end-to-end call time without double-counting Codex or legacy overhead", () => {
  const call={total_sec:81.5, duration_sec:30.9, snapshot_sec:50.2, workflow:{stage:"work"}};
  assert.match(ui.renderStatusBadge(call,false,null,"zh"),/1m 22s/);
  const body=ui.renderRunDetailBody(call,false,false,"zh");
  for(const label of ["Codex 31s", "工作区检查 50s"]) assert.ok(body.includes(label),label);
  const old={started_at:"2026-01-01T00:00:00Z",finished_at:"2026-01-01T00:01:00Z",duration_sec:40};
  assert.match(ui.renderStatusBadge(old,false,null,"zh"),/1m 0s/);
  assert.match(ui.renderTiming([call],"zh"),/1m 22s/);
  assert.match(ui.renderStatusBadge({duration_sec:119.9},false,null,"en"),/2m 0s/);
  assert.match(ui.renderStatusBadge({duration_sec:13,total_sec:-2},false,null,"en"),/13s/);
  assert.doesNotMatch(ui.renderRunDetailBody({duration_sec:4},false,false,"zh"),/工作区检查/);
});
