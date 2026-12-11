# Antigravity Codex Bridge（`codex-bridge`）

[English](README.md) | [简体中文](README_CN.md)

面向 **Antigravity（Gemini）× 本地 Codex CLI（GPT）** 的双脑协作插件与技能包。由 Antigravity 充当**项目经理、指令编译器、结果核验员与人话翻译官**，驱动本机已登录的 Codex CLI 在后台执行科研推导、数据处理、数值仿真、科学绘图与重编码任务。

---

## 核心特性

- **双机械门禁强约束的 Gemini 主控闭环（`v2.4.2`）**：插件内置常驻分工规则（`rules/AGENTS.md`）、`codex_bridge.py` 输出自带的 `orchestrator_gate` 强制清单，以及原生 Antigravity **`PreToolUse` + `Stop` 双生命周期钩子**（`hooks.json` → `hooks/quality_gate.py`）。`PreToolUse` 事前阻断把审稿回信等面向人的最终说服性文案直接派给 Codex 写入；`Stop` 事后结合 `transcript_full.jsonl` 与 `telemetry.jsonl` 零截断核查（内置三重防死循环保险），强制校验 Gemini 完成四维实质审核、目标人读文档终轮重写以及跨步回归复验后方可交付。
- **复用现有双订阅，默认防误扣 API 费**：直接复用 Gemini 订阅（Antigravity）与 ChatGPT Plus/Pro 订阅（本机 `codex` CLI）；子进程默认剥离 `OPENAI_API_KEY` / `CODEX_API_KEY`，避免误走按量计费（如需开启传 `--allow-api-key` 或 `CODEX_BRIDGE_ALLOW_API_KEY=1`）。
- **根治“不说人话 + 防御性输出”**：按阶段自动注入执行/修改/只读审查契约，配合 `--output-schema` 强制 Codex 返回结构化 JSON，并结合执行前后客观文件改动审计（Git 仓库用 SHA-1 + `diff --stat`，非 Git 科研目录自动走文件系统快照）。
- **内置面向用户视角的 MCP Apps 实时面板与额度看板（`v2.3`）**：插件内建零第三方 Python 依赖的轻量 stdio MCP Server，提供右侧 **Codex Status** 实时面板（`aux_pane`）与左侧 **Codex Monitor** 全局看板（`global`）；用独立色块清晰区分模型信息、当前工作目录与完整日期时间（如 `12月11日 16:49`），优先呈现人话任务摘要、实时思路、结论与产出文件（底层命令明细默认折叠可按需展开），并内置假死看门狗（`--idle-timeout`）与 Windows 沙箱 UTF-8 自动透传。
- **稳健双通道架构（适配 `codex-cli 0.172.0+`）**：核心任务走稳定的 `codex exec` / `resume` / `fork`（完整保留 `--image` 传图、长任务后台自动唤醒与并发安全），仅在查询官方订阅额度时按需短连 `codex app-server --stdio` 的 `account/rateLimits/read`。
- **质量优先的目录与缓存治理**：Codex `--workdir` 严格锚定当前 Antigravity 工作目录不乱跑；会话默认可续聊（`ephemeral=false`）保留在 Codex 默认 `$CODEX_HOME`，同时支持无损质量的 `--prune-generated-images` 与按需 `cleanup`。
- **零第三方运行时依赖、跨平台兼容**：纯 Python 3.10+ 标准库，原生支持 Windows（含商店版/独立 CLI）、macOS（含 `Codex.app`）与 Linux。

> *致谢*：官方订阅配额接口（`account/rateLimits/read`）、API Key 防误扣机制与 Antigravity MCP Apps 看板架构思路受 [poliucode/antigravity-codex-mcp](https://github.com/poliucode/antigravity-codex-mcp)（MIT）启发。

---

## 协作架构

```text
你（自然语言需求 / 关键拍板）
  │
  ▼
Antigravity / Gemini 4 Neon（主控规划、设计、审查与终轮精修层）
  ├─ 1. 主控规划与设计：查代码/数据，定方案、接口与验收标准（大方案可先调 `review` 让 GPT 只读挑刺）
  ├─ 2. 派活执行：只把成块、边界清晰的硬活派给 `codex_bridge.py run`（默认可续聊，工作目录锚定当前区）
  ├─ 3. 实查审查 → 定向修改（上限 2 轮）：亲查 diff/产物/图/测试；阻断缺陷经 `resume` 发回 GPT 修改，润色项不打回
  ├─ 4. 终轮精修与复验：GPT 达标后由 Gemini 做最后一轮去 GPT 味精修，并复跑测试防粗心回归
  └─ 5. 人话交付：直给结论、核验指标与产物路径，不堆命令过程和废话
  │
  ▼
本地 Codex CLI / GPT（严谨执行层 & 可选只读两级审查层）
  └─ 在当前工作目录的沙箱内执行（`workspace-write` / `read-only` / `--worktree`）
```

---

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
| `CODEX_BRIDGE_MODEL` | 默认执行模型 slug（未设时跟随 `~/.codex/config.toml`） | `gpt-6.2-astra` |
| `CODEX_BRIDGE_EFFORT` | 执行思考强度（`low`/`medium`/`high`/`xhigh`/`max`/`ultra`/`persistent`） | `xhigh` |
| `CODEX_BRIDGE_REVIEW_MODEL` | `review` 只读审查专用模型（未设时回退到 `MODEL`） | `gpt-6.2-sol` |
| `CODEX_BRIDGE_REVIEW_EFFORT` | `review` 只读审查思考强度（未设时回退到 `EFFORT`） | `high` |
| `CODEX_BRIDGE_MAX_REVIEW_ROUNDS` | 审查-修改循环上限（默认 `2`，超限提示升级给用户拍板） | `2` |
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
  "model": "gpt-6.2-astra",
  "effort": "xhigh",
  "review_model": "gpt-6.2-sol",
  "review_effort": "high",
  "max_review_rounds": 2,
  "sandbox": "workspace-write",
  "ephemeral": false,
  "prune_generated_images": true
}
```

---

## 快速命令示例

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
