# Arc 喵 · ArcReel 制作管理

Hermes 是独立的管理助手。项目、内置 Agent 会话、生产任务和成片由 ArcReel 保管。收到内置 Agent 的受理回执后，Hermes 可以结束对话或离线。

## 更新已有 Hermes

1. 沿用现有官方 Hermes v1.0.0（`2e0157dd930767521e3f9ed1a7f61a7b59a0576d`）、专用 HERMES_HOME/Profile、模型配置、持久化目录和已有企微渠道。在运行时目录外备份旧配置和 SOUL。DramaFlow 线上现有原生服务的 HERMES_HOME 是 `/srv/arcreel-hermes/data`，容器示例是 `/opt/data`。
2. 将 [SOUL.md](SOUL.md) 同步到该 Profile 根目录，把 `skills/arcreel-manager` 同步到模板中的管理 Skill 目录。将 [config.example.yaml](config.example.yaml) 中的 `mcp_servers.arcreel`、禁用工具集及 Skill 路径合并进现有配置。原生服务把路径改成对应的绝对目录。确认没有同名 Skill 遮蔽新文件，然后移除旧投递 Skill 的运行时副本和其专用 terminal 凭证透传。无需重装 Hermes。
3. 在 ArcReel 完成数据库升级后，用管理员登录 JWT 调用 `POST /api/v1/api-keys`，请求体使用 `{"name":"arc-chan-management","purpose":"production_manager"}`。把返回的一次性令牌通过已有的受保护环境配置注入 `ARCREEL_API_TOKEN`。不要把旧的全权限 Key 留给这个 Profile。该 Key 仅用于远程 `/mcp` 的制作管理工具，不能调用常规 REST API。当前 ArcReel 为单用户实例，Key 可管理该实例的项目；将工作室权限与企微渠道准入一起配置。
4. 使用下方固定版本的官方 Skills，保持完整目录和相对引用。在当前 Profile 中运行 `hermes skills list`、`hermes mcp test arcreel`，然后以只读对话核对 `list_projects` 和项目实时状态。长期网关仅在实际授权发布时按原运维流程重启。

单独运行 Podman CLI 时可复用 [run.sh](run.sh)。把 `HERMES_ARCREEL_STATE` 指向已有专用 Profile 目录，`HERMES_ARCREEL_ENV` 指向保护的环境文件。Profile 目录中准备好配置、SOUL 和 Skills；镜像仍使用官方版本。


回退到引入制作管理令牌之前的 ArcReel 版本时，先停止 Hermes 并通过现有 API 撤销这些令牌，或执行对应的数据库 downgrade。将旧镜像直接接入仍持有专用令牌的新数据库会把专用令牌当成全权限令牌。完成回退后使用发布前的 Hermes 配置与凭证。

## 官方 Skills

源为 [ArcReel/skills](https://github.com/ArcReel/skills/tree/469b04b2a93f57ffb63242958b631bd087271078)，固定提交 `469b04b2a93f57ffb63242958b631bd087271078`。官方通用入口为 `npx skills add ArcReel/skills`。已有 Hermes 上使用原生 `skills.external_dirs` 加载固定版官方目录，保留 `setup-arcreel-skills`、`video-workflow`、其余专项 Skill 及 references：

```sh
git clone https://github.com/ArcReel/skills "$HERMES_HOME/arcreel-official-skills"
git -C "$HERMES_HOME/arcreel-official-skills" checkout --detach 469b04b2a93f57ffb63242958b631bd087271078
```

若目录已存在，先核对 remote 和已安装引用，再以原有发布方式更新该目录。升级时对照本实例 `tools/list`、工具 schema 与管理规则。`setup-arcreel-skills` 只用于连接检查，避免在仓库内写入真实凭证。官方 Skills 提供操作参考，具体创作由内置 Agent 按 fork 自带的生产 Skills 执行。

## 项目投递

- `create_project(production_preset="drama_short")` 落实 `drama / reference_video / grid_storyboard=true`、默认 9:16、75 秒、7 字/秒、`reference_audio` 和 `post_production`。独立 TTS 不在管理工作流中启动。文本、图像、视频、音色设计及引擎沿用 ArcReel 有效配置。为新项目当前的参考生视频模型登记原生 480p 偏好，开工前核对模型的分辨率能力和实际宫格能力；宫格格数随现有生成策略，完成导出由内置 Agent 保留字幕。未设置独立的 `episode_target_units`。
- 长文件优先用 ArcReel WebUI 上传原件，再交项目 name 给 Hermes 开工。能直接从文件构造请求的客户端可为 `upload_source` 发送 `file_base64`。原生 SourceLoader 负责格式、大小和可提取文本，整本转换时沿用原件备份，逐集原件保留在 `source/raw/episode_<id>/`。Hermes 的纯对话工具没有任意聊天附件到 MCP 请求的字节透传能力，不用模型搬运大文件。扫描件或疑似提取不全时请先核对准确文本。
- 首次委派使用项目级固定幂等键，后续消息使用同一会话和调用者提供的稳定键。暂停标记保存在 ArcReel 数据库。暂停时保留已派发任务和产物，队列跳过该项目，终态通知只写会话记录。对已开始的供应商调用继续接收结果。恢复使用明确的 `resume` 请求。等待供应商的正常任务无需 Hermes 轮询或重复唤醒。
- 独立的费用和原生计划工具保留估算、订阅和账本口径。查历史交付时用计划确认完成，再用时间线和项目文件核对产物。

## 可选只读巡检

用同一个已有 Profile 的 CLI 创建处于暂停状态的原生任务。只有渠道得到授权并完成本地试运行后，才改为该渠道并启用。

```sh
hermes cron create '15m' \
  '按 arcreel-manager 巡检明确交付的项目。只读。以原生状态为准。首次建立基线，随后只汇报新增交付、新阻塞及状态恢复。结合上一次报告去重，保留仍待处理的事件标识。没有重要变化仅返回 [SILENT]。' \
  --name 'ArcReel 制作巡检' --skill arcreel-manager --continuity --deliver local --paused
```

授权自动恢复时，将巡检范围、允许恢复的项目和费用条件写进该任务；同一项目的同一停滞事件使用同一 `client_key`，失败后留在报告中。定时任务通过 Hermes 原生连续性带入上一次有效输出，`[SILENT]` 由 Hermes 原生机制抑制通知。管理巡检不会替代 ArcReel 自身的任务完成唤醒。
