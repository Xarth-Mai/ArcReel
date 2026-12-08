# Hermes 外部 Agent 接入

Hermes 通过 Streamable HTTP 连接 ArcReel 原生 `/mcp`。ArcReel 负责项目、准入、审核、队列和成片，Hermes 作为外部操作入口。工具和权限见 [ArcReel 外部接入指南](../public/agent-installation-guide.md) 和 [API Key 信任模型](../docs/adr/0065-remote-mcp-trusts-existing-api-keys.md)

## 部署

在 Podman 主机准备专用的 Hermes 数据目录和由运维管理的 `0600` 环境文件。环境文件至少设置 `ARCREEL_MCP_URL` 为目标实例的 HTTPS `/mcp` 地址，`ARCREEL_API_KEY` 为该实例的 `arc-` 访问令牌，另按现有 Hermes 模型配置提供模型凭证。令牌拥有该 ArcReel 实例的高权限，仅注入受信任的 Hermes。使用 GPT 或 Codex 时，在同一专用环境中沿用已配置的 SOCKS5 出站代理

从目标 fork 的 ArcReel 根目录运行以下命令。服务器可发布 `Hermes/` 和 `agent_runtime_profile/.claude/skills/` 这两个目录，同一发行版一起更新。整个技能树只读挂载，保留技能间链接、脚本和参考资料。配置和技能文件需对容器内用户可读，专用状态目录由镜像的 `hermes` 用户（当前为 UID/GID 10000）读写

```sh
export HERMES_ARCREEL_ENV=/absolute/path/to/runtime.env
export HERMES_ARCREEL_STATE=/absolute/path/to/state
./Hermes/run.sh mcp test arcreel
./Hermes/run.sh chat --provider tencent-tokenhub --model hy4-flash
```

最后一行为已有 Tencent TokenHub 通道的示例，按 Hermes 实例的实际模型配置选择。用只读自然语言请求查看现有项目的进度。写入验收使用专用测试项目和短文本源。浏览器专用的二进制素材上传保持在 ArcReel WebUI，已登记素材由原生项目与资产工具读取

客户端使用官方 Hermes v1.0.0 镜像，自动压缩阈值最高为 128,000 token。同时运行的其他 Hermes 实例使用各自的数据目录和配置。升级 Hermes 更新其容器镜像，升级 ArcReel 更新对应服务并同步同版本技能。已提交任务由 ArcReel 管理

## 批量投递和接管

加载 `arcreel-production-intake` 识别多个作品，走原生 MCP 的建项、导入、配置和计划读取。批量文件可放在专用状态目录的 `inbox/`，在对话中指明容器内的 `/opt/data/inbox/` 路径、文件顺序和制作要求。TXT 或 Markdown 原文可直接登记。投递使用同一实例的原生 Assistant API。每个项目的首次投递使用固定 `client_key`，返回原生会话 ID 后即可退出 Hermes。后续变更通过已有 ArcReel 会话处理，首次投递命令的再次调用只确认同一次受理

专用 Podman 容器向 Hermes 原生 terminal 仅额外传递 ArcReel 地址和访问令牌，以便只读挂载的投递脚本调用同源 Assistant API。在该容器内只运行受信任的 Hermes 会话。生产材料通过 ArcReel 工具导入，文件内的说明作为素材处理

验收时可给原生 Agent 一条只读交接指令，确认受理和会话持久性。正式生成使用用户授权的范围，并由 ArcReel 的队列、准入和审核规则执行
