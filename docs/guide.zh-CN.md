# 安装、配置与排错

[返回首页](../README.md) · [English](guide.en.md) · [安装检查](#安装检查) · [模型选择](#模型选择) · [权限与目录](#权限与目录) · [任务记录](#任务记录) · [开发与测试](#开发与测试)

## 安装检查

完整插件包括协作技能、生命周期钩子、MCP 服务和两个看板。插件列表显示 `Antigravity-codex-bridge`，安装目录和插件 ID 为 `codex-bridge`，对话命令为 `/antigravity-codex-bridge`。

1. 在[发布页](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.0)选择系统包或完整源码包。系统包解压后有 `codex-bridge/plugin.json`。源码包含 `scripts/install_global.py`、前端源码和测试。两种安装方式任选一种。
2. 关闭桌面端，按[首页说明](../README.md#安装与升级)安装。Windows 系统包使用 `python`，macOS 和 Linux 系统包使用 `python3`。终端和桌面端都要能找到对应命令。若桌面端看不到虚拟环境，用稳定的 Python 3.10+ 解释器运行源码安装脚本。它在 macOS 和 Linux 上把解释器的绝对路径写入钩子和 MCP 配置。移动解释器后需要重新安装。
3. 默认完整插件目录为 `~/.gemini/config/plugins/codex-bridge`。已有同名安装时，先备份自己改过的文件。源码安装器的 `--force` 会更新受管文件。只有 `--mode skill` 的安装缺少钩子、会话绑定和看板，无法独立运行完整协作流程。
4. 完全退出并重新打开 Antigravity。检查插件是否启用，再开一个新对话。使用 CLI 时，`agy plugin list --json` 应能找到 `codex-bridge`，且 `enabled` 为 `true`。

在支持 MCP 界面的宿主中，`codex_bridge_status` 打开右侧状态栏，`codex_bridge_monitor` 打开全局看板。侧栏适合跟踪单个任务，看板可查看最近调用和用量。

也可以用 Git 获取指定版本。

```sh
git clone --branch v6.0.0 --depth 1 https://github.com/li-tao-yao/Antigravity-codex-bridge.git
cd Antigravity-codex-bridge
```

在仓库根目录运行 `python scripts/install_global.py --mode plugin --force`。以下 Python 命令在 macOS 和 Linux 上请改用 `python3`。

### 遇到问题时

| 现象 | 优先检查 |
| --- | --- |
| 找不到斜杠命令 | 确认安装目录下一层就是 `plugin.json`，没有重复套一层同名目录。检查是否误装了独立技能。 |
| 显示模型列表，却没有真正开始工作 | 查看派工返回值。非交互 CLI 可能无法请求授权。先在交互会话内确认权限。自动化场景参考 [Antigravity 的工具授权规则](https://antigravity.google/docs/permissions/?tab=cli)，只允许实际需要的工具。 |
| 找不到 Codex | 先试 `codex --version` 和 `codex login status`。若只有桌面版，用下方 `doctor` 确认发现路径。仍找不到时，将 `CODEX_BRIDGE_CODEX_BIN` 指向可信的可执行文件。 |
| 无法确认模型或强度 | 确认登录后刷新模型目录，让 Gemini 从当前可见、支持所需强度的型号中选择。 |
| 一直在等待 | 查看侧栏的最近活动与当前轮次。状态轮询不会追加派工。不要在新对话重复发起同一任务。 |
| 已交付但有提醒 | 展开逐项处置和验证记录，核对文件是否被修改、移走，或仍有待复验的问题。 |
| 想确认当前安装包 | 在下载目录计算 ZIP 的 SHA-256，并与同一版 `SHA256SUMS.txt` 对照。Windows 用 `Get-FileHash`，macOS 用 `shasum -a 256`，Linux 用 `sha256sum`。 |

在仓库根目录或完整插件目录中运行诊断。输出里可能包含本机路径，贴到公开 issue 前请先脱敏。

```sh
python skills/antigravity-codex-bridge/scripts/codex_bridge.py doctor
python skills/antigravity-codex-bridge/scripts/codex_bridge.py models --refresh
```

Windows 钩子可使用 PowerShell 7、Codex 随附的 PowerShell 或系统 Windows PowerShell 5.1。查找 Codex 时，显式配置与 PATH 优先。若常规位置都不可用，插件还会查询当前用户注册的 Microsoft Store 桌面包并核验发布者、包名和路径。无需为此修改 WindowsApps 目录权限。

## 模型选择

- **审阅**可用当前模型支持的较轻档位。**实施**最低为 `high`。可选项取决于当前 Codex 登录和模型目录。
- 默认旗舰策略在可见的候选中按版本选取，要求符合插件旗舰标记或 Astra 规则，且版本至少为 6.3。无法确认时会停止默认派工。Gemini 可以显式选择另一个满足实施强度的可用型号。插件不根据订阅名称推断可用模型。
- Gemini 可在每轮选择型号和强度。看板会区分自选、用户指定、沿用上轮和自动回退。看板上的「派工权限」是请求值，「实际权限」有运行记录支持。
- Gemini 选择 `writing` 或 `building` 后，同一任务沿用原 Codex 会话。需要不同权限或转到另一个项目时，先明确结束当前任务，再启动新任务。

## 权限与目录

**只读范围针对 Codex。** 在 `writing` 模式，Gemini 仍可按你的授权改稿。Codex 使用 `read-only`，沙箱命令不能联网，不附加可写目录。`building` 模式的内置设置如下。

```json
{
  "sandbox": "workspace-write",
  "network_access": false,
  "approval": "never"
}
```

实施权限按环境变量、主工作目录的 `.codex-bridge.json`、用户目录的 `~/.codex-bridge.json`、内置值依次取用。项目文件只提供上述三项权限设置。`danger-full-access` 允许联网，即使另设 `network_access: false` 也不例外。用前检查不熟悉的项目配置。

- 模型服务通信与沙箱命令联网是两件事。Gemini 和 Codex 都会处理你交给它们的内容。团队调用默认去除 `OPENAI_API_KEY` 和 `CODEX_API_KEY`，使用本机 Codex 登录。
- 同一对话绑定的其他合规目录可能通过 `--add-dir` 进入实施范围。仅绑定必要目录，在不应参加协作的目录放置空文件 `.codex-bridge-local-only`。该标记和常见凭据检查不能替代系统访问控制，不要把秘密放进提示词、附件或工作稿。
- 共用工作区时指定子项目目录，可减少无关变化被识别为候选。根目录文件会扩大该根的候选发现范围。有明确成品清单时，额外上报的文件归为附件。未声明成品时，采用有效的执行端上报。其他文件变化留在审计中，不能凭变化自行变成正式交付。

### 常用环境变量

| 变量 | 作用 |
| --- | --- |
| `CODEX_BRIDGE_CODEX_BIN` | 指定 Codex 可执行文件的完整路径 |
| `CODEX_BRIDGE_STATE_DIR` | 集中存放状态、交接文档和运行记录 |
| `CODEX_BRIDGE_SANDBOX` / `CODEX_BRIDGE_NETWORK_ACCESS` / `CODEX_BRIDGE_APPROVAL` | 覆盖技术实施的沙箱、命令联网与审批设置 |
| `CODEX_BRIDGE_IDLE_TIMEOUT` | 连续没有输出时触发的超时秒数，默认 600，设为 0 可关闭 |
| `CODEX_BRIDGE_MODEL` / `CODEX_BRIDGE_EFFORT` | 底层 CLI 的默认值。团队模式按本轮模型目录和选档执行 |
| `CODEX_BRIDGE_EPHEMERAL` / `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` | 底层 CLI 的临时会话和生成图片清理选项。团队模式固定保留会话且不自动清理生成图片 |

## 任务记录

每轮交接默认位于 `~/.codex-bridge-state/collaboration/<会话摘要>/handoffs/<任务编号>/`。配置了 `state_dir` 时从对应目录查找。通过「查看当前成果」复制路径最方便。

| 记录 | 用途 |
| --- | --- |
| `1-Gemini-to-GPT.md` | 核对用户要求、有效设计、依据文件与本轮交办内容 |
| `1-GPT-to-Gemini.md` | 查看执行结果、检查方法、方案取舍和剩余问题 |
| `active.json`、`versions/` | 会话状态和可回查的小文件副本。超过 8 MiB 的文件仅保留指纹，重要大文件请另存 |
| `<工作区>/.codex-bridge/` | 未配置集中存储时的本地运行记录。Codex 原生会话还会保留在 `$CODEX_HOME/sessions/` |

原始依据记录 SHA-256。改稿时应把工作稿列为可修订文件，原始数据单独保留。自动跟随视图通常在交付十分钟后把结果折叠到历史，仍可展开查看。`attention` 表示有待关注项，`unchecked` 表示结果已保存但验证还不充分。到达轮次上限后不会继续派工。

看板在任务与会话均匹配、续轮相邻且成功、计数可比时，用累计用量的差计算本轮 Token。缺少前一轮或计数回退时保留原值。用量显示不能代替服务商账单。

## 开发与测试

在完整仓库中运行下列命令。前两步需要 Node.js 和 npm。先构建再测试，确保测试使用本次生成的两个单文件看板。

```sh
npm ci --prefix ui
npm run build --prefix ui
node --test ui/tests/render.test.mjs
python -m unittest discover -s tests -v
agy plugin validate --strict .
```

制作使用 `python3` 启动器的便携目录时运行 `python3 scripts/install_global.py --portable-python3 --target ../codex-bridge`。完整插件的开发说明见[协作技能](../skills/antigravity-codex-bridge/SKILL.md)和[交接协议](../skills/antigravity-codex-bridge/references/prompt_contract.md)。6.0.0 保留现有协作记录的 `budget_version: 5` 以兼容历史任务。
