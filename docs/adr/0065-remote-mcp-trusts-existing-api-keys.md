---
status: accepted
---

# 远程 MCP 使用现有 API Key，制作管理使用专用令牌

远程 MCP 始终要求 `arc-` API Key。关闭 WebUI 登录认证时仍要求 MCP 凭证。当前为单用户实例，工具以 API Key 的用户身份调用，任务来源记为 `mcp`。

普通 API Key 保留原有远程创作工具和 REST API 权限。管理员可签发 `production_manager` 专用 Key。服务端在发现和调用两处限制其工具范围，并禁止该 Key 访问普通 REST API。它可以管理当前实例内的项目，暂无按项目授权；应只交给有权管理该实例的外部助手。原生 Agent 的会话 MCP 不提供对外管理工具。

制作管理工具复用原生会话、项目参数校验、迁移门禁、队列、付费准入及费用记录。项目暂停标记由 ArcReel 持久化，队列、供应商提交入口和 Agent 唤醒共同读取。管理助手可结束会话，后续推进仍由 ArcReel 负责。
