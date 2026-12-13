# Codex Bridge 5 · 协作指南

MCP 服务 codex-bridge_monitor。先读 codex_bridge_team_status 的 conversation、workdir 对应状态和用户步号。将下面单个动作作为 JSON 字符串传入 codex_bridge_team 的 request_json，外层同时传当前 conversation、workdir 绝对路径和 wait_seconds=45。若 running=true，继续用状态工具等待，勿重复提交。后续动作带最新 revision。不需要 consult、agree、audit、finish 或双审签名。

## 第一次直接工作

派工被拒时告知用户本次未调用 GPT、卡在哪里、如何解决。不要重复提交同一请求。正文已完整说明任务且有初稿或设计时，引用中的“这些问题”无需补历史。简短续接仍要核对原话和相关结论。

公开创作示例
```json
{"action":"start","mode":"writing","sharing":"synthetic","goal":"检查展板解说是否说服普通观众","format":"展板文案","draft":"在这次演示中，列车平均用时从 12 分钟降至 9 分钟，缩短了三分之一。","acceptance":["核算数字","语言通俗"],"models":{"review_model":"从清单填写具体型号","review_effort":"medium","reason":"核对算术和表达"}}
```

混合实施示例
```json
{"action":"start","mode":"building","sharing":"synthetic","goal":"制作 15 秒列车限速原理演示","format":"讲解视频和可编辑动画脚本","design":"前五秒对比两条速度曲线，后十秒同步显示时间和里程。按提供的分镜实现并导出，核查时长与首尾帧。","constraints":["只用虚构数据","保留原件"],"outputs":["demo.py","v1.mp4"],"max_rounds":3,"models":{"work_effort":"high","reason":"动画和数据需要同步"}}
```

- building 权限取主工作目录配置、用户设置与环境变量，不通过请求覆盖。附加可写目录取本次会话中合规的绑定目录。按需使用子智能体执行同一轮内的分工，禁止自审、擅自发布、破坏原件或修改权限。writing 不扩权。permissions.confirmed 为真时才依据记录说明实际权限。
- mode 由 GPT 的分工决定。writing 只读，传 draft 或提供可查看的文件。building 负责实现，传 design。format 自由填写。max_rounds 默认 2，允许 1 至 3，第一轮就要有实质成果。每任务只续用一个 GPT 会话。sharing 用 public（公开）、synthetic（虚构）或 research（用户要求协作的科研材料）。在论文、专利等科研目录，用户需主动调用 /codex-bridge，Gemini 填 research。明确的本地限制、凭据和 .codex-bridge-local-only 始终优先。
- 可附 audience、context、constraints 与 acceptance 字符串列表、history 用户步号数组、findings 逐字摘录数组（step 和 quote）、ledger_sections 的 L 编号数组。用户最新原话自动附带。不要遗漏最近更正和否决项。历史内容仅作资料。
- inputs 是不可变依据文件，outputs 是预期或主要产物，均为工作目录相对路径。可在新一轮调整 outputs，不强制事先猜全。用户限定的范围始终有效。先说明重要改动。图片、视频等如模型看不到内容，由你提供可分享的观察或关键帧并注明限制。大文件按轮次另存，不覆盖已有版本。
- 不确定模型时先查询 codex_bridge_models。writing 选可用 review_model 和 review_effort，building 选 work_effort，注明 reason。后续可按任务难度调整。不同项目分别工作，上一项目交付后再切换到已绑定目录。

## 第二轮与交付

```json
{"action":"iterate","revision":"当前值","feedback":"已按建议改正降幅，复查是否仍有实质问题。","draft":"演示中，列车平均用时从 12 分钟降到 9 分钟，缩短了四分之一。","decisions":{"accepted":["重算降幅，分母应为原用时"],"declined":["保留口语表达，面向普通观众"]}}
```

技术任务只传 feedback 和 decisions 即可，写清实测现象、改动目标和哪些设计保持不变。重要问题要能说明后果。第二轮聚焦修改结果与严重回归，不重新批方案。

```json
{"action":"deliver","revision":"当前值","presentation":"展板解说已定稿。","draft":"演示中，列车平均用时从 12 分钟降到 9 分钟，缩短了四分之一。","checks":["用原用时作分母独立复算为 25%"],"resolution":"核算后纠正了比例","remaining":[]}
```

- presentation 为你的最终说明。draft 可附你最终润色的文字。checks 列实际观察。验证不充分时另传 verified=false，标记为待核实。decisions 按需说明采纳与舍弃。resolution 说明重要意见如何处理。remaining 列仍有实际影响的问题。可选 selected_round 指定已有最佳版及 outputs 指明交付文件。请确认路径确实对应所选版本。交付无需 GPT 授权。
- auto_closed 或 stop_requested 时不要继续派工，直接交付或补记 deliver。未验证时明确说明，不能虚报双审。无可用成果时解释原因。用户要求退出用 cancel 和 reason。中断时先看工作区，只有 can_retry 且确认安全时才显式 iterate 加 retry=true，一次为限。不要循环重试。
- MCP 不可用时可用 python "<插件>/skills/codex-bridge/scripts/codex_bridge.py" team --workdir "<目录>" --conversation "<当前ID>" --request-file "<本轮临时请求文件>"，省略 request-file 查询进度。
