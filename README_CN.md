# Antigravity Codex Bridge（`codex-bridge`）

[English](README.md) | [简体中文](README_CN.md)

Gemini 理解用户目标、设计与验收，Codex 负责独立质询、技术实施和只读复核。最终说明由 Gemini 面向实际读者撰写。

---

## 在桌面端使用

4.3.0 可在侧栏与全屏看板切换任务。长目标可以展开，暂停显示具体阻断摘要。设置只影响新协作，旧记录保留原计数并标记「含评估」。额度查询失败时协作可以继续。网络短暂中断时，最近一次有效读数最多保留五分钟，窗口重置后不再显示。提交默认等待 15 秒，进行中可用 `wait_seconds=45` 查询。

看板的已结束调用按完整耗时统计。耗时差异明显时，调用详情分别列出 Codex 命令和工作区检查。Git、模型目录等只读探测独立使用标准输入，避免等待下一条 MCP 消息。用户原话中没有点名的“你”保留对 Gemini 的称呼，写作继续由 Gemini 主笔。

协作期间的命令检查用于区分普通源码检索与另起 Codex 派工。在 Windows 标准位置已有 PowerShell 7 时，插件通过本地 ParseInput 读取静态命令结构，测试字符串不会作为命令执行。未安装或解析不可用时使用内置的有限分词。动态生成的指令、别名、外部解释器和任意脚本可能无法可靠判断。仍需依靠宿主权限、工作目录和系统沙箱保护数据。

多目录项目须在 Project Settings → Folders → Add Folder 显式添加仓库，新开对话。先核对宿主登记的目录，workdir 指向这一步的实际仓库，禁止扩大到共同父目录。一个会话逐仓处理，上一仓双审完成后才可在同一请求中切换到另一已绑定根目录。分别核对 task_id、产物和签收。任何目录标为本地专用时请把公共任务放在独立的公开项目中。

4.2.0 重新设计了两个视图。侧栏 `Codex Status` 用五个步骤展示进度，暂停时直接显示原因、下一步和验收状态。展开「分工与证据」可核对模型、用户原话步号和复测记录。全屏 `Codex Monitor` 按阶段汇总有耗时记录的调用，支持按执行、修改、审查及退回异常筛选。下图数据均为虚构示例。

![已完成任务的全屏看板](docs/dashboard.png)

[查看深色侧栏的暂停示例](docs/sidebar.png)

桥接服务区分隐私拦截、讨论用尽、意外中断与主动暂停。暂停立即向用户说明。看板显示历史状态、原话步号、文件阅读和复测回执。仅 Windows 沙箱无法启动 Git Bash 时由宿主独立复测，检查与双审标准保持不变。用户本轮明确指定的执行强度限于本次请求，其他任务继续动态选档。

安装版通过 `monitor` 服务提供 `codex_bridge_team` 和 `codex_bridge_team_status`。前者提交一轮，后者等候或恢复。桌面端会按自身的工具授权规则运行。Windows 的受限 Codex 子进程使用进程级 `features.prefer_mxc=true`，由官方 CLI 按设备支持和策略选择可用沙箱。

在需要协作的对话里输入 `/codex-bridge` 加上目标即可。Gemini 可以独立完成简单问答、文案或视觉微调。严谨写作由 Gemini 主笔，GPT 只读核对。复杂工程工作先由双方独立提出方案，再共同确认边界和验收标准。

`team` 使用本次对话的 ID、最新用户原话、明确选取的历史步号、约束与输入文件摘要。GPT 首次评估看不到 Gemini 的提案字段。Gemini 比较意见、解释取舍并交回 GPT 核准。只有通过的技术方案才能启动写入。Gemini 读取真实文件并独立执行约定检查，GPT 对当前版本做只读复核，最后 Gemini 验收并撰写给用户的说明。任一方驳回就重回讨论。用户更正或文件变化会使旧结论失效。可查看[完整交换格式](skills/codex-bridge/references/prompt_contract.md)。

- **选型**  技术实施强制使用当前可用的最新稳定 GPT 旗舰（当前为 GPT-6.3 Astra）。每次实施前调用 Codex CLI 刷新型号，无法确认时保留任务，禁止降级。Gemini 每项任务重新选择 GPT 审核型号、审核和实施各自的思考深度。执行最低 `high`，初选或旧会话为低档时自动上调并显示原因。审核可选更轻的档位。需要时用 `models --refresh` 检查目录。
- **看板**  在 Codex Status 查看当前阶段、型号、思考深度与选型依据。打开 Codex Monitor，展开记录查看详情，点“退回与异常”筛选问题。运行状态实时读取，本地缓存占用每分钟重新统计。
- **讨论时间**  先让 GPT 独立评估一次，这一步单列。Gemini 合并方案后通常核对一次，有实质分歧时最多核对三轮。首轮集中列出可复现的反例和采用条件，下一轮逐项回答，避免重复讨论。实施后的返工方案核对和成果复核各自最多两次，两者都不消耗方案轮数。复核退回后提交 agree 核对修正，保留全部 R 编号，再 work 或由 Gemini 改稿、独立复测、audit 和 finish。仍有具体阻断时暂停，向用户说明影响、可选方案及建议，绝不伪造批准。
- **状态**  运行 `python "<技能目录>/scripts/codex_bridge.py" team --workdir "<目录>" --conversation "<当前对话ID>"` 查看阶段、待解决问题、证据和验收结果。状态存于桥接状态目录的 `collaboration/`。只有当前版本的 `dual_approved=true` 表示双审已完成。宿主的结束钩子最多补一次提醒，无法替模型判断文风或强行撤回已发出的消息。
- **边界**  只在允许分享的公开或合成工作区使用云端模型。可用 `.codex-bridge-local-only` 标识受保护目录。真实保密材料、摘录与改写仅在本地处理。已有的仪表板、用量查询和底层 CLI 保留。下文的 run、resume、review 是独立低层命令，完整讨论和验收使用带宿主钩子的插件及 team 入口。

实现参考了 [PAL](https://github.com/BeehiveInnovations/pal-mcp-server/blob/main/docs/tools/consensus.md) 的意见综合、[CodexMCP](https://github.com/GuDaStudio/codexmcp) 的会话续接、[Gemini Consultant](https://github.com/amu3dev/gemini-consultant-mcp) 的证据边界和 [Antigravity Codex MCP](https://github.com/poliucode/antigravity-codex-mcp) 的订阅及监控设计。

## 环境要求

1. **Antigravity**（IDE 或 `agy` CLI）
2. 本机已安装并登录 **Codex CLI**（`codex login status` 显示已登录）
3. **Python 3.10+**（无需安装任何第三方包）

---

## 安装方式

### 方式一：安装为 Antigravity 全局插件（推荐）

```bash
git clone https://github.com/li-tao-yao/Antigravity-codex-bridge.git
cd Antigravity-codex-bridge

# 安装到 ~/.gemini/config/plugins/codex-bridge
python scripts/install_global.py --mode plugin --force
```

也可以直接用 `agy` CLI 校验并安装：

```bash
agy plugin validate --strict .
agy plugin install .
```

### 方式二：安装为独立全局 Skill

```bash
python scripts/install_global.py --mode skill --force
```

---

## 参数优先级与个人预设（不硬编码进仓库）

所有运行参数按以下优先级生效：**命令行参数 > 环境变量 `CODEX_BRIDGE_*` > 本机 `~/.codex-bridge.json` > Codex 自身 `~/.codex/config.toml`**。

### 支持的环境变量

| 环境变量 | 说明 | 示例 |
| :--- | :--- | :--- |
| `CODEX_BRIDGE_MODEL` | 底层 CLI 执行策略。完整团队流程单独强制使用最新旗舰 | `latest-flagship` |
| `CODEX_BRIDGE_EFFORT` | 执行思考强度（`low`/`medium`/`high`/`xhigh`/`max`/`ultra`/`persistent`） | `xhigh` |
| `CODEX_BRIDGE_REVIEW_MODEL` | `review` 只读审查专用模型（未设时回退到 `MODEL`） | `gpt-6.2-sol` |
| `CODEX_BRIDGE_REVIEW_EFFORT` | `review` 只读审查思考强度（未设时回退到 `EFFORT`） | `high` |
| `CODEX_BRIDGE_MAX_REVIEW_ROUNDS` | 底层 resume 的修订提醒阈值，team 方案讨论有独立硬上限 | `2` |
| `CODEX_BRIDGE_IDLE_TIMEOUT` | 假死看门狗秒数（默认 `600`，有事件自动续期，绝不误杀健康长任务；`0` 关闭） | `600` |
| `CODEX_BRIDGE_SANDBOX` | 默认沙箱策略（`read-only`/`workspace-write`/`danger-full-access`） | `workspace-write` |
| `CODEX_BRIDGE_APPROVAL` | 沙箱内审批策略（默认 `never`） | `never` |
| `CODEX_BRIDGE_EPHEMERAL` | 仅一次性扔掉的任务设为 `1`（默认 `false`，保证多轮审查续聊上下文完整） | `0` |
| `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` | 设为 `1`/`true` 后，任务成功时自动清理本次会话在 `$CODEX_HOME/generated_images/<id>` 中的原始生图缓存 | `1` |
| `CODEX_BRIDGE_STATE_DIR` | 将 `.codex-bridge` 留痕集中放到项目目录外 | `D:\cache\codex-bridge` |
| `CODEX_BRIDGE_NO_INHERIT_PATH` | 设为 `1`/`true` 关闭向沙箱仅透传 `PATH` | `0` |
| `CODEX_BRIDGE_CODEX_BIN` | 手动指定 `codex` 可执行文件路径 | `/opt/homebrew/bin/codex` |

### 本机持久化个人偏好（`~/.codex-bridge.json`）

在用户主目录新建 `~/.codex-bridge.json`（不会进入 Git 仓库），即可把你的常用习惯设为本机默认：

```json
{
  "model": "latest-flagship",
  "max_review_rounds": 2,
  "sandbox": "workspace-write",
  "ephemeral": false,
  "prune_generated_images": true
}
```

---

## 底层命令示例

### 环境自检

```bash
python skills/codex-bridge/scripts/codex_bridge.py doctor
```

### Windows（PowerShell 7）

```powershell
# 1. 启动多轮可续聊任务
python skills/codex-bridge/scripts/codex_bridge.py run `
  --workdir "D:\projects\sim" `
  --name "exp-01" `
  --prompt "拟合 data.csv 的单指数与双指数衰减模型并对比 AIC/BIC"

# 2. 按反馈续聊同一会话（自动继承原会话参数）
python skills/codex-bridge/scripts/codex_bridge.py resume `
  --workdir "D:\projects\sim" `
  --session "exp-01" `
  --prompt "截掉前 5ms 噪声重拟合，并输出残差图"

# 3. 只读两级审查（方案挑刺或终版高风险防漏检查）
python skills/codex-bridge/scripts/codex_bridge.py review `
  --workdir "D:\projects\sim" `
  --name "plan-audit" `
  --prompt "只读核查当前方案与改动，仅将可复现的阻断缺陷写入 blocking_issues。"

# 4. 按需预览并清理已完结旧任务在 Codex 缓存目录留下的文件
python skills/codex-bridge/scripts/codex_bridge.py cleanup --workdir "D:\projects\sim" --include-sessions
python skills/codex-bridge/scripts/codex_bridge.py cleanup --workdir "D:\projects\sim" --include-sessions --apply
```

### macOS / Linux（Bash / Zsh）

```bash
python skills/codex-bridge/scripts/codex_bridge.py run \
  --workdir /path/to/project \
  --name exp-01 \
  --ephemeral \
  --prune-generated-images \
  --prompt-file task.md
```

---

## 文件落盘与质量优先的缓存策略

| 位置 | 存放内容 | 管理原则 |
| :--- | :--- | :--- |
| 当前工作目录（`--workdir`） | Codex 最终交付的脚本、数据、图表 | 严格锚定 Antigravity 当前对话工作目录，不乱跑、不留临时 prompt 垃圾 |
| `<workdir>/.codex-bridge/`（或 `--state-dir`） | 轻量文本留痕（`sessions.json`、`prompt.md`、`events.jsonl`、`result.json`） | 可选通过 `--state-dir` 统一外置，保持代码/论文目录绝对干净 |
| `$CODEX_HOME/sessions/`（Windows 默认 `C:\Users\<用户>\.codex\sessions\`） | Codex 原生完整会话记录（支撑 `resume` 多轮审查修改闭环） | **质量优先：默认保留（`ephemeral: false`）**，留在默认路径；仅在彻底完结后按需运行 `cleanup --include-sessions --apply` |
| `$CODEX_HOME/generated_images/<session_id>/` | Codex 原生生图工具落盘的中间 PNG 底稿 | 建议开启 `prune_generated_images: true`：仅在最终成果成功落盘后删除冗余中间图，零质量损失 |

---

## 测试与插件校验

```bash
python -m unittest discover -s tests -v
agy plugin validate --strict .
```

## 开源协议

[MIT](LICENSE)
