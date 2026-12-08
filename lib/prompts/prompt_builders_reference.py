"""参考生视频 Prompt 构建器。

设计原则与 prompt_builders_script.py 一致：
- 不重复 schema 已声明的枚举（type 等）；让 response_schema 直接约束。
- 多选枚举字段不在 prompt 里写"如何选"判据；让模型按画面内容自行决定。
- 字段说明给指导和示例，不堆"必须 / 禁止"清单。
- 跨 backend 时长 / references 上限通过参数显式注入，不在文本里硬编码秒数。

两级 prompt 经内置整段模版渲染，引用语法规范是两者共用的同一个共享片段；资产外观、大纲、
档位与单元列表由本模块投影为槽位值。
"""

from __future__ import annotations

from lib.infra.text_metrics import reading_unit_noun
from lib.prompts.prompt_builders_script import outline_slot, overview_slot, project_asset_appearances
from lib.prompts.prompt_rules.asset_appearance import asset_reference_names
from lib.prompts.prompt_templates.builtin import builtin_templates
from lib.script.reference_video.draft_validation import (
    dialogue_spoken_seconds,
    normative_lines,
    render_source_anchor_lines,
)
from lib.script.script_models import get_generated_assets
from lib.speech.speech_rate import speech_rate_units_per_second


def build_episode_direction_prompt(
    *,
    novel_text: str,
    project_overview: dict,
    episode_outline: dict | None,
    characters: dict,
    style: str,
    aspect_ratio: str,
    target_language: str,
    instructions: str | None,
    scenes: dict | None = None,
    props: dict | None = None,
    source_kind: str = "novel",
    next_episode_outline: dict | None = None,
    episode_target_duration: int | None = None,
    source_language: str | None = None,
    speech_rate_override: float | None = None,
) -> str:
    return builtin_templates.render(
        "text/reference_video_episode_direction",
        novel_text=render_source_anchor_lines(novel_text),
        project_overview=overview_slot(project_overview),
        episode_outline=outline_slot(episode_outline),
        character_names=asset_reference_names("character", characters),
        assets=project_asset_appearances(characters, scenes, props),
        is_screenplay=source_kind == "screenplay",
        next_episode_outline=outline_slot(next_episode_outline),
        style=style,
        aspect_ratio=aspect_ratio,
        target_language=target_language,
        instructions=instructions,
        episode_target_duration=episode_target_duration,
        speech_rate=f"{speech_rate_units_per_second(source_language, speech_rate_override):g}",
        speech_unit=reading_unit_noun(source_language or "zh"),
    )


def render_episode_direction(
    direction: dict,
    *,
    include_shots: bool = True,
    source_language: str | None = None,
    speech_rate_override: float | None = None,
) -> str:
    count = sum(len(scene["shots"]) for scene in direction["scenes"])
    lines = [f"全剧镜头范围 D1–D{count}，共 {count} 镜", direction["arc"]]
    number = 0
    for scene in direction["scenes"]:
        end = number + len(scene["shots"])
        lines.append(f"\n## {scene['title']}（D{number + 1}–D{end}）\n{scene['staging']}")
        if include_shots:
            for index, shot in enumerate(scene["shots"], start=number + 1):
                speech = normative_lines(shot)
                estimate = ""
                if speech:
                    modes = dict.fromkeys(
                        {
                            "dialogue": "现场台词",
                            "native_inner_monologue": "原生心声",
                            "inner_monologue": "后期心声",
                            "voiceover": "后期画外音",
                        }[delivery]
                        for delivery, _, _ in speech
                    )
                    seconds = dialogue_spoken_seconds(shot, source_language, speech_rate_override)
                    estimate = f"（发声：{'、'.join(modes)}，按项目语速估算 {seconds:.1f} 秒，另留表演余量）"
                lines.append(f"[D{index}]{estimate} {shot}")
        number = end
    return "\n".join(lines)


def _candidate_names(characters: dict | None, scenes: dict | None, props: dict | None) -> dict:
    return {
        "character_names": asset_reference_names("character", characters),
        "scene_names": asset_reference_names("scene", scenes),
        "prop_names": asset_reference_names("prop", props),
    }


def _join_durations(durations: list[int]) -> str:
    return ", ".join(str(d) for d in durations)


def build_reference_units_split_prompt(
    *,
    novel_text: str,
    project_overview: dict,
    characters: dict,
    scenes: dict,
    props: dict,
    supported_durations: list[int],
    reference_supported_durations: list[int] | None = None,
    text_supported_durations: list[int] | None = None,
    max_duration: int,
    max_reference_images: int | None,
    storyboard_reference_limit: int | None = None,
    max_prompt_chars: int | None = None,
    reference_max_speakers: int | None = None,
    text_max_speakers: int | None = None,
    reference_audio_budget: str | None = None,
    default_duration: int | None,
    episode: int,
    source_kind: str = "novel",
    target_language: str = "中文",
    source_language: str | None = None,
    speech_rate_override: float | None = None,
    episode_target_duration: int | None = None,
    episode_outline: dict | None = None,
    next_episode_outline: dict | None = None,
    instructions: str | None = None,
    director_plan: str | None = None,
) -> str:
    """Step-1 video_unit 拆分 prompt：源文 → 扁平 unit 表（时长 + 原文锚 + 引用语法正文）。

    由 ``generate_script_plan`` 的参考生视频变体消费。script_plan 定的是**结构与内容契约**——
    unit 边界、时长（即计费单位）、台词落位、核心资产指认；提示词编写（景别 / 构图 / 运镜）
    留给 prompt_authoring。产出受 response_schema（``build_reference_units_script_plan_model``，unit 时长
    枚举硬约束）约束；unit_id / utterances 全部机器派生，不进 LLM 输出。

    Args:
        supported_durations: unit 允许的时长取值集合（秒），即两种引用状态下档位的并集，
            与 response_schema 的枚举同集合。
        reference_supported_durations: 带 ``@`` 引用的 unit 适用的档位。
        text_supported_durations: 不带 ``@`` 引用的 unit 适用的档位。两套档位相同（或任一为
            None）时不写入该联动约束——多数型号不声明「参考图↔时长」，多写一条无效约束只挤占
            注意力；两套不同时**两套都写**，不假定谁包含谁。
        max_duration: 单次视频生成的时长上限（秒），即档位最大值。
        max_reference_images: 单 unit 参考图上限；None 时不写入硬性数量约束。
        reference_max_speakers / text_max_speakers: 带 / 不带可用参考图的 unit 说话人数上限；
            参考音频会随请求挂出时才有，None 时不约束。两桶相同时合写，不同时只写受约束的桶。
        default_duration: 用户项目偏好的默认秒数；须为 supported_durations 成员或 None。
        source_kind: 本集源文件类型；``"screenplay"`` 走提取分支（照用场次、台词逐字照搬），
            其余取值一律按 ``"novel"`` 渲染。
        source_language: 项目源文语言码（zh / en / vi / ru 或 None），供台词口播时长下界取语速。
        speech_rate_override: 项目级语速覆盖（阅读单位 / 秒，由调用方经
            ``project_speech_rate_override`` 解析）；None 即无覆盖、回退语言默认。
        episode_target_duration: 项目级「单集目标时长」偏好（秒，由调用方经
            ``project_episode_target_duration`` 解析）。设了目标时打包效率按该目标组织，
            未设（None）时按单次生成上限组织，与不设该项的项目行为一致。
        episode_outline / next_episode_outline: 分集账本大纲（``episode_outline_context``
            的返回值），用于约束本集内容边界；为 None 时不插入该段。
        instructions: 附加指令正文；空 / None 时不渲染该分节。
        director_plan: 整板路线先产出的跨场镜头序列；仅在执行分组时注入。
    """
    normalized_durations = sorted({int(d) for d in supported_durations})
    if not normalized_durations:
        raise ValueError("supported_durations 不能为空：必须提供模型支持的秒数集合")
    if default_duration is not None and int(default_duration) not in normalized_durations:
        raise ValueError(f"default_duration={default_duration} 不在 supported_durations={normalized_durations} 内")
    normalized_reference_durations = sorted({int(d) for d in reference_supported_durations or []})
    normalized_text_durations = sorted({int(d) for d in text_supported_durations or []})
    for name, tier in (
        ("reference_supported_durations", normalized_reference_durations),
        ("text_supported_durations", normalized_text_durations),
    ):
        if not set(tier) <= set(normalized_durations):
            raise ValueError(f"{name}={tier} 不是 supported_durations={normalized_durations} 的子集")

    duration_tiers = None
    if (
        normalized_reference_durations
        and normalized_text_durations
        and normalized_reference_durations != normalized_text_durations
    ):
        in_reference = default_duration is not None and int(default_duration) in normalized_reference_durations
        in_text = default_duration is not None and int(default_duration) in normalized_text_durations
        duration_tiers = {
            "with_references": _join_durations(normalized_reference_durations),
            "without_references": _join_durations(normalized_text_durations),
            "default_with_references_only": in_reference and not in_text,
            "default_without_references_only": in_text and not in_reference,
        }
    source_language = source_language if isinstance(source_language, str) else None
    speech_rate = speech_rate_units_per_second(source_language, speech_rate_override)

    return builtin_templates.render(
        "text/reference_video_script_plan",
        source_kind="screenplay" if source_kind == "screenplay" else "novel",
        target_language=target_language,
        project_overview=overview_slot(project_overview),
        assets=project_asset_appearances(characters, scenes, props),
        **_candidate_names(characters, scenes, props),
        novel_text=render_source_anchor_lines(novel_text) if director_plan else novel_text,
        episode_outline=outline_slot(episode_outline),
        next_episode_outline=outline_slot(next_episode_outline),
        episode=episode,
        durations=_join_durations(normalized_durations),
        duration_tiers=duration_tiers,
        default_duration=default_duration,
        speech_rate=f"{speech_rate:g}",
        speech_unit=reading_unit_noun(source_language),
        max_duration=max_duration,
        max_reference_images=str(max_reference_images) if max_reference_images is not None else None,
        storyboard_reference_limit=storyboard_reference_limit,
        max_prompt_chars=max_prompt_chars,
        max_speakers=reference_max_speakers if reference_max_speakers == text_max_speakers else None,
        reference_max_speakers=reference_max_speakers if reference_max_speakers != text_max_speakers else None,
        text_max_speakers=text_max_speakers if reference_max_speakers != text_max_speakers else None,
        reference_audio_budget=reference_audio_budget,
        episode_target_duration=episode_target_duration,
        instructions=instructions,
        director_plan=director_plan,
    )


def render_reference_units_for_prompt_authoring(units: list[dict], *, episode_units: list[dict] | None = None) -> str:
    """按正式单元 ID 渲染本轮待编写的正文。"""
    blocks: list[str] = []
    targets = {unit["unit_id"] for unit in units}
    positions: dict[str, tuple[int, int]] = {}
    elapsed = 0
    for index, unit in enumerate(episode_units or []):
        positions[unit["unit_id"]] = index, elapsed
        elapsed += int(unit.get("duration_seconds") or 0)
    for unit in units:
        duration = int(unit.get("duration_seconds") or 0)
        body = str(unit.get("text") or "")
        uid = unit["unit_id"]
        block = f"#### unit {uid}（时长 {duration}s）\n{body}"
        if episode_units is not None:
            index, start = positions[uid]
            block += f"\n\n整集规划时间：{start}s–{start + duration}s（供核稿，送模镜头仍从 0 起算）"
            if source_text := unit.get("source_text"):
                block += f"\n\n原文校对片段（只读，不输出）：\n{source_text}"
            board = "已绑定" if get_generated_assets(unit).get("storyboard_image") else "待绑定"
            block += f"\n\n整张故事板：{board}，画格按本段镜号对应"
            for adjacent, side in ((index - 1, "前段末态"), (index + 1, "后段开场")):
                if not 0 <= adjacent < len(episode_units):
                    continue
                neighbor = episode_units[adjacent]
                if neighbor["unit_id"] in targets:
                    continue
                text = str(neighbor.get("text") or "")
                block += f"\n\n只读衔接参考（{side} {neighbor['unit_id']}，不输出）：\n{text}"
        blocks.append(block)
    return "\n\n".join(blocks)


def build_reference_video_prompt(
    *,
    project_overview: dict,
    style: str,
    style_description: str,
    characters: dict,
    scenes: dict,
    props: dict,
    script_plan_units: list[dict],
    max_refs: int | None,
    episode: int,
    aspect_ratio: str = "9:16",
    target_language: str = "中文",
    instructions: str | None = None,
    episode_units: list[dict] | None = None,
    max_prompt_chars: int | None = None,
    director_context: str | None = None,
) -> str:
    """构建参考生视频 prompt_authoring（提示词编写）的 LLM Prompt。

    prompt_authoring 只做一件事：把 script_plan 每个 unit 的正文按同一份书写语法扩写出视觉层，**保结构**——
    unit 数与顺序不变、台词逐字不变；时长不进输出（script_plan 定稿、机械沿用）。

    Args:
        project_overview: 项目概述（synopsis, genre, theme, world_setting）。
        style / style_description: 视觉风格标签与描述。
        characters / scenes / props: 三类已注册资产字典（用于候选列表）。
        script_plan_units: 结构化 script_plan units（``script_plan_reference_units.json`` 经校验后的 dict 列表），
            由 ``render_reference_units_for_prompt_authoring`` 机械渲染进 prompt。
        max_refs: 当前视频模型支持的最大参考图数；为 None 时不写入硬性数量约束。
        instructions: 附加指令正文；空 / None 时不渲染该分节。
    """
    return builtin_templates.render(
        "text/reference_video_prompt_authoring",
        target_language=target_language,
        project_overview=overview_slot(project_overview),
        style=style,
        style_description=style_description,
        aspect_ratio=aspect_ratio,
        assets=project_asset_appearances(characters, scenes, props),
        **_candidate_names(characters, scenes, props),
        units_content=render_reference_units_for_prompt_authoring(script_plan_units, episode_units=episode_units),
        segment_storyboards=episode_units is not None,
        episode=episode,
        max_refs=str(max_refs) if max_refs is not None else None,
        max_prompt_chars=max_prompt_chars,
        director_context=director_context,
        instructions=instructions,
    )
