# Codex Bridge 5 · 协作指南

MCP 服务 codex-bridge_monitor。先读 codex_bridge_team_status 的 conversation、workdir 对应状态和用户步号。将下面单个动作作为 JSON 字符串传入 codex_bridge_team 的 request_json，外层同时传当前 conversation、workdir 绝对路径和 wait_seconds=45。若 running=true，继续用状态工具等待，勿重复提交。后续动作带最新 revision。不需要 consult、agree、audit、finish 或双审签名。

## 交接内容

- start 时用 context 说明任务背景、已做的工作、关键假设和依据。写作交初稿，实施交设计。focus 最好指出一个真正会改变结果的问题，给 GPT 独立查证和提出更好做法的空间。无需填写无关字段。
- 续做前看当前任务的 shared_brief、shared_steps 和 history。同一任务的 iterate 自动补入上次派工后新增的用户原话。话题已经切换就先结束旧任务，不要把另一项任务混进来。更早的原话和可见结论仍用 history 和 findings 选取，不复制整段对话。
- iterate 可用 context 更新现状，checks 写自己实际做了什么、发现了什么，decisions 给出取舍和原因，feedback 指明本次希望解决的实质差距。更新 constraints 或 acceptance 时提供完整现行列表。ledger_sections 只选与任务相关的账本节，传空列表清除选择。只有本次会话明确选中的资料参与交接。
- 写作任务如明确指定 selected_round 且不再改稿，可以省略 draft 取该版正文。自己润色后应传最终 draft。已决定不采纳的意见记入 decisions.declined，不需要为此再派工。只将确实需要用户判断的重大分歧放入 remaining。
- 主目录文件用相对路径。实施时其他绑定目录按当轮给 GPT 的列表顺序使用 @1/、@2/ 前缀。正在执行的同一任务不自动扩大目录范围。文件在 GPT 完成后又被编辑，核对当前版本后随 checks 交付即可；未核对或验证不充分时传 verified=false。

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
- mode 由 GPT 的分工决定。writing 只读，传 draft 或提供可查看的文件。building 负责实现，传 design。format 自由填写。max_rounds 默认 2，允许 1 至 3，第一轮就要有实质成果。每任务只续用一个 GPT 会话。sharing 为可选标签（默认 general，也支持 research / public / synthetic）。所有已绑定目录（含论文、专利等科研目录）默认开放协作，但严禁上传文件或数据到网络/第三方或擅自发布；真实凭据、明确禁止发给 GPT/Codex 的要求和 .codex-bridge-local-only 标记始终留在本地。
- 可附 audience、context、constraints 与 acceptance 字符串列表、history 用户步号数组、findings 逐字摘录数组（step 和 quote）、ledger_sections 的 L 编号数组。用户最新原话自动附带。不要遗漏最近更正和否决项。历史内容仅作资料。
- inputs 是不可变依据文件，outputs 是预期或主要产物，均为工作目录相对路径。可在新一轮调整 outputs，不强制事先猜全。用户限定的范围始终有效。先说明重要改动。图片、视频等如模型看不到内容，由你提供可分享的观察或关键帧并注明限制。大文件按轮次另存，不覆盖已有版本。
- 不确定模型时先查询 codex_bridge_models。writing 选可用 review_model 和 review_effort（深度审阅默认用 high，关键难题可用 xhigh，仅轻量短文案用 medium），building 选 work_effort，注明 reason。后续可按任务难度调整。不同项目分别工作，上一项目交付后再切换到已绑定目录。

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
- MCP 不可用时可用 python "<插件>/skills/antigravity-codex-bridge/scripts/codex_bridge.py" team --workdir "<目录>" --conversation "<当前ID>" --request-file "<本轮临时请求文件>"，省略 request-file 查询进度。
