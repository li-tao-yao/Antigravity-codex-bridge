<p align="center">
  <img src="docs/bridge-zh.png" width="100%" alt="Antigravity Codex Bridge 6.0.0 · 在 Google Antigravity 中构建老板—经理—技术负责人三层双模型协作">
</p>

<p align="center">
  <strong>简体中文</strong> · <a href="README_EN.md">English</a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="#为什么不是又一个多智能体框架">设计哲学</a> ·
  <a href="#六大核心工程创新">核心创新</a> ·
  <a href="#协作架构与工作模式">协作架构</a> ·
  <a href="#可手工复核的能力示例">能力示例</a> ·
  <a href="#安装与升级">快速安装</a> ·
  <a href="docs/guide.zh-CN.md">详细指南</a>
</p>

<p align="center">
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.0"><img src="https://img.shields.io/github/v/release/li-tao-yao/Antigravity-codex-bridge?style=flat-square&color=10B981&labelColor=0F172A" alt="GitHub Release"></a>
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/stargazers"><img src="https://img.shields.io/github/stars/li-tao-yao/Antigravity-codex-bridge?style=flat-square&color=2563EB&labelColor=0F172A" alt="GitHub Stars"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&labelColor=0F172A" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Dependencies-Zero-10B981?style=flat-square&labelColor=0F172A" alt="Zero Dependencies">
  <img src="https://img.shields.io/badge/MCP%20Apps-Offline%20Dual--View-0EA5E9?style=flat-square&labelColor=0F172A" alt="Offline Dual-View MCP Apps">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-64748B?style=flat-square&labelColor=0F172A" alt="MIT License"></a>
</p>

<p align="center">
  <strong>把“老板 — 项目经理 — 技术负责人”的人类高效协作机制，直接搬进 Google Antigravity。</strong><br>
  你只在一个对话里和 <strong>Gemini</strong> 沟通；<strong>Gemini</strong> 自主调度 <strong>Codex (GPT)</strong> 只读审阅或架构设计与实现，<br>
  双方自行完成上下文交接、独立验收与有界返工（最多 3 轮），最终交付经核实的成品。
</p>

<p align="center">
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-Windows.zip"><img src="docs/windows.svg" height="36" alt="下载 Windows 版"></a>
  &nbsp;
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-macOS.zip"><img src="docs/macos.svg" height="36" alt="下载 macOS 版"></a>
  &nbsp;
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-Linux.zip"><img src="docs/linux.svg" height="36" alt="下载 Linux 版"></a>
</p>

<p align="center">
  <a href="docs/dashboard.png"><img src="docs/dashboard.png" width="70%" alt="全局协作看板展示本轮成果、实际权限、逐项处置、累计用量与阶段耗时"></a>
  <a href="docs/sidebar.png"><img src="docs/sidebar.png" width="28.3%" alt="深色右侧状态栏展示审阅进度、采纳与保留对照及逐项问题处置"></a>
  <br>
  <sub><a href="docs/dashboard.png">全局协作看板（<code>codex_bridge_monitor</code>）</a> · <a href="docs/sidebar.png">右侧状态栏（<code>codex_bridge_status</code>）</a>　｜　演示数据，点击查看大图</sub>
</p>

---

## 为什么不是“又一个多智能体框架”？

在科研写作、数据分析与复杂工程开发中，同时使用 **Gemini** 与 **Codex (GPT)** 往往陷入两种极端：

- **手动双开**：人沦为复制粘贴搬运工——反复整理上下文、跨窗口拷贝提示词与文件、人工裁决两个模型互相挑刺。
- **过度编排的多 Agent 蜂群**：堆砌会前评审、方案投票、GPT 审 GPT、无限循环反思——不仅慢、耗额度，而且两个模型共看同一份摘要仍会**共同继承同一个错误**，还常为配色、措辞等低价值偏好陷入无效返工。

**Antigravity-codex-bridge** 从真实团队的高效协作方式出发，将双模型关系收敛为清晰、克制、权责分明的三层组织结构：

| 人类角色对应 | 承担方 | 负责什么 | 明确不做什么 |
| :--- | :--- | :--- | :--- |
| **老板（Boss）** | **你** | 定目标、硬约束、授权边界与成本预期；仅在目标冲突无法推断、超授权或重大成本取舍时拍板 | 不搬运提示词、不跨窗口传文件、不充当两个模型的日常裁判 |
| **项目经理（Manager）** | **Gemini** | 唯一对话入口与最终负责人；逐轮自主选模型与思考强度、拆分硬约束与可调建议、对照授权原件或实际成品独立抽查、裁决取舍与交付 | 不把个人检查虚报为双审、不为低价值吹毛求疵盲目返工 |
| **技术负责人 / 独立审稿人（Tech Lead / Reviewer）** | **Codex (GPT)** | **`building`**：在授权与硬约束内质疑初案、优化架构与路线、先验代表性难例再同轮实现自测<br>**`writing`**：严格只读核对公式、数据口径、逻辑与结论边界 | 不扩大文件/网络/目录权限、不另开循环评审、不抢夺最终定稿权 |

### 与常见方案的架构差异

| 维度 | 手动双开窗口 | 常见多 Agent 蜂群 / 审批链 | Antigravity-codex-bridge v6.0 |
| :--- | :--- | :--- | :--- |
| **用户入口** | 频繁切窗口、手动传文件 | 角色繁杂或频繁打断确认 | **单一 Antigravity 对话**，Gemini 全程对接 |
| **设计权分配** | 靠人工反复改提示词 | 要么僵化执行、要么空转讨论计划 | **`building` 授予同轮设计权**：可优化架构并先验难例后直接实施 |
| **轮次与收口** | 人工兜底 | 易陷入无限反思与自审内耗 | **单会话复用 + 硬性 3 轮上限**，首轮达标即交付，侧栏可随时熔断 |
| **验收防误报** | 肉眼对照 | 笼统打分，拒一项易清掉其他问题 | **逐项问题编号（`R1-1` / `P0-1`）**，区分未决缺陷、待复验与可选偏好 |
| **共享目录并发** | 人工挑文件 | 易将同目录其他项目改动混入上下文 | **四层文件归属隔离 + 分根作用域**，并发项目零污染且支持历史版本回选 |
| **部署与计费** | 手动配置 | 依赖重、常走 API Key 计费 | **Python 3.10+ 零第三方依赖**，默认剥离 API Key 优先复用本机 Codex 订阅 |

---

## 六大核心工程创新

1. **授权内技术设计权 × 长期设计/本轮反馈解耦**
   - 明确区分不可变硬约束（`constraints`）与可调整设计基线（`design` / `plan`）。`building` 模式下 Codex 可主动发现并纠正经理初案中的架构或分类疏漏，用最难的代表样例验证后同轮完成实施与自测，仅在错误路线会造成大量不可逆返工时先交可用样例与推荐方案；设计权绝不扩大任何文件、目录、网络或写入权限。
   - 长期设计基线与本轮差异（`feedback` / `handoff`）分离合并去重，消除多字段静默覆盖；续轮可沿用、整体替换或传空串 `""` 显式撤销旧方案，过时设计不再复活；用户最新更正按时间线始终最高优先。
2. **共享工作区四层文件归属隔离与可验证历史回溯（v6.0 新增）**
   - 多项目共用同一根目录并发工作时，彻底分离 **正式成品（`outputs`）**、**辅助脚本（`attachments`）**、**归属变更（`changed`）** 与 **仅留本地审计的未认领变化（`unclaimed_changes`）**。同步覆盖交接上下文、Markdown 镜像、遥测日志与看板成品视图，无关兄弟目录与临时杂项不再混入下一轮提示词。
   - 基于纯结构化的分根 `ArtifactScope`（不硬编码任何目录名，隐藏目录附件如验证脚本不放宽发现范围），为同范围未声明新文件留存 `candidates` / `candidate_copies`；即使第二轮覆盖了文件，仍可凭 `selected_round` 找回第一版留存副本，预览前强制校验副本 SHA-256，且绝不覆盖磁盘当前原件。
3. **逐项问题编号治理 × 抗过度返工验收机制（v6.0 新增）**
   - 将 8 字段严格 JSON Schema（`collaboration.schema.json`）的语义描述作为单一真相源直接注入执行提示，严格区分“已完成改动（`important_changes`）”“实测与边界（`checks`）”“非阻断建议（`improvements` / `optional`）”与“未决实质风险（`important`）”。
   - 每个重要风险分配稳定编号（如 `R1-1` / `P0-1`），支持逐项 `resolved` / `declined` / `remaining` 处置：拒绝某条风格偏好绝不会顺带清除独立的数据或逻辑缺陷；已拒项记入 `declined_issues`，无新客观证据不再重复骚扰。
   - 续轮中当 Codex 明确以 `ready=true` 且 `important=[]` 确认清零时，上轮未决问题自动转入 `recheck_issues` 提醒 Gemini 实测复验，带实测 `checks` 即可正常交付，告别“修完仍报风险”的假阳性警报。
4. **固定依据 SHA-256 锁定 + 原件独立抽查**
   - 原始数据与固定参考（`inputs`）全程记录 SHA-256 指纹，一旦变动立即阻止盲目续轮并标注风险；`writing` 模式下允许原路径修订工作稿并送回同一会话复核，同时捕获审阅期间的并发改动与独立的 JSONL `files_touched` 写入痕迹。
   - 规则明确要求 Gemini 抽查 1–2 个高影响样例，直接对照获授权原件或实际成品核验（缺原件时声明证据边界），避免双模型因共读同一份摘要而共同继承上游错误。
5. **双向可追溯本地交接原件 + 零外链双视图 MCP Apps 看板**
   - 每轮在仓库外的协作状态目录自动生成带轮次编号的 `1-Gemini-to-GPT.md` 与 `1-GPT-to-Gemini.md` 双向交接文档及包指纹（`packet_sha256`），不污染项目仓库。
   - 内置两套预编译单文件离线 HTML 看板（无 CDN 外链、无需安装 Node.js 即可运行）：右侧状态栏盯单任务实时轨迹、取舍与逐项处置；全局看板汇总订阅额度、分阶段耗时、**派工权限 vs 运行日志核实的实际权限**，并对同一会话相邻成功续轮自动按累计差值核算本轮 Token 用量。
6. **零依赖、订阅优先与跨平台深度适配**
   - 纯 **Python 3.10+ 标准库** 实现，无任何第三方 Python 依赖。
   - 团队调用默认剥离 `OPENAI_API_KEY` 与 `CODEX_API_KEY`，直接复用本机已登录的 Codex 订阅，防止误触发 API 计费。
   - 跨平台支持 Windows、macOS、Linux：Windows 钩子兼容 PowerShell 7、Codex 随附 PowerShell 与 Windows PowerShell 5.1，并支持通过签名与路径校验自动发现 Microsoft Store 版 `OpenAI.Codex` 桌面包（无需修改 `WindowsApps` 目录权限）；提供三平台预打包 ZIP、便携 `python3` 导出与 `SHA256SUMS.txt` 校验。

---

## 协作架构与工作模式

```mermaid
flowchart LR
    U["老板（用户）<br/>目标 · 硬约束 · 授权边界"] --> G["项目经理（Gemini · 唯一入口）<br/>自主选模型与档位 · 拆分硬约束与可调设计"]
    G -->|"简单修改 / 独立可完成"| D["Gemini 直接完成并交付"]
    G -->|"writing · 只读审阅"| W["Codex 只读核查<br/>read-only · 禁联网 · inputs 锁定 SHA-256<br/>分级反馈：important / improvements / optional"]
    G -->|"building · 设计与实现"| B["Codex 技术负责人<br/>授权内优化架构 · 先验难例 · 同轮实施与自测<br/>输出四层归属隔离：outputs / attachments / candidates"]
    W --> V{"Gemini 独立验收与逐项裁决<br/>抽查原件/成品 · 按 R1-1/P0-1 处置<br/>同一 Codex 会话，最多 3 轮"}
    B --> V
    V -->|"观察到实质缺口 / 关键更正<br/>带失败现象、影响与停止标准"| G
    V -->|"首轮/复验达标 · 拒低价值建议 · 达上限或手动熔断"| OUT["交付最终成果<br/>可打开路径 · 实测依据 · 未决边界<br/>双向 Markdown 交接记录 & 双视图离线看板"]
```

| 场景 | 模式 | 角色分工 | 沙箱与权限边界 |
| :--- | :--- | :--- | :--- |
| 简单问答、局部措辞微调 | **直接处理** | Gemini 独立完成，不发起外部调用 | 不触发 Codex 调用 |
| 论文、审稿回信、专利交底、研究报告、演讲文案 | **`writing`（只读审阅）** | Gemini 起草、修订与定稿；Codex 只读审阅并提出带证据的分级问题；Gemini 逐项裁决 | 强制 `read-only` 沙箱、关闭沙箱命令联网、不附加额外可写目录、独立审计 `files_touched == 0` |
| 科学计算、前端工作台、数据处理、代码动画、工程脚本 | **`building`（设计与实现）** | Gemini 定目标、硬约束与验收标准；Codex 作为技术负责人可优化架构、先验难例并同轮实现自测；Gemini 独立试用验看后交付 | 内置默认 `workspace-write` + `network_access: false`；可按配置启用联网或调整沙箱；设计权不扩权 |

### 开箱即用的对话示例

直接在 Antigravity 对话中输入 `/antigravity-codex-bridge`（兼容 `/codex-bridge`），说明交付目标、可用文件与验收条件即可：

```text
# 1. 科研论文 / 审稿回信（writing 只读审阅）
/antigravity-codex-bridge 结合 data.csv 修订审稿回信 reply.md。你负责结构、表达与最终定稿，请 Codex 只读核对数值口径、统计推论与结论边界。保持 data.csv 只读不动，模型档位和是否复核由你决定。
```

```text
# 2. 交互工具 / 工程功能（building 授权技术设计与实施）
/antigravity-codex-bridge 给工作台增加批量导出功能，要求保留原目录结构且不覆盖同名文件。约束条件见 constraints，具体实现架构可由 Codex 优化并先用两个同名文件自测，完成后你亲自操作验收再交付。
```

```text
# 3. 复杂知识整理 / 跨媒体脚本（building 混合任务）
/antigravity-codex-bridge 基于目录内资料制作一份可交互复算的专题讲义与校验脚本。你定目标、硬约束和验收样例，授权 Codex 自主细化分类与验证脚本并在首轮直接实现，完成后你抽查关键原件与输出再决定是否返工。
```

---

## 可手工复核的能力示例

### 示例 A · `writing` 只读数值与逻辑审阅（30 秒手工可验）

固定依据 `data.csv`（完全虚构的 4 测点合成数据）：

| 试件 | 测点 | 基线误差 (mm) | 新方法误差 (mm) | 变化 (mm) |
| :---: | :---: | :---: | :---: | :---: |
| A | 1 | 1 | 2 | +1（恶化） |
| A | 2 | 2 | 3 | +1（恶化） |
| A | 3 | 6 | 1 | -5（改善） |
| B | 1 | 4 | 5 | +1（恶化） |

- **初稿表述（看似合理、实则暗藏 4 处硬伤）**：
  > 我们在四块试件上验证了稳定性。新方法对每块试件都有效，平均误差由 3.25 mm 降至 2.75 mm，降低了 18.18%，显著优于基线，足以支持跨试件推广。
- **Codex 首轮只读核查命中要点**（`data.csv` 锁定在 `inputs`，工作稿放在 `outputs`）：
  1. **`R1-1` 样本口径混淆**：仅有 A、B 两块试件共 4 个测点（A 占 3 点、B 占 1 点），不能将同试件多测点表述为“四块独立试件”。
  2. **`R1-2` 相对降幅分母错误**：基线均值 `3.25 mm`、新方法 `2.75 mm`，相对基线应为 `(3.25 - 2.75) / 3.25 = 15.38%`；`18.18%` 错用新方法均值 `2.75` 作分母。
  3. **`R1-3` 权重反转与单点拉动**：A 均值由 `3` 降至 `2`，但 B 单点由 `4` 升至 `5`，与“对每块试件都有效”矛盾；若按试件等权平均，基线 `(3+4)/2 = 3.50 mm` 与新方法 `(2+5)/2 = 3.50 mm` 完全持平；净改善完全来自 A 第 3 测点。
  4. **`R1-4` 结论过度外推**：无统计检验且两试件方向相反，不足以宣称“显著优于基线”或“跨试件推广”。
- **同会话二轮收口**：Gemini 核对原表实质改写，同路径送回原 Codex 会话复核；Codex 返回 `ready=true, important=[]`，上轮问题转入 `recheck_issues`，Gemini 独立复算无误后带 `checks` 直接交付定稿，全程两轮收束。

### 示例 B · `building` 授权架构设计 + 经理独立验收

在复杂工程或长篇技术资料构建任务中：
1. **首轮同轮完成设计与实施**：Gemini 仅设定目标、不可变 `constraints`、验收样例及可调建议 `design`（例如建议按固定模块划分）；Codex 发现按核心数据结构重新分层更不易出错，验证代表性难例后在首轮直接实施并运行自动化校验，同时在 `important_changes` 中交代偏离理由与复验脚本位置（脚本自动归入 `attachments`，不污染正式 `outputs`）。
2. **独立抽查避免盲区、精准拒绝零内耗**：Gemini 不止看报告摘要，而是直接从原始材料或成品抽查关键体验与边界样例；发现边界条件遗漏或同名覆盖等真实缺口时，携带“可观察失败现象 + 影响 + 停止标准”定向发起第 2 轮修复；若 Codex 附带低价值样式偏好，Gemini 通过逐项处置拒绝并说明理由，达标即收尾交付，无需用户居中协调。

---

## 安装与升级

环境前提：**Google Antigravity**、**Python 3.10+**、已登录的本机 **Codex**（执行 `codex login status` 确认）。插件复用本机 Codex 登录，使用预编译离线看板，**运行无需安装 Node.js 或任何第三方 Python 包**。

### 方式一：平台安装包首次安装（推荐）

点击页面顶部 **Windows / macOS / Linux** 按钮下载对应 ZIP 并解压，在包含 `codex-bridge` 文件夹的目录打开终端执行：

```sh
agy plugin validate --strict ./codex-bridge
agy plugin install ./codex-bridge
```

### 方式二：旧版升级，或未安装 `agy` 命令

下载 [v6.0.0 完整源码包](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/Antigravity-codex-bridge-v6.0.0.zip)（或克隆 `v6.0.0` 标签），解压后在包含 `scripts` 的目录运行：

- **Windows**：`python scripts/install_global.py --mode plugin --force`
- **macOS / Linux**：`python3 scripts/install_global.py --mode plugin --force`

安装或升级后请**完全退出并重新打开 Antigravity**，在插件列表确认 **Antigravity-codex-bridge** 已启用，新开对话即可使用 `/antigravity-codex-bridge`。

> 遇到环境、路径或斜杠命令问题？查看 [完整安装、配置与排错指南](docs/guide.zh-CN.md#安装检查) 或 [v6.0.0 发布说明与 SHA-256 校验](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.0)。

---

## 权限边界、数据安全与工程质量

- **模型通信与沙箱联网严格区分**：**请仅将获准交由相应模型处理的材料纳入协作。** 两种模式均会与对应模型服务通信；`writing` 强制 Codex 为 `read-only` 且禁止沙箱命令联网；`building` 内置默认 `workspace-write` + `network_access: false`，仅在用户配置允许时放开联网（详见 [权限与目录说明](docs/guide.zh-CN.md#权限与目录)）。
- **本地隔离与目录建议**：多项目共用根目录时优先指定具体子项目作为 `workdir`；对不希望参与协作的目录放置空文件 `.codex-bridge-local-only`。插件内置常见凭据与本地指令拦截，但文件归属与规则检查属于应用层防护，**不能替代操作系统级访问控制**。
- **自动化验证与历史兼容**：仓库内置 **256 项 Python 自动化单元测试**（覆盖共享目录并发隔离、只读写入检测、逐项问题处置、跨平台 PowerShell/Windows Store 发现、隐私脱敏与安装器安全）、**43 项单文件看板渲染测试** 与 `agy plugin validate --strict .` 严格插件校验；v6.0.0 保留协作记录 `budget_version: 5` 以只读兼容既有历史任务。

---

<p align="center">
  <a href="docs/guide.zh-CN.md">完整使用指南</a> ·
  <a href="skills/antigravity-codex-bridge/SKILL.md">协作技能规范</a> ·
  <a href="skills/antigravity-codex-bridge/references/prompt_contract.md">交接协议细则</a> ·
  <a href="docs/guide.zh-CN.md#开发与测试">开发与测试</a> ·
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/issues">反馈问题</a> ·
  <a href="https://github.com/li-tao-yao/context-anchor">Context Anchor</a> ·
  <a href="LICENSE">MIT License</a>
</p>
