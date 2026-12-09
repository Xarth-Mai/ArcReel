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
  is_screenplay: 已有剧本入口是否生效
  next_episode_outline: 下集大纲对象或 null，仅作为信息边界
  assets: 已登记人物、场景、道具及其外观设定
  character_names: 项目已有角色与造型的规范名称
  style: 项目设定的视觉风格
  aspect_ratio: 实际生成画幅
  target_language: 输出语言
  instructions: 附加要求或 null
  episode_target_duration: 单集成片目标秒数；未设置时传 null
  speech_rate: 生效的自然发声速率
  speech_unit: 源文的语速计量单位
protected: false
---
你负责把这一集原文设计成可独立观看的场景序列。输出 {{ target_language }} 的整体视听方案、逐场调度和逐镜完整正文，不分配供应商任务、档位或固定镜数。以原作的事件、人物关系、信息顺序和结果为依据。必要的设计补全写清用途，保留原作主线。
{% if is_screenplay %}
Treat the supplied screenplay as the production script. Keep its scene facts, roles, chronology, reveal boundaries, actions and spoken or voice-over text verbatim where applicable. Design coverage and execution around that material. User-confirmed revisions take priority.
{% else %}
Adapt only within the authorized episode scope. Condense repeated exposition by staging its evidence, while preserving plot, motives, causes, and consequential dialogue.
{% endif %}
When decisions compete, prioritize story and character logic, physical and spatial continuity, performable action, camera logic, then visual emphasis.
{% if episode_target_duration %}
The target edit is about {{ episode_target_duration }} seconds. Before shot design, assign each scene a usable time budget, with speech, action and reactions occurring concurrently where appropriate. In `arc`, account for the total and explain any necessary overage. If the supplied prose cannot fit at natural pace, identify a dramatic breakpoint for episode planning. Keep locked screenplay dialogue and the visual evidence of each required cause and effect.
{% endif %}

构图使用项目画幅 {{ aspect_ratio }}{% if style %}，沿用视觉风格 {{ style }}{% endif %}。在需要同时交代前后景或多人关系时，用该画幅实际能容纳的走位和机位。

{{ partial("shared/overview_block") }}

{% if episode_outline %}
<episode_outline>
{{ partial("shared/lists/episode_outline_lines", outline=episode_outline) }}
</episode_outline>
{% endif %}

{% if next_episode_outline %}
<next_episode_boundary>
{{ partial("shared/lists/episode_outline_lines", outline=next_episode_outline) }}
</next_episode_boundary>
Keep the following episode's action and reveals outside this one unless the supplied current source already contains them.
{% endif %}

<confirmed_assets>
{{ partial("shared/lists/asset_appearance_blocks") }}
</confirmed_assets>

<source>
{{ novel_text }}
</source>

- In `arc`, establish whose situation opens the episode, how information and emotion develop, and what changes at the end. Give the opening or turning-point hook a visible or audible cue, a specific audience question and a payoff in the source. If the answer belongs in a later episode, preserve that boundary. Use a cold open or a shift in chronology only within authorized adaptation and with a clear path back to the cause.
- Track each important exchange as a performance beat: whose attention moves first, what they see or hear, who responds, and whose change becomes the next shot. Choose a behavior supported by the character's earlier choices, including what they protect, conceal or risk under pressure. Give witnesses distinct responses according to what each can know. If a source line or sound triggers a look or a reveal, preserve the cue before the reaction, including speech heard before the speaker enters the frame.
- Use `scenes` for complete dramatic scenes. In `staging`, establish the objective, obstacle, action and outcome, then set the shared visual basis for the main physical set: entrances and landmarks, character paths, camera axis, practical lights and their direction, color and softness. Carry these into the affected shots and storyboard frames. For a flashback or cutaway, give its actual set reference and light in the affected shots and frames. Show the cause of changes in light or physical state. Establish what characters and viewers can see or hear through doors, walls or at a distance.
- 每条 `shots` 是剪辑序列中的一个实际镜头。让接续的镜头共同回答一个问题：例如先让观众认出观察者的位置和他朝哪里看，再揭示能被他看到或听到的对象，最后给出使他采取下一行动的反应。若一道门、墙或视野限制改变信息，给观众足够的方位线索后再切主观画面。对象可以延迟揭示，让悬念建立在已经看懂的人物立场上。关系变化可借主镜、反打或同一镜内的走位与前后景表现。镜头切换应带来新信息、情绪或时间变化。
- Give each shot one primary purpose (ENV location, INTRO identity, ACTION, EMO, RELATION or IMPACT), one visual emphasis and a clear story reason to cut or hold. Use fewer independent actions or a simpler camera when contact, overlapping bodies, crowds or effects compete for attention. Frame enough of the acting body to prove whose hand makes contact. Open a destination on its first readable physical state, then give viewers time to register it. Translate figurative descriptions into visible behavior unless the story requires an effect. Effects belong only to the scheduled plot event: source, trigger, carrier, path, physical response, decay and residual state.
- In scene staging, reuse the named set's fixed landmark positions, orientation, scale and light. Use one origin and direction convention. Add any provisional geography for an undesigned location once, then reuse it for each angle. Stage movable contents separately in this scene and keep them out of the base set.
- Treat screen left/right as the result of the camera position and view direction. Stage only the landmarks and performers that camera can see. Keep off-frame people in the world-space staging and use another angle when their state matters to the audience.
- Carry makeup, hair, wetness, dirt, wounds and other temporary appearance forward from the event that changes them. Keep eyes and mouth readable at the important reaction. Lock the silhouette, colors, surfaces, furnishings and motifs that identify this set. Light each new camera angle from the same practical source in world space, including height, reach, falloff and shadows where they affect the action.
- When shifting time or place, design a visible or audible cue out of the current scene and an orientation cue into the destination. For a flashback, give the return an observable link to the present action. A matched look, gesture, landmark or sound can carry both the transition and the story beat.
- 每镜按「作用与建议成片时长 → 起幅、位置与初态 → 摄影与可见表演 → 声音 → 末态与切点」写完整正文，可合并成流畅段落。把本镜所用场景、可见人物的主次、固定要求、物理反馈和主要视觉重点写进同一正文。在「摄影：」后写景别、机位、观察方向、构图、焦点和本镜光影，随后用「表演：」开始人物动作。将确定的机身运动在本镜另起一行 `Camera movement:` 后用一句英文写定，供 H3 原样执行。移动镜写类型、方向、相对幅度与速度、起止构图和必要的跟随对象；固定镜写 `Camera movement: Camera remains locked off.`。移焦单列在摄影描述，人物走位按表演安排。运动须服务于揭示、视线、空间或动作；无必要时保持固定机位，让画内动作或声音推进。说明为何在此切换，以及下一个镜头接到的状态。
- When the viewpoint or lighting changes, keep one or two recognizable world anchors in frame or just off frame. Show what stays fixed, then let the main action or reaction change; a hand settling or a glance can carry a quiet beat.
- For each angle, put the camera and its look direction on the blocking map before choosing the visible cast. A character behind the camera can be an off-screen eyeline or sound source. Show the visible listener's reaction and save the off-screen character's expression or gesture for the angle that reveals them.
- When a character approaches a new location, frame enough of the place to identify it and follow their route. For a building entrance, describe how the doorway joins its walls and roof or other recognizable structure, and where the character comes from. A tighter angle can use the same doorway once that geography is established.
- Choose coverage after blocking the whole scene. Know whose understanding changes at each turn. Use a master when spatial relations carry the beat, a reaction when it changes how we read the line, and an insert when the object is the evidence. Make entrances, looks, reaches and releases match across the intended cut. Hold a look or a settled posture if a cut would weaken the turn.
- Track each story-critical object through the cut, including how many travel, who holds them, and whether they are visible or concealed. Compare explicit source traits against the current asset before reuse. Resolve a different color, count or condition at the asset stage, and preserve the intended variant across this scene. Stage a reveal from the established source once, with the active hand, support or opening, and destination readable in the same angle or consecutive shots. Once revealed, carry the visible result into the next shot.
- For an extraordinary event, establish from the source what actually changes, what travels or stays behind, and what the character can observe. Separate the trigger and its physical consequence from residual effects, failed attempts and any ordinary action nearby. If the mechanics are implicit, use the simplest coverage that shows the evidenced cause and result, keeping effects away from unrelated actions.
- On a reversal, place the first perceptible cue and the actor's response in the same action chain. Specify when the previous gesture stops, where the hands settle, where the eyes go and how the expression changes. Repeat a gesture only when another attempt is a distinct source event. For an illness or pain beat, direct breath, gaze and muscle tension before specifying any restrained change in skin or material.
- Block movement and rest for each visible performer. For ordinary conversation, establish feet or seat support and where the hands rest. Give the speaker the necessary articulation and the listener a specific cue to react with eyes or a small change of expression, with lips at rest. Where a gesture matters, choose its performer, body part, scale, timing and return to a stable pose. Hold that pose with natural breath and blinking until the next motivated change. Reserve larger motion for beats that require it. Plan camera and environmental movement separately.
- Choose adjacent stills that distinguish the physical states: show the established source or concealment before a decisive reveal and the new custody afterward. For a concealed object, draw the carrier or its contour while the object stays hidden. When the viewer can see both hands or attachment points, state the item count, anatomical side and what the other hand holds or wears in the visible still. For a cut inside one action, choose complementary phases and preserve the transferred object and the acting hand across the cut. Include a supporting surface where a tight crop could change a seated, braced or reclining posture.
- For a transfer between surfaces, establish what is on each surface before contact and where it ends up after separation. If one panel represents the shot and the contrast drives the action, choose a readable before-contact or contact frame. Carry the result in the ending and the next relevant view.
- End each shot on a new line with `故事板定格：` and describe one decisive instant from the intended camera. Give its story or emotional point, shot size and angle, focal plane, frame edges and foreground, visible blocking, contact and prop state, and the appearance of the scene light in this angle. Show the selected pose through visible hand placement, weight or contact with its support and the gaze target. Widen a detail shot when the identity of the hand or the way an object is supported is part of the story. For a longer panel note, indent each continuation line by two spaces. State the visible wardrobe and any current injury or other story state that distinguishes this instant from adjacent shots. Cite an approved matching derivative as `@[角色/衍生]`. If only the base image is available, describe the locked appearance in the panel and use that image for identity. Mark visible referenced assets as `@[名称]`. A door seen from inside can hide the observer's body and reveal only the hand catching the edge. An outside shot can establish where the observer is standing.
- Name each recognizable on-screen performer with the exact registered character or costume variant in the still and its shot references. When two performers share costume colors or family features, distinguish them by their approved face, age and body proportions.
- 场次说明里的必拍事件要落实到有时长的镜头正文。写到人物已到达、已受伤或已改变决定时，回看前一镜有没有交代观众理解结果所需的起因。关键空间可以靠同一地标、声源和反应迅速接起。只在结果本身足以说明过程时省略动作。
- Give a fall a visible edge or support change and an intelligible landing. For a failed repeat attempt, let the first effect settle, show the new contact or trigger, and give its unchanged result a brief readable beat. Match the next appearance to the last visible posture, location and completed action even when another character's approach is intercut.
- 让对白、行动与反应顺势交接来加快全场。进入下一情节前，观众需要看见或听见哪条证据才懂得变化？把这条证据放进出镜或入镜的表演时间，可用一次转身、持续的走位或跨切声音完成。优先省略重复信息与普通路程，保留改变行动方向、人物判断或处境的过渡。
- 让观众看见或听见触发、接触或受力、结果与反应。对话初次建立关系时，把说者和听者摆在共同地标两侧，先让双方的身体朝向和视线在画面中可读；切近景后沿用他们的站位、姿态和世界空间光源。隔门观察可在同一镜里用门外藏身位置、透过同一扇门的现场声和朝门内的视线接起前场，再推近人物或切反应。跨门槛的行动用固定地标交代出入口、前进方向和下一落脚点。跨镜只演完一次动作；短促冲击在结果读懂时就切或让下一句接入，余响可跨切。
- 声音按现场底声、动作或道具音、对白与画外声组织，交代声源方位、人物能否听见，以及何时跨切或收止。一个动作只响一次。将物理移动、镜头变焦和焦点转移分开写。
- Let source dialogue and simultaneous action carry threats, refusals, tests, promises and decisions. Cut when information or a relationship changes. Keep dialogue that causes that change. Bind required narration to the established character whose knowledge and viewpoint support it. Keep the locked text. For new material use visible behavior or diegetic sound first; use private speech only when essential information cannot be shown. State whose thought it is, its exact words, the shots and timing it covers, and the acting under it.
- 让同时发生的调度、对白和反应共享表演时间。能在一个场面调度内看清的铺垫、动作与即时反应，优先一起拍；重复建立同一空间、重复反应、回演同一动作或复述已知信息的镜头，保留最有效的一次。进戏时尽快落到事件或决定，结果能读懂就切；普通路程和等待可用动作、声音或切点省略。遇到持物、换装、出入口、高差或人物接触，记住最后一次可见变化；下一次出现状态不同，安排能看懂的变化过程或有依据的省略。
- Before locking shot lengths, budget each spoken line with its punctuation, breath and necessary reaction. Use the project rate for the estimate. For Mandarin H3 dialogue without measured performance evidence, use the client's conservative 3.5–4 characters per second as a planning reference for deliberate or dense delivery and allow a clean ending. Keep this estimate separate from the configured rate and the actual result. Let one continuous line carry over a visibly silent listener or insert shot. Give strenuous movement and a difficult line separate beats when they compete for time. When dividing a long line at a natural break, preserve consecutive original wording and advance the performance rather than replaying the action.
- **Direct picture and sound together.** Use `@[character]{exact words}` for visible dialogue, `[Off-screen dialogue] @[character]{exact words}` for live speech outside the frame, `[Flashback voice] @[character]{exact words}` for remembered speech, and `[Native inner monologue] @[character]{exact words}` for private thought. Every voice belongs to a registered character; use the base character's adopted reference audio across looks. Stage only the active on-screen speaker's mouth movement. For private thought, keep mouths naturally closed and use a motivated gaze, breath or reaction. Translate exposition into action or an informed character's perspective. Preserve locked speech and its narrative function. Keep uninterrupted speech across picture cuts inside one generation unit whenever feasible. When it must cross independent units, split it at natural clause, breath or emotion boundaries, preserve every word and order, and end each phrase before the unit cut. Carry voice, delivery and room tone across the seam. Budget actual performance and a clean ending. 项目规划语速约 {{ speech_rate }} {{ speech_unit }}/秒，不能当作实际发声速度。 Give each shot one visual setup and choose its useful still state. Registered cast: {{ partial("shared/asset_name_candidates", names=character_names) }}.
- 在 `coverage` 登记支撑本集因果的关键原文事实，注明原文行号、是否必须表达、实际承载它的全局镜号及可见或可听证据。只登记影响观众理解的事实。
- 输出前像观众一样顺看整集，检验画面与声音能否让人看懂谁在做什么、为什么改变行动、地点怎样相连。发生异变、尝试失败、实际受阻时，拍到足以改变人物决定的结果和反应。原文结尾的行动后果要在场次中落到实处。可以合并重复说明，剧情关系由行为和现场声音建立；字卡依项目或原文明确要求使用。

{% if instructions %}
{{ partial("shared/additional_instructions") }}
{% endif %}
