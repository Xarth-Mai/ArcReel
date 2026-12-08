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
  max_prompt_chars: 整板视频送模正文字符上限；其他路线传 null
  storyboard_reference_limit: 当前整板图生图通道参考图数量上限；未声明时传 null
  max_speakers: 两桶相同时的单个视频单元说话人数上限；不约束或两桶不同时传 null
  reference_max_speakers: 两桶不同时带可用参考图的视频单元的说话人数上限；不约束或两桶相同时传 null
  text_max_speakers: 两桶不同时无可用参考图的视频单元的说话人数上限；不约束或两桶相同时传 null
  reference_audio_budget: 整板视频实际参考音频总时长预算及角色音频时长；不可用时传 null
  episode_target_duration: 单集目标秒数；未设置时传 null
  instructions: 附加指令正文；缺值传 null
  director_plan: 已完成的整集场景与跨场镜头序列；非整板剧情路径传 null
protected: false
---
{% if director_plan %}
# 已确认导演镜头的执行分组

程序按原顺序写入每个 D 镜的正文和对白。本次只返回执行参数。先为每镜估计可演时长，再从同一事件中连续选镜，按声轨、空间、资产和模型可用档位决定生成边界。对话主镜与反打、听者反应、道具状态变化、动作与后果优先放在同一次生成；这些镜头由 H3 在段内切换。每段完成后对照左右两组：连演能改善同一动作或同一关系，且时长、参考和声轨均可满足时，合并并保留切点。拆分时在 `boundary_reason` 写出本段末镜与下一镜为何必须分开，例如声轨切换、超过可用档位、超出参考容量、明确换场或需独立控制的效果。最后一段写明剧集结束。分组本身不决定全集篇幅，也不把每次景别变化当作任务边界。

<director_plan>
{{ director_plan }}
</director_plan>

- 输出使用 {{ target_language }}，JSON 键名保持英文。每个镜头填原始编号 `number`（例如 D7 填 7）、段内起点 `start_ms`、入画资产名列表 `references`。首镜从 0 开始，后续切点按可演时长递增，最后一镜也留足时长。发声顺序、原字和说话人由导演正文传入。
- `duration_seconds` 是供应商一次生成的素材时长，选能放下完整表演和必要剪辑余量的最短可行档位（{{ durations }}）。单个镜头可短于最低生成档。给关键对白自然语速、换气和听者反应，参考 {{ speech_rate }} {{ speech_unit }}/秒。短镜与同步表演留在同一事件内，优先保护动作结果和声音收尾；只有必要表演确实放不下才升档或在自然交接点拆组。档位产生的多余时间留在可裁切的起尾，表演及时起止。
- 定每个切点前，把必须依次发生的动作、结果反应和读字时间相加，可并行的动作与声音共享时间。若一个镜头要从失去支撑演到落地，再等角色完成一次新尝试，逐步留够时间；需要让观众读完的文字也给停留时间。发现已确认镜头需要改变因果或镜序时，交回导演规划修正。
{% if max_prompt_chars %}The final execution prompt has a {{ max_prompt_chars }} character ceiling including attachment, sound and style bindings. Estimate the authored English shot blocks and exact dialogue against an approximate {{ max_prompt_chars * 65 // 100 }} character writing budget per unit. Reserve about 500 characters for shared scene and sound notes, then estimate room for each shot’s camera, action/response, sound, and verbatim dialogue. Distinguish a quiet glance or insert from shots with sequential physical handoffs, overlapping cast or long dialogue. Pack simple adjoining shots together. If a group of dense shots cannot fit without losing a cause, contact, reaction or line, split at a readable handoff. Preserve the director's shot order and screen time.{% endif %}
{% if episode_target_duration %}本集目标约 {{ episode_target_duration }} 秒，口径为剪辑实际使用的时长。核对已确认导演稿的有效镜长与执行档位余量，镜序和对白仍以已确认正文为准。{% endif %}
- Use the planned delivery route and project-rate estimate. Reserve time before speech for the triggering action and after speech for the last syllable and any story-critical reaction. A line can run across a cut to a silent listener within the unit. Separate native speech from independent post-production voice tracks as required by the script contract. Choose a different cut boundary if the performance cannot fit the available tier.
{% if duration_tiers %}
- 根据画面资产引用取对应档位：带引用（{{ duration_tiers.with_references }}），无引用（{{ duration_tiers.without_references }}）。
{% endif %}
{% if max_reference_images %}
- 该任务已预留整张故事板作为参考。各镜所用资产去重后，剩余图片名最多 {{ max_reference_images }} 个。
{% endif %}
{% if storyboard_reference_limit %}
- **Storyboard image budget**: at most {{ storyboard_reference_limit }} attached images. Reserve one for the preceding board when continuing the same set and lighting. Bind the visible performers, set and plot-critical props needed by the panels. Let approved on-character sheets supply details they already show. If the essential references cannot fit, group the confirmed shots at a continuous cut.
{% endif %}
{% if reference_audio_budget %}
- **Native reference audio budget**: {{ reference_audio_budget }} Count each speaking character's registered clip once per unit. If their total exceeds the budget, group the confirmed shots at an existing speech or cut boundary. Preserve every line, speaker, action and shot in order.
{% endif %}
{% if max_speakers %}
- 每个 unit 至多 {{ max_speakers }} 个现场说话人。
{% endif %}
{% if reference_max_speakers %}
- 带参考的 unit 至多 {{ reference_max_speakers }} 个现场说话人。
{% endif %}
{% if text_max_speakers %}
- 无参考的 unit 至多 {{ text_max_speakers }} 个现场说话人。
{% endif %}
- `setup` 写开场状态，`handoff` 写段末可见状态和接续。逐镜从起幅、动作和出幅找素材：绑定能建立人物站位、出入口、视线遮挡和走位的已登记场景，绑定改变动作或连续状态的关键道具，以及需要保持身份的在场人物。包含随后的换场或闪回才出镜的资产。人物不发声仍可入画，同一资产可用于多镜。
- 按场景、镜号盘点画内可辨物件。对反复入镜、经人物使用、改变状态或决定空间识别的物件逐件登记，写清首次及后续出镜、位置或持有人、手别和初末状态。需要独立锁定外形或接触状态的道具给独立参考；固定背景陈设在场景图内锁定并在镜头描述指出其位置。逐镜引用只上传该段实际需要的独立资产；附件放不下时按动作接点重新分组。
- 人物连续穿过的邻接区域，优先登记为同一套场景资产。让一个关系视角同时看懂共用入口和两边关键地标，再在同一张设定板展开内外机位；相关镜头共同引用该资产。只有已确认是不同地点，或已有图能共同证明连接关系时才分用独立场景图。
- 已有「故事板定格」由程序继承，此时省略 `frame`。只有导演稿未给定格时，才在 `frame` 中按已定机位和动作补一个可拍瞬间。定格内的资产标记只覆盖这个瞬间可见的参考，`references` 仍覆盖整个镜头的动态表演。补写时交代这一瞬间的画面重点、取景、视线和关键接触；动态过程和声音留在导演正文。
- In `references`, include a character only if this camera sees them at some point in the shot. In a fallback still, use explicit `@[name]` bindings for the assets visible at that instant. A behind-camera listener has no visual binding in this shot. Keep their binding in the shots that show them. If the approved frame contradicts its camera, send the shot back to direction before grouping.
- 定格里必须辨认的佩戴、持握和接触，应有一张能看清该关系的参考：优先复用实际显示该姿势和部位的造型图或局部状态图，同时保留人物身份依据。单独的道具图只提供物件外形；遇到该部位被遮挡的机位，先选更清楚的定格构图或补足状态参考。字卡、字幕作为后期说明保留在正文，定格画出承载叙事的画面；剧情中特意给观众看的物件文字仍属画内证据。
- 已有候选：角色 {{ partial("shared/asset_name_candidates", names=character_names) }}，场景 {{ partial("shared/asset_name_candidates", names=scene_names) }}，道具 {{ partial("shared/asset_name_candidates", names=prop_names) }}。需要入画的缺失资产写原文名称并提供 `new_assets` 处理决定。
- `references` 使用已登记的候选名或本次 `new_assets[].name`，逐字填名。必要的场景和关键道具必须进入承担其叙事作用的镜头引用，名称出现在文字里不会自动上传图。缺少必要素材时提出登记，并在它出镜时引用。画外声源、看不见的陈设留在说明。新增资产的 `description` 随实拍用途写入稳定的可见证据：场景的入口、地标、高差和通行方向，角色的身材比例与持续佩戴部位，道具的结构、接触面和需要在镜头里保留的状态。左右用角色自身的解剖侧；具体拿取、拆卸或交接留在所属镜头。已有附着或接触参考时，选与该镜状态一致的图，并保留负责身份的角色图。
- `source_line` 只填下方支撑该组主要动作的原文行号，例如 L12 填 12。程序保留该行原文。下面的段落和句子只用于定位，不产生额外镜头。

<source_anchors>
{{ novel_text }}
</source_anchors>

{{ partial("shared/new_assets_rule") }}
{% else %}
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

- **先定戏，再分段**：以本集的开场处境和集尾变化为两端，逐场确定谁想做成什么、遇到什么阻力、采取什么行动、由此改变什么。选定观众跟随的视角和信息揭示时机，再为关键因果安排可见或可听的证据。允许一镜靠走位、视线或声音完成一拍，也允许一拍跨多镜。
- **unit 边界**：{{ variant("text/reference_video_script_plan/unit_rule", source_kind) }}
- **切在可接续的动作阶段**：拆分前先排清触发、感知、动作和结果。按可拍证据和表演耗时决定分段。如果省略接触或受力变化会让观众误判人物是主动还是被迫，给接触发生或支撑失效留出可见机位和镜长。关键接触或不可逆动作优先留在一次生成内拍完整；跨段时写清前段最后实际可见的状态与后段第一个新动作。安排切点时问观众此刻多知道或多感受到什么；已经完成的动作由其结果接入。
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
  3. 默认偏好：{% if default_duration %}unit 默认取 {{ default_duration }} 秒{% if duration_tiers and duration_tiers.default_with_references_only %}（该默认值只落在带 `@` 引用的 unit 的档位内，另一种状态的 unit 按上面的硬约束取值）{% endif %}{% if duration_tiers and duration_tiers.default_without_references_only %}（该默认值只落在不带 `@` 引用的 unit 的档位内，另一种状态的 unit 按上面的硬约束取值）{% endif %}，按表演所需可选更短或更长的合法档位{% else %}按叙事需要从档位中取值，不强制默认值{% endif %}。
  4. 在 1-3 之内按完整表演选档。{% if episode_target_duration %}按本集目标时长组织单元——{{ partial("shared/episode_target_duration_rule") }}。{% endif %}根据动作耗时、自然语速、换气和必要反应分配镜长；能同时发生的动作、对白和运镜并行计时。短动作及时开始，留给停顿的时间用于具体的观察、反应或决定。按剧情安排速度与力度的变化，档位余量不靠慢动作、拉长对白或空等填充。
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

- 先定人物如何使用空间：出入口、地标、相互位置与动作轴线，再选能看清关键走位、接触和反应的机位。由叙事决定何时固定观察、随人物移动或转移焦点。
- 每个 Segment 先写叙事目标、总时长、角色及服装状态、所用场景与道具和开场状态。按局部时码写独立的 `[Shot N] At MM:SS.mmm` 标题，首镜从 00:00.000 开始，后续镜号和切点依次递增，末镜结束时间等于 Segment 时长。镜头数量随叙事需要。
- 每个 Shot 写明观众在这一镜新看懂什么及具体的视觉证据，再据此写起止时间、镜长、景别机位、焦段、运镜、构图、表演、视线、声音、末态和切点。按需用建立镜头交代空间、主镜交代关系、插入特写展示证据、反应镜与回到主镜表现局势变化。一个镜头已交代清楚的信息无需靠换景别再讲一遍。每镜单独一行 `故事板定格：`，写最能读出本镜核心信息的单帧状态、构图和可见证据，连续动作的其他阶段留给视频。发声注明说话者、段内时间窗及原文。
- Segment 末尾另起一行 `段末交接：`，写下一段需要接手的可见状态。按戏保留人物位置与视线、接触点与受力、持物状态、光向以及正在延续的声音。同场关键动作可短暂承接原有动势。已有原片末态时先与剧情核对，冲突处标明供确认；换场或跳时写明新的起幅依据。
- 把心理和叙事信息落实为可拍或可听的变化：视线落到哪件东西、表情怎样变、手怎么动、空间或声音如何变化。用这些线索让观众看懂人物的感知、选择及结果。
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
{% endif %}
