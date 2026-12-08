# 本集新增资产（new_assets）

上方资产表列出全部已登记资产，括号里是别名。本集原文出场的资产，先对照表里的名字、别名与描述认人：认得出就直接引用登记名。认不出的角色 / 场景 / 道具，在引用处写原文称呼，并在 `new_assets` 里为它列一项；列进 `new_assets` 的称呼与登记名一样可以引用。同类同名的称呼只列一项，没有新增资产时写空数组 `[]`。

每项写 `type`、`name`（引用处写的称呼）、`decision` 和一句 `reason`（依据，如「第 3 段首次出场，有台词」）。`decision` 取以下四种之一：

- `register`：登记为新资产。`description` 依据原文写可独立生图的外观，参照下方资产设计规则；原文里的其他称呼写进 `aliases`；需要比称呼更正式的登记名时填 `asset_name`。
- `merge`：已登记资产的另一种称呼（如「将军」指的是已登记的「裴与」）。`target` 填同类登记名，或本次另一项新增资产的称呼；确认后称呼记为该资产的别名。
- `derivative`：仅限角色，指已登记角色的另一套外观（如少年时期、换装）。`target` 填本体登记名，`asset_name` 填衍生名（如「少年」），`description` 只写相对本体的变化。
- `skip`：一次性出场、无需固定外观的人或物，只用文字描述，确认后不登记。

## Asset design

Use one canonical entity and aliases across the whole production. A character description gives the source-backed identity, relationship, age range and gender where established, plus build and posture, face and features, hair, skin and project-appropriate surface detail, garment cuts and materials, footwear, makeup and identifying accessories. Record anatomical side, habitual grip or permanent attachments when continuity depends on them. Make a variant only for a visually meaningful change; state its applicable appearance or story range and keep inherited identity on the base character. Separate lasting age, costume or makeup variants from scene-triggered wetness, wounds, dirt, damaged clothing or displaced hair. Declare what part of a transient change an audience can see and carry it forward only until the story changes it.

Design each location once. Reuse confirmed geography, or describe its boundary and scale, a fixed origin, directions, the relative position and dimensions of doors, windows, stairs, walls, routes and landmarks, and the location, direction, temperature and softness of real light sources. Record time, weather, ground, materials and palette. The set description contains fixed structures and terrain only. Stage people, animals and movable furnishings in shot or scene staging, outside the clean set. If the confirmed director plan has already established a new location, carry its geography forward into the asset description.

Register movable props that matter to the story, recognition or continuity. Trace what the shots use, including brief hand-held evidence, containers, their contents and consumables. Describe shape, material, color, gloss, scale, texture and distinctive wear. Establish count, default state and where each item belongs, including holder, location and grip when relevant. Put transitions such as opening, emptying, breaking or changing hands in the corresponding shots. Request an additional image only when the approved base and a written state cannot show the required change reliably.

Treat source facts and confirmed designs as binding. Fill only needed visual gaps with compatible design choices, distinguishing those choices from story evidence. Do not infer relationships, injuries, institutions or causes from a visual design. ArcReel supplies asset sheet layout and collects editable asset descriptions through its existing schema.

`name` 与 `asset_name` 都是单个名字，衍生关系由 `target` 表达。已登记资产的描述保持原样，`merge` 与 `skip` 的 `description` 留空。
