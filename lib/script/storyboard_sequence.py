"""
Helpers for storyboard sequence ordering and dependency planning.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import ceil, isqrt
from pathlib import Path
from typing import Any

from lib.infra.content_digest import canonical_json_digest
from lib.infra.path_safety import safe_join, try_safe_join
from lib.material.work_files import material_file_present
from lib.project.asset_types import ALIASES_FIELD
from lib.project.resource_paths import END_FRAME_RESOURCE_TYPE, resource_relative_path
from lib.references.reference_catalog import ReferenceCatalog, build_reference_catalog
from lib.script.script_editor import resolve_items
from lib.script.script_models import get_generated_assets
from lib.script.script_skeleton import SKELETONS


@dataclass(frozen=True)
class StoryboardTaskPlan:
    resource_id: str
    script_file: str | None
    dependency_resource_id: str | None
    dependency_group: str
    dependency_index: int


class StoryboardImageUnavailable(ValueError):
    """The storyboard required for video input is unavailable."""


class StoryboardImageBindingRequired(StoryboardImageUnavailable):
    """A manifest-active project cannot infer a formal storyboard by filename."""


class EndFrameImageUnavailable(ValueError):
    """The optional end-frame binding is invalid or its snapshot is unavailable."""


def segment_storyboards_enabled(project: Mapping[str, Any]) -> bool:
    return project.get("generation_mode") == "reference_video" and project.get("grid_storyboard") is True


def segment_prompt_limit(provider_limit: object) -> int:
    return min(provider_limit, 7000) if type(provider_limit) is int else 7000


def segment_storyboard_plan_text(item: Mapping[str, Any]) -> str:
    text = str(item.get("text") or "")
    plan = item.get("storyboard_plan")
    if (
        isinstance(plan, dict)
        and isinstance(original := plan.get("text"), str)
        and original.strip()
        and plan.get("authored_text_digest") == canonical_json_digest(text)
    ):
        return original
    return text


_SEGMENT_SHOT_LINE = re.compile(r"(^[ \t]*\[Shot [1-9][0-9]*\][^\n]*)", re.MULTILINE)
_DIRECTOR_SHOT_ID = re.compile(r"\[D([1-9][0-9]{0,8})\]")


def segment_storyboard_shot_count(text: str) -> int:
    return max(1, len(_SEGMENT_SHOT_LINE.findall(text)))


def segment_storyboard_scene_indices(script: Mapping[str, Any], items: Sequence[Any]) -> list[int | None]:
    """Map whole units to director scenes only when the complete shot order is present."""
    direction = script.get("direction")
    scenes = direction.get("scenes") if isinstance(direction, Mapping) else None
    unknown: list[int | None] = [None] * len(items)
    if not isinstance(scenes, list) or not all(isinstance(item, Mapping) for item in items):
        return unknown
    sequence: list[int] = []
    for index, scene in enumerate(scenes):
        shots = scene.get("shots") if isinstance(scene, Mapping) else None
        if not isinstance(shots, list) or not shots:
            return unknown
        sequence.extend([index] * len(shots))
    headings = [_SEGMENT_SHOT_LINE.findall(segment_storyboard_plan_text(item)) for item in items]
    tagged = [[int(match[1]) for line in unit if (match := _DIRECTOR_SHOT_ID.search(line))] for unit in headings]
    result: list[int | None] = []
    if any(tagged):
        for unit, ids in zip(headings, tagged, strict=True):
            valid = bool(ids) and len(ids) == len(unit) and ids == sorted(set(ids))
            if valid and ids[-1] <= len(sequence) and sequence[ids[0] - 1] == sequence[ids[-1] - 1]:
                result.append(sequence[ids[0] - 1])
            else:
                result.append(None)
        return result
    counts = [len(unit) for unit in headings]
    if 0 in counts or sum(counts) != len(sequence):
        return unknown
    offset = 0
    for count in counts:
        end = offset + count - 1
        result.append(sequence[offset] if sequence[offset] == sequence[end] else None)
        offset += count
    return result


def segment_storyboard_grid(shots: int, *, shot_aspect_ratio: str) -> tuple[int, int]:
    if shots == 3 and shot_aspect_ratio == "9:16":
        return 3, 1
    columns = isqrt(shots - 1) + 1
    return columns, ceil(shots / columns)


def segment_storyboard_locations(
    item: Mapping[str, Any],
    project: Mapping[str, Any],
    *,
    shot_index: int | None = None,
    catalog: ReferenceCatalog | None = None,
) -> set[str]:
    from lib.script.reference_video.text_parser import derive_references_from_text

    text = segment_storyboard_plan_text(item)
    if catalog is None:
        catalog = build_reference_catalog(project)
    panels = segment_storyboard_frame_text(text, catalog=catalog)
    shots = _SEGMENT_SHOT_LINE.split(panels)[2::2]
    if shots:
        panels = shots[shot_index] if shot_index is not None else "\n".join(shots)
    refs, _ = derive_references_from_text(panels, dict(project), catalog=catalog)
    return {ref.name for ref in refs if ref.type == "scene"}


def same_segment_storyboard_location(
    previous: Mapping[str, Any],
    current: Mapping[str, Any],
    project: Mapping[str, Any],
    *,
    catalog: ReferenceCatalog | None = None,
) -> bool:
    """A narrative scene can cut away to a different physical set."""
    if catalog is None:
        catalog = build_reference_catalog(project)
    outgoing = segment_storyboard_locations(previous, project, shot_index=-1, catalog=catalog)
    incoming = segment_storyboard_locations(current, project, shot_index=0, catalog=catalog)
    return not outgoing or not incoming or bool(outgoing & incoming)


STORYBOARD_FRAME_LINE = re.compile(r"(?m)^[ \t]*故事板定格[:：][ \t]*(\S[^\r\n]*(?:\n[ \t]{2,}\S[^\r\n]*)*)")
STORYBOARD_CAMERA_LINE = re.compile(
    r"(?m)(?:^[ \t]*|(?<=[。；｜])[ \t]*)(?:摄影[:：]|\[Composite camera move\])[ \t]*"
    r"([^\r\n]+?)(?=[。；｜][ \t]*(?:动作(?:与表演)?|(?:可见)?表演|声音|末态(?:与切点)?)[:：]|[\r\n]|\Z)"
)
_V3_BOARD_VISUAL_LINE = re.compile(
    r"(?m)^[ \t]*(?:本镜参考[:：]|\[Composite camera move\]|\[Action and performance\])[^\r\n]+"
)


def segment_storyboard_frame_text(text: str, *, catalog: ReferenceCatalog | None = None) -> str:
    """Project planned panels without feeding competing motion prose back to the image model."""
    from lib.script.reference_video.text_parser import extract_mentions, render_mentions

    blocks = _SEGMENT_SHOT_LINE.split(text)
    if not any(STORYBOARD_FRAME_LINE.search(body) for body in blocks[2::2]):
        if re.search(r"(?m)^SHOT EXECUTION\s*$", blocks[0]):
            panels = [
                "\n".join((shot.split("]", 1)[0].strip() + "]", *map(str.strip, _V3_BOARD_VISUAL_LINE.findall(body))))
                for shot, body in zip(blocks[1::2], blocks[2::2], strict=True)
            ]
            if panels and all("\n" in panel for panel in panels):
                return "\n\n".join(panels)
        return text
    frames = []
    for shot, body in zip(blocks[1::2], blocks[2::2], strict=True):
        if frame := STORYBOARD_FRAME_LINE.search(body):
            heading = shot.split("]", 1)[0].strip() + "]"
            references = re.search(r"(?m)^[ \t]*本镜参考[:：][^\r\n]+", body)
            lines = [heading, frame[0].strip()]
            if (camera := STORYBOARD_CAMERA_LINE.search(body)) and "\n" not in frame[1]:
                lines.append(
                    "Camera position and framing; use the still for the focal instant — "
                    + render_mentions(camera[1], str)
                )
            visible = extract_mentions(frame[1])
            if references:
                if not visible:
                    lines.append(references[0].strip())
                elif catalog:

                    def locations(names: Iterable[str]) -> set[str]:
                        return {
                            entry.name
                            for name in names
                            if (entry := catalog.resolve(name)) and entry.asset_type == "scene"
                        }

                    declared = extract_mentions(references[0])
                    planned = locations(declared)
                    if len(planned) == 1 and not locations(visible):
                        lines.append(f"Set reference: @[{next(iter(planned))}]")
                    still = render_mentions(frame[1], lambda _: "").casefold()
                    for name in dict.fromkeys(declared):
                        prop = catalog.resolve(name)
                        if prop is None or prop.asset_type != "prop" or name in visible:
                            continue
                        aliases = prop.asset.get(ALIASES_FIELD) if isinstance(prop.asset, Mapping) else None
                        names = (name, *(aliases if isinstance(aliases, list) else []))
                        if any(
                            re.search(r"(?<![a-z0-9])" + re.escape(alias.casefold()) + r"(?![a-z0-9])", still)
                            for alias in names
                            if isinstance(alias, str) and alias.strip()
                        ):
                            lines.append(f"Prop reference for the described still only: @[{name}]")
            frames.append("\n".join(lines))
        else:
            frames.append(shot.strip() + "\n" + body.strip())
    return "\n\n".join(frames)


def get_storyboard_items(
    script: dict, *, include_reference: bool = False
) -> tuple[list[Any], str, str | None, str, str]:
    """返回 旁白/解说、剧情演绎与广告/短片剧本的分镜列表 + 各引用字段名。

    ``video_units`` 骨架没有 storyboard 一说（视频按 unit 直出，见
    ``server/media_tools/videos.py`` 的参考生视频分支），这里硬返回空列表是
    「该骨架下不存在 storyboard 任务」的明示，调用方据此跳过。判别只看剧本实际骨架、不看项目
    生成模式：本函数是查看 / 编辑 / 生成共用的结构访问器，对存量失配剧本也要如实回答；生成分派按
    项目生成模式在各生成入口做，失配由 ``lib.script.script_skeleton.ensure_route_skeleton`` 显式拒绝。
    该分支的 ``char_field`` 取 ``SKELETONS`` 声明的缺位（``None``）——``video_units`` 无逐条
    角色名单（角色以 ``references`` 条目形态存在），不返回假字段名让调用方 ``get()`` 静默取空。

    分镜族骨架委托给 ``lib.script.script_editor.resolve_items``——与写盘咽喉
    / 编辑核心 / 元数据重算共用同一判别（``narration→segments``、``drama→scenes``、
    以及 narration 数据落 scenes 键的历史兼容）。``char_field`` 改查 ``SKELETONS`` 单一
    真相源（``.get(kind, ...)`` 静默兜底删除），第五种骨架出现时未登记即随查表报错。
    ``segments`` / ``scenes`` 键存在但值非 list（如 ``null``）时 ``resolve_items`` 抛
    ``ScriptEditError``——读取侧的调用方（``cost_estimation`` / 路由 / enqueue 工具）应让
    异常上冒，避免脏数据被静默吞成 ``TypeError: 'NoneType' is not iterable``。
    """
    items, id_field, kind = resolve_items(script)
    char_field = SKELETONS[kind].chars_field
    if kind == "video_units" and not include_reference:
        return ([], id_field, char_field, "scenes", "props")
    return (items, id_field, char_field, "scenes", "props")


def find_storyboard_item(
    items: Sequence[Any],
    id_field: str,
    resource_id: str,
) -> tuple[Any, int] | None:
    for index, item in enumerate(items):
        if isinstance(item, dict) and str(item.get(id_field)) == str(resource_id):
            return item, index
    return None


def resolve_storyboard_image_ref(project_path: Path, storyboard_rel: object) -> Path | None:
    """校验 ``generated_assets.storyboard_image`` 字段值，返回解析后落在 ``storyboards/``
    内的绝对路径；字段未设置（``None``/``""``）返回 ``None``，由调用方按各自默认路径回退。

    该字段来自磁盘上的 project.json / 剧本 JSON，不可信任（归档导入、外部编辑、脏数据都能
    落值）：绝对路径 / ``..`` 会把项目外任意文件当作分镜图使用，须先做类型检查、显式拒绝
    绝对路径（含 Windows 无盘符根路径），再用 ``try_safe_join`` 解析并确认结果落在
    ``storyboards/`` 目录内。旧宫格项目 ``storyboard_image`` 指向非 canonical 文件名
    （``scene_{id}_first.png``）仍需正常解析，故只做目录归属校验，不与 canonical 路径逐一
    比对（这点与 ``end_frame_image`` 不同）。

    Raises:
        ValueError: 字段值非字符串、是绝对路径、越界、或解析结果不在 ``storyboards/`` 内。
    """
    if storyboard_rel in (None, ""):
        return None
    if not isinstance(storyboard_rel, str):
        raise ValueError(f"invalid storyboard image path: {storyboard_rel!r}")
    # `os.path.join` 遇到绝对路径会丢弃 base，若该绝对路径恰好落在项目 storyboards/ 内仍会
    # 通过越界检查，须在解析前显式挡掉。Windows 原生运行时无盘符的「根路径」（如 `\Users\...`）
    # 对 `Path.is_absolute()` 不算绝对，但 os.path.join 遇到它同样会丢弃 base（仅保留 base 的
    # 盘符），需按正斜杠归一化后再查是否以根分隔符开头。
    if Path(storyboard_rel).is_absolute() or storyboard_rel.replace("\\", "/").startswith("/"):
        raise ValueError(f"invalid storyboard image path: {storyboard_rel!r}")
    storyboards_root = safe_join(project_path, "storyboards", allow_base=True)
    storyboard_file = try_safe_join(project_path, storyboard_rel)
    if storyboard_file is None:
        raise ValueError(f"invalid storyboard image path: {storyboard_rel!r}")
    try:
        storyboard_file.relative_to(storyboards_root)
    except ValueError:
        raise ValueError(f"storyboard image path must stay under storyboards/: {storyboard_rel!r}") from None
    return storyboard_file


def resolve_storyboard_video_inputs(
    *,
    project_path: Path,
    resource_id: str,
    item: dict[str, object],
) -> tuple[Path, Path | None]:
    """Resolve the exact current storyboard and optional canonical end frame.

    The recorded binding is the only evidence of which image belongs to this
    resource; a resource without one is refused rather than matched against a
    same-named file that nothing claims.
    """

    storyboard_file = resolve_storyboard_video_image(project_path=project_path, resource_id=resource_id, item=item)
    return storyboard_file, resolve_end_frame_snapshot(project_path=project_path, resource_id=resource_id, item=item)


def resolve_storyboard_video_image(*, project_path: Path, resource_id: str, item: dict[str, object]) -> Path:
    """The storyboard bound to ``item``; raises :class:`StoryboardImageUnavailable` when it is unbound or missing."""

    storyboard_rel = get_generated_assets(item).get("storyboard_image")
    storyboard_file = resolve_storyboard_image_ref(project_path, storyboard_rel)
    if storyboard_file is None:
        raise StoryboardImageBindingRequired(f"storyboard binding missing: {resource_id}")
    if not material_file_present(storyboard_file):
        raise StoryboardImageUnavailable(f"storyboard not found: {storyboard_file.name}")
    return storyboard_file


def resolve_end_frame_snapshot(*, project_path: Path, resource_id: str, item: dict[str, object]) -> Path | None:
    """The canonical end-frame snapshot ``item`` names, or ``None`` when it names none.

    Raises :class:`EndFrameImageUnavailable` when the named snapshot is off its canonical path or missing.
    """

    end_frame_rel = item.get("end_frame_image")
    if end_frame_rel in (None, ""):
        return None
    if not isinstance(end_frame_rel, str):
        raise EndFrameImageUnavailable(f"invalid end frame snapshot path: {end_frame_rel!r}")
    normalized = end_frame_rel.strip().replace("\\", "/")
    candidate = normalized if "/" in normalized else f"{END_FRAME_RESOURCE_TYPE}/{normalized}"
    expected_rel = resource_relative_path(END_FRAME_RESOURCE_TYPE, resource_id)
    end_frame_file = try_safe_join(project_path, candidate)
    expected_file = safe_join(project_path, expected_rel)
    canonical_path_tampered = False
    current = project_path
    for component in Path(expected_rel).parts:
        current = current / component
        if current.is_symlink() or current.is_junction():
            canonical_path_tampered = True
            break
    if end_frame_file is None or end_frame_file != expected_file or canonical_path_tampered:
        raise EndFrameImageUnavailable(f"invalid end frame snapshot path: {end_frame_rel!r}")
    if not material_file_present(end_frame_file):
        raise EndFrameImageUnavailable(f"end frame snapshot not found: {end_frame_file.name}")
    return end_frame_file


def resolve_previous_storyboard_path(
    project_path: Path,
    items: Sequence[Any],
    id_field: str,
    resource_id: str,
) -> Path | None:
    resolved = find_storyboard_item(items, id_field, resource_id)
    if resolved is None:
        raise KeyError(f"scene/segment not found: {resource_id}")

    target_item, index = resolved
    if index == 0 or bool(target_item.get("segment_break")):
        return None

    previous_item = items[index - 1]
    if not isinstance(previous_item, dict):
        return None
    previous_id = str(previous_item.get(id_field) or "").strip()
    if not previous_id:
        return None

    previous_rel = get_generated_assets(previous_item).get("storyboard_image")
    if previous_rel in (None, ""):
        return None
    previous_path = resolve_storyboard_image_ref(project_path, previous_rel)
    return previous_path if previous_path is not None and previous_path.is_file() else None


def group_scenes_by_segment_break(items: list[dict], id_field: str) -> list[list[dict]]:
    """Groups consecutive scene dicts, breaking at segment_break=True.

    Args:
        items: List of scene/segment dicts.
        id_field: Key in each dict for the item ID (unused but kept for API consistency).

    Returns:
        List of groups, each a list of consecutive scene dicts.
    """
    groups: list[list[dict]] = []
    current: list[dict] = []
    for item in items:
        if item.get("segment_break", False) and current:
            groups.append(current)
            current = []
        current.append(item)
    if current:
        groups.append(current)
    return groups


def build_storyboard_dependency_plan(
    items: Sequence[dict],
    id_field: str,
    selected_ids: Iterable[str],
    script_file: str | None,
) -> list[StoryboardTaskPlan]:
    selected_set = {str(item_id) for item_id in selected_ids}
    if not selected_set:
        return []

    plans: list[StoryboardTaskPlan] = []
    group_counter = 0
    current_group = ""
    current_group_index = 0

    for index, item in enumerate(items):
        resource_id = str(item.get(id_field) or "").strip()
        if not resource_id or resource_id not in selected_set:
            continue

        previous_resource_id: str | None = None
        if index > 0:
            previous_resource_id = str(items[index - 1].get(id_field) or "").strip() or None

        starts_new_group = (
            bool(item.get("segment_break")) or not previous_resource_id or previous_resource_id not in selected_set
        )

        if starts_new_group:
            group_counter += 1
            current_group = f"{script_file or 'storyboard'}:group:{group_counter}"
            current_group_index = 0
            dependency_resource_id = None
        else:
            current_group_index += 1
            dependency_resource_id = previous_resource_id

        plans.append(
            StoryboardTaskPlan(
                resource_id=resource_id,
                script_file=script_file,
                dependency_resource_id=dependency_resource_id,
                dependency_group=current_group,
                dependency_index=current_group_index,
            )
        )

    return plans
