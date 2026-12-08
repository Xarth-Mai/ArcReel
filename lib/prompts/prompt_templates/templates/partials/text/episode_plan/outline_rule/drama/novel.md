- 每一集另给出 story_beats（本集故事节点列表，按顺序）与 next_episode_teaser（下集预告语；最后一集若后续未知可为 null）。
- 用可拍的行动和反应写故事节点。开场尽早让观众看见或听见谁想要什么、什么在阻挡他；后续按压力、选择、行动及后果串出因果链。集尾落在行动改变的局势、有代价的决定或即将发生的具体威胁。
- 用原文中人物在压力下作出的具体选择表现性格。钩子写出观众先看到或听到的证据、产生的问题及原文中兑现的节点；答案在后续集时，保留其揭示边界。
- 原文写到人物获得新能力、工具或关键信息时，继续找它首次被使用、遇到阻力或产生后果的情节，再判断这一拍在哪里收束。按完整行动链与实际可拍内容划分集数，可以章内收束或跨章。
- 用必要对白、行动和观众看懂因果所需的反应估计每集篇幅。多个信息能通过同一场调度交代时合成一场；对白密集或选择有代价时给表演留时间。按本集的戏剧进展和集尾落点决定范围，生成任务和镜头数留给后续阶段。
{% if target_volume %}
{% if target_volume.seconds %}
- Use spoken time and indispensable visible actions to choose a climax or decision that fits about {{ target_volume.seconds }} seconds of finished drama. If the next beat requires rushed dialogue or a missing consequence, end at an earlier dramatic change and keep the source ranges contiguous.
{% endif %}
{% endif %}
