<p align="center">
  <img src="docs/bridge-zh.png" width="100%" alt="Antigravity Codex Bridge 6.0.0 · 让 Gemini 和 Codex 在同一对话中协作">
</p>

<p align="center">
  <strong>简体中文</strong> · <a href="README_EN.md">English</a> &nbsp; / &nbsp; <a href="#安装与升级">安装</a> · <a href="#开始协作">使用</a> · <a href="docs/guide.zh-CN.md">指南</a>
</p>

<p align="center">
  <strong>你只和 Gemini 对话，插件负责交接。</strong><br>
  任务说明、文件路径和检查结果自动传递。<br>
  Codex 审阅或实现，Gemini 验收后交付。
</p>

<p align="center">
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-Windows.zip"><img src="docs/windows.svg" height="36" alt="下载 Windows 版"></a>
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-macOS.zip"><img src="docs/macos.svg" height="36" alt="下载 macOS 版"></a>
  <a href="https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/codex-bridge-6.0.0-Linux.zip"><img src="docs/linux.svg" height="36" alt="下载 Linux 版"></a>
</p>

<p align="center">
  <a href="docs/dashboard.png"><img src="docs/dashboard.png" width="70%" alt="协作看板展示本轮成果、实际权限、累计用量与各阶段耗时"></a>
  <a href="docs/sidebar.png"><img src="docs/sidebar.png" width="28.3%" alt="深色侧栏展示审阅进度、采纳意见、保留方案和问题处置"></a>
  <br>
  <sub><a href="docs/dashboard.png">协作看板</a> · <a href="docs/sidebar.png">右侧状态栏</a>　｜　演示数据，点击放大</sub>
</p>

## 安装与升级

准备好 **Google Antigravity**、**Python 3.10+** 和已登录的 **Codex**。插件复用本机 Codex 登录，使用预编译看板，无需安装 Node.js 或第三方 Python 包。

**首次安装**　点上方系统按钮下载并解压。在包含 `codex-bridge` 文件夹的目录打开终端，依次运行下面两条命令。

```sh
agy plugin validate --strict ./codex-bridge
agy plugin install ./codex-bridge
```

**从旧版升级，或没有 `agy` 命令**　下载 [v6.0.0 完整源码包](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/download/v6.0.0/Antigravity-codex-bridge-v6.0.0.zip)，解压后在含 `scripts` 的目录运行对应命令。

- **Windows**　`python scripts/install_global.py --mode plugin --force`
- **macOS / Linux**　`python3 scripts/install_global.py --mode plugin --force`

完全退出并重新打开 Antigravity，在插件列表确认 **Antigravity-codex-bridge** 已启用。找不到插件或斜杠命令时，请看[安装检查](docs/guide.zh-CN.md#安装检查)。

## 开始协作

在 Antigravity 对话里输入 `/antigravity-codex-bridge`，接着写明**交付目标、可用文件和验收条件**。Gemini 会整理上下文、编写给 Codex 的指令，并检查它交回的结果。你只需在同一个对话里查看最终答复。

### 只读审阅　`writing`

你或 Gemini 提供草稿。Codex 只读核对文件、计算和论证，Gemini 负责修改与定稿。原始依据和待改稿可以分开指定。

> `/antigravity-codex-bridge` 请 Codex 对照原表核对报告数字。你复算后改稿。

### 设计与实现　`building`

Gemini 说明目标和硬约束。Codex 可以调整技术路线，先验证难点，再实现并自测。Gemini 直接检查成品，判断是否需要返工。

> `/antigravity-codex-bridge` 让 Codex 实现批量导出。你用两个同名文件验收。

### 查看进度与结果

- **选模型**　可以交给 Gemini，也可以在请求里指定可用型号和思考强度。技术实施最低为 `high`，只读审阅可选更轻的档位。
- **打开看板**　让 Gemini 打开右侧状态栏跟踪当前任务，或打开全局看板查看用量和最近的调用。
- **决定何时结束**　首轮达标即可交付。需要修正时沿用同一 Codex 会话，每项任务最多三轮。点击「本轮后结束」可阻止继续派工。
- **追溯一次改动**　在侧栏点「查看当前成果」可复制文件和双向交接记录的路径。展开「验证与依据」和「版本与取舍记录」，查看每轮检查了什么、哪些建议被采纳，以及还有哪些问题。

## 6.0 的变化

- **成果归属**　成品、附件和其他改动分开记录，减少同时处理多个项目时的文件混入。
- **问题跟踪**　重要问题逐项编号。Gemini 可分别解决、拒绝或保留，下一轮再复验修复结果。
- **跨轮交接**　设计方案与本轮反馈分开传递。Gemini 可以沿用、替换或撤销原方案。
- **用量统计**　同一任务在同一会话中连续成功执行时，看板用可比的累计值之差计算本轮 Token 用量，保留原始记录。

[版本说明与 SHA-256 校验文件](https://github.com/li-tao-yao/Antigravity-codex-bridge/releases/tag/v6.0.0) · [协作协议](skills/antigravity-codex-bridge/references/prompt_contract.md)

## 权限与数据

**请只交给模型获准处理的内容。** 两种模式都要与对应的模型服务通信。只读审阅限制的是 Codex 的文件写入和沙箱命令联网。技术实施默认允许工作区写入、关闭沙箱命令联网，同一对话绑定的其他合规目录也可能进入范围。

多项目共用一个工作区时，优先指定具体子目录。可用 `.codex-bridge-local-only` 排除不应参与协作的目录。文件归属规则用于整理交付清单，不能替代文件系统的访问控制。[查看权限、日志和本地存储说明](docs/guide.zh-CN.md#权限与目录)

---

[使用指南](docs/guide.zh-CN.md)　·　[开发与测试](docs/guide.zh-CN.md#开发与测试)　·　[反馈问题](https://github.com/li-tao-yao/Antigravity-codex-bridge/issues)　·　[Context Anchor](https://github.com/li-tao-yao/context-anchor)　·　[MIT 许可](LICENSE)
