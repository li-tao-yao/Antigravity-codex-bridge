<div align="center">

<img src="assets/logo.svg" alt="Antigravity-codex-bridge Logo" width="72" height="72" />

# Antigravity-codex-bridge

**在 Google Antigravity 中，由 Gemini 主导任务，调用 Codex 审阅文稿或实现技术方案。**

*保留每轮交接记录、检查结果与取舍依据，支持在同一 Codex 会话中按需复核（最多 3 轮），内置双视图状态看板。*

**简体中文** · [English](README_EN.md) · [工作模式](#两种协作模式) · [看板预览](#内置状态看板) · [快速安装](#快速安装) · [可复算示例](#虚构数据协作示例) · [权限与数据边界](#权限多目录与数据边界)

`v5.0.1` · `Google Antigravity Plugin` · `MCP Apps` · `Python 3.10+（无第三方 Python 依赖）` · `MIT License`

</div>

---

## 简介

在科研写作、数据分析与工程开发中，同时使用 Gemini 与 Codex 往往需要反复切换窗口、手动整理上下文和核对修改。早期版本中，引入会前评估、方案表决、模型自审与强制双签等多阶段审批显著增加了交接成本，也容易使普通任务停滞。

**Antigravity-codex-bridge v5.0** 将双模型协作收束为一个清晰、可追溯的单会话工作流：

- **Gemini 负责主控**：理解需求、设计方案、起草文稿、实测验看、决定是否采纳建议以及最终交付。
- **Codex 按分工介入**：在 `writing` 模式下以只读沙箱独立核查逻辑、数据与论证；在 `building` 模式下直接实现代码、计算、界面或脚本并自测。
- **可追溯交接与有限轮次**：每轮在本地状态目录写入带轮次编号的 Markdown 交接记录（如 `1-Gemini-to-GPT.md`、`1-GPT-to-Gemini.md`），单个协作任务最多 3 轮，由 Gemini 结合实测决定继续或交付。

---

## 两种协作模式

```mermaid
flowchart LR
    U["用户请求<br/>/antigravity-codex-bridge 或自然语言"] --> G["Gemini 主控<br/>理解目标 · 选择模式与档位"]
    G -->|"简单修改 / 直接处理"| D["Gemini 直接完成并交付"]
    G -->|"writing · 只读审阅"| W1["Gemini 起草或修订工作稿<br/>(inputs 记录固定依据 SHA-256)"] --> W2["Codex 同会话只读核查<br/>(区分重要问题 / 改进建议 / 可选项)"] --> W3{"Gemini 验看并自主取舍<br/>(最多 3 轮)"}
    W3 -->|"实质改稿或关键更正"| W2
    W3 -->|"确认交付或达上限"| OUT["输出成果、实测依据与未决说明"]
    G -->|"building · 技术实施"| B1["Gemini 提供目标、设计与验收标准"] --> B2["Codex 实施并自测<br/>(≥ high · 可含同会话绑定目录)"] --> B3{"Gemini 运行/操作实测<br/>(最多 3 轮)"}
    B3 -->|"存在实质缺口"| B2
    B3 -->|"验收通过或达上限"| OUT
```

| 场景 | 模式 | 分工方式 | 沙箱与改动范围 |
| :--- | :--- | :--- | :--- |
| 简单问答、局部文字微调 | **直接处理** | Gemini 独立完成，不调用 Codex | 不触发外部模型调用 |
| 论文、审稿回复、专利交底、研究方案、演示文案 | **`writing`（只读审阅）** | Gemini 起草与修改；Codex 只读审阅并给出分级意见；Gemini 决定采纳或保留 | 强制 `read-only` 沙箱，关闭沙箱命令联网，不附带额外可写目录 |
| 科学计算、数据处理、前端工作台、代码动画、工程脚本 | **`building`（技术实施）** | Gemini 给出目标与验收标准；Codex 直接实现并自测（无额外 GPT 自审）；Gemini 亲自验看后交付 | 内置默认 `workspace-write` 且关闭沙箱命令联网；可按配置启用联网或调整沙箱 |

---

## 内置状态看板

安装为完整插件后，提供两套单文件离线 **MCP Apps** 面板，原生嵌入 Google Antigravity（下图为超声教学工作台演示数据下的界面预览）：

<table>
  <tr>
    <td width="34%" valign="top">
      <strong>右侧状态栏 · Codex Status</strong><br/>
      <sub>展示当前模型、思考强度与选档来源、实际核实权限、交付摘要、采纳/保留对照及成果与交接文档路径复制</sub>
      <p></p>
      <img src="docs/sidebar.png" alt="Codex Status 右侧状态栏界面预览" width="100%" />
    </td>
    <td width="66%" valign="top">
      <strong>全屏协作看板 · Codex Monitor</strong><br/>
      <sub>提供任务切换、可用订阅额度定期刷新（服务端缓存 60 秒）、累计统计、分阶段耗时与可展开调用历史</sub>
      <p></p>
      <img src="docs/dashboard.png" alt="Codex Monitor 全屏协作看板界面预览" width="100%" />
    </td>
  </tr>
</table>

- **结果留存与历史折叠**：自动跟随模式下，已完成且包含 Codex 成果（`round >= 1`）的交付卡片默认展开 **10 分钟**，便于查看摘要与取舍；超时或新任务开始准备时自动折叠至历史，零轮中断、已取消与直接处理记录保留在历史折叠区。
- **写入容错**：对看板状态文件常见的锁冲突或只读异常做了容错隔离，进度记录写入失败会标记提示，不会因此中止已运行的 Codex 调用或丢弃结果。

---

## 快速安装

### 环境前提

1. **Google Antigravity**（桌面端或 `agy` CLI）。
2. **Codex CLI** 已在本机安装并登录（执行 `codex login status` 确认状态）。插件复用已登录的 Codex CLI，默认不透传 OpenAI API Key，实际可用型号、调用权限与额度取决于你的 Antigravity 与 Codex 账户。
3. **Python 3.10+**（仅依赖标准库，无需安装第三方 Python 包）。
4. **模型目录说明**：`building` 模式默认从当前账户可用目录中解析符合规则的最新旗舰型号（要求版本号 ≥ 6.3 的旗舰或 `astra` 型号，最低思考强度 `high`）；若账户目录中无法确认符合条件的旗舰，默认派工会被阻止以避免静默降级，此时也可由 Gemini 显式指定目录中其他支持 `high` 及以上档位的 GPT 型号。`writing` 审阅模式支持选用目录中较轻档位（如 `medium`）。

### 方式一：安装为完整 Antigravity 插件（推荐）

包含 Skill、MCP 服务、双视图看板与生命周期钩子：

```bash
git clone https://github.com/li-tao-yao/Antigravity-codex-bridge.git
cd Antigravity-codex-bridge

# 安装至 ~/.gemini/config/plugins/codex-bridge（展示名：Antigravity-codex-bridge）
# Windows
python scripts/install_global.py --mode plugin --force

# macOS / Linux
python3 scripts/install_global.py --mode plugin --force
```

macOS / Linux 建议用稳定的 Python 3.10+ 环境执行上方安装脚本。安装器为三个钩子及 MCP 写入本次解释器的绝对路径，桌面端无需配置 `python` 别名。若移动或删除了该解释器，重新执行安装即可。下文的 Python 命令在这些系统上也请使用 `python3`。

Windows 会查找标准 PowerShell 7、PATH 中的独立可执行文件、Codex 自带的 PowerShell 及系统 Windows PowerShell 5.1。若只使用 `python3` 的电脑通过 agy 安装，先按下方方式生成可移植目录。桌面端的 PATH 需能找到 `python3`。

```bash
python3 scripts/install_global.py --portable-python3 --target ../codex-bridge-python3
agy plugin validate --strict ../codex-bridge-python3
agy plugin install ../codex-bridge-python3
```

若桌面环境已提供 `python` 命令，也可从仓库根目录用 `agy` 校验并安装。

```bash
agy plugin validate --strict .
agy plugin install .
```

> **安装与升级提示**：完成后请**完全退出并重新打开 Antigravity**，以加载最新的 MCP 服务、面板与钩子。<br/>
> 插件展示名为 `Antigravity-codex-bridge`，斜杠命令为 `/antigravity-codex-bridge`（钩子与请求识别同时兼容旧命令 `/codex-bridge`）；底层唯一键 `name` 与安装目录保持 `codex-bridge` 以兼容既有配置。

### 方式二：安装为独立全局 Skill

仅安装协作规范与底层 CLI 脚本，**不包含** MCP 服务、可视化看板与生命周期钩子。由于完整的 `team` 协作流程依赖插件钩子建立宿主会话绑定，如需使用带会话绑定与看板的完整双模型协作，请采用方式一安装为插件：

```bash
python scripts/install_global.py --mode skill --force
```

---

## 虚构数据协作示例

以下使用一组**完全虚构的 4 测点合成数据**，演示 `writing` 模式下只读审阅如何核查定量陈述，以及修订后如何在同一会话中完成第二轮复核（数值可直接手工复算）：

**固定依据 `data.csv`（虚构数据）**：

| 试件 | 测点 | 基线误差 (mm) | 新方法误差 (mm) | 变化 (mm) |
| :---: | :---: | :---: | :---: | :---: |
| A | 1 | 1 | 2 | +1（恶化） |
| A | 2 | 2 | 3 | +1（恶化） |
| A | 3 | 6 | 1 | -5（改善） |
| B | 1 | 4 | 5 | +1（恶化） |

- **初稿表述（含多处隐蔽问题）**：<br/>
  > 我们在四块试件上验证了稳定性。新方法对每块试件都有效，平均误差由 3.25 mm 降至 2.75 mm，降低了 18.18%，显著优于基线，足以支持跨试件推广。
- **首轮只读审阅核查要点**：
  1. **样本口径错误**：记录中仅有 A、B 两块试件共 4 个测点（A 占 3 点、B 占 1 点），现有记录不足以支持将同一试件上的多个测点视为 4 块独立试件。
  2. **相对降幅分母错误**：基线总误差 13 mm（均值 3.25 mm），新方法总误差 11 mm（均值 2.75 mm），绝对降幅 0.50 mm；相对基线应为 `(3.25 - 2.75) / 3.25 = 15.38%`，18.18% 错误地以新方法均值 2.75 为分母。
  3. **分试件方向相反且存在权重反转**：A 试件均值由 3 mm 降至 2 mm，而 B 试件唯一测点由 4 mm 升至 5 mm，与“对每块试件都有效”矛盾；若先计算每块试件的均值再对两块试件等权平均，基线为 `(3 + 4) / 2 = 3.50 mm`，新方法为 `(2 + 5) / 2 = 3.50 mm`，两者完全持平，15.38% 的降幅仅在测点等权口径下成立。
  4. **单点拉动均值**：总体净降低 2 mm 完全来自 A 试件第 3 测点（6 mm → 1 mm），其余 3 个测点误差均增加 1 mm。
  5. **结论过度外推**：未提供统计检验，且仅两块试件、结果方向相反，不足以宣称“显著优于基线”或“支持跨试件推广”。
- **第二轮同会话复核与收口**：<br/>
  Gemini 核实 `data.csv` 后对初稿进行实质性重写，并保留 `data.csv` 在 `inputs`、工作稿在 `outputs` 发起第二轮复审。Codex 在同一会话中重新核对修订稿与原始数据指纹，确认全部数值与结论边界一致后，Gemini 交付最终稿：
  > 数据仅含 A、B 两试件共 4 个测点（A 占 3 点、B 占 1 点），现有记录不足以支持将同一试件上的多个测点视为相互独立的样本，亦不足以确认两试件独立。按测点等权计算，平均误差由 3.25 mm 降至 2.75 mm，相对基线降低 15.38%；但若按试件等权平均，基线与新方法均为 3.50 mm。总体改善完全由 A 第 3 测点（6 mm 降至 1 mm）拉动，其余 3 点均增加 1 mm；A 均值由 3 mm 降至 2 mm，B 单点由 4 mm 升至 5 mm。本次未做统计检验，且两试件变化方向相反，不足以证明跨试件稳定性、统计显著性或推广性。

<details>
<summary><strong>展开查看：常用场景提示词示例</strong></summary>

```text
# 论文 / 审稿回信（writing 只读审阅）
/antigravity-codex-bridge 请结合 data.csv 修改审稿回复 reply.md。你负责结构、表达与最终定稿，请 Codex 只读核对数值口径、统计推论与结论边界。原始数据保持不动，模型档位与是否复核由你决定。
```

```text
# 科研前端 / 交互工具（building 技术实施）
/antigravity-codex-bridge 设计一个纯本地的超声 A-scan 波形分析教学工作台（支持导入 CSV、交互式闸门测量与结果导出）。你负责功能与界面设计，交给 Codex 实现并自测，完成后由你在浏览器中操作验看再交付。
```

```text
# 教学动画 / 科研可视化脚本（building 混合任务）
/antigravity-codex-bridge 用 Python 制作一段 15 秒解释采样频率与混叠的教学动画。你规划分镜与视觉样式，Codex 编写渲染脚本并自测，你核对关键帧与时长后交付视频和可编辑源码。
```

</details>

---

## 协作机制与设计细节

- **单会话与最多 3 轮上限**：每个任务复用同一个 Codex 会话。每轮结束后，插件根据轮次、是否存在重要风险、验证依据是否完整以及文件/用户指令是否更新，生成下一轮操作建议，由 Gemini 自主决定 `iterate` 或 `deliver`。达到 3 轮上限或用户点击“本轮后结束”后会停止后续派工，并在交付视图中如实标注未解决项（`attention`）或待核实状态（`unchecked`）。
- **双向 Markdown 交接记录**：每轮默认在用户级协作状态目录的 `handoffs/<task_id>/` 下生成带轮次前缀的 `1-Gemini-to-GPT.md`、`1-GPT-to-Gemini.md`（至多 3 轮），记录关联的用户原话、背景、实测与取舍，可在看板“查看当前成果”中复制路径，不写入项目代码目录。
- **固定依据与可修订工作稿分层**：在 `writing` 模式下，`inputs` 用于登记固定参考资料或原始实验数据，插件记录其 SHA-256 指纹，在派工前、审阅完成及交付时比对变化并提示或阻止继续派工；`outputs` 用于指定当前送审的工作稿（如 `.docx`、`.pptx`、`.md`、`.tex`），支持原路径修订后直接送入同一会话复核，同时检测审阅期间的并发修改。
- **模型选档与短期目录缓存**：`building` 默认解析最新旗舰（最低 `high`），Gemini 可按任务风险与推理成本选择 `xhigh` 等更高可用档位，或显式指定目录内其他支持该档位的 GPT 型号。本地模型目录解析内置短期有效缓存，用于缓解 CLI 单次刷新不完整或瞬时失败。

---

## 权限、多目录与数据边界

为了便于准确评估安全与合规边界，以下将**模型服务**、**沙箱联网**、**文件写入范围**与**敏感内容检查**分开说明：

1. **模型服务通信**：无论 `writing` 还是 `building` 模式，调用 Gemini 与 Codex 本身都会向对应的模型服务发送本轮获准提交的任务材料。**请仅将获准交由相应模型处理的材料纳入协作。**
2. **沙箱命令联网权限**：
   - `writing` 审阅模式：始终使用 `read-only` 沙箱，且禁用沙箱内命令联网，不附带额外可写目录。
   - `building` 实施模式：**内置默认**为 `workspace-write` 且 **`network_access: false`（禁用沙箱命令联网）**，并自动将同一 Antigravity 对话中其他合规绑定目录通过 `--add-dir` 带入协作。
   - 如需在 `building` 模式下允许沙箱命令装包或访问本地/公开网络，可通过用户全局 `~/.codex-bridge.json`、工作区 `.codex-bridge.json` 或环境变量显式开启 `network_access: true`（优先级：**环境变量 > 主工作目录 `.codex-bridge.json` > 用户主目录 `~/.codex-bridge.json` > 内置默认**）。
   - **重要边界**：当沙箱设为 `danger-full-access` 时，底层权限会覆盖 `network_access: false`（最终联网权限仍为 `true`），不能依赖该组合实现命令离线隔离。看板会区分展示“派工权限”与经运行记录核实的“实际权限”。
3. **敏感内容检查与目录控制**：
   - 科研与日常绑定目录默认开放，不再按目录名称（如 `论文`、`专利`）自动拦截；如某目录不希望参与 Codex 协作，可在该目录放置空的 `.codex-bridge-local-only` 文件。
   - 插件在派工前检查敏感路径、常见凭据格式（如 `API_KEY=...`、`Bearer ...`、私钥块）与明确的“不要发给 GPT / 仅限本地”指令，在模型回传时再次检查可能泄露的凭据；提示词中亦明确要求禁止向第三方上传文件、禁止 `git push` 或公开发布。上述规则用于降低误发风险，**不等同于操作系统级的数据防泄漏（DLP）机制**。

<details>
<summary><strong>展开查看：可选全局配置示例、环境变量、本地存储与 CLI 诊断</strong></summary>

#### 可选的个人全局配置示例（`~/.codex-bridge.json`，按需启用联网）

```json
{
  "model": "latest-flagship",
  "sandbox": "workspace-write",
  "network_access": true,
  "approval": "never",
  "ephemeral": false,
  "prune_generated_images": false
}
```

> 说明：上述示例中的 `"network_access": true` 为可选放开项；不配置该文件时，`building` 默认保持 `workspace-write` 且禁用沙箱命令联网。若需对单个工作区单独关闭联网，可在该目录 `.codex-bridge.json` 中设置 `{"sandbox": "workspace-write", "network_access": false}`。

#### 常用环境变量

| 环境变量 | 说明 | 内置默认 / 示例 |
| :--- | :--- | :--- |
| `CODEX_BRIDGE_SANDBOX` | 覆盖实施沙箱（`read-only` / `workspace-write` / `danger-full-access`） | `workspace-write` |
| `CODEX_BRIDGE_NETWORK_ACCESS` | 覆盖 `workspace-write` 下的沙箱命令联网权限（`true` / `false`） | `false`（内置默认） |
| `CODEX_BRIDGE_APPROVAL` | 沙箱审批策略（非交互后台运行请保持 `never`） | `never` |
| `CODEX_BRIDGE_MODEL` | 底层 CLI 默认执行策略（团队实施默认解析符合规则的最新旗舰） | `latest-flagship` |
| `CODEX_BRIDGE_EFFORT` | 底层 CLI 默认思考强度（`low` / `medium` / `high` / `xhigh` / `max` / `ultra` / `persistent`） | `high` |
| `CODEX_BRIDGE_IDLE_TIMEOUT` | 无输出看门狗秒数（收到实时事件自动续期；`0` 为关闭） | `600` |
| `CODEX_BRIDGE_EPHEMERAL` | 仅对底层 CLI 单独调用生效；设为 `true` 时不保留会话（团队协作 `team` 固定传 `--no-ephemeral` 以保持同会话复核） | `false` |
| `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` | 仅对底层 CLI 单独调用生效；设为 `true` 时成功后清理 `$CODEX_HOME/generated_images/<id>`（团队协作 `team` 固定传 `--no-prune-generated-images`） | `false` |
| `CODEX_BRIDGE_STATE_DIR` | 指定集中存放协作状态、交接文档与日志的目录 | `~/.codex-bridge-state`（示例） |
| `CODEX_BRIDGE_CODEX_BIN` | 手动指定 `codex` 可执行文件路径 | `/opt/homebrew/bin/codex` |

#### 本地存储位置

| 位置 | 内容 | 说明 |
| :--- | :--- | :--- |
| `<workdir>/` | 正式产出的代码、数据、文档与页面 | 业务成果 |
| `~/.codex-bridge-state/collaboration/<会话摘要>/`（或 `state_dir`） | 协作状态、带轮次前缀的双向 Markdown 交接文件（`handoffs/<task_id>/`）与小文件快照 | 默认用户级协作状态目录，不写入项目仓库 |
| `<workdir>/.codex-bridge/`（未配置统一 `state_dir` 时） | 工作区运行记录与事件日志（≥ 8 KiB 自动 gzip 压缩） | 配置统一 `state_dir` 后可一并集中存放于仓库外 |
| `$CODEX_HOME/sessions/` | Codex 原生会话记录 | 默认保留，可通过 `cleanup` 按需清理 |
| `$CODEX_HOME/generated_images/` | Codex 生图工具图像缓存 | 如需保留请维持 `prune_generated_images: false` |

#### CLI 诊断与清理

```bash
# 检查 Codex CLI、登录状态与账户模型目录
python skills/antigravity-codex-bridge/scripts/codex_bridge.py doctor

# 预览并清理当前工作区追踪的旧会话缓存
python skills/antigravity-codex-bridge/scripts/codex_bridge.py cleanup --workdir "/path/to/project" --include-sessions
python skills/antigravity-codex-bridge/scripts/codex_bridge.py cleanup --workdir "/path/to/project" --include-sessions --apply
```

</details>

---

## 相关项目

- **[Context Anchor](https://github.com/li-tao-yao/context-anchor)**：面向 Google Antigravity 的本地工作记忆与跨会话续接插件，用于在长任务多版本迭代与上下文压缩后保持指定底稿、约束与用户更正，可与本插件配合使用。

## 开发、测试与贡献

本仓库包含完整的自动化单元测试与前端渲染测试，协议细节请参阅 [Gemini 协作规范](skills/antigravity-codex-bridge/SKILL.md) 与 [协作协议示例](skills/antigravity-codex-bridge/references/prompt_contract.md)。欢迎通过 Issue 或 Pull Request 参与改进：

```bash
# 开发者首次运行前端构建与测试前安装 Node 依赖（普通用户无需此步骤）
npm ci --prefix ui

# 运行 Python 单元测试
python -m unittest discover -s tests -v

# 构建离线单文件看板并运行前端测试
cd ui && npm run build && cd ..
node --test ui/tests/render.test.mjs

# Antigravity 严格插件校验
agy plugin validate --strict .
```

## 开源协议

[MIT License](LICENSE)
