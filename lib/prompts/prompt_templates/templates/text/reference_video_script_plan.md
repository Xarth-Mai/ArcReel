---
id: text/reference_video_script_plan
category: text
title: 参考生视频 · 单元拆分
description: 把源文拆分为参考生视频单元表，每个单元含时长、原文锚与引用语法正文。
stage: script_plan
invoked_by:
  kind: agent_tool
  name: generate_script_plan
applies_to:
  content_mode: [drama, narration]
  generation_mode: [reference_video]
  source_kind: [novel, screenplay]
output_schema: lib.script.script_models:ReferenceScriptPlanFlatDraft
slots:
  source_kind: 源文类型；只有剧情演绎会取 screenplay
  target_language: 输出语言
  project_overview: 项目概述，键齐全的对象 {synopsis, genre, theme, world_setting}；缺值传 null
  assets: 已登记资产，对象 {characters, scenes, props}，每项是 [{name, aliases, appearance}] 列表（尖括号已中和；衍生写作「本体/衍生」）
  character_names: 角色候选引用名列表（含 本体/衍生）
  scene_names: 场景候选引用名列表
  prop_names: 道具候选引用名列表
  novel_text: 逐字源文
  episode_outline: 本集大纲，键齐全的对象 {title, story_beats, hook, next_episode_teaser}；无有效内容时传 null
  next_episode_outline: 下集大纲，形状同上；无有效内容时传 null
  episode: 当前集号
  durations: 排序去重后的合法秒数档位，已格式化为文本
  duration_tiers: 「参考图↔时长」两套档位，对象 {with_references, without_references, default_with_references_only, default_without_references_only}，档位已格式化为文本，后两项表示默认秒数只落在其中一套档位内；两套相同或型号未声明时传 null
  default_duration: 默认秒数偏好；未设置时传 null
  speech_rate: 口播语速（阅读单位 / 秒），已格式化为文本
  speech_unit: 阅读单位量词（字 / 词）
  max_duration: 单次生成的时长上限（秒）
  max_reference_images: 单个视频单元的参考图上限；不限时传 null
  max_speakers: 两桶相同时的单个视频单元说话人数上限；不约束或两桶不同时传 null
  reference_max_speakers: 两桶不同时带可用参考图的视频单元的说话人数上限；不约束或两桶相同时传 null
  text_max_speakers: 两桶不同时无可用参考图的视频单元的说话人数上限；不约束或两桶相同时传 null
  episode_target_duration: 单集目标秒数；未设置时传 null
  instructions: 附加指令正文；缺值传 null
protected: false
---
# 角色与任务

{{ variant("text/reference_video_script_plan/task", source_kind) }}
每个 video_unit 是一个 **Segment**，对应一次参考生视频生成调用。Shot 是 Segment 内部的镜头和切换，所有 Shot 写在该 Segment 的同一份正文中。
本阶段定的是**结构与内容契约**：unit 边界、时长、台词落位、核心资产指认——用户会逐 unit 审阅确认这份契约。
为内容确认和故事板制作交付文字分镜。源文明定的镜头与声音要求随正文保留，后续 prompt_authoring 按确认稿扩写生成指令。

**输出语言**：所有字符串值必须使用 {{ target_language }}；JSON 键名保持英文。
例外（逐字保留、不翻译）：`@[名称]` 中的资产名、`source_text`，以及要求逐字保留的台词和画外音。
**结构约束**：字段 / 枚举 / 必填项由 response_schema 强制；本提示只解释**如何写好每个字段的内容**。

# 上下文

{{ partial("shared/overview_block") }}

{{ partial("shared/lists/asset_registry_blocks") }}

{{ variant("text/reference_video_script_plan/source_heading", source_kind) }}

<{{ source_kind }}>
{{ novel_text }}
</{{ source_kind }}>

{% if episode_outline %}
<episode_outline>
{% if episode_outline.title %}
标题：{{ episode_outline.title }}
{% endif %}
{{ partial("shared/lists/episode_outline_lines", outline=episode_outline) }}
</episode_outline>

{% endif %}
{% if next_episode_outline %}
<next_episode_outline>
{% if next_episode_outline.title %}
标题：{{ next_episode_outline.title }}
{% endif %}
{{ partial("shared/lists/episode_outline_lines", outline=next_episode_outline) }}
</next_episode_outline>

{% endif %}
# 拆分规则

当前正在生成第 {{ episode }} 集。请覆盖全部源文情节，按叙事顺序逐 unit 产出。

- **unit 边界**：{{ variant("text/reference_video_script_plan/unit_rule", source_kind) }}
- **source_text**：该 unit 所依据的源文片段，**逐字复制**（可截断首尾，但中间不得删字、改写、翻译或概括）。
  它是追溯锚，用于把生成结果对回原文；不逐字复制会被机械校验拒绝。
- **时长决策序**（自上而下，高优先级是硬边界，低优先级在其内做优化）：
  1. 硬约束：`duration_seconds` 是 unit 时长（一次生成调用一个时长），必须取支持档位（{{ durations }}）中的值。
     叙事需要的时长放不下时，把该 unit 按叙事顺序重拆为多个 unit，**不得违约时长**。
{% if duration_tiers %}
     本型号下该档位还随「有无参考图」分两套，按该 unit **画面描述里有没有 `@` 资产引用**取用（台词记号 `@[角色]{台词}` 的说话人不计入——它不生成参考图，只驱动音色声明）：带 `@` 引用取（{{ duration_tiers.with_references }}），不带取（{{ duration_tiers.without_references }}）。服务端按该 unit 此刻**可用的参考图**定档：引用的资产还没有生成参考图时，该 unit 按不带引用的那套档位执行。两者取其一：要么改取该 unit 引用状态对应档位内的值，要么调整引用——把次要资产融入描述文字、不用 `@` 引用，从而适用不带引用的那套档位。
{% endif %}
  2. 台词下界：先估算该 unit 全部台词与画外音念完约需的秒数（口播语速约 {{ speech_rate }} {{ speech_unit }}/秒），
     取**不低于**这个秒数的档位。这是单向下界——台词永不压进念不完的短档；无台词的 unit 没有此下界。
     台词量超过最长档（{{ max_duration }} 秒）时把该 unit 拆开，不要把台词硬塞进一个 unit。
  3. 默认偏好：{% if default_duration %}unit 默认取 {{ default_duration }} 秒{% if duration_tiers and duration_tiers.default_with_references_only %}（该默认值只落在带 `@` 引用的 unit 的档位内，另一种状态的 unit 按上面的硬约束取值）{% endif %}{% if duration_tiers and duration_tiers.default_without_references_only %}（该默认值只落在不带 `@` 引用的 unit 的档位内，另一种状态的 unit 按上面的硬约束取值）{% endif %}，叙事需要更长时可取更长档（偏好可被内容需要覆盖，硬约束不可）{% else %}按叙事需要从档位中取值，不强制默认值{% endif %}。
  4. 打包效率：在 1-3 之内组织正文内容，{% if episode_target_duration %}按本集目标时长打包——{{ partial("shared/episode_target_duration_rule") }}；单个 unit 在目标之内可长可短，不必贴近单次上限 {{ max_duration }} 秒，也{% else %}使 unit 时长贴近 {{ max_duration }} 秒；{% endif %}不要默认选最短 / 保守值。
{% if max_reference_images %}
- **references 上限**：一个 unit 的**画面描述里** `@` 引用的资产名（去重后）不超过 {{ max_reference_images }} 个（台词记号 `@[角色]{台词}` 的说话人不计入——它不生成参考图）；超出时把次要角色融入背景描述（不用 `@` 引用），不要压缩主体资产。
{% endif %}
{% if max_speakers %}
- **参考音频上限**：一个视频单元的说话人数（按角色本体去重，衍生共享本体声音）不超过 {{ max_speakers }}；超出时按说话人拆分镜头，分到不同视频单元。角色未设参考音频时仍计入说话人数。
{% endif %}
{% if reference_max_speakers %}
- **参考音频上限**：带可用参考图的视频单元的说话人数（按角色本体去重，衍生共享本体声音）不超过 {{ reference_max_speakers }}；超出时按说话人拆分镜头，分到不同视频单元。角色未设参考音频时仍计入说话人数。
{% endif %}
{% if text_max_speakers %}
- **参考音频上限**：无可用参考图的视频单元的说话人数（按角色本体去重，衍生共享本体声音）不超过 {{ text_max_speakers }}；超出时按说话人拆分镜头，分到不同视频单元。角色未设参考音频时仍计入说话人数。
{% endif %}

# 正文书写语法

{{ partial("shared/writing_syntax") }}

# 本阶段的正文写作指引

- 先按场次规划叙事目标和情绪变化、动作与对白的节奏、人物和出入口的空间关系、服装与光源等视觉接续、现场声源与跨镜声，再据此安排镜头。每镜有明确的叙事、动作、情绪或空间作用。
- 每个 Segment 先写叙事目标、总时长、角色及服装状态、所用场景与道具和开场状态。按局部时码写独立的 `[Shot N] At MM:SS.mmm` 标题，首镜从 00:00.000 开始，后续镜号和切点依次递增，末镜结束时间等于 Segment 时长。镜头数量随叙事需要。
- 每个 Shot 写明叙事作用、起止时间、镜长、代表画面、景别机位、可拍摄的焦段建议、运镜、构图与焦点、动作与表演、视线、声音、末态和切点。发声在所属镜头注明说话者、段内时间窗及原文。用动作细节、前后景、道具和听者反应交代信息。
- Segment 末尾写可交接的状态和下一段应接入的动作阶段。同场连续可用约半秒承接原有动势，按剧情保留换装、跳时或换场。
- 每个 unit 明确可见的起幅状态、动作推进和可交接的末态。同一时空继续上一段留下的动作阶段，保留暂时出画的人物、位置、移动方向、朝向与视线，以及道具的持有者和状态。若已提供上一原片的实测末态，以它为交接依据；关键状态与定稿剧情冲突时标明差异供确认。换场或跳时时写明新的起幅状态。
- 画面描述聚焦当下瞬间的**可见动作**：谁做了什么、物件互动、环境动态；动词描述物理可观察动作
  （伸手 / 转身 / 推门 / 投向），避免「陷入 / 回忆 / 意识到 / 决定」等内心动词。
- 资产名逐字取自下列候选；候选里没有的写原文称呼，并列进 `new_assets`（见下文），台词记号的说话人同样如此：
  - character: {{ partial("shared/asset_name_candidates", names=character_names) }}
  - scene: {{ partial("shared/asset_name_candidates", names=scene_names) }}
  - prop: {{ partial("shared/asset_name_candidates", names=prop_names) }}
{{ variant("text/reference_video_script_plan/dialogue_rule", source_kind) }}
- 每个 unit 的正文都要 `@` 引用它发生地的场景资产；地点切换到新 unit 时换成新地点的场景，
  地点不变的连续 unit 逐条重复引用同一个场景（候选表里没有匹配的场景时才用文字写地点）。
- 按关键动作、对白和停顿估算成片镜长，区分源素材、动作耗时和成片选用时长；有剪辑重叠时注明按何处剪去重复。放不下时顺着因果拆分，保留动作结果、发声和叙事顺序。
- 交付前逐镜对照原文和相邻镜头，检查动作因果、视线和屏幕方向、持物和光源、声源接续、镜长和约束。仅有分镜文本时以规划结果交付，镜长仍是估算。

{{ partial("shared/new_assets_rule") }}
{% if instructions %}

{{ partial("shared/additional_instructions") }}
{% endif %}
