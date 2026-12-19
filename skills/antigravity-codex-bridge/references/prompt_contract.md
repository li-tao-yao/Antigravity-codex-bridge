# Codex Bridge 6 · 协作指南

MCP 服务 codex-bridge_monitor。先读 codex_bridge_team_status 的 conversation、workdir 对应状态和用户步号。将下面单个动作作为 JSON 字符串传入 codex_bridge_team 的 request_json，外层同时传当前 conversation、workdir 绝对路径和 wait_seconds=45。若 running=true，继续用状态工具等待，勿重复提交。后续动作带最新 revision。不需要 consult、agree、audit、finish 或双审签名。

## 交接内容

用户决定目标、硬要求和授权。Gemini 是唯一对话入口，自主选档、验收与取舍，仅就无法推断的目标冲突、额外授权或重大成本请用户决定。共享工作区优先把 workdir 设为具体子项目。下面字段由两边自行交接，无需用户填写。

- constraints 是硬约束。design 与 plan 合并去重后成为可调整设计。续轮省略两者即沿用，传任一字段替换，传空串撤销。feedback 与 handoff 合并为本轮目标，均空时使用新传的设计，首次实施也可直接用 goal。用户最新更正优先。
- building 的 GPT 可纠正初案，优化架构、分类或技术路线，先用代表性难例验证，再同轮实施、自测。仅在错误路线将导致大量不可逆返工时先交可用样例和建议。设计权不增加文件、目录、网络、子代理或写入权限。writing 始终只读。
- GPT 的 summary 写完成概况，important_changes 写主要修改、方案取舍、偏离依据和复验方法，checks 记录实测与边界。important 仅列仍影响正确性、使用或结论的问题，说明依据、影响和修法，无则 []。ready 仅在无未决实质缺陷时为真。improvements 是非阻断改进，optional 是偏好。artifacts 只列本任务成品与关键脚本的相对路径。
- building 用 outputs 列出成品，GPT 另报的文件为 attachments。iterate 省略 outputs 会沿用上轮成品，传完整列表可替换，传 [] 清除旧声明。首次未声明或清除后，采用本轮有效的 artifacts。工作区其他变化只作审计，候选按各绑定目录分别收窄，隐藏目录中的附件不扩大范围。iterate 或 deliver 可将选中的附件和候选加入完整 outputs 列表。
- 固定 inputs 不可作为派工产物。若其中包含经理事先完成的成品，可在 deliver 的 outputs 中显式列入，插件会核对原始指纹。选旧版用 selected_round，若工作区不同，先核实 copies 或 candidate_copies 留存的版本，原件不会被自动覆盖。超过 8 MiB 的文件只有指纹，应分轮另存。
- 逐项核对 open_issues。iterate 和 deliver 都可传 issue_resolutions，示例为 [{"id":"R1-1","status":"resolved","reason":"对照原始读数复算一致"}] 或 {"P0-2":"remaining"}。支持 resolved/fixed、declined/rejected、remaining/open。也可在 resolution、decisions.declined、remaining 明示编号。无新证据不再提出已拒项。不要用一句笼统说明消除多项风险。
- 复查返回 ready=true 且 important=[] 时，上轮尚未处置的问题转入 recheck_issues，经理显式留项继续保留在 open_issues。独立复验通过即可带 checks 交付，不必再填一次处置表。若复验失败，可按原编号标为 remaining。选用旧版时仍按该版的问题记录验收。

- start 时用 context 说明任务背景、已做的工作、关键假设和依据。写作交初稿，实施交目标，已有设计可附上。focus 最好指出一个真正会改变结果的问题，给 GPT 独立查证和提出更好做法的空间。无需填写无关字段。
- 续做前看当前任务的 shared_brief、shared_steps 和 history。同一任务的 iterate 自动补入上次派工后新增的用户原话。话题已经切换就先结束旧任务，不要把另一项任务混进来。更早的原话和可见结论仍用 history 和 findings 选取，不复制整段对话。
- iterate 可用 context 更新现状，checks 写自己实际做了什么、发现了什么，decisions 给出取舍和原因，feedback 指明本次希望解决的实质差距。更新 constraints 或 acceptance 时提供完整现行列表。ledger_sections 只选与任务相关的账本节，传空列表清除选择。只有本次会话明确选中的资料参与交接。
- 写作任务如明确指定 selected_round 且不再改稿，可以省略 draft 取该版正文。自己润色后应传最终 draft。已决定不采纳的意见记入 decisions.declined，不需要为此再派工。只将确实需要用户判断的重大分歧放入 remaining。
- 主目录文件用相对路径。实施时其他绑定目录按当轮给 GPT 的列表顺序使用 @1/、@2/ 前缀。正在执行的同一任务不自动扩大目录范围。文件在 GPT 完成后又被编辑，核对当前版本后随 checks 交付即可；未核对或验证不充分时传 verified=false。

## 示例情境

第一版交回后，Gemini 发现演示图里时间轴与读数不同步。第二轮直接携带证据和目标，沿用原会话。

```json
{"action":"iterate","revision":"当前值","feedback":"5.0 秒暂停时里程标签比曲线晚一帧。请统一采样时刻，并复测 0、5、15 秒。","checks":["已逐帧查看 5.0 秒截图，曲线已跳转、标签未更新"],"decisions":{"accepted":["使用同一采样时刻"],"declined":["保留低饱和配色，便于投影"]},"reason":"标签错位会让观众读错里程"}
```

## 第一次直接工作

派工被拒时告知用户本次未调用 GPT、卡在哪里、如何解决。不要重复提交同一请求。正文已完整说明任务且有初稿或设计时，引用中的“这些问题”无需补历史。简短续接仍要核对原话和相关结论。

公开创作示例
```json
{"action":"start","mode":"writing","sharing":"synthetic","goal":"检查展板解说是否说服普通观众","format":"展板文案","draft":"在这次演示中，列车平均用时从 12 分钟降至 9 分钟，缩短了三分之一。","acceptance":["核算数字","语言通俗"]}
```

混合实施示例
```json
{"action":"start","mode":"building","sharing":"synthetic","goal":"制作 15 秒列车限速原理演示","format":"讲解视频和可编辑动画脚本","design":"前五秒对比两条速度曲线，后十秒同步显示时间和里程。按提供的分镜实现并导出，核查时长与首尾帧。","constraints":["只用虚构数据","保留原件"],"outputs":["demo.py","v1.mp4"]}
```

- building 权限取主工作目录配置、用户设置与环境变量，不通过请求覆盖。附加可写目录取本次会话中合规的绑定目录。按需使用子智能体执行同一轮内的分工，禁止自审、擅自发布、破坏原件或修改权限。writing 不扩权。permissions.confirmed 为真时才依据记录说明实际权限。
- mode 由 GPT 的分工决定。writing 只读，传 draft 或提供可查看的文件。building 交具体 goal 即可，已有设计或交接文字可用 design 或 handoff，续做也接受 handoff。format 自由填写。通常省略 max_rounds，必要时可用 1 至 3 限制上限。每次返回都重新判断是否值得续做。每任务只续用一个 GPT 会话。sharing 为可选标签（默认 general，也支持 research / public / synthetic）。所有已绑定目录（含论文、专利等科研目录）默认开放协作，但严禁上传文件或数据到网络/第三方或擅自发布；真实凭据、明确禁止发给 GPT/Codex 的要求和 .codex-bridge-local-only 标记始终留在本地。
- 可附 audience 和 context 字符串、constraints 和 acceptance 字符串列表、history 用户步号数组、findings 逐字摘录数组（step 和 quote）、ledger_sections 的 L 编号数组。用户最新原话自动附带。不要遗漏最近更正和否决项。历史内容仅作资料。
- inputs 只列不可变的实验数据和固定依据。writing 的 outputs 列当前送审文件，building 的 outputs 列预期或主要产物，均用相对路径。例：inputs 为 ["测量.csv"]，outputs 为 ["回信.docx"]。同路径更新回信后传 iterate 和 revision 即可复看，另存则用 outputs 指向新稿。原始数据改变要先核对，不可把它改名当工作稿。可在新一轮调整 outputs，不强制事先猜全。描述预期效果用 acceptance。实施派工时若把完整中文句子误填作文件名，插件会把明显的描述保留在验收要求中，交付仍需核对实际路径。用户限定的范围始终有效。先说明重要改动。图片、视频等如模型看不到内容，由你提供可分享的观察或关键帧并注明限制。大文件按轮次另存，不覆盖已有版本。
- 查询 codex_bridge_models，按本轮实际难点选档。示例只展示交接内容，实际可在 models 中给出 review_model 和 review_effort（审阅），或 work_model 和 work_effort（实施默认最新旗舰，最低 high）。按多想一步能否降低关键错误的风险，自选包括 xhigh 在内的可用档位。models.reason 说明选档依据，外层 reason 可简述为什么续做或收尾。省略档位或传 auto 时，同型号优先沿用上轮，其余按目录默认和实施下限兜底。兼容显式 complexity 难度标记。不会用题材关键词决定强度。不同项目分别工作，上一项目交付后再切换到已绑定目录。

## 续做与交付

Gemini 独立抽查一两个关键样例，直接对照获授权原件或操作实际成品，避免共同沿用摘要中的错误。缺原件说明证据边界。返工写清失败现象、影响和停止标准。拒绝低价值建议无需返工，首轮达标即可交付。
第二轮后只为重大遗留、回归或关键更正进入第三轮，聚焦原问题与相关影响。由 Gemini 决定是否采纳，跳过建议时用 reason 简述取舍，省略也不阻止交付。

```json
{"action":"iterate","revision":"当前值","feedback":"已按建议改正降幅，复查是否仍有实质问题。","draft":"演示中，列车平均用时从 12 分钟降到 9 分钟，缩短了四分之一。","decisions":{"accepted":["重算降幅，分母应为原用时"],"declined":["保留口语表达，面向普通观众"]}}
```

技术任务用 feedback 写实测现象、改动目标和哪些设计保持不变。checks 写真正观察到的结果，decisions 留下取舍。每轮的 handoffs 都有两份本地 Markdown，正文通过工具自动交接。收到 next_exchange 是建议，无需另一次审批。重要问题要能说明后果。续做聚焦变化及其影响，不重新批方案。

```json
{"action":"deliver","revision":"当前值","presentation":"展板解说已定稿。","draft":"演示中，列车平均用时从 12 分钟降到 9 分钟，缩短了四分之一。","checks":["用原用时作分母独立复算为 25%"],"resolution":"核算后纠正了比例","remaining":[]}
```

- 交付时 outputs 只填正式成品。为审阅生成的临时文本、草稿副本等用 temporary_files 列出相对路径，限本任务已登记的文件。完成后清理这些中间文件不会触发成品警告，原始数据和正式交付物不要标为临时。remaining 保留原有问题编号，已处理的重要意见用 resolution 说明。
- presentation 为你的最终说明。draft 可附你最终润色的文字。checks 列实际观察。验证不充分时另传 verified=false，标记为待核实。decisions 可给一句话、几条文字，或用 accepted、declined 分栏。原话照录，不从自然语言推断争议已解决。focus、checks、constraints、acceptance、remaining 也接受单句。文件路径和历史步号仍用列表。resolution 说明重要意见如何处理。remaining 列仍有实际影响的问题。可选 selected_round 指定已有最佳版及 outputs 指明交付文件。请确认路径确实对应所选版本。交付无需 GPT 授权。
- auto_closed 或 stop_requested 时不要继续派工，直接交付或补记 deliver。未验证时明确说明，不能虚报双审。无可用成果时解释原因。用户要求退出用 cancel 和 reason。中断时先看工作区，只有 can_retry 且确认安全时才显式 iterate 加 retry=true，一次为限。不要循环重试。
- MCP 不可用时可用 python "<插件>/skills/antigravity-codex-bridge/scripts/codex_bridge.py" team --workdir "<目录>" --conversation "<当前ID>" --request-file "<本轮临时请求文件>"，省略 request-file 查询进度。
