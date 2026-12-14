<div align="center">

<img src="assets/logo.svg" alt="Antigravity-codex-bridge Logo" width="76" height="76" />

# Antigravity-codex-bridge

**让 Gemini 与 GPT 在 Google Antigravity 中真正协作的双模型插件（v5.0）**

*Gemini 负责理解需求、主创表达、审美设计与最终验收；GPT 负责只读挑硬伤或最新旗舰直接实施。*<br/>
*告别两窗口来回复制交接，告别多 Agent 审批死循环——1–3 轮按需收口，交付经得起实测的成品。*

**简体中文** · [English](README_EN.md) · [30 秒上手](#30-秒快速安装) · [看板预览](#可视化双视图看板) · [两轮实测案例](#真实双模型协作是什么体验) · [权限与安全](#权限多目录与安全边界)

`v5.0.0` · `Google Antigravity Plugin` · `MCP Apps` · `Python 3.10+` · `零运行时依赖` · `MIT License`

</div>

---

## 为什么做这个插件？

如果你同时用过 **Gemini** 和 **GPT（Codex）**，大概率踩过这三种坑：

1. **单模型天花板**：Gemini 擅长理解意图、组织表达、把控页面审美，但偶尔会“过于自信”——说改好了，一查细节却漏了隐含假设；GPT 逻辑严谨、工程和查错能力极强，但直接写面向人的中文长文或做交互排版往往不够自然。
2. **手动双开太消耗精力**：在两个窗口之间反复复制文件、手写交接提示词、同步最新更正，把大量时间耗在“当传话筒”上。
3. **重型多 Agent 审批流容易死循环**：如果强行引入会前盲评、方案投票、GPT 审 GPT、双方签字才能交付，很容易跑 20 分钟、调七八次模型却还在挑小毛病，迟迟拿不到可用成品。

**Antigravity-codex-bridge v5.0** 把协作拉回最朴素的本质——**像两位性格互补的同事，围绕实际成品协作**：

| 维度 | 单模型使用 | 传统重型多 Agent 审批流 | **Antigravity-codex-bridge v5.0** |
| :--- | :--- | :--- | :--- |
| **能力互补** | 只能二选一 | 角色重叠，经常模型自审 | **Gemini 主控表达/审美/验收 × GPT 只读核查或旗舰实施** |
| **上下文交接** | 人工复制粘贴 | 反复重读全量历史，耗时烧额度 | **单会话续聊 + 自动生成双向 Markdown 交接文档 + 用户更正追踪** |
| **轮次与收口** | 靠人工反复催改 | 容易陷入无限挑刺或卡在审批门 | **不预设配额、证据驱动 1–3 轮收口，Gemini 随时可自主拍板交付** |
| **过程透明度** | 仅聊天流 | 日志冗长、难看清核心分歧 | **零依赖离线 MCP Apps 看板：实时进度、选档理由、采纳/保留对照、官方额度** |
| **数据与权限** | 全靠人工小心 | 要么全拦影响干活，要么无约束 | **写作强制只读离线 + 原始数据防篡改 + 分级权限 + 真实凭据硬拦截** |

---

## 可视化双视图看板

内置零依赖、单文件离线 **MCP Apps** 界面，在 Antigravity 内原生呈现，半秒看清模型档位、实际权限、交付摘要、双方取舍与官方订阅剩余额度：

<table>
  <tr>
    <td width="34%" valign="top">
      <strong>右侧状态栏 · Codex Status</strong><br/>
      <sub>置顶模型/档位与核实权限条、交付摘要卡、采纳/保留分色对照、交接文档复制入口与可折叠详情</sub>
      <p></p>
      <img src="docs/sidebar.png" alt="Codex Status 右侧状态栏实拍" width="100%" />
    </td>
    <td width="66%" valign="top">
      <strong>全屏协作与额度看板 · Codex Monitor</strong><br/>
      <sub>全局任务切换、官方订阅额度与重置倒计时、调用统计、分阶段耗时分布与可展开调用历史</sub>
      <p></p>
      <img src="docs/dashboard.png" alt="Codex Monitor 全屏协作看板实拍" width="100%" />
    </td>
  </tr>
</table>

> 看板细节：刚交付完成的协作结果在自动跟随模式下默认展开 **10 分钟**（方便直接核对总结、双方取舍与复制成果路径），新任务开始准备时自动收起旧记录；看板进度写入与模型执行完全隔离，即使 Windows 文件锁偶发冲突也绝不会中断 GPT 运行。

---

## 核心特性

- **按交付物自然分流，彻底告别形式主义**
  - 简单问答、局部润色：Gemini 直接完成，零额外等待。
  - **`writing`（只读审阅）**：论文、审稿回信、专利交底、研究方案、PPT 文案——Gemini 先给初稿，GPT 只读挑出实质逻辑漏洞、算术/统计硬伤与证据缺口，Gemini 自主决定采纳或保留原方案。
  - **`building`（旗舰实施）**：科学计算、数据处理、前端工作台、代码动画、工程脚本——Gemini 给出目标、设计与验收标准，GPT 最新旗舰直接实现并自测（**0 次 GPT 自审**），由 Gemini 亲自运行、复算或打开浏览器验看后交付。
- **证据驱动的 1–3 轮智能收口**
  - **1 轮达标即走**：首轮无实质风险且验看合格，直接交付不拖沓。
  - **按需触发第 2 轮**：写作首轮做过实质改稿、实施实测发现功能/精度/复用缺口、或用户中途更正要求时，自动带证据续用同一 Codex 会话进入第 2 轮复核。
  - **第 3 轮严格收窄**：仅用于关闭第 2 轮遗留的重大风险、新回归或关键更正，不重开全面挑刺；3 轮硬上限自动收口，绝不死循环。
- **动态解析最新 GPT 旗舰 + 透明选档**
  - 自动读取本机 Codex 账号模型目录解析当前最新旗舰（实施默认最新旗舰、最低 `high`，可由 Gemini 按任务难度自主选用 `xhigh` 等更高可用档位，也可按需选用目录内其他 GPT 型号）。
  - 内置模型目录短期有效缓存，避免上游单次刷新瞬断导致误报不可用；看板清晰标明选档来源（Gemini 自选 / 用户指定 / 沿用上轮 / 执行下限 / 插件兜底）及理由。
- **自动双向交接文档 + 原始数据防篡改**
  - 每轮在本地状态目录自动落盘人类可读的 `Gemini-to-GPT.md` 与 `GPT-to-Gemini.md`（不污染你的项目 Git 仓库），记录用户原话、更正、实测检查、采纳/拒绝理由与产物路径。
  - 写作模式明确区分 **`inputs`（不可变原始实验数据/固定依据）** 与 **`outputs`（可原路径修订的 Word / PPT / Markdown / TeX 工作稿）**——支持原路径改稿后直接送审第 2 轮，同时严格保护原始数据不被改动。
- **零额外 API 费用，零第三方 Python 依赖**
  - 直接复用你已登录的 Google Antigravity 与本机 Codex CLI 订阅，纯 Python 3.10+ 标准库运行，无需 `pip install`。

---

## 协作架构与流程

```mermaid
flowchart LR
    U["用户需求<br/>/antigravity-codex-bridge 或自然语言"] --> G["Gemini 主控<br/>理解目标 · 分流 · 自主选档"]
    G -->|"简单修改 / 纯审美"| D["Gemini 直接交付"]
    G -->|"writing · 只读审阅"| W1["Gemini 起草 / 修订工作稿<br/>(inputs 锁死原始数据)"] --> W2["GPT 同会话只读核查<br/>(重要风险 / 改进建议 / 可选项)"] --> W3{"Gemini 亲自验看与取舍<br/>(1–3 轮按需收口)"}
    W3 -->|"实质改稿 / 关键更正"| W2
    W3 -->|"达标或已闭环"| OUT["润色定稿 · 交付成果与依据"]
    G -->|"building · 旗舰实施"| B1["Gemini 给目标、设计与验收标准"] --> B2["GPT 最新旗舰直接实现与自测<br/>(≥ high · 多绑定目录 · 允许子智能体)"] --> B3{"Gemini 亲自运行/操作实测<br/>(1–3 轮按需收口)"}
    B3 -->|"实测发现缺口"| B2
    B3 -->|"验收通过"| OUT
```

---

## 真实双模型协作是什么体验？

以下为 v5.0 隔离环境真实双模型联调案例（使用虚构铁路工程测试数据，**未人为指定轮数或思考强度**）：

- **任务背景**：一封虚构的论文审稿回复初稿 `reply.md` + 固定实测表 `data.csv`（A 试件 3 个测点、B 试件 1 个测点）。初稿中藏有试件数混淆、降幅分母算错、夸大跨试件稳定性等多处科研硬伤。
- **第 1 轮（GPT-6.3-Astra · `high` 只读审阅，用时 40 秒）**：
  - GPT 逐条核对 `data.csv`，抓出全部 **5 项实质问题**：把 2 块试件 4 个测点误写成 4 块独立试件、用新方法均值作分母算出错误降幅 18.18%（正确为 15.38%）、未做统计检验却宣称显著优于基线等。
  - 更关键的是，GPT 挖出一个仅看均值很容易被掩盖的致命隐患：**总体 15.38% 的误差降低完全由 A 试件第 3 测点拉动（6 mm → 1 mm），其余 3 个测点误差反而各上升了 1 mm，B 试件整体恶化。**
- **Gemini 独立决策**：核实 `data.csv` 后对 `reply.md` 进行了结论边界与数据的实质重写，**主动决定带修订稿进入第 2 轮同会话复审**（未强制两轮）。
- **第 2 轮（同会话只读复看修订稿，用时 33 秒）**：
  - GPT 核验 `data.csv` SHA-256 未改动，确认修订稿与当前文件一致，独立重算分试件与逐点数据，5 项重要风险全部归零。
- **收口交付**：Gemini 确认无剩余重要问题，**直接定稿交付，未开启第 3 轮**。

> 这正是双模型互补的价值：既没有为了凑轮数原地空转，也没有在第一轮改完后盲目自信跳过复核。

---

## 30 秒快速安装

### 环境前提

1. **Google Antigravity**（桌面端或 `agy` CLI）
2. 本机已安装并登录 **Codex CLI**（运行 `codex login status` 确认可用）
3. **Python 3.10+**（纯标准库，零第三方依赖）

### 方式一：安装为 Antigravity 全局插件（推荐）

```bash
git clone https://github.com/li-tao-yao/Antigravity-codex-bridge.git
cd Antigravity-codex-bridge

# 安装至 ~/.gemini/config/plugins/codex-bridge（展示名：Antigravity-codex-bridge）
python scripts/install_global.py --mode plugin --force
```

或使用 `agy` CLI 直接校验并安装：

```bash
agy plugin validate --strict .
agy plugin install .
```

> **重要**：安装或升级后请**完全退出并重新打开 Antigravity**，以加载新版 MCP 服务、状态看板与生命周期钩子。<br/>
> 插件展示名为 **`Antigravity-codex-bridge`**，斜杠命令为 **`/antigravity-codex-bridge`**（兼容旧命令 `/codex-bridge`）；底层唯一标识与安装目录保留 `codex-bridge` 以保证配置与钩子平滑升级。

### 方式二：仅安装为独立全局 Skill

```bash
python scripts/install_global.py --mode skill --force
```

---

## 开箱即用的提示词模板

无需手写复杂流程或指定模型档位，像给同事派活一样直接说清楚**你要什么、材料在哪、哪些不能动**即可：

<details open>
<summary><strong>1. 论文修改 / 审稿回信（<code>writing</code> 只读审阅）</strong></summary>

```text
/antigravity-codex-bridge 请结合 data.csv 帮我修改这份审稿回复 reply.md。你负责整体逻辑、学术表达和最终定稿，让 GPT 只读核对数据口径、统计推论与审稿人可能继续追问的漏洞。原始数据保持不动，如何选档和是否再复核由你自主决定。
```

</details>

<details>
<summary><strong>2. 科研软件 / 交互式前端工作台（<code>building</code> 旗舰实施）</strong></summary>

```text
/antigravity-codex-bridge 帮我做一个纯本地的超声 A-scan 波形分析教学工作台（支持导入 CSV、交互式闸门测量和结果导出）。你负责功能规划、视觉风格与交互设计，交给最新 GPT 旗舰实现并自测，完成后你亲自在浏览器里操作验看再给我成品。
```

</details>

<details>
<summary><strong>3. 代码教学动画 / 科研可视化（<code>building</code> 混合创意与工程）</strong></summary>

```text
/antigravity-codex-bridge 用 Python 代码制作一段 15 秒解释采样频率与混叠现象的教学动画。你负责分镜、节奏与配色设计，GPT 负责编写脚本、渲染并自检时长与帧率，你亲自查看关键帧确认无误后交付视频和可编辑源码。
```

</details>

<details>
<summary><strong>4. 专利交底书 / 汇报 PPT 审核（<code>writing</code> 逻辑把关）</strong></summary>

```text
/antigravity-codex-bridge 先按我的技术方案起草一份专利交底书核心章节，再请 GPT 只读检查技术问题与方案是否闭环、边界条件有无遗漏、前后描述是否矛盾。你自主取舍修改后给我定稿。
```

</details>

---

## 权限、多目录与安全边界

### 1. 分级权限控制（默认高效，按需精细收放）

- **`writing` 模式**：始终强制 `read-only`、关闭联网、不附加额外可写目录，绝不改动工作区文件。
- **`building` 模式**：默认 `workspace-write`，并自动把当前 Antigravity 会话中已绑定的其他合规目录通过 `--add-dir` 带入协作；允许 GPT 在同一轮内使用子智能体并行调研、编码与测试。
- **配置优先级**：环境变量 → 主工作目录 `.codex-bridge.json` → 用户全局 `~/.codex-bridge.json` → 内置默认。看板明确区分“派工权限”与经运行日志核实的“实际权限”。

#### 推荐的本机全局配置（`~/.codex-bridge.json`，不提交 Git）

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

- 在保持 `workspace-write` 写范围隔离的同时开启 `network_access: true`，方便 `building` 装包、查公开文档和本地服务自测；
- 若某个可信研发项目确需跨盘工具链或本机浏览器，可在该项目目录单独放置 `.codex-bridge.json` 写入 `{"sandbox": "danger-full-access"}`；若某个目录不希望联网，放 `{"network_access": false}` 即可单独收紧。

### 2. 实用安全底线（守住红线，不误伤日常科研）

- **科研与日常目录默认开放**：不再按 `论文`、`专利`、`manuscripts` 等目录名设卡，自然语言或 `/antigravity-codex-bridge` 均可直接调用。
- **严禁外传与擅自发布**：所有派工提示词均硬性禁止 GPT 上传工作区文件/稿件/数据到网络或第三方服务，禁止 `git push` 或公开发布，禁止覆盖原始依据文件。
- **精准硬拦截**：始终阻断真实凭据/密钥赋值（`API_KEY=...`、`Bearer ...`、私钥块）、私密文件（`.env*`、`.pem`、`.key`、`credentials.json`）、手动放置 `.codex-bridge-local-only` 标记的本地专用目录，以及明确的“不要发给 GPT / 本次仅限本地”指令；日常讨论中的“请保密”“不要上传到网络”不会误拦协作。

<details>
<summary><strong>展开查看：完整环境变量、本地缓存目录与 CLI 诊断命令</strong></summary>

#### 常用环境变量

| 环境变量 | 说明 | 默认 / 示例 |
| :--- | :--- | :--- |
| `CODEX_BRIDGE_SANDBOX` | 覆盖实施沙箱（`read-only` / `workspace-write` / `danger-full-access`） | `workspace-write` |
| `CODEX_BRIDGE_NETWORK_ACCESS` | 覆盖 `workspace-write` 下的沙箱联网权限（`true` / `false`） | `true` |
| `CODEX_BRIDGE_APPROVAL` | 沙箱审批策略（后台非交互运行请保持 `never`） | `never` |
| `CODEX_BRIDGE_MODEL` | 底层 CLI 默认执行策略（团队实施默认自动解析最新旗舰） | `latest-flagship` |
| `CODEX_BRIDGE_EFFORT` | 底层 CLI 默认思考强度（`low` / `medium` / `high` / `xhigh` / `max` / `ultra` / `persistent`） | `high` |
| `CODEX_BRIDGE_IDLE_TIMEOUT` | 假死看门狗秒数（有实时事件自动续期；`0` 为关闭） | `600` |
| `CODEX_BRIDGE_EPHEMERAL` | 设为 `true` 不保存续聊会话（推荐保持 `false` 支持多轮续聊） | `false` |
| `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` | 任务成功后是否清理 `$CODEX_HOME/generated_images/<id>` 缓存 | `false` |
| `CODEX_BRIDGE_STATE_DIR` | 将运行态、双向交接文档与日志集中存放到项目仓库外 | `D:\cache\codex-bridge` |
| `CODEX_BRIDGE_CODEX_BIN` | 手动指定 `codex` 可执行文件路径 | `/opt/homebrew/bin/codex` |

#### 本地存储说明

| 存储位置 | 存放内容 | 建议 |
| :--- | :--- | :--- |
| `<workdir>/` | 实际产出的代码、数据、文档与页面 | 你的正式成果文件 |
| `<workdir>/.codex-bridge/`（或 `state_dir`） | 会话索引、双向 Markdown 交接文档、自动 gzip 压缩日志与版本快照 | 建议配置统一 `state_dir` 保持业务仓库整洁 |
| `$CODEX_HOME/sessions/` | Codex 原生续聊会话 | 默认保留，需要时用 `cleanup` 按需清理 |
| `$CODEX_HOME/generated_images/` | Codex 生图工具缓存 | 如需保留生成图请保持 `prune_generated_images: false` |

#### CLI 自检与清理

```bash
# 环境、登录状态与可用模型目录自检
python skills/antigravity-codex-bridge/scripts/codex_bridge.py doctor

# 预览并清理当前工作区追踪的旧 Codex 会话缓存
python skills/antigravity-codex-bridge/scripts/codex_bridge.py cleanup --workdir "/path/to/project" --include-sessions
python skills/antigravity-codex-bridge/scripts/codex_bridge.py cleanup --workdir "/path/to/project" --include-sessions --apply
```

</details>

---

## 常见问题（FAQ）

<details>
<summary><strong>需要额外购买 OpenAI / Gemini API Key 吗？</strong></summary>

不需要。插件直接复用你在 Google Antigravity 中的 Gemini 环境，以及本机已登录订阅的 Codex CLI（可通过 `codex login status` 验证），并可在右侧看板实时查看官方订阅剩余额度。

</details>

<details>
<summary><strong>会不会像其他多 Agent 框架一样陷入死循环或疯狂烧额度？</strong></summary>

不会。v5.0 移除了方案审批、GPT 审自己和双方签字门；每个任务只复用 1 个 Codex 会话，通常 1–2 轮收口、硬上限 3 轮；达到上限或点击看板“本轮后结束”立即停止派工并交付最佳版本。

</details>

<details>
<summary><strong>长项目多版本迭代时，如何防止对话压缩后忘掉之前的底稿和要求？</strong></summary>

推荐搭配同系列开源插件 **[Context Anchor](https://github.com/li-tao-yao/context-anchor)** 一起使用：`Context Anchor` 负责跨会话、跨压缩的长项目底稿锚定与用户更正记忆，`Antigravity-codex-bridge` 负责当前任务的双模型协作与交接，两者天生互补。

</details>

---

## 开发、测试与贡献

当前版本已通过 **218 项 Python 单元测试**、**41 项前端渲染与交互测试**及 `agy plugin validate --strict` 零告警校验。深入阅读可参阅 [Gemini 协作规范](skills/antigravity-codex-bridge/SKILL.md) 与 [协作协议示例](skills/antigravity-codex-bridge/references/prompt_contract.md)。欢迎提 Issue、反馈真实协作场景或提交 PR：

```bash
# 开发者首次运行前端测试前安装 UI 构建与测试依赖（普通用户无需执行）
npm ci --prefix ui

# 运行 Python 全量单元测试
python -m unittest discover -s tests -v

# 重新构建离线单文件 MCP App 看板并运行前端测试
cd ui && npm run build && cd ..
node --test ui/tests/render.test.mjs

# Antigravity 严格插件校验
agy plugin validate --strict .
```

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。如果它帮你省下了来回切窗口的时间，欢迎点一个 Star 支持 ⭐
