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
  const intervals = new Map();
  const clock = { dataset: { liveElapsed: "live" }, textContent: "" };
  const trace = { dataset: { toggleTrace: "live" }, addEventListener(name, fn) { buttons.trace = fn; } };
  const root = { innerHTML: "", querySelectorAll(sel) {
    if (sel === "[data-live-elapsed]") return [clock];
    if (sel === "[data-toggle-trace]" && this.innerHTML.includes('data-toggle-trace="live"')) return [trace];
    return [];
  } };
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
    setInterval(fn, ms) { intervals.set(ms, fn); }, clearInterval() {}, setTimeout() {}, clearTimeout() {},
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
  return { root, buttons, snapshot, flush, intervals, clock };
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

test("elapsed time updates only its own text, without replacing the trace", async () => {
  const { root, buttons, snapshot, flush, intervals, clock } = await mount("sidebar", "dark");
  snapshot.active_calls = [{ call_id: "live", elapsed_sec: 61 }];
  buttons["btn-refresh"]();
  await flush();
  assert.match(root.innerHTML, /data-live-elapsed="live"/);
  Object.defineProperty(root, "innerHTML", { set() { assert.fail("ticker rebuilt the view"); } });
  intervals.get(1000)();
  assert.match(clock.textContent, /1m/);
});

test("both views anchor the visible step by call ID across trims, reordered calls and new events", async () => {
  const { outputFiles: files } = await build({
    entryPoints: [fileURLToPath(new URL("../src/shared.ts", import.meta.url))],
    bundle: true, write: false, format: "cjs", platform: "node", target: "es2020",
  });
  const module = { exports: {} };
  const document = {};
  runInNewContext(files[0].text, { module, document });
  const steps = Array.from({ length: 24 }, (_, index) => ({ ts: String(index), label: "test " + index }));
  const html = ui.renderRunDetailBody({ call_id: "sample", steps }, true, true, "zh");
  assert.match(html, /data-trace-id="sample"/);
  assert.equal((html.match(/<li data-ts=/g) || []).length, 24);
  function box(id, top, skipped = 0) {
    const rows = steps.slice(skipped).map((s, i) => ({
      dataset: { ts: s.ts }, textContent: s.label, offsetTop: 30 * i, offsetHeight: 30,
    }));
    return { dataset: { traceId: id }, scrollTop: top, scrollHeight: rows.length * 30, clientHeight: 100,
      querySelectorAll: () => rows, closest: () => null, focus() { this.focused = true; } };
  }
  let boxes = [box("mid", 126), box("bottom", 619), box("top", 0)];
  document.activeElement = boxes[0];
  const root = {
    querySelectorAll: sel => sel === "[data-trace-id]" ? boxes : [],
    set innerHTML(_) { boxes = [box("new", 0), box("bottom", 0), box("top", 0), box("mid", 0, 2)]; },
  };
  assert.equal(module.exports.paint(root, "changed"), true);
  assert.equal(boxes[0].scrollTop, 0);
  assert.equal(boxes[1].scrollTop, boxes[1].scrollHeight);
  assert.equal(boxes[2].scrollTop, 0);
  assert.equal(boxes[3].scrollTop, 66);
  assert.ok(boxes[3].focused);
  assert.equal(module.exports.paint(root, "changed"), false);
});

test("an open live trace follows the call into history even if another result is newer", async () => {
  for (const name of ["sidebar", "dashboard"]) {
    const { root, buttons, snapshot, flush } = await mount(name, "light");
    const run = { call_id: "live", steps: [{ kind: "step", label: "fixture step" }] };
    snapshot.active_calls = [run];
    buttons["btn-refresh"]();
    await flush();
    buttons.trace({ stopPropagation() {} });
    assert.match(root.innerHTML, /data-trace-id="live"/);
    snapshot.active_calls = [];
    snapshot.recent_calls = [{ call_id: "newer", ok: true }, { ...run, ok: true }];
    buttons["btn-refresh"]();
    await flush();
    assert.match(root.innerHTML, /data-trace-id="live"/);
    buttons.trace({ stopPropagation() {} });
    assert.doesNotMatch(root.innerHTML, /data-trace-id="live"/);
  }
});

const project = {
  budget_version:5, stage:"decide", route:"build", format:"讲解视频", round:1, limit:2, task_id:"abc",
  workdir_name:"演示", goal:"列车动画", outputs:["rail.mp4"], can_stop:true, models:{worker:"astra",work_effort:"high"},
  decisions:{accepted:["增加单位"],declined:["保留原色"]},
  history:[{round:1, summary:"渲染完成", optional:["配色"], improvements:["<tag>"], checks:["96 帧"]}],
};
test("studio displays the result and director's decisions instead of legacy approval gates",()=>{
  const html=ui.renderWorkflowOverview(project,"zh");
  for (const item of ["列车动画","讲解视频","增加单位","保留原色","渲染完成","第 1 轮 · 最多 2 轮","rail.mp4","本轮后结束","查看当前成果","&lt;tag&gt;"]) assert.ok(html.includes(item),item);
  assert.doesNotMatch(html,/双方验收|已读 0|独立评估|已暂停|<tag>/);
  assert.equal((html.match(/<li class="(past|here|)"/g)||[]).length,4);
});
test("choice, fallback and a cap are different from a planned number of rounds",()=>{
  for (const [source,zh,en] of [["gemini","Gemini 自选","Gemini choice"],["inherited","沿用上轮","Inherited"],
    ["user","用户指定","User choice"],["fallback","插件兜底","Fallback"],["minimum","执行下限","Build minimum"]]) {
    const demo={...project,limit:3,models:{...project.models,effort_source:source,reason:"test <script>"},
      decision_reason:"独立复算 <ok>",decisions:{notes:["自然语言取舍 <text>"]},history:[{...project.history[0],models:{worker:"gpt",work_effort:"xhigh",effort_source:"gemini"}}]};
    const html=ui.renderWorkflowOverview(demo,"zh");
    for(const s of [zh,"第 1 轮 · 最多 3 轮","独立复算 &lt;ok&gt;","test &lt;script&gt;","gpt · xhigh","自然语言取舍 &lt;text&gt;"]) assert.ok(html.includes(s),s);
    assert.ok(ui.renderWorkflowOverview(demo,"en").includes(en));
    const done=ui.renderWorkflowOverview({...demo,stage:"complete"},"zh");
    assert.match(done,/共 1 轮/);
    assert.doesNotMatch(done,/最多 3 轮|<script>/);
  }
  assert.doesNotMatch(ui.renderWorkflowOverview(project,"zh"),/Gemini 自选|插件兜底/);
});
test("the studio keeps additional file changes and unmatched review risks visible",()=>{
  const html=ui.renderWorkflowOverview({...project,stage:"complete",outcome:"attention",problem:"正式稿缺失",
    additional_problems:["证据变化 <csv>"],remaining:["P0-1 已合并"],review_pending:["P0-2 独立问题"]},"zh");
  for(const label of ["正式稿缺失","证据变化 &lt;csv&gt;","P0-1 已合并","GPT 另提","P0-2 独立问题"])
    assert.ok(html.includes(label),label);
  assert.equal(html.split("P0-1 已合并").length,2);
});
test("studio separates deliverables, attachments, historical changes and issue decisions",()=>{
  const data={...project,outputs:["A/final.md"],outputs_count:1,attachments:["A/helper.py"],
    remaining:["R1-2 units"],issue_resolutions:[{id:"P0-1",status:"declined",reason:"kept <format>"}],
    history:[{...project.history[0],important:["R1-2 units"],important_changes:["validated route"],
      unclaimed_changes:{"B/other.txt":"added"},candidate_snapshot:{"A/tmp.txt":"hash"}}]};
  const html=ui.renderWorkflowOverview(data,"zh");
  const deliverables=html.split('data-key="studio-abc-files"')[1].split("</details>")[0];
  assert.match(deliverables,/成果文件[\s\S]+final.md/);
  assert.doesNotMatch(deliverables,/helper.py/);
  assert.match(html,/辅助附件[\s\S]+helper.py/);
  assert.match(html,/R1-2 units[\s\S]+P0-1 · 不采纳 · kept &lt;format&gt;/);
  assert.match(html,/主要修改与取舍[\s\S]+validated route/);
  assert.doesNotMatch(html,/other.txt|tmp.txt|<format>/);
  const legacy=ui.renderWorkflowOverview({...project,history:[{...project.history[0],ready:true,important:["old risk"]}]},"en");
  assert.match(legacy,/Needs attention[\s\S]+old risk/);
});
test("studio never presents an unverified or unresolved result as approved",()=>{
  for (const [outcome,title] of [["attention","有待确认项"],["unchecked","待核实"],["delivered","已交付"]]) {
    const html=ui.renderWorkflowOverview({...project,stage:"complete",outcome,can_stop:false,route:"write",remaining:["复核单位"]},"zh");
    assert.ok(html.includes(title));
    assert.match(html,/初稿/);
    assert.doesNotMatch(html,/本轮后结束|双审/);
  }
  assert.match(ui.renderWorkflowOverview({...project,stage:"interrupted"},"en"), /Interrupted/);
});
test("both bundled views project v5 updates, preserve role names and retire old approval counters",async()=>{
  for (const view of ["dashboard","sidebar"]) {
    const {buttons,root,snapshot,flush}=await mount(view,"dark");
    snapshot.workflows=[project];
    snapshot.config.workflow_version=5;
    snapshot.recent_calls=[];
    buttons["btn-refresh"]();await flush();
    assert.match(root.innerHTML,/等待 Gemini 实测/);
    assert.doesNotMatch(root.innerHTML,/返工核对|独立评估单列|双方验收/);
    buttons["btn-lang"]();assert.match(root.innerHTML,/Gemini to test/);
  }
});

test("v5 displays the actual per-task access in both views, without inventing legacy permissions",async()=>{
  for (const view of ["sidebar","dashboard"]) {
    const {buttons,root,snapshot,flush}=await mount(view,"light");
    snapshot.config.workflow_version=5;
    snapshot.recent_calls=[];
    for (const [sandbox,network,label] of [["read-only",false,"只读审阅"],["workspace-write",false,"工作区写入"],
      ["workspace-write",true,"工作区写入 + 联网"],["danger-full-access",true,"完全本地访问"]]) {
      snapshot.workflows=[{...project,route:sandbox==="read-only"?"write":"build",
        permissions:{sandbox,network_access:network,additional_count:sandbox==="read-only"?0:2,confirmed:true}}];
      buttons["btn-refresh"]();await flush();
      assert.ok(root.innerHTML.includes(label));
      assert.match(root.innerHTML,/实际权限/);
      if(sandbox!=="read-only") assert.match(root.innerHTML,/另含 2 个绑定目录/);
      if(!network) assert.doesNotMatch(root.innerHTML,/写入 \+ 联网/);
    }
    buttons["btn-lang"]();assert.match(root.innerHTML,/Full local access/);
  }
  assert.doesNotMatch(ui.renderWorkflowOverview(project,"zh"),/实际权限|派工权限/);
});

test("current release opens ready and keeps old paused work in a disclosure",()=>{
  const html=ui.projectOverview(task,"zh",false,5);
  assert.match(html,/协作已就绪/);
  const manifest = JSON.parse(readFileSync(new URL("../../plugin.json", import.meta.url), "utf8"));
  assert.ok(html.includes("Bridge " + manifest.version));
  assert.ok(html.indexOf("查看旧版任务记录")<html.indexOf("已暂停"));
  assert.doesNotMatch(ui.projectOverview(task,"zh",true,5),/协作已就绪/);
});

test("a delivered result stays open for ten minutes but old and incomplete work folds immediately",()=>{
  const now=Date.parse("2026-12-14T22:40:00+08:00");
  const original=Date.now;
  Date.now=()=>now;
  try {
    const delivered={...project,stage:"complete",outcome:"delivered",round:1,can_stop:false,
      updated_at:new Date(now-599999).toISOString(),running:false,summary:"课堂修订稿"};
    assert.equal(ui.isHistory(delivered),false);
    assert.equal(ui.isHistory({...delivered,updated_at:new Date(now).toISOString()}),false);
    const html=ui.projectOverview(delivered,"zh",false,5);
    assert.match(html,/课堂修订稿/);
    assert.match(html,/查看当前成果/);
    assert.doesNotMatch(html,/暂无正在运行|data-key="history-/);
    for(const data of [{updated_at:new Date(now-600000).toISOString()},{updated_at:"invalid"},
      {updated_at:new Date(now+2000).toISOString()},{round:0},{archived:true},{route:"direct"},{stage:"cancelled"}]) {
      const closed={...delivered,...data};
      assert.equal(ui.isHistory(closed),true);
      assert.match(ui.projectOverview(closed,"zh",false,5),/data-key="history-abc"/);
      assert.doesNotMatch(ui.projectOverview(closed,"zh",true,5),/data-key="history-abc"/);
    }
    const pending=ui.projectOverview(delivered,"zh",false,5,{code:"preparing",at:now/1000});
    assert.match(pending,/Gemini 正在准备/);
    assert.match(pending,/data-key="prior-abc"/);
    assert.doesNotMatch(ui.projectOverview(delivered,"zh",true,5,{code:"preparing",at:now/1000}),/Gemini 正在准备/);
  } finally { Date.now=original; }
});

test("both views follow the recent delivery, a new request and an expired delivery",async()=>{
  for (const name of ["dashboard","sidebar"]) {
    const {buttons,root,snapshot,flush}=await mount(name,"light");
    snapshot.config.workflow_version=5;
    snapshot.active_calls=[];snapshot.recent_calls=[{call_id:"done",workflow:{id:"abc"},ok:true}];
    snapshot.workflows=[{...project,stage:"complete",running:false,can_stop:false,summary:"新版回信",
      outcome:"delivered",updated_at:new Date(Date.now()-10000).toISOString()}];
    buttons["btn-refresh"]();await flush();
    assert.match(root.innerHTML,/新版回信/);
    assert.doesNotMatch(root.innerHTML,/data-key="history-abc"/);
    snapshot.preflight={code:"preparing",at:Date.now()/1000};
    buttons["btn-refresh"]();await flush();
    assert.match(root.innerHTML,/data-key="prior-abc"/);
    snapshot.preflight=null;
    snapshot.workflows[0].updated_at=new Date(Date.now()-610000).toISOString();
    buttons["btn-refresh"]();await flush();
    assert.match(root.innerHTML,/data-key="history-abc"/);
    if(name==="sidebar") assert.match(root.innerHTML,/历史调用/);
  }
});

test("auto follow keeps a closed zero-round failure in history during local preparation and after expiry",async()=>{
  const closed={...project,task_id:"aa0",stage:"complete",round:0,history:[],outcome:"attention",
    problem:"OLD_PPT_FAILURE",updated_at:"2026-12-14T21:39:18+08:00",running:false,can_stop:false};
  for(const name of ["sidebar","dashboard"]){
    const {buttons,root,snapshot,flush}=await mount(name,"light");
    snapshot.workflows=[closed,{...closed,task_id:"aa1"}];
    snapshot.config.workflow_version=5;
    snapshot.active_calls=[];snapshot.recent_calls=[{call_id:"prev",workflow:{id:"aa0"},ok:false}];
    snapshot.preflight={code:"preparing",at:1797257541};
    buttons["btn-refresh"]();await flush();
    assert.match(root.innerHTML,/Gemini 正在准备/);
    assert.ok(root.innerHTML.indexOf('data-key="prior-aa0"') < root.innerHTML.indexOf("OLD_PPT_FAILURE"));
    snapshot.preflight=null;
    buttons["btn-refresh"]();await flush();
    const html=root.innerHTML;
    assert.match(html,/暂无正在运行的 GPT 任务/);
    assert.match(html,/自动跟随 · 全部会话/);
    assert.match(html,/<details class="breakdown" data-key="history-aa0">[\s\S]*OLD_PPT_FAILURE/);
    assert.doesNotMatch(html.split('data-key="history-aa0"')[0],/OLD_PPT_FAILURE|有待确认项/);
    if(name==="sidebar") assert.match(html,/历史调用/);
    buttons["task-picker"]({target:{value:"aa0"}});
    assert.match(root.innerHTML,/OLD_PPT_FAILURE/);
    assert.doesNotMatch(root.innerHTML,/暂无正在运行的 GPT 任务/);
    buttons["task-picker"]({target:{value:""}});
    snapshot.workflows=[{...project,task_id:"live",running:true,stage:"working"},closed];
    buttons["btn-refresh"]();await flush();
    assert.match(root.innerHTML,/GPT 正在实现/);
    assert.doesNotMatch(root.innerHTML,/OLD_PPT_FAILURE|暂无正在运行的 GPT 任务/);
  }
});
test("a failed start is visible in both views without an active task or raw request", async()=>{
  for (const view of ["dashboard","sidebar"]) {
    const {buttons,root,snapshot,flush}=await mount(view,"light");
    snapshot.workflows=[]; snapshot.active_calls=[]; snapshot.recent_calls=[];
    snapshot.config.workflow_version=5;
    for (const [code,label] of Object.entries({preparing:"Gemini 正在准备",checking:"正在检查派工条件",waiting:"还没收到派工确认",user:"用户原话",
      draft:"派工材料",context:"需要补充前文",workspace:"仅限本地",request:"请求未通过",not_sent:"未调用 GPT"})) {
      snapshot.preflight={code, at:1731234567, reason:"SECRET-EXAMPLE"};
      buttons["btn-refresh"](); await flush();
      assert.ok(root.innerHTML.includes(label), code);
      assert.doesNotMatch(root.innerHTML,/协作已就绪|SECRET-EXAMPLE/);
    }
    buttons["btn-lang"](); assert.match(root.innerHTML,/No GPT call/);
    snapshot.preflight=null; buttons["btn-refresh"](); await flush();
    assert.match(root.innerHTML,/Ready/);
    assert.doesNotMatch(root.innerHTML,/No GPT call/);
  }
});

test("studio keeps long goals in the heading and puts model, duration and access before results", () => {
  const goal = "按载荷分组比较位移曲线与误差范围".repeat(5);
  const html = ui.renderWorkflowOverview({ ...project, goal, can_stop:false,
    history:[{round:1,duration:16},{round:2,duration:20}],
    permissions:{sandbox:"workspace-write",additional_count:2} }, "zh");
  assert.ok(html.includes('>'+goal+'</h2>'));
  assert.match(html, /class="studio-format">讲解视频</);
  assert.match(html, /技术实施[\s\S]+studio-telemetry[\s\S]+执行模型[\s\S]+astra[\s\S]+data-effort="high"[\s\S]+GPT 用时 36s[\s\S]+派工权限[\s\S]+另含 2 个绑定目录[\s\S]+studio-result-card/);
  assert.doesNotMatch(html, /<footer>|实际权限/);
  assert.match(html, /data-key="studio-abc-brief"/);
});

test("studio shows the active role's effort and distinguishes missing and zero durations", () => {
  const writing = { ...project, route:"write", models:task.models };
  const html = ui.renderWorkflowOverview(writing,"en");
  assert.match(html, /Writing[\s\S]+Review model[\s\S]+sol<\/strong>[\s\S]+data-effort="medium"[\s\S]+GPT time —/);
  assert.doesNotMatch(html, /astra|data-effort="high"/);
  assert.match(ui.renderWorkflowOverview({...writing,history:[{duration:0}]},"zh"),/GPT 用时 0\.0s/);
  const direct = ui.renderWorkflowOverview({...project,route:"direct",permissions:{sandbox:"read-only"}},"zh");
  assert.match(direct,/直接处理/);
  assert.doesNotMatch(direct,/studio-telemetry|实际权限|派工权限|data-end-task|<ol>/);
});

test("zero GPT rounds cannot masquerade as a fully verified team delivery", () => {
  const warning="GPT 未返回完整结果";
  const html=ui.renderWorkflowOverview({...project,stage:"complete",outcome:"attention",history:[],round:0,problem:warning,remaining:[warning,"由 Gemini 完成"]},"zh");
  assert.match(html,/Gemini 单独收尾/);
  assert.doesNotMatch(html,/第 0 \/|<ol>/);
  assert.equal(html.split(warning).length-1,1);
  const pre=ui.projectOverview(undefined,"zh",false,5,{code:"catalog",at:1700000000});
  assert.match(pre,/模型目录暂不可用/);
  assert.match(pre,/未消耗协作轮次/);
});

test("studio marks lifecycle states separately from mode and outstanding issues", () => {
  for (const [patch, state] of [
    [{stage:"complete",outcome:"delivered"},"delivered"], [{stage:"complete",outcome:"unchecked"},"attention"],
    [{stage:"complete",outcome:"attention"},"attention"], [{running:true},"running"], [{},"decide"],
    [{stage:"interrupted",running:true},"interrupted"], [{stage:"cancelled"},"ended"],
  ]) {
    const html = ui.renderWorkflowOverview({...project,...patch},"en");
    assert.ok(html.includes('data-state="'+state+'"'),state);
    assert.match(html,/studio-mode">Build</);
    assert.equal((html.match(/aria-current="step"/g)||[]).length,1);
  }
  const ready = ui.projectOverview(undefined,"zh",false,5);
  assert.match(ready,/data-state="ready"[\s\S]+studio-modes[\s\S]+严谨写作[\s\S]+技术实施/);
  const notice = code => ui.projectOverview(undefined,"zh",false,5,{code,at:1731234567});
  assert.match(notice("checking"),/data-state="running"/);
  assert.doesNotMatch(notice("waiting"),/未消耗/);
  assert.match(notice("not_sent"),/data-state="held"[\s\S]+未消耗协作轮次/);
});

test("studio access styling distinguishes permission scope and confirmation", () => {
  for (const [sandbox,network_access,scope] of [
    ["read-only",false,"read"],["workspace-write",false,"write"],
    ["workspace-write",true,"network"],["danger-full-access",true,"full"],
  ]) {
    const html = ui.renderWorkflowOverview({...project,permissions:{sandbox,network_access,confirmed:true}},"zh");
    assert.ok(html.includes('data-scope="'+scope+'"'));
    assert.match(html,/实际权限\s*<svg/);
    assert.doesNotMatch(html,/派工权限|studio-folders/);
  }
  assert.doesNotMatch(ui.renderWorkflowOverview(project,"en"),/studio-access|Verified access|Requested access/);
});

test("studio separates issues, decisions and keyed drawers, with escaped paths and file change labels", () => {
  const html = ui.renderWorkflowOverview({...project,problem:"<error>",remaining:["units"],important_files:["report"],
    outputs:["data/a<b.csv","out\\final.csv"],selected_round:1,checks:["ok"],
    history:[{...project.history[0],duration:36,changes:["new","modified","deleted"].map(status=>({status,path:"<file>"}))}]}, "zh");
  assert.match(html,/studio-result-card[\s\S]+data-preview="abc"[\s\S]+studio-points alert[\s\S]+&lt;error&gt;/);
  assert.equal((html.match(/studio-points attention/g)||[]).length,2);
  assert.match(html,/studio-decisions[\s\S]+studio-points chosen[\s\S]+studio-points kept/);
  for (const id of ["checks","feedback","files","versions"]) {
    assert.ok(html.includes('data-key="studio-abc-'+id+'"'));
  }
  assert.match(html,/<summary><svg[^]*?class="studio-count">\d+<\/span><svg[^]*?<\/summary>/);
  assert.ok(html.includes("data/<b>a&lt;b.csv</b>") && html.includes("out\\<b>final.csv</b>"));
  assert.match(html,/studio-version[\s\S]+交付选用[\s\S]+36s/);
  for (const kind of ["added","modified","deleted"]) assert.ok(html.includes('data-change="'+kind+'"'));
  assert.doesNotMatch(html,/<file>|<error>/);
  assert.match(html,/data-end-task="abc"/);
});

test("both studio bundles inline the responsive visual hierarchy and avoid external assets", () => {
  for (const view of ["sidebar","dashboard"]) {
    const html = readFileSync(new URL("../dist/"+view+".html",import.meta.url),"utf8");
    const css = html.match(/<style>([\s\S]*?)<\/style>/)[1];
    assert.match(css,/\.studio h2\[title\][^}]+-webkit-line-clamp:\s*2/);
    assert.match(css,/\.studio ol \.past i::after[^}]+✓/);
    assert.match(css,/@media\s*\(max-width:\s*379px\)\s*\{\s*\.studio-telemetry\s*\{[^}]*grid-template-columns:\s*1fr/);
    assert.match(css,/\.studio details\[open\]/);
    assert.match(css,/\[data-theme="dark"\][^}]+--result:[^}]+--warning:[^}]+--kept:/);
    assert.doesNotMatch(css,/@import|@font-face|url\(\s*["']?https?:/i);
    assert.doesNotMatch(html.split("<script>")[0],/<link\b|<script[^>]+src=/i);
  }
});
