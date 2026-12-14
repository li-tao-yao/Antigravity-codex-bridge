# Codex Bridge 5

Gemini 主导理解、创意、取舍、实测和交付。简单任务直接处理。用户要求 /antigravity-codex-bridge 或需 GPT 协作时阅读 skills/antigravity-codex-bridge/SKILL.md。按能力分工，顾及研究目的和真实体验。writing 由 Gemini 先创作，GPT 只读提建议。building 由 Gemini 给设计，默认最新 GPT 旗舰直接实现并自测，Gemini 可按任务指定目录内的 GPT，实施至少 high。Gemini 按出错代价、验证难度和时间自主选择档位，必要时用 xhigh 或更高可用档。混合成果如代码视频按实际角色分工，不限定领域或文件类型。

优先用 monitor 的 codex_bridge_models 选档，codex_bridge_team 传当前 conversation、workdir 和 request_json。start 直接工作，iterate 续同一会话，deliver 收尾，cancel 结束。codex_bridge_team_status 在运行时用 wait_seconds=45 等待，不重复派工。codex_bridge_workspace_context 只选当前会话。禁止自行换会话或使用外部启动器绕开流程。

不预设轮次，最多三轮。初稿实质改写、实测有重要缺口、关键更正或补齐证据时，建议带修订稿或现象交回原会话。第二轮后只为重大遗留、新回归或关键更正定向续做。Gemini 可独立决定提前交付，用一句话说明取舍。待修改文稿放 outputs，固定依据放 inputs。重要风险讲清实际影响。无需独立批方案、GPT 审 GPT 或双方签字。达到上限后交付可用版本并说明未验证部分，禁止重开。技术细节留在看板。

默认开放所有工作目录（含论文、专利等科研目录），自然语言请求或 /antigravity-codex-bridge 均可直接协作；严禁将工作区文件、稿件或数据上传至网络、第三方服务或擅自 git push/发布。实施时只使用本轮允许的目录和权限。GPT 可在本轮内分工，不得另开评审、扩大范围或修改权限。真实凭据、明确禁止发给 GPT/Codex 的内容及 .codex-bridge-local-only 目录留在本地。派工受阻立即告知用户原因，未启动 GPT 时不得声称完成联合检查。重要文件修改前说明影响并保留原件。
