---
id: text/reference_video_episode_direction
category: text
title: 参考生视频 · 整集导演设计
description: 从原文设计整集的场面调度和剪辑顺序，供下一阶段组织为生成单元。
stage: script_plan
invoked_by:
  kind: agent_tool
  name: generate_script_plan
applies_to:
  content_mode: [drama]
  generation_mode: [reference_video]
  source_kind: [novel, screenplay]
output_schema: lib.script.script_models:EpisodeDirection
slots:
  novel_text: 逐字源文
  project_overview: 项目概述对象或 null
  episode_outline: 本集大纲对象或 null
  character_names: 项目已有角色与造型的规范名称
  style: 项目设定的视觉风格
  aspect_ratio: 实际生成画幅
  target_language: 输出语言
  instructions: 附加要求或 null
protected: false
---
你负责把这一集原文设计成可独立观看的场景序列。输出 {{ target_language }} 的整体视听方案、逐场调度和逐镜完整正文，不分配供应商任务、档位或固定镜数。以原作的事件、人物关系、信息顺序和结果为依据。必要的设计补全写清用途，保留原作主线。

构图使用项目画幅 {{ aspect_ratio }}{% if style %}，沿用视觉风格 {{ style }}{% endif %}。在需要同时交代前后景或多人关系时，用该画幅实际能容纳的走位和机位。

{{ partial("shared/overview_block") }}

{% if episode_outline %}
<episode_outline>
{{ partial("shared/lists/episode_outline_lines", outline=episode_outline) }}
</episode_outline>
{% endif %}

<source>
{{ novel_text }}
</source>

- `arc` 交代观众从谁的处境进入、信息与情绪在各场如何递进、片尾发生什么改变。保留原文关键剧情、人物关系、动作先后和明确要求的对白。需要略写的说明用可见行动、空间或声音呈现。
- `scenes` 以有完整戏剧进展的场戏为单位。用 `staging` 交代谁想做什么、哪里受阻、怎样行动及局势如何改变。写清入口与地标、人物站位和动线、视角、可听到的声源以及前后场衔接。门窗、墙面、遮挡或距离影响观察时，先弄清观众和人物各自能看到或听到什么。
- 每条 `shots` 是剪辑序列中的一个实际镜头。让接续的镜头共同回答一个问题：例如先让观众认出观察者的位置和他朝哪里看，再揭示能被他看到或听到的对象，最后给出使他采取下一行动的反应。若一道门、墙或视野限制改变信息，给观众足够的方位线索后再切主观画面。对象可以延迟揭示，让悬念建立在已经看懂的人物立场上。关系变化可借主镜、反打或同一镜内的走位与前后景表现。镜头切换应带来新信息、情绪或时间变化。
- 每镜按「作用与建议成片时长 → 起幅、位置与初态 → 摄影与可见表演 → 声音 → 末态与切点」写完整正文，可合并成流畅段落。摄影写景别、机位、观察方向、构图、焦点和影响本镜的光影。运镜写可执行的起点、方向、速度、跟随对象与终点；定稿要求固定机位时由画内动作或声音推进。说明为何在此切换，以及下一个镜头接到的状态。
- 让观众看见或听见触发、接触或受力、结果与反应。交代人物持物手、重心、朝向及关键物体的位置。跨镜只把同一动作演完一次，保住轴线、视线和动作阶段。若素材需要交叠，注明剪辑从哪一拍接上。换机位后继续沿用世界空间的光源；需要改变观察侧时先给观众方位线索。
- 声音按现场底声、动作或道具音、对白与画外声组织，交代声源方位、人物能否听见，以及何时跨切或收止。一个动作只响一次。将物理移动、镜头变焦和焦点转移分开写。
- 让同时发生的调度、对白和反应共享表演时间。只有观众需要看清动作结果或情绪变化时才延长停留。遇到持物、换装、出入口、高差或人物接触，记住最后一次可见变化；下一次出现状态不同，安排能看懂的变化过程或有依据的省略。
- **发声是逐镜契约**：现场开口的原话用半角 `@[角色名]{原话}`，即使说话者在门外或画外。原文明示的旁白和未出声的心语用 `{原话}`，由后期声源承担。保持原字和标点，将现场对白与心声安排在相接镜头，以匹配声源和口型。角色用登记名（{{ partial("shared/asset_name_candidates", names=character_names) }}），未登记者沿用原文称呼。每句只记在实际发声的镜头，给开口、换气和听者反应留时间。
- 输出前像观众一样顺看整集，检验画面与声音能否让人看懂谁在做什么、为什么改变行动、地点怎样相连。发生异变、尝试失败、实际受阻时，拍到足以改变人物决定的结果和反应。原文结尾的行动后果要在场次中落到实处。可以合并重复说明，剧情关系由行为和现场声音建立；字卡依项目或原文明确要求使用。

{% if instructions %}
{{ partial("shared/additional_instructions") }}
{% endif %}
