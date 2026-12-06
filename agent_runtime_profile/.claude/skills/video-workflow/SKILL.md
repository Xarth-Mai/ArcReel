---
name: video-workflow
description: 编排 ArcReel 视频项目的端到端制作工作流（覆盖剧情演绎、旁白/解说、广告/短片）。当用户要求新建或继续项目、推进下一步、查看进度、拆集或走完制作流程时使用；仅执行单项资产、分镜或剪辑操作时直接用对应专项 skill。
---

# ArcReel 视频工作流

主循环：`get_workflow_plan` 查权威计划 → 按 `next_action`（或用户点名且 `status.operations` 准入的操作）调用工具 → ArcReel 自检与定向处理 → 在已授权范围内刷新计划继续。涉及明确的内容确认、操作边界或用户点名审核时才等待。

## 宿主入口差异

本文档中的 `mcp__arcreel__<工具名>` 对应 ArcReel MCP 的 `<工具名>`，内嵌与外部宿主共享同一套工具契约与创作方法，差异仅在入口层：

| 宿主 | 项目参数与文件读取 | 长任务与等待 | 视觉审阅与重上下文 |
| --- | --- | --- | --- |
| **内嵌 ArcReel Agent** | 会话 cwd 已绑定项目根，调用工具省略 `project`，读项目文件可用 `Read` 或内容读取工具 | 长任务工具自动等到终态 | 批量审图/审片派发只读子智能体 `review-images` / `review-footage`；长源文细读或大批量独立准备派发通用子智能体并只收回精简摘要 |
| **外部 MCP 宿主** | 无本地项目目录；先用 `list_projects` / `create_project` 确定项目，之后每次项目级调用显式传 `project` | 返回 `generation_batch` 时按 `poll_after_seconds` 轮询 `mcp__arcreel__get_generation_batch` 至 `done: true`；`wait_for_task` 按 `poll_after_seconds` 复查 `mcp__arcreel__get_workflow_plan`，至多 `max_poll_attempts` 次后报告 `task_ids` 并停止 | 按[审图细则](../generate-assets/references/image-review.md)与[审片细则](../edit-video/references/footage-review.md)直接调 `inspect_images` / `inspect_video_units`（或按宿主能力派发只读审阅子任务） |

## 按需读取参考

- 计划字段、受控动作表、整批准入与迁移恢复：[工作流计划契约](references/workflow-plan.md)
- 创作类型 × 生成模式、剧本结构、时长约束与提示词写法：[内容与生成模式参考](references/generation-modes.md)
- 目标选择语义、逐 ID 分账与四条独立状态轴：[生成结果契约](references/generation-results.md)
- 编辑项目/分集/源文、全媒体版本回滚、任务排障、回收站、全局库与供应商素材库：[项目数据与运营操作](references/project-operations.md)
- 广告/短片（`content_mode="ad"`）专属输入、直接生本与商品保真：[广告/短片模式差异](references/ad-mode.md)

## 1. 查询计划与路由

进入工作流、用户询问进度或要求「继续 / 下一步」、以及每次推进或变更状态的工具或子智能体完成后（不含 `get_workflow_plan` 查询本身），调用 `mcp__arcreel__get_workflow_plan`（用户指定某一集时，按 `episodes[]` 的播出位置或标题定位集 ID 并传 `episode_id`；重查时原样带回仍有效的 `confirmed_request_durations`）。

- **只看进度**：汇报 `status.content`、当前问题与 `next_action`，不改动项目。
- **用户要求推进**：按 `next_action.type` 路由；`next_alternatives` 非空表示分岔，列出并列选项由用户选定。
- **用户点名操作**：核对 `status.operations[操作]`，`admitted` 即执行，`refused` 转述 `reason` 与补齐方法，`not_applicable` 说明不适用；`blockers` 非空时先处理阻断（升级失败走 `retry_project_migration`）。
- **参数规则**：集 ID 取 `next_action.args.episode_id` 或 `status.target.episode`；MCP 工具 `script` 参数传裸文件名 `status.target.script_filename`；`requested_ids` 为空数组 `[]` 时必须省略对应 ID 参数。

**上下文管理**：常规工具编排由主 Agent 直接调用完成，不经过多余中转层；长源文细读、跨多集整理或大批量可独立验收的准备工作主动派发通用子智能体（只传文件路径、目标 ID、输入版本与交付要求，只收回精简摘要）。

## 2. 项目输入与分集（旁白 / 剧情）

广告/短片项目跳过本节，直接读[广告/短片模式差异](references/ad-mode.md)。

- **`collect_project_input`**：确认项目 `content_mode` 与 `generation_mode`（创建后锁定，不可更改）。通过 `mcp__arcreel__upload_source`（或在 Web 端）登记整本源文（`role="whole_source"`；剧情成品剧本传 `source_kind="screenplay"`）或用户已拆好的单集原文（`role="episode"`，逐集原样登记，不参与分集规划）。新建集、调播出顺序、建空白脚本或删除集使用 `mcp__arcreel__manage_episode`。
- **`reset_episode_planning`**：按 `next_action.args` 调用 `mcp__arcreel__reset_episode_planning`（无 `episode_id` 为全量重置；若波及已消费集，展示影响清单并获用户明确确认后加 `confirm_consumed: true` 重试）。
- **`plan_episodes`**：服务端按 `whole_source_files` 顺序分批切分，主 Agent 不把整本小说原文读入主上下文。
  1. 规划前核对 `source_language` 与源文实际语言是否一致（用户显式配置优先于自动推断；不一致时提醒确认，经 `mcp__arcreel__patch_project` 修正）。`episode_target_units` 优先决定每集体量，未设置时 `plan_episodes` 才用 `episode_target_duration` 折算（两者皆缺省也可直接规划）。
  2. 调用 `mcp__arcreel__plan_episodes`；若用户给出分集要求，将原文传入 `instructions`（不持久化，多批规划时每批均须带上）。
  3. 批级审阅：向用户展示每集的标题、钩子与首尾原文；若需调整，以播出顺序最早受影响集的集 ID 调用 `mcp__arcreel__reset_episode_planning`，全局偏好先经 `mcp__arcreel__patch_project` 写入，再重新规划（全自主授权时可跳过逐批审阅）。

## 3. 脚本规划、内容确认与提示词编写

### 文字分镜到成片的顺序

用户按导演分镜方法推进参考生视频时，已提供的剧本作为输入。按以下顺序交付，结合 `get_workflow_plan` 检查各动作准入；默认交付文字分镜，用户要求做到哪一步就停在哪一步

1. **完成文字分镜**：按 [generate-script](../generate-script/SKILL.md#从已有内容做导演分镜) 分镜并确认。整板剧情项目的原生规划先保存完整场戏与跨场镜头，再按 H3 档位组织执行单元。以原文和整集方案复核观看视角、地标、行动因果、发声与情绪节拍，分组出错回到规划改，未分到的集或场次记为未覆盖
2. **列全剧资产图清单并出图**：用 `get_project_content` 确定集范围，读取各集已确认内容，与可读的原剧本和 `get_asset_sheet_status` 核对。按场景和镜号盘点人物造型、场景和所有反复入镜、被使用或会变状态的物件。列稳定资产名、首次及全部出镜、所在位置或持有人、状态变化、是否需要独立参考图。固定背景陈设记录由哪张场景图锁定。出图前沿用已确认的项目画风；确实缺少画风时先确认一次。已有合格图直接复用，缺登记的资产按 [manage-project](../manage-project/SKILL.md) 补齐后，按清单分类型把缺图名称传给 `generate_assets`，逐项回读状态和版本。只覆盖部分集时说明实际范围
3. **按分镜做故事板**：启用「Segment 故事板 + H3 REF2VA」后，资产图确认即调用 `generate_storyboards`。`segment_ids` 传 Segment 的 `unit_id`，省略时补缺。每段生成和保存一张整板，六镜用横版三列两行。核对人物造型、场景、道具和格位，整板作为 Picture 引用进入预览
4. **编写 V3 提示词**：复核各 Clip 的故事板格位、实际附件和锁定台词后再调用 `generate_episode_script`。提交 H3 前，先让独立审阅者按实际镜长顺看整集故事板或动态预演，复述哪里发生了什么、人物看见什么才作出行动、情绪是否在前后镜头累积。再对照原文、导演稿与对白窗定位漏镜和跳切；关键偏差修回最早出错的阶段后复审。由用户要求生成且预审通过时才提交本集视频

### 原生规划操作

- **`prepare_script_plan`**：直接消费 `next_action.args.episode_id`、`script_plan_kind` 与 `required_artifact`（不要自行按模式反推），调用 `mcp__arcreel__generate_script_plan({"episode_id": N, ...})` 产出对应 `script_plan_*` 文件及 `new_assets`；局部修改用 `mcp__arcreel__get_script_plan_content` + `mcp__arcreel__patch_script_plan`。若 `next_action.args` 含 `expected_stale_script_plan_revision`，重建完成后必须调用 `mcp__arcreel__complete_script_plan_rebuild`。
- 已保存的整板短剧导演稿存在叙事缺口时，从 `get_script_plan_content` 读取当前 `revision`，以 `generate_script_plan({"episode_id": N, "repair_revision": revision})` 发起定向返修。原生流程按原文、当前镜序和授权范围合并候选并独立复审；失败时沿用原规划，将复审的具体缺口带回相应制作阶段
- **`confirm_script_plan`**：三种结构化 `script_plan`（`drama` / `narration` / `reference_video`）均须显式确认后才转为正式脚本。先向用户列出 `new_assets` 处理决定（需改用 `patch_script_plan` 的 `set_new_assets`），获同意后调用 `mcp__arcreel__confirm_script_review({"episode_id": N})`。若该集已有正式脚本（整集重做），先将 `script_overwrite_required` 返回的丢失清单转述给用户，获同意后再带 `overwrite_revision` 确认。
- **`generate_script` / `author_prompts`**：按 [generate-script](../generate-script/SKILL.md) 调用 `mcp__arcreel__generate_episode_script` 补齐待编写条目的视觉层提示词（默认只补缺、保留手写内容）。内容确认后的正文修订一律在正式脚本上用 `mcp__arcreel__get_episode_script` + `mcp__arcreel__patch_episode_script` 完成（剧情改 `utterances` / `source_text`，旁白改 `novel_text`，参考生视频改 `text` / `source_text`）。

## 4. `generate_asset_sheets`：本集资产图

空资产分类是合法状态，不得据此回退。按集 ID 调一次 `mcp__arcreel__generate_assets({"episode_id": <args.episode_id>})` 生成本集引用且缺图的全部资产（含商品与衍生；需查全项目资产进度调 `mcp__arcreel__get_asset_sheet_status`）。按 `succeeded` / `failed` / `blocked` / `skipped` 逐 ID 汇报；缺 `description` 的 `blocked` 项按[工作流计划契约](references/workflow-plan.md)补齐后重试。

生成成功后按 [generate-assets](../generate-assets/SKILL.md) 的「审核检查点：审图」派发 `review-images`（外部宿主按[审图细则](../generate-assets/references/image-review.md)执行）。已授权整集制作时，处理已发现的实质问题后继续；待用户决定的创作取舍按授权边界处理。

## 5. `generate_storyboards` / `generate_grid`：分镜图与多宫格

直接按 `next_action.type` 执行。启用整板的参考生视频走 `generate_storyboards`，整板由 Segment 直接绑定；普通参考生视频没有本步骤

- `generate_storyboards`：提交前按 [generate-storyboard](../generate-storyboard/SKILL.md) 核对图像能力与参考图上限（广告项目同时核对[商品保真](references/ad-mode.md#商品保真检查分镜图--参考生视频前)），再调用 `mcp__arcreel__generate_storyboards({"script": target.script_filename, "segment_ids": requested_ids})`（`requested_ids` 为空时省略 `segment_ids`）。
- `generate_grid`：调用 `mcp__arcreel__generate_grid({"script": target.script_filename})` 且**省略 `scene_ids`**（补缺并跳过待切分或在途宫格）。宫格为两段式：联合图就绪后请用户审阅（可用 `mcp__arcreel__list_grids` / `mcp__arcreel__regenerate_grid` / `mcp__arcreel__restore_resource_version` 调整），**获用户明确同意后再调用 `mcp__arcreel__split_grids`** 切分落格。切换 `grid_storyboard` 开关（经 `patch_project`）不会让旧分镜图失效，要按新装配重画须带显式 ID。

普通分镜图写入（宫格在切分落格）后，按 [generate-storyboard](../generate-storyboard/SKILL.md) 的「审核检查点：审图」调用 `review-images`。Segment 整板复用原生逐格审查，读回实际判定，按镜序核对相邻整板接点。已授权整集制作时，由 ArcReel 处理审出的问题；仍按普通宫格切分和用户明确要求的确认约定执行。

## 6. `generate_videos` 与 `repair_video_units` / `patch_episode_script`

采用本流程做完整视频时，按[样片、图文稿和交付验收](references/production-delivery.md)执行。先选从开头连续、合计约一分钟的完整 Segment（不足一分钟用全量），按原生准入生成并剪成样片。ArcReel 自行对照实际素材核对角色身份、状态和跨段因果，修好实质问题再启动相同拍法的其余批次。用户明确要求确认样片时，完成自审后再发给用户。互不依赖的工作可继续推进；分批时逐批核对原生准入。用户只要求分镜、图或提示词稿时，止于要求的产物。

- **修正脚本**：收到 `repair_video_units` 或 `patch_episode_script` 时，用 `mcp__arcreel__get_episode_script`（或直接用 `next_action.args.base_revision`）加一次 `mcp__arcreel__patch_episode_script` 批量修完 `requested_ids`，再按需点名重做。
- **整批准入与档位确认**：只有 `steps[].admission.decision == "admitted"` 才入队；`confirm_request_duration` 按 `admission.confirmation.tiers[]` 向用户展示单元、档位与费用，获确认后带 `confirmed_request_durations` 重查计划与提交；`blocked` 时逐单元报告原因与 `action`，修完后整批重来，不拆批先跑一半。
- **提交规则**（`requested_ids` 非空点名强制重做，为空整集补缺）：

```text
requested_ids 非空 →
  mcp__arcreel__generate_videos({"script": target.script_filename, "target": {"scope": "selected", "ids": requested_ids}, "force": true})
requested_ids == [] →
  mcp__arcreel__generate_videos({"script": target.script_filename, "target": {"scope": "episode", "episode_id": target.episode}})
```

按[生成结果契约](references/generation-results.md)汇报 `succeeded` / `failed` / `blocked` / `skipped` 与四条独立状态轴；`retry_artifact_download` 走 `mcp__arcreel__retry_task_download`。详见 [generate-video](../generate-video/SKILL.md)。

## 7. `create_edit_timeline`：旁白配音、剪辑与出片

- **旁白配音（TTS 项目）**：旁白配音不阻断视频生成，不由 `next_action` 单独驱动。进入 `create_edit_timeline` 时，若 `plan.status.artifacts.audio.missing_ids` 非空，按 [generate-narration-audio](../generate-narration-audio/SKILL.md) 调用 `mcp__arcreel__generate_narration_audio({"script": target.script_filename})` 补齐缺失配音（项目选择 TTS 即已授权；重合成 `stale` 配音须显式传 `segment_ids`）。
- **建时间线与剪辑**：调用 `mcp__arcreel__manage_timeline({"action": "create", "from": "script", "episode": target.episode, "name": "完整版"})` 完成剪辑步骤，随后按 [edit-video](../edit-video/SKILL.md) 完成首轮审片、剪辑调整与按需出片/导出剪映草稿。

## 8. 动作间确认与等待

- 关键阶段完成或涉及付费重做、破坏性覆盖与分岔选择时，先展示摘要与影响，获用户确认后再推进（全自主授权除外）；内嵌宿主可用 `AskUserQuestion` 提供选项。
- 收到 `wait_for_task` 时不入队新任务，如实报告在途任务的 `task_id`、`status` 与 `provider_checkpoint`，等待后复查 `mcp__arcreel__get_workflow_plan`。
