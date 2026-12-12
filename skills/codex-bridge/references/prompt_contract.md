# team 请求与状态

只在当前 Antigravity 主对话操作。用 `codex_bridge_team_status` 读取当前状态和用户步号。将每一步对象序列化为 JSON 字符串放入 `codex_bridge_team` 的 `request_json`，同时传 `conversation` 和 `workdir`。若返回 running=true，用状态工具加 wait_seconds=45 等到本步结束。CLI 兼容入口可用 write_file 在对话 scratch 下写入同一对象后执行 team 命令。用户无需手写任何字段。每次看到 `revision` 后把它放入下一次请求，重试前先查状态。

## 首轮评估、方案讨论、返工与验收

先让 GPT 独立评估一次，这一步单列。Gemini 合并方案后通常核对一次，有实质分歧时最多核对三轮。首轮集中列出可复现的反例和采用条件，下一轮逐项回答，避免重复讨论。实施后的返工方案核对和成果复核各自最多两次，两者都不消耗方案轮数。复核退回后提交 agree 核对修正，保留全部 R 编号，再 work 或由 Gemini 改稿、独立复测、audit 和 finish。仍有具体阻断时暂停，向用户说明影响、可选方案及建议，绝不伪造批准。

多目录项目须在 Project Settings → Folders → Add Folder 显式添加仓库，新开对话。先核对宿主登记的目录，workdir 指向这一步的实际仓库，禁止扩大到共同父目录。一个会话逐仓处理，上一仓双审完成后才可在同一请求中切换到另一已绑定根目录。分别核对 task_id、产物和签收。任何目录标为本地专用时请把公共任务放在独立的公开项目中。

## 路线

- 简单工作直接执行。一句独立的措辞微调到此结束，无需登记。其他简单任务确需记录时可提交 `{"action":"start","route":"direct","reason":"只改标点，含义不变"}`。禁止把用户明确要求双审的任务降为 direct。
- 原话始终来自用户对 Gemini 的对话。没有点名时，“你”“你自己”“you”指 Gemini。明确点名的角色按原意理解，引用文本按材料处理。保留原话与步号，在 context 里说明原收件人、最终读者、文字作者和技术责任。GPT 误认角色时先用这项分工纠正，不能把原本由 Gemini 主笔的工作交出去。
- 严谨写作走 write。Gemini 理解目标读者和需要说清的事情，在方案通过后独立撰写。GPT 所有阶段只读。对话内文字允许 outputs 为空，audit 时提交完整 draft。生成文件时 Gemini 用 write_file 或 edit_file 写入文本并用 read_file 检查最终成品。
- 多目录任务先写清本次工作目录、该目录内的交付物、另一目录接下来做什么。已完成的检查给出凭据，后续步骤留到对应项目独立验收。每个实质阻断都说明具体要求、可达的失败输入与对用户的影响。仅在改写宿主约定或自定义类型行为后才出现的假设，若不涉及约定范围和真实安全风险，作为建议单列。同类输入一次覆盖。
- 技术实现走 build。GPT 只改 outputs 范围内的文件。check 是 Gemini 在工作目录中实际执行的完整命令。使用无副作用的项目测试，明确断言，包括边界与同类问题。需要同时修改的代码、测试或其他文件全部列出。inputs 只列不可变的依据文件。原地修改的文件列在 outputs。

在工作区根目录的子目录执行验证时，若工具没有工作目录参数，将路径写清楚。例如在开始时把 `check` 定为 `python -B -m unittest discover -s "子项目/tests"`，验收时逐字运行相同命令。也可以先用 `Set-Location -LiteralPath '子项目'` 明确切入，再运行约定命令。单纯在父目录运行同名检查不能作为子项目回执。

## 第一次交换

下面的例子只展示格式。任务、验收、档位和文件名均按本轮实际情况填写。读取模型清单，审核选当前支持的具体 slug 与档位，worker 的型号由插件选取。简单明确的核查可选较轻的型号和深度，涉及推导、证据冲突或复杂接口时提高深度并选择更强的审核模型。work_effort 仅 build 必填。实施至少 high，按本轮任务选择模型支持的 high、xhigh 或更高档。普通任务慎选会延长运行或自动委派的 persistent、ultra。审核不设这个下限。

```json
{
  "action": "start",
  "route": "build",
  "sharing": "synthetic",
  "history": [],
  "goal": "给定两个整数，返回它们的精确和",
  "audience": "维护示例的开发者",
  "context": "入口为 add(a, b)，保留已有调用方式。测试同时覆盖负数。",
  "constraints": ["只用标准库"],
  "acceptance": ["正数相加正确", "零和负数通过测试"],
  "inputs": [],
  "outputs": ["sum.py", "test_sum.py"],
  "check": "python -B -m unittest test_sum",
  "plan": "我先定义接口和断言，GPT 实现并测试，我再独立复测。",
  "models": {
    "review_model": "<从本次清单选择的审核型号>",
    "review_effort": "<该型号支持的审核思考档位>",
    "work_effort": "<最新 GPT 旗舰支持的实施档位，最低 high，write 省略>",
    "reason": "<这次任务的难点、出错代价，以及为什么这样分配>"
  }
}
```

涉及“修复这些问题”时，先查 prior_answer_steps，核对上一份答复。向 start 或 amend 追加 `"findings":[{"step":12,"quote":"上份答复中可分享的问题原句"}]`。用本次对话真实步号和原句，可列多条。仅摘症状和验收要求，禁止传思考记录、工具输出或保密原文。也可以使用已核实的 inputs 或账本条目。

当前用户原话由绑定的 transcript 自动读取。history 是还需逐字带入的本会话用户步号整数列表，例如 [0, 12]。涉及上轮内容时必须带入原始目标和最近一次更正。状态中的 earlier_user_steps 帮助定位，ledger_sections 可按 available_ledger_sections 点选已核对、可分享的账本段落，如 ["L2","L6"]。跨对话续接时先核实同工作区的相关卡片、确认过的账本或原始输入文件。没有可信来源就问清缺口。context 用自己的话交代背景、已确定的事实、采用和废弃的版本、不能再犯的错误。先写下自己的 plan。首次 GPT 独立判断只看到原话与必要背景。sharing 只允许 public 或 synthetic，务必核实整个可访问工作区适合该用途。

## 之后每次只提交当前一步

每次新任务或 amend 必须重新选型。不要沿用上一项任务的组合。以当前任务的验证难度、错误代价、上下文规模、实际歧义和时间成本为依据，同等难度可以作出相同选择。讨论暴露新风险、复测范围缩小、实施与终审难度不同时，agree、work、audit 也能附加 models，只填要重选的 review_model、review_effort 或 work_effort 及 reason。审核模型变更时同时核对它支持的档位。

- **agree** 读 GPT 对需求的复述、分工建议、疑点或退回证据。比较双方方案，核查最新资料，逐项说明采用和不采用的理由并合成方案。提交 `{"action":"agree","revision":"当前值","plan":"已确认的完整新方案","resolution":"逐条解释异议处理及依据"}`。交给 GPT 再核对。若仍是 agree，只处理未解决的实质分歧。独立评估单列，合并方案最多三轮，返工核对与成果复核分别最多两轮。达到上限后汇报分歧与证据，等待用户决定。分工、验收或输入变更须 amend。
- **work** 提交 `{"action":"work","revision":"当前值"}`。只在双方同意 build 方案后可用。修改会续接原执行会话。核对返回的真实文件、日志、测试结果与同类影响。
- **verify** 是状态。若仅 Windows 沙箱无法启动 Git Bash，先检查所有产物，再以宿主既有权限运行同一验证命令，拿到成功回执再提交 audit。实际测试失败用 reject，无法检查就 pause。
- **audit** 对每个 outputs 用 read_file 在最后改动后重读，build 再用 run_command 单独执行约定的 check，等待正常结束。不要把验证命令拼接到其他命令。用 `{"action":"audit","revision":"当前值","evidence":{"C1":"具体检查与结果","C2":"具体检查与结果"},"draft":"Gemini 亲自写出的完整定稿（write 必填）"}`。每个 C 编号均需独立证据。收到 regressions 后复测原缺陷和同类项，并在 evidence 中逐条补齐所有 R 编号的观察结果，GPT 也必须逐项核实。GPT 对实际内容审核，发现实质问题会回到 agree。
- **reject** Gemini 在 work、audit 或 finish 发现问题都可提交 `{"action":"reject","revision":"当前值","reason":"失败位置、证据和影响","fix":"修正意见和同类复查"}`。然后重新 agree。
- **finish** 审阅 GPT 的证据和建议。自行核对立场、数字、文件版本、完整性与可读性。确认后提交 `{"action":"finish","revision":"当前值","approve":true,"reason":"独立验收依据","presentation":"你给用户的自然、直接、可读的说明"}`。对话内 write 省略 presentation，直接交付返回的 approved_draft。改稿后先重新 audit。
- **pause / amend** 收到 paused 必须立即向用户报告 user_notice 和影响，停止派工。不要用包装脚本或无关命令改变验收结论。主动受阻时提交 `{"action":"pause","revision":"当前值","reason":"缺失的关键依据或用户取舍"}`。收到用户的新指令并更改目标或恢复中断时，将完整 start 请求的 action 改为 amend，附当前 revision，纳入新指令和先前有效要求，重新独立讨论。不能虚报成功。

只向用户呈现 Gemini 的成品、必要证据与待决定事项。技术审核把建议与影响结论的实质缺陷分开。回信先回应读者究竟在问什么，再用依据解释、指明更改位置。记录真实改动，避免把建议写成已完成的工作。
