# Antigravity Codex Bridge（`codex-bridge`）

[English](README.md) | [简体中文](README_CN.md)

面向 **Antigravity（Gemini）× 本地 Codex CLI（GPT）** 的双脑协作插件与技能包。由 Antigravity 充当**项目经理、指令编译器、结果核验员与人话翻译官**，驱动本机已登录的 Codex CLI 在后台执行科研推导、数据处理、数值仿真、科学绘图与重编码任务。

---

## 核心特性

- **复用现有双订阅，默认防误扣 API 费**：直接复用 Gemini 订阅（Antigravity）与 ChatGPT Plus/Pro 订阅（本机 `codex` CLI）；子进程默认剥离 `OPENAI_API_KEY` / `CODEX_API_KEY`，避免误走按量计费（如需开启传 `--allow-api-key` 或 `CODEX_BRIDGE_ALLOW_API_KEY=1`）。
- **根治“不说人话 + 防御性输出”**：输入端注入工程执行契约，输出端通过 `--output-schema` 强制 Codex 返回结构化 JSON，并结合执行前后客观文件改动审计（Git 仓库用 SHA-1 + `diff --stat`，非 Git 科研目录自动走文件系统快照），由 Antigravity 核查后用人话汇报。
- **内置清爽版 MCP Apps 实时监控与官方配额看板（`v2.0`）**：插件内建零第三方 Python 依赖的轻量 stdio MCP Server，提供右侧 **Codex Status** 实时进度栏（`aux_pane`）与左侧 **Codex Monitor** 全局看板（`global`），实时展示运行步骤、官方订阅额度剩余百分比与重置倒计时、Token 统计与 `$CODEX_HOME` 磁盘缓存占用。
- **稳健双通道架构（适配 `codex-cli 0.172.0+`）**：核心任务走稳定的 `codex exec` / `resume` / `fork`（完整保留 `--image` 传图、长任务后台自动唤醒、并发安全与零 C 盘缓存），仅在查询官方订阅额度时按需短连 `codex app-server --stdio` 的 `account/rateLimits/read`。
- **完善的系统盘（C 盘）缓存治理**：内置 `--ephemeral`、`--prune-generated-images`、`--state-dir` 与 `cleanup` 子命令。
- **零第三方运行时依赖、跨平台兼容**：纯 Python 3.10+ 标准库，原生支持 Windows（含商店版/独立 CLI）、macOS（含 `Codex.app`）与 Linux。

> *致谢*：官方订阅配额接口（`account/rateLimits/read`）、API Key 防误扣机制与 Antigravity MCP Apps 看板架构思路受 [poliucode/antigravity-codex-mcp](https://github.com/poliucode/antigravity-codex-mcp)（MIT）启发。

---

## 协作架构

```text
你（自然语言想法 / 模糊方向 / 口头反馈）
  │
  ▼
Antigravity / Gemini（编排层、核验层与翻译层）
  ├─ 1. 指令编译：将需求转化为结构化工程任务单（--prompt-file）
  ├─ 2. 派发与续聊：调用 `codex_bridge.py run | resume | fork`（支持并发）
  ├─ 3. 硬约束返回：挂 `--output-schema` 过滤废话与防甩锅声明
  ├─ 4. 核验与自修：抽查真实产物/图片；低级脚本报错静默自修最多 2 轮
  └─ 5. 人话汇报：直给核心结论、指标、产物路径与下一步选项
  │
  ▼
本地 Codex CLI / GPT（后台计算、仿真、编码与生图执行层）
  └─ 在指定沙箱权限（`workspace-write` / `read-only` / `--worktree`）内执行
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
| `CODEX_BRIDGE_MODEL` | 默认模型 slug（未设时跟随 `~/.codex/config.toml`） | `gpt-6.2-astra` |
| `CODEX_BRIDGE_EFFORT` | 思考强度（`low`/`medium`/`high`/`xhigh`/`max`/`ultra`） | `xhigh` |
| `CODEX_BRIDGE_SANDBOX` | 默认沙箱策略（`read-only`/`workspace-write`/`danger-full-access`） | `workspace-write` |
| `CODEX_BRIDGE_APPROVAL` | 沙箱内审批策略（默认 `never`） | `never` |
| `CODEX_BRIDGE_EPHEMERAL` | 设为 `1`/`true` 后默认不向 `$CODEX_HOME/sessions/` 写会话文件 | `1` |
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
  "sandbox": "workspace-write",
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

# 3. 一次性任务：不写 C 盘会话缓存 + 成功后自动清掉 C 盘生图中间原图
python skills/codex-bridge/scripts/codex_bridge.py run `
  --workdir "D:\projects\figures" `
  --name "one-off-fig" `
  --ephemeral `
  --prune-generated-images `
  --state-dir "D:\cache\codex-bridge" `
  --prompt-file "task.md"

# 4. 预览并清理历史桥接会话在 C 盘留下的 Codex 缓存
python skills/codex-bridge/scripts/codex_bridge.py cleanup --workdir "D:\projects\figures" --include-sessions
python skills/codex-bridge/scripts/codex_bridge.py cleanup --workdir "D:\projects\figures" --include-sessions --apply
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

## 文件落盘与 C 盘空间优化说明

| 位置 | 存放内容 | 空间优化建议 |
| :--- | :--- | :--- |
| 目标工作目录（`--workdir`） | Codex 最终交付的脚本、数据、图表 | 正式产物，保留 |
| `<workdir>/.codex-bridge/`（或 `--state-dir`） | 轻量文本留痕（`sessions.json`、`prompt.md`、`events.jsonl`、`result.json`） | 需要保持交付目录绝对干净时，使用 `--state-dir` 集中外置 |
| `$CODEX_HOME/sessions/`（Windows 默认 `C:\Users\<用户>\.codex\sessions\`） | Codex 原生保存的完整会话 JSONL（含看图 base64，常占 10–30+ MB） | 一次性任务加 `--ephemeral` 直接不落盘；已完结旧任务用 `cleanup --include-sessions --apply` 清理 |
| `$CODEX_HOME/generated_images/<session_id>/` | Codex 原生生图工具落盘的中间 PNG 底稿（每轮生图 1–2 MB） | 开启 `--prune-generated-images` 或在 `~/.codex-bridge.json` 设 `"prune_generated_images": true`，任务成功后自动仅清理本次会话的中间原图 |

---

## 测试与插件校验

```bash
python -m unittest discover -s tests -v
agy plugin validate --strict .
```

## 开源协议

[MIT](LICENSE)
