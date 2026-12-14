<div align="center">

# Antigravity-codex-bridge

**面向 Google Antigravity 的 Gemini × GPT 双模型协作插件（v5.0）**<br/>
*Gemini-led dual-model collaboration plugin for Google Antigravity: read-only GPT peer review or latest-flagship execution in 1–3 rounds.*

**简体中文** · [English](README_EN.md) · [Gemini 协作规范](skills/antigravity-codex-bridge/SKILL.md) · [协作协议示例](skills/antigravity-codex-bridge/references/prompt_contract.md)

`v5.0.0` · `Python 3.10+` · `零运行时依赖` · `MIT License`

</div>

---

## 为什么做 v5.0？

很多多模型协作工作流容易把时间浪费在反复审批方案、模型互相打分和无休止的来回拉锯上。**Antigravity-codex-bridge v5.0** 回归一个朴素原则——**以最终成果为中心，由 Gemini 主导全局，让 GPT 在最擅长的环节出手**：

- **明确分工，不走形式**：简单修改 Gemini 直接完成；写作与方案类任务走 **只读审阅（`writing`）**，代码、计算、前端与可视化类任务走 **最新旗舰直接实现（`building`）**，彻底取消“会前盲评、方案表决、GPT 审自己、双签卡死”。
- **单会话、快收口**：每个任务只续用 1 个 Codex 会话，通常 **1–2 轮**、硬上限 **3 轮**，达标即可提前交付，绝不死循环消耗额度。
- **自动跟进最新 GPT 旗舰 + 按难度动态选档**：技术实施自动从本机 Codex 模型目录解析当前最新旗舰（最低 `high`，可随复杂度动态升档至 `xhigh` / `max` / `ultra` / `persistent`）；审阅模型与思考强度由 Gemini 按任务难度自主选择。
- **高区分度可视化状态看板**：配套零依赖单文件 MCP Apps 面板——右侧边栏 **Codex Status** 与全屏 **Codex Monitor**，半秒看清状态、模型/档位、实际权限、核心结论、待关注风险与双方取舍。
- **高效开放且守住底线**：默认开放所有已绑定目录（含论文、专利等科研目录），自然语言或 `/antigravity-codex-bridge` 均可直接调用，并支持按目录分级配置权限与同会话多目录协作；同时严格约束禁止上传文件至网络/第三方或擅自发布，硬拦截聚焦真实凭据、私密文件与手动 `.codex-bridge-local-only` 标记，不再误伤日常科研工作。

---

## 看板实拍预览

<table>
  <tr>
    <td width="34%" valign="top">
      <strong>右侧状态栏（Codex Status）</strong><br/>
      <sub>置顶模型/档位与实际权限条、翡翠结论卡、采纳/保留分色对照与独立收纳抽屉</sub>
      <p></p>
      <img src="docs/sidebar.png" alt="Codex Status 侧边栏预览" width="100%" />
    </td>
    <td width="66%" valign="top">
      <strong>全屏协作与额度看板（Codex Monitor）</strong><br/>
      <sub>汇总任务进度、官方订阅剩余额度、分阶段耗时分布与可展开调用历史</sub>
      <p></p>
      <img src="docs/dashboard.png" alt="Codex Monitor 全屏看板预览" width="100%" />
    </td>
  </tr>
</table>

---

## 协作流程与分工

```mermaid
flowchart LR
    U["用户需求 (/antigravity-codex-bridge)"] --> G["Gemini 理解意图与分流"]
    G -->|"简单问答 / 局部润色"| D["Gemini 直接完成并交付"]
    G -->|"writing · 写作 / 论文 / 展板 / 方案"| W1["Gemini 写初稿"] --> W2["GPT 只读审阅<br/>(区分重要问题 / 建议 / 偏好)"] --> W3["Gemini 自主取舍<br/>(1–3 轮收口)"] --> OUT["交付成稿与依据"]
    G -->|"building · 代码 / 算法 / 前端 / 数据 / 动画"| B1["Gemini 定设计与验收标准"] --> B2["GPT 最新旗舰直接实现与自测<br/>(≥ high · 可用子智能体 · 多绑定目录)"] --> B3["Gemini 实测验看<br/>(复算 / 运行 / 浏览器实操)"] --> OUT
```

| 任务场景 | 推荐分工 | 实际体验 |
| :--- | :--- | :--- |
| 简单问答、单句润色、纯审美偏好 | **Gemini 直接处理** | 不启动外部调用，零额外等待 |
| 论文、审稿回复、科普展板、研究方案 | **`writing`（GPT 只读审阅）** | Gemini 先给初稿 → GPT 只读核查逻辑、数字与遗漏 → Gemini 自主决定采纳或保留原方案，满意即交付 |
| 科学计算、数据处理、前端工作台、动画渲染 | **`building`（GPT 旗舰实施）** | Gemini 出设计与验收标准 → GPT 最新旗舰直接写代码并自测 → **0 次 GPT 自审**，由 Gemini 亲自运行/打开浏览器验看后交付 |

### 直接可用的开场示例

```text
/antigravity-codex-bridge 先为科普展板起草一段钢轨超声相控阵原理解说，请 GPT 只读检查物理公式与逻辑跳跃。你自主决定采纳哪些建议，最多两轮，给我最终成稿。
```

```text
/antigravity-codex-bridge 用虚构模拟数据做一个单页超声 A-scan 波形分析教学工作台。你设计仪器质感界面与交互，交给最新 GPT 旗舰实现并自测，最后你亲自在浏览器里操作验看再交付。
```

---

## 环境要求与安装

### 环境要求

1. **Google Antigravity**（桌面端或 `agy` CLI）
2. 本机已安装并登录 **Codex CLI**（运行 `codex login status` 确认已登录 ChatGPT 订阅或配置好认证）
3. **Python 3.10+**（纯标准库运行，**零第三方 Python 依赖**）

### 方式一：安装为 Antigravity 全局插件（推荐）

```bash
git clone https://github.com/li-tao-yao/Antigravity-codex-bridge.git
cd Antigravity-codex-bridge

# 安装至 ~/.gemini/config/plugins/codex-bridge（插件显示名：Antigravity-codex-bridge）
python scripts/install_global.py --mode plugin --force
```

也可以使用 `agy` CLI 校验并安装：

```bash
agy plugin validate --strict .
agy plugin install .
```

> 说明：遵循 Antigravity 插件规范，`plugin.json` 中展示名 `displayName` 为 **`Antigravity-codex-bridge`**，斜杠命令为 **`/antigravity-codex-bridge`**（同时在钩子与科研授权检测中向下兼容旧命令 `/codex-bridge`）；底层插件唯一键 `name` 与安装目录保留 **`codex-bridge`**，确保既有配置、钩子和 MCP 工具名无缝兼容。安装或升级后请**完全退出并重启 Antigravity** 使新版命令、面板与钩子生效。

### 方式二：安装为独立全局 Skill

```bash
python scripts/install_global.py --mode skill --force
```

---

## 权限、多目录与隐私边界

### 1. 分级实施权限（保底线、放生产力）

- **`writing` 审阅模式**：始终强制 `read-only`、无联网、不附加可写目录，绝不改动原稿。
- **`building` 实施模式**：默认采用 `workspace-write`（工作区写入、无联网），并自动将同一 Antigravity 对话中其他符合条件的已绑定目录通过 `--add-dir` 带入协作；允许 GPT 在单轮内按需使用子智能体并行调研、实现与验证。
- **按需扩展联网或完全访问**：通过本机全局配置 `~/.codex-bridge.json` 或单个项目根目录的 `.codex-bridge.json` 灵活放开（优先级：**环境变量 > 主工作目录 `.codex-bridge.json` > 用户主目录 `~/.codex-bridge.json` > 内置默认**）。看板会明确区分**派工权限**与运行记录核实后的**实际权限**。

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

- 保持 `workspace-write` 文件系统隔离，同时开启 `network_access: true` 方便 `building` 装包、查公开文档和本地服务自测；
- 将 `prune_generated_images` 设为 `false` 可保留 `$CODEX_HOME/generated_images/` 中生成的图片缓存（若只需省磁盘空间，可按需改为 `true`）；
- 若某个可信研发项目确需本机浏览器或跨盘工具链，可在该项目目录单独放置 `.codex-bridge.json` 写入 `{"sandbox": "danger-full-access"}`；若某个敏感目录不想联网，放 `{"network_access": false}` 即可单独关闭。

### 2. 安全边界与防误拦机制

- **硬防线**：始终拦截真实凭据/密钥赋值（`API_KEY=...`、`Bearer ...`、私钥块）、私密文件（`.env*`、`.pem`、`.key`、`credentials.json`）以及手动放置了 `.codex-bridge-local-only` 标记的本地专用目录。
- **科研与日常目录默认开放**：不再按 `论文`、`专利`、`manuscripts`、`patents` 等目录名设卡；无论使用 `/antigravity-codex-bridge` 还是自然语言（如“让 GPT 帮我审一下”），均可直接协作并自动带入同会话多目录。若某个特定目录确实不想调用 Codex，放一个空的 `.codex-bridge-local-only` 文件即可锁定。
- **严禁网络上传与零误伤**：系统提示词明确禁止 GPT 将工作区文件、稿件或数据上传至网络/第三方或执行 `git push`/公开发布；日常提到的“请保密”“不要上传到网络”“密码校验”均不会误拦 Codex，仅拦截明确针对 AI 的禁令（如独立写明“本次仅限本地”或“不要发给 GPT”）。

### 3. 常用环境变量

| 环境变量 | 说明 | 示例 |
| :--- | :--- | :--- |
| `CODEX_BRIDGE_SANDBOX` | 覆盖实施沙箱（`read-only` / `workspace-write` / `danger-full-access`） | `workspace-write` |
| `CODEX_BRIDGE_NETWORK_ACCESS` | 覆盖 `workspace-write` 下的沙箱联网权限（`true` / `false`） | `true` |
| `CODEX_BRIDGE_APPROVAL` | 沙箱审批策略（非交互后台运行请保持 `never`） | `never` |
| `CODEX_BRIDGE_MODEL` | 底层 CLI 默认执行策略（完整团队实施固定自动解析最新旗舰） | `latest-flagship` |
| `CODEX_BRIDGE_EFFORT` | 底层 CLI 默认思考强度（`low` / `medium` / `high` / `xhigh` / `max` / `ultra` / `persistent`） | `high` |
| `CODEX_BRIDGE_IDLE_TIMEOUT` | 假死看门狗秒数（默认 `600`，有实时事件自动续期；`0` 为关闭） | `600` |
| `CODEX_BRIDGE_EPHEMERAL` | 设为 `true` 则不保存续聊会话（默认 `false`，推荐保持以支持多轮续聊） | `false` |
| `CODEX_BRIDGE_PRUNE_GENERATED_IMAGES` | 设为 `true` 时在任务成功后自动清理 `$CODEX_HOME/generated_images/<id>` 中间缓存 | `false` |
| `CODEX_BRIDGE_STATE_DIR` | 将运行态与事件日志集中存放到项目仓库外 | `D:\cache\codex-bridge` |
| `CODEX_BRIDGE_CODEX_BIN` | 手动指定 `codex` 可执行文件路径 | `/opt/homebrew/bin/codex` |

---

## 底层 CLI 诊断与缓存管理

日常协作直接使用 `/antigravity-codex-bridge` 即可；如需单独排查环境或清理旧会话缓存，可使用底层脚本：

```bash
# 1. 环境、登录与模型目录自检
python skills/antigravity-codex-bridge/scripts/codex_bridge.py doctor

# 2. 预览并清理当前工作区追踪的旧 Codex 会话缓存
python skills/antigravity-codex-bridge/scripts/codex_bridge.py cleanup --workdir "/path/to/project" --include-sessions
python skills/antigravity-codex-bridge/scripts/codex_bridge.py cleanup --workdir "/path/to/project" --include-sessions --apply
```

| 存储位置 | 存放内容 | 管理建议 |
| :--- | :--- | :--- |
| `<workdir>/` | 实际产出的代码、数据、文档与页面 | 你的正式成果文件 |
| `<workdir>/.codex-bridge/`（或 `state_dir`） | 会话索引、事件日志（≥ 8 KiB 自动无损 gzip 压缩）与小文件版本快照 | 建议配置统一 `state_dir`，保持业务目录干净 |
| `$CODEX_HOME/sessions/` | Codex 原生续聊上下文 | 默认保留（`ephemeral: false`），需要时用 `cleanup` 按需清理 |
| `$CODEX_HOME/generated_images/` | Codex 生图工具产生的图像缓存 | 需要保留生成图时保持 `prune_generated_images: false` |

---

## 开发、测试与打包

```bash
# 运行 Python 全量单元测试
python -m unittest discover -s tests -v

# 重新构建离线单文件看板 UI 并运行前端渲染单测
cd ui && npm run build && cd ..
node --test ui/tests/render.test.mjs

# Antigravity 严格插件校验
agy plugin validate --strict .
```

## 开源协议

[MIT](LICENSE)
