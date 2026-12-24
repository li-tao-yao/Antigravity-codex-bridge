<p align="center">
  <img src="docs/bridge-zh.png" width="100%" alt="Antigravity Codex Bridge 6.0.1 · 在 Google Antigravity 中构建受控的双模型协作流程">
</p>

<p align="center">
  <strong>简体中文</strong> · <a href="README_EN.md">English</a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="#视频演示">视频演示</a> ·
  <a href="#设计背景与三层协作分工">设计理念</a> ·
  <a href="#协作架构与工作模式">协作架构</a> ·
  <a href="#核心机制与工程实现">工程实现</a> ·
  <a href="#可复核的协作案例">协作案例</a> ·
  <a href="#安装与升级">安装与升级</a> ·
  <a href="docs/guide.zh-CN.md">使用指南</a>
</p>

<p align="center">
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.1"><img src="https://img.shields.io/github/v/release/li-tao-yao/Antigravity-codex-bridge?style=flat-square&color=0D9488&labelColor=0F172A" alt="GitHub Release"></a>
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/stargazers"><img src="https://img.shields.io/github/stars/li-tao-yao/Antigravity-codex-bridge?style=flat-square&color=2563EB&labelColor=0F172A" alt="GitHub Stars"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-334155?style=flat-square&labelColor=0F172A" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Python%20Deps-Stdlib%20Only-0F766E?style=flat-square&labelColor=0F172A" alt="Python Standard Library Only">
  <img src="https://img.shields.io/badge/MCP%20Apps-Offline%20Dual--View-0284C7?style=flat-square&labelColor=0F172A" alt="Offline Dual-View MCP Apps">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-475569?style=flat-square&labelColor=0F172A" alt="MIT License"></a>
</p>

<p align="center">
  在 <strong>Google Antigravity</strong> 的同一个对话中，<strong>Antigravity (Gemini)</strong> 负责组织任务、独立核验并最终交付；<br>
  <strong>Codex (GPT)</strong> 按任务分工承担只读审阅，或在授权范围内完成架构设计、实现与自测。<br>
  需要复核时，双方沿用同一 Codex 会话并留存双向交接记录，每个任务最多三轮。
</p>

<p align="center">
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.1/codex-bridge-6.0.1-Windows.zip"><img src="docs/windows.svg" height="36" alt="下载 Windows 版"></a>
  &nbsp;
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.1/codex-bridge-6.0.1-macOS.zip"><img src="docs/macos.svg" height="36" alt="下载 macOS 版"></a>
  &nbsp;
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.1/codex-bridge-6.0.1-Linux.zip"><img src="docs/linux.svg" height="36" alt="下载 Linux 版"></a>
</p>

## 视频演示

> 78 秒全代码宣传片（含配乐与音效）—— 本片本身由 **Antigravity (Gemini)** 与 **Codex (GPT)** 通过本插件从零协作制作，完整呈现三层分工、结构化双向交接引擎、真实制作复盘、三轮机制与离线双看板。

https://github.com/user-attachments/assets/2ffd9537-6b50-4c10-825a-8a9d50bb9bdb

<p align="center">
  <a href="docs/dashboard.png"><img src="docs/dashboard.png" width="70%" alt="全局协作看板展示本轮成果、实际权限、逐项处置、累计用量与阶段耗时"></a>
  <a href="docs/sidebar.png"><img src="docs/sidebar.png" width="28.3%" alt="深色右侧状态栏展示审阅进度、采纳与保留对照及逐项问题处置"></a>
  <br>
  <sub><a href="docs/dashboard.png">全局协作看板（<code>codex_bridge_monitor</code>）</a> · <a href="docs/sidebar.png">右侧状态栏（<code>codex_bridge_status</code>）</a>　｜　示例数据，点击查看大图</sub>
</p>

---

## 设计背景与三层协作分工

审阅一份研究报告或推进一项复杂工程时，联合使用 **Antigravity (Gemini)** 与 **Codex (GPT)** 的难点往往不在单次模型能力，而在协作方式本身：

- 如果靠人手工在两个窗口之间切换，提示词、文件路径和版本修订会迅速割裂，过程难以追溯；
- 如果堆砌多轮会前讨论和模型互相复审，不仅拉长等待时间，更隐蔽的风险在于——当两个模型看到的都是同一份中间摘要时，摘要里的计算或理解错误仍会被双方共同沿用，或者在非实质性的风格细节上反复返工。

**Antigravity-codex-bridge** 借鉴成熟工程团队的委托协作结构，将原始依据、工作稿与复核记录分开管理，把双模型配合收敛为权责清楚、过程可核查的三层分工：

| 协作层级 | 承担角色 | 核心职责 | 明确边界 |
| :--- | :--- | :--- | :--- |
| **目标与边界设定** | **用户** | 确定交付目标、硬约束与授权范围；仅在目标冲突无法推断、超出授权或涉及重大成本取舍时介入决策 | 无需在多窗口间搬运上下文、同步文件路径或逐条调解细节分歧 |
| **主控调度与独立验收** | **Antigravity (Gemini)** | 唯一用户对话入口与最终交付负责人；每轮自主选择模型与推理强度、区分硬约束与可调初案、对照授权原件或实际成品抽查并逐项裁决 | 不把单方检查声明为双模型复核；不为无实质收益的风格偏好发起额外返工 |
| **独立审阅 / 技术负责人** | **Codex (GPT)** | **`writing`**：在严格只读环境下核查公式、数据口径、推理链与结论边界<br>**`building`**：在授权与硬约束内优化架构路线，先用代表性难例验证，再同轮完成实现与自测 | 设计权不扩大文件、目录、网络或写入权限；不另开嵌套评审，不越权定稿 |

### 与常见协作方式的对照

| 维度 | 手动双窗口协作 | 常规多 Agent 审批链 | Antigravity-codex-bridge v6.0 |
| :--- | :--- | :--- | :--- |
| **交互入口** | 跨应用切换、人工同步文件 | 多角色穿插对话或频繁中途确认 | **单一 Antigravity 对话**，由 Gemini 统一承接 |
| **设计权与执行效率** | 依赖人工反复改写提示词 | 照单执行，或停留在多轮方案讨论 | **`building` 授予授权内设计权**：可修正初案、先验难例后同轮实现自测 |
| **轮次与节奏控制** | 依赖人工判断何时停止 | 易陷入反复反思或互相复审 | **单会话上下文复用 + 最多 3 轮硬上限**，首轮达标即可交付，支持本轮后手动结束 |
| **验收与问题追踪** | 人工肉眼比对改动 | 粗粒度通过/打回，容易掩盖未决风险 | **实质风险按稳定编号（`R1-1` / `P0-1`）逐项处置**，与普通偏好分离记录 |
| **共享工作区并发** | 人工筛选变更文件 | 同根目录其他项目变动易混入上下文 | **成果归属分类 + 分根候选范围控制**，支持不覆写当前文件的历史副本预览 |
| **运行依赖与登录** | 临时脚本拼装 | 依赖重、常依赖 API Key 独立配置 | **仅依赖 Python 3.10+ 标准库**，默认移除 API Key 环境变量并复用本机 Codex 登录 |

---

## 协作架构与工作模式

```mermaid
flowchart LR
    U["用户<br/>目标 · 硬约束 · 授权边界"] --> G["Antigravity (Gemini)（主控 · 唯一入口）<br/>按轮选模型与档位 · 拆分硬约束与可调设计"]
    G -->|"单模型可独立完成"| D["Antigravity (Gemini) 直接完成并交付"]
    G -->|"writing · 只读审阅"| W["Codex (GPT) 只读审阅<br/>read-only · 禁沙箱联网 · inputs 校验 SHA-256<br/>结构化输出：important / improvements / optional"]
    G -->|"building · 设计与实现"| B["Codex (GPT) 技术负责人<br/>授权内优化设计 · 先验难例 · 同轮实现与自测<br/>区分 outputs / attachments / candidates"]
    W --> V{"Antigravity (Gemini) 独立验收与逐项裁决<br/>对照原件或成品抽查 · 按编号处置实质风险<br/>复用同一 Codex 会话 · 最多 3 轮"}
    B --> V
    V -->|"观察到实质缺口或用户更正<br/>附失败现象、影响范围与停止标准"| G
    V -->|"验收达标 · 拒绝非必要建议 · 达上限或手动结束"| OUT["正式交付<br/>可打开路径 · 实测核验 · 未决边界<br/>双向 Markdown 交接记录 & 离线双视图看板"]
```

| 适用场景 | 工作模式 | 分工方式 | 权限与运行边界 |
| :--- | :--- | :--- | :--- |
| 常规问答、局部润色与小型修改 | **直接处理** | Antigravity (Gemini) 独立完成 | 不发起 Codex 调用 |
| 学术论文、审稿回复、专利交底、研究报告、演讲文案 | **`writing`（只读审阅）** | Antigravity (Gemini) 起草、修订并定稿；Codex (GPT) 只读审阅并给出带证据的分级意见；Gemini 逐项取舍 | 强制 `read-only` 沙箱、禁用沙箱命令联网、不附加可写目录，运行后核查 `files_touched == 0` |
| 科学计算、交互式工作台、数据处理流水线、代码动画、工程脚本 | **`building`（设计与实现）** | Antigravity (Gemini) 设定目标、硬约束与验收样例；Codex (GPT) 可优化架构、验证难例并同轮实现自测；Gemini 实际试运行验看后交付 | 内置默认 `workspace-write` 与 `network_access: false`（可按配置覆写）；设计授权不扩大权限 |

### 典型调用示例

在 Antigravity 对话中以 `/antigravity-codex-bridge`（兼容 `/codex-bridge`）发起协作，说明交付目标、依据文件与验收标准：

```text
# 1. 论文修订与审稿回复（writing · 只读审阅）
/antigravity-codex-bridge 依据 data.csv 修订审稿回复 reply.md。你负责结构组织、措辞与最终定稿，请 Codex 只读核对数值口径、统计推论与结论边界。保持 data.csv 不动，模型档位与复核轮次由你决定。
```

```text
# 2. 工程功能与交互工作台（building · 授权设计与实现）
/antigravity-codex-bridge 为工作台增加批量导出功能，要求保留原目录层级且不覆盖同名文件。硬约束以外的实现架构可由 Codex 优化并先用同名冲突样例自测，完成后你亲自操作验证再交付。
```

```text
# 3. 复杂技术文档与校验工具（building · 混合任务）
/antigravity-codex-bridge 基于目录内的设计资料编写一份可复算的技术规格说明及 Python 校验脚本。你负责设定硬约束与验收样例，授权 Codex 在首轮细化模块划分、先验证边界难例并同步实现，完成后你抽查原件与成品再决定是否返工。
```

---

## 核心机制与工程实现

### 1. 授权内技术设计权与设计/反馈解耦

- **硬约束与可调方案分离**：交接协议区分不可变硬要求（`constraints`）与可演进的参考方案（`design` / `plan`）。在 `building` 模式下，Codex 若发现初案在架构划分或边界处理上存在更优路线，可在硬约束和既有权限内主动修正，先用代表性难例验证可行性，再同轮完成实现与自测，并在 `important_changes` 中交代偏离依据与复验方法；仅在路线失误会导致大量不可逆返工时先交付可用样例与推荐方案。设计权绝不扩大文件、目录、网络或写入权限。
- **避免续轮静默覆盖**：长期设计基线与本轮增量反馈（`feedback` / `handoff`）分离合并并去重；续轮可沿用既有设计、整体替换，或显式传入空字符串 `""` 撤销过时方案，防止已废弃方案重新生效；用户最新更正按时间线保持最高优先级。

### 2. 共享工作区中的成果归属与变更追踪（v6.0）

- **清晰的成果与变更分类**：多项目共用同一根目录时，系统在交接上下文、本地记录、遥测日志与看板成品视图中区分 **正式交付物（`outputs`）**、**辅助附件（`attachments`，当已明确声明 `outputs` 时额外报告的验证脚本等归入此类；未预声明时有效 `artifacts` 直接作为 `outputs`）**、**归属本任务的文件变更记录（`changed`）**，以及 **仅保留在本地审计中的未认领变化（`unclaimed_changes`）**。
- **分根候选范围与历史副本预览**：采用结构化的分根 `ArtifactScope` 控制未声明新文件的候选发现范围（不硬编码目录名，隐藏目录中的辅助脚本不会放宽发现范围），避免无关兄弟目录的变更自动成为正式交付；注意 `ArtifactScope` 用于归属发现，不替代文件系统权限控制。选择历史轮次（`selected_round`）绝不会覆盖磁盘当前文件；若交付时发现当前文件与历史版本不同，预览会校验可用的历史留存副本的 SHA-256；超过 **8 MiB** 的文件仅记录指纹，需按轮次自行另存。

### 3. 基于严格 Schema 的逐项问题治理（v6.0）

- **单一语义契约**：将 8 字段严格模式 JSON Schema（`collaboration.schema.json`，禁止额外字段）的语义说明直接注入执行提示，明确区分已完成变更（`important_changes`）、实测与边界（`checks`）、非阻断建议（`improvements` / `optional`）与未决实质风险（`important`，无问题时为 `[]`）。
- **编号风险与普通偏好分离处置**：每个重要风险分配稳定编号（如 `R1-1`、`P0-1`），由 Gemini 通过 `issue_resolutions` 逐项标记为 `resolved`、`declined` 或 `remaining`，避免拒绝单项时连带清除独立缺陷；普通风格偏好不自动分配风险编号，可通过 `decisions.declined` 记录取舍，无需另行发起复核。
- **复核收敛与待复验提示**：当续轮复核返回 `ready=true` 且 `important=[]` 时，此前尚未处置的编号转入 `recheck_issues` 提醒 Gemini 独立实测核验（而 Gemini 明确标为 `remaining` 的编号仍保留在 `open_issues` 中直至解决）。复验通过并记录 `checks` 后即可正常交付。

### 4. 固定依据 SHA-256 校验与原件独立抽查

- **关键节点指纹核对**：插件记录固定依据（`inputs`）的 SHA-256 指纹，并在派工前、返回后及交付时核对（属应用层变更检测，而非系统写保护）。一旦发现源数据变化，即阻止盲目续轮或提示重新核实。`writing` 模式下允许原路径修订工作稿并送回同一会话复核，同时检测审阅期间的并发改动并核验 JSONL 运行记录中的 `files_touched == 0`。
- **原件抽查机制**：协作规则要求 Gemini 在验收阶段直接对照获授权原件或实际成品抽查 1–2 个高影响样例（缺少原件时声明验证边界），避免双模型仅凭同一份摘要共享上游偏差。

### 5. 按轮次保存双向交接记录与离线双视图看板

- **仓库外本地留痕**：每轮在独立协作状态目录生成便于人工核对的 `1-Gemini-to-GPT.md` 与 `1-GPT-to-Gemini.md` 双向交接记录，并对结构化交接包记录 `packet_sha256` 指纹，不污染项目 Git 仓库。
- **预编译单文件离线看板**：内置两套无外链 HTML MCP Apps 视图（运行无需 Node.js）：右侧状态栏展示当前任务进度、采纳/保留对照与逐项问题处置；全局看板汇总订阅额度窗口、分阶段耗时、**派工权限与运行日志核实的实际权限对照**，并在同一任务与会话的相邻成功续轮间，当累计计数可比时按差值计算本轮 Token 用量。

### 6. 仅依赖 Python 标准库，复用本机 Codex 登录与跨平台适配

- **零第三方 Python 依赖**：核心脚本完全使用 **Python 3.10+ 标准库** 编写（运行前提为宿主机已安装 Antigravity 与本机 Codex CLI）。
- **优先复用本机登录**：团队调用默认从子进程环境剥离 `OPENAI_API_KEY` 与 `CODEX_API_KEY`，优先使用本机已登录的 Codex 账户（实际额度与计费方式仍取决于本机登录账户及服务商规则）。
- **Windows / macOS / Linux 深度适配**：Windows 钩子依次兼容 PowerShell 7、Codex 随附 PowerShell 与 Windows PowerShell 5.1；若常规路径未检出 Codex，自动查询当前用户注册的 Microsoft Store 版 `OpenAI.Codex` 桌面包并核验发布者、包名与规范路径（无需修改 `WindowsApps` 目录权限）。提供三平台预打包 ZIP、便携 `python3` 导出与 `SHA256SUMS.txt` 校验文件。

---

## 可复核的协作案例

### 案例一：`writing` 只读数值与论证审阅（30 秒可手工复算）

假设固定依据 `data.csv` 为如下虚构的 4 测点实验数据（列入 `inputs`）：

| 试件 | 测点 | 基线误差 (mm) | 新方法误差 (mm) | 变化量 (mm) |
| :---: | :---: | :---: | :---: | :---: |
| A | 1 | 1 | 2 | +1（恶化） |
| A | 2 | 2 | 3 | +1（恶化） |
| A | 3 | 6 | 1 | -5（改善） |
| B | 1 | 4 | 5 | +1（恶化） |

> **关键对照**：按全部 4 个测点平均，误差由 `3.25 mm` 降至 `2.75 mm`（下降 **15.38%**）；但若按试件等权平均，基线与新方法均为 **3.50 mm**（完全持平）——因为 4 个测点中仅有 A3 改善，其余 3 个测点全部恶化。

- **初稿段落（置于 `outputs`，表述看似流畅却隐含四处实质错误）**：
  > 我们在四块试件上验证了方法稳定性。新方法对每块试件均有效，平均误差由 3.25 mm 降至 2.75 mm，降低了 18.18%，显著优于基线，支持跨试件推广。
- **Codex 首轮只读核查输出的编号问题**：
  1. **`R1-1` 分析单元混淆**：数据仅包含 A、B 两块试件共 4 个测点（A 占 3 点、B 占 1 点），将同一试件的多测点写成“四块试件”存在口径错误。
  2. **`R1-2` 相对降幅分母错误**：相对基线降幅应为 `(3.25 - 2.75) / 3.25 = 15.38%`；`18.18%` 误用新方法均值 `2.75` 作为分母。
  3. **`R1-3` 加权口径改变结论且由单点主导**：试件 A 均值由 `3.00` 降至 `2.00 mm`，而试件 B 由 `4.00` 升至 `5.00 mm`，与“对每块试件均有效”矛盾；按试件等权平均后两者持平于 `3.50 mm`，净改善全部来自 A3 单个测点。
  4. **`R1-4` 推论超出证据边界**：缺乏统计检验且两试件方向相反，不足以支持“显著优于基线”或“跨试件推广”。
- **同会话二轮收口**：Gemini 核对原表完成实质改写并在原路径送回同一 Codex 会话复核；Codex 返回 `ready=true, important=[]`，上轮未处置编号转入 `recheck_issues`，Gemini 独立复算并记录 `checks` 后于第二轮交付定稿。

### 案例二：`building` 授权架构优化与独立验收

1. **首轮完成设计修正、难例验证与实施**：Gemini 明确交付目标、不可变 `constraints`、验收样例及可调初案 `design`，并将主成品路径声明于 `outputs`。Codex 在检查边界条件后优化模块分层，先构造同名冲突难例验证通过，随即同轮完成实现与自动化自测，并在 `important_changes` 中交代偏离理由；由于主成品已预先声明，Codex 额外报告的辅助校验脚本自动归入 `attachments`，不混入正式 `outputs`。
2. **实测抽查与定向收口**：Gemini 直接试运行成品并对照原始需求抽查边界场景；若发现真实缺口，携带“可观察失败现象 + 影响范围 + 停止标准”定向发起第二轮修复；对非阻断性的样式或措辞偏好，直接通过 `decisions.declined` 记录不采纳理由，避免无效返工，验收达标即交付。

---

## 安装与升级

环境前提：**Google Antigravity**、**Python 3.10+** 及已登录的本机 **Codex**（执行 `codex login status` 确认）。插件仅依赖 Python 标准库并内置预编译离线看板，**运行无需安装 Node.js 或任何第三方 Python 包**。

### 方式一：平台预打包 ZIP 首次安装（推荐）

点击页面顶部 **Windows / macOS / Linux** 按钮下载对应平台的发布包并解压，在包含 `codex-bridge` 目录的位置打开终端执行：

```sh
agy plugin validate --strict ./codex-bridge
agy plugin install ./codex-bridge
```

### 方式二：旧版升级，或未配置 `agy` CLI 时安装

下载 [v6.0.1 完整源码包](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.1/Antigravity-codex-bridge-v6.0.1.zip)（或克隆 `v6.0.1` 标签），解压后在包含 `scripts` 的根目录执行：

- **Windows**：`python scripts/install_global.py --mode plugin --force`
- **macOS / Linux**：`python3 scripts/install_global.py --mode plugin --force`

安装或升级完成后请**完全退出并重新打开 Antigravity**，在插件管理页确认 **Antigravity-codex-bridge** 已启用，新开对话即可通过 `/antigravity-codex-bridge` 启动协作。

> 需要环境诊断、环境变量优先级或排错说明？请参阅 [完整安装、配置与排错指南](docs/guide.zh-CN.md#安装检查) 及 [v6.0.1 发布说明与 SHA-256 校验](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.1)。

---

## 权限边界、安全说明与测试覆盖

- **模型服务通信与沙箱命令联网的区别**：**请仅将获准交由相应模型处理的材料纳入协作。** 两种模式均会与对应模型服务通信；`writing` 强制 Codex 运行于 `read-only` 沙箱并禁用沙箱命令联网；`building` 内置默认 `workspace-write` 与 `network_access: false`，仅在显式配置时放开联网（详见 [权限与目录说明](docs/guide.zh-CN.md#权限与目录)）。
- **目录范围与本地排除**：多项目共用根目录时优先指定具体子项目作为 `workdir`；对不希望参与协作的目录放置空文件 `.codex-bridge-local-only`。插件内置常见凭据与本地限制拦截，但文件归属与规则检查属于应用层防护，**不能替代操作系统级访问控制**。
- **自动化测试与兼容保证**：仓库内置 **273 项 Python 自动化单元测试**（覆盖共享目录成果归属、只读写入核查、逐项问题处置、Windows Store 与多宿主 PowerShell 发现、敏感信息脱敏及安装器安全）、**43 项单文件看板渲染测试** 及 `agy plugin validate --strict .` 严格插件校验；v6.0.1 保留协作记录 `budget_version: 5` 以兼容既有历史任务记录。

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
