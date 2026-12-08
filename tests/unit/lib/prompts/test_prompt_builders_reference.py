"""reference_video prompt builder 单元测试。"""

import pytest

from lib.project.project_manager import ProjectManager
from lib.prompts.prompt_builders_reference import (
    build_episode_direction_prompt,
    build_reference_units_split_prompt,
    build_reference_video_prompt,
    render_reference_units_for_prompt_authoring,
)
from lib.script.production_context import ContextBuilder
from lib.script.script_plan_validation import EpisodePlanSource

_SCENE_REFERENCE_RULE = "同一地点的连续单元**逐条重复引用**同一个场景资产，不能只在第一个单元写一次。"


def test_next_episode_reads_previous_planned_handoff_without_replacing_its_source(tmp_path):
    manager = ProjectManager(tmp_path / "projects")
    path = manager.create_project("demo")
    manager.create_project_metadata("demo", "Demo", "Animation", "drama")
    manager.save_script(
        "demo",
        {
            "title": "Opening",
            "episode": 1,
            "content_mode": "drama",
            "video_units": [
                {"unit_id": "E1U1", "duration_seconds": 4, "text": "段末交接：钥匙留在桌下，门仍锁着。"},
            ],
        },
        "episode_1.json",
        validate=False,
    )
    project = manager.load_project("demo")
    project["episodes"].append({"episode": 4, "title": "Continuation"})
    result = ContextBuilder.build(path, project, 4, {}, source=EpisodePlanSource("第二幕原文", "source/episode_4.txt"))

    assert "钥匙留在桌下，门仍锁着" in result.render()
    assert "第二幕原文" in result.render()
    assert "scripts/episode_1.json#closing_state" in result.revisions()


def test_shared_context_renders_speech_delivery_and_current_project_rate():
    context = ContextBuilder(
        EpisodePlanSource("原文", "source/episode_1.txt"),
        None,
        {
            "arc": "Arc",
            "scenes": [
                {
                    "title": "Room",
                    "staging": "Fixed",
                    "shots": [
                        "[Native inner monologue] @[甲]{一二三四五六七八九十。}",
                        "[Voice-over] @[甲]{一二三四五六七八九十。}",
                    ],
                }
            ],
        },
        1,
        {"source_language": "zh", "speech_rate_units_per_second": 4},
    )
    result = context.render()
    assert "原生心声，按项目语速估算 2.8 秒" in result
    assert "后期画外音，按项目语速估算 2.8 秒" in result


@pytest.mark.parametrize("seconds", [None, 130])
def test_episode_direction_gets_configured_timing_before_shot_design(seconds):
    prompt = build_episode_direction_prompt(
        novel_text="完整原文",
        project_overview={},
        episode_outline=None,
        next_episode_outline={"story_beats": ["Next episode's gate reveal"]},
        characters={},
        scenes={"渡口": {"description": "North stair beside the retaining wall"}},
        props={"灯": {"description": "Unlit before handoff"}},
        source_kind="screenplay",
        style="",
        aspect_ratio="9:16",
        target_language="中文",
        instructions=None,
        episode_target_duration=seconds,
        source_language="zh",
        speech_rate_override=4.5,
    )

    assert ("The target edit is about 130 seconds." in prompt) is (seconds is not None)
    assert "完整原文" in prompt
    assert "Treat the supplied screenplay as the production script" in prompt
    assert "North stair beside the retaining wall" in prompt
    assert "Unlit before handoff" in prompt
    assert "<next_episode_boundary>" in prompt
    assert "Next episode's gate reveal" in prompt
    assert "约 4.5 字/秒" in prompt
    assert "必拍事件要落实到有时长的镜头正文" in prompt
    assert "把这条证据放进出镜或入镜的表演时间" in prompt


def test_director_grouping_uses_real_performance_time_and_state_references():
    prompt = _split_prompt(
        director_plan="D1 先失重然后落地。D2 被抱起，腕上的饰物仍未摘下。",
        supported_durations=[4, 8, 12],
        max_prompt_chars=6400,
        storyboard_reference_limit=8,
        reference_audio_budget="up to 15s in total; available voice references: @[甲]=7.350s, @[乙]=7.850s.",
    )

    assert "D1 先失重然后落地。D2 被抱起，腕上的饰物仍未摘下。" in prompt
    assert "必须依次发生的动作、结果反应和读字时间相加" in prompt
    assert "单独的道具图只提供物件外形" in prompt
    assert "保留人物身份依据" in prompt
    assert "6400 character ceiling" in prompt
    assert "4160 character writing budget per unit" in prompt
    assert "at most 8 attached images" in prompt
    assert "Reserve one for the preceding board" in prompt
    assert "up to 15s in total" in prompt
    assert "@[甲]=7.350s" in prompt


def _prompt_authoring_prompt(**overrides) -> str:
    kwargs = {
        "project_overview": {"synopsis": "s", "genre": "g", "theme": "t", "world_setting": "w"},
        "style": "s",
        "style_description": "d",
        "characters": {"A": {"description": "d"}},
        "scenes": {},
        "props": {},
        "script_plan_units": [],
        "max_refs": 9,
        "episode": 1,
    }
    kwargs.update(overrides)
    return build_reference_video_prompt(**kwargs)


def _split_prompt(**overrides) -> str:
    kwargs = {
        "novel_text": "text",
        "project_overview": {},
        "characters": {},
        "scenes": {},
        "props": {},
        "supported_durations": [8],
        "max_duration": 8,
        "max_reference_images": None,
        "default_duration": None,
        "episode": 1,
    }
    kwargs.update(overrides)
    return build_reference_units_split_prompt(**kwargs)


def test_build_reference_video_prompt_contains_required_sections():
    script_plan_units = [
        {
            "unit_id": "E1U01",
            "text": "@[主角] 推门走进 @[酒馆]\n@[主角] 按住 @[长剑]",
            "duration_seconds": 8,
        }
    ]
    prompt = _prompt_authoring_prompt(
        project_overview={"synopsis": "少年入江湖", "genre": "武侠", "theme": "成长", "world_setting": "北宋江湖"},
        style="国漫",
        style_description="水墨渲染风格",
        characters={"主角": {"description": "少年剑客"}, "张三": {"description": "酒客"}},
        scenes={"酒馆": {"description": "黑木桌椅的江湖酒馆"}},
        props={"长剑": {"description": "祖传青锋"}},
        script_plan_units=script_plan_units,
    )

    assert "北宋江湖" in prompt
    assert "水墨渲染风格" in prompt
    assert "主角" in prompt
    assert "张三" in prompt
    assert "酒馆" in prompt
    assert "长剑" in prompt
    assert "@[主角] 推门走进 @[酒馆]\n@[主角] 按住 @[长剑]" in prompt
    assert "（时长 8s）" in prompt
    assert "不超过 9 个（模型上限）" in prompt


def test_build_reference_video_prompt_emphasizes_no_appearance_description():
    assert "外貌" in _prompt_authoring_prompt()


def test_build_reference_video_prompt_structures_shot_text_by_four_elements():
    """镜头描述指导按景别 / 构图 / 运镜 / 画面内容四要素组织（对抗生成过短的镜头描述）。"""
    prompt = _prompt_authoring_prompt()
    for element in ("景别", "构图", "运镜", "画面内容"):
        assert element in prompt


def test_build_reference_video_prompt_states_structure_preserving_contract():
    """prompt_authoring 的职责是提示词编写：unit 数与台词两项保结构要求必须写进 prompt。"""
    prompt = _prompt_authoring_prompt()
    assert "原样返回对应的 `unit_id`" in prompt
    assert "逐字保留" in prompt


def test_reference_authoring_requests_the_v3_sequence_for_a_confirmed_storyboard():
    confirmed = "故事板 @[E1U01 故事板] 的第 2 格对应第 2 镜。\n[Shot 2] At 00:02.500, 固定机位。"
    prompt = _prompt_authoring_prompt(
        props={"E1U01 故事板": {"description": "构图与镜序参考"}},
        script_plan_units=[{"unit_id": "E1U01", "text": confirmed, "duration_seconds": 8}],
    )

    assert confirmed in prompt
    sections = (
        "summary:",
        "retention_analysis:",
        "eyeline_lock:",
        "dialogue_lock:",
        "detailed_description:",
        "SHOT EXECUTION",
        "Total duration and ending:",
        "Negative prompt:",
        "overall_soundscape:",
        "non_diegetic_music:",
    )
    positions = [prompt.index(section) for section in sections]
    assert positions == sorted(positions)


def test_build_reference_video_prompt_omits_duration_from_output_contract():
    """时长是 script_plan 定稿、机械沿用的字段，prompt_authoring 不写——prompt 不得要求模型产出它。"""
    prompt = _prompt_authoring_prompt(script_plan_units=[{"unit_id": "E1U01", "text": "x", "duration_seconds": 8}])
    assert "duration_seconds" not in prompt


def test_build_reference_video_prompt_max_refs_none_skips_rule():
    assert "模型上限" not in _prompt_authoring_prompt(max_refs=None)


def test_reference_authoring_uses_the_configured_final_request_budget():
    prompt = _prompt_authoring_prompt(max_prompt_chars=8123)
    assert "The compiled prompt limit is 8123 characters" in prompt
    assert "Target about 5279 characters" in prompt
    assert "including headings and exact dialogue" in prompt
    assert prompt.count("500 characters") == 1
    assert "The compiled prompt limit" not in _prompt_authoring_prompt()


def test_build_reference_units_split_prompt_contains_constraints_and_candidates():
    prompt = _split_prompt(
        novel_text="李明推门走进酒馆",
        project_overview={"synopsis": "s", "genre": "g", "theme": "t", "world_setting": "w"},
        characters={"李明": {"description": "少年"}},
        scenes={"酒馆": {"description": "江湖酒馆"}},
        supported_durations=[4, 6, 8],
        max_duration=12,
        max_reference_images=3,
        default_duration=4,
        episode=2,
        target_language="中文",
    )
    assert "李明推门走进酒馆" in prompt
    assert "李明" in prompt
    assert "酒馆" in prompt
    assert "第 2 集" in prompt
    assert "4, 6, 8" in prompt
    assert "12 秒" in prompt
    assert "不超过 3 个" in prompt
    assert "默认取 4 秒" in prompt
    assert "@[名称]" in prompt
    assert "外貌" in prompt
    assert "source_text" in prompt
    assert "口播语速约" in prompt


def test_build_reference_units_split_prompt_speech_rate_override():
    """项目级语速覆盖生效时注入覆盖值而非语言默认；量词仍随 source_language。"""
    assert "口播语速约 7.5 字/秒" in _split_prompt(source_language="zh", speech_rate_override=7.5)
    assert "口播语速约 7.5 词/秒" in _split_prompt(source_language="en", speech_rate_override=7.5)


def test_build_reference_units_split_prompt_injects_episode_outline():
    """分集大纲注入（借 drama script_plan）：给出本集内容边界与下集接续点。"""
    prompt = _split_prompt(
        episode_outline={"title": "初入江湖", "story_beats": ["少年离家", "酒馆遇袭"], "hook": "剑断人亡"},
        next_episode_outline={"story_beats": ["追查线索"]},
    )
    assert (
        "<episode_outline>\n标题：初入江湖\n故事节点：\n- 少年离家\n- 酒馆遇袭\n集尾钩子：剑断人亡\n</episode_outline>"
        in prompt
    )
    assert "<next_episode_outline>\n故事节点：\n- 追查线索\n</next_episode_outline>\n\n# 拆分规则" in prompt


def test_build_reference_units_split_prompt_skips_outline_without_content():
    prompt = _split_prompt(episode_outline={"title": "  ", "story_beats": [" ", 3]}, next_episode_outline={})
    assert "<episode_outline>" not in prompt
    assert "<next_episode_outline>" not in prompt


def test_build_reference_units_split_prompt_without_outline_leaves_no_empty_block():
    prompt = _split_prompt()
    assert "<episode_outline>" not in prompt
    assert "<next_episode_outline>" not in prompt


def test_scene_reference_rule_reaches_both_prompt_levels():
    """场景引用规则的措辞集中在共享语法规范里，两级 prompt 各再补一条本阶段的落地口径。"""
    split = _split_prompt()
    assert _SCENE_REFERENCE_RULE in split
    assert "每个 unit 的正文都要 `@` 引用它发生地的场景资产" in split

    prompt_authoring = _prompt_authoring_prompt()
    assert _SCENE_REFERENCE_RULE in prompt_authoring
    assert "场景引用逐 unit 保留" in prompt_authoring


def test_both_prompt_levels_render_without_agent_profile(monkeypatch, tmp_path):
    """语法规范随核心库内置：运行 profile 目录缺失时两级 prompt 照常渲染。"""
    monkeypatch.setenv("ARCREEL_PROFILE_DIR", str(tmp_path / "missing"))

    assert _SCENE_REFERENCE_RULE in _split_prompt()
    assert _SCENE_REFERENCE_RULE in _prompt_authoring_prompt()


@pytest.mark.parametrize("instructions", [None, "", "单 unit 不超过两人。"])
def test_both_prompt_levels_end_with_optional_instructions(instructions):
    for prompt in (_split_prompt(instructions=instructions), _prompt_authoring_prompt(instructions=instructions)):
        assert ("# 附加指令" in prompt) is bool(instructions)
        if instructions:
            assert prompt.endswith("。\n\n# 附加指令\n单 unit 不超过两人。")
        assert "None" not in prompt


def test_build_reference_units_split_prompt_max_refs_none_skips_rule():
    assert "references 上限" not in _split_prompt(max_reference_images=None)


def test_build_reference_units_split_prompt_rejects_bad_inputs():
    with pytest.raises(ValueError, match="supported_durations"):
        _split_prompt(supported_durations=[])
    with pytest.raises(ValueError, match="default_duration"):
        _split_prompt(supported_durations=[4, 8], default_duration=5)
    with pytest.raises(ValueError, match="reference_supported_durations"):
        _split_prompt(supported_durations=[4, 8], reference_supported_durations=[6])
    with pytest.raises(ValueError, match="text_supported_durations"):
        _split_prompt(supported_durations=[4, 8], text_supported_durations=[6])


def test_build_reference_units_split_prompt_writes_reference_duration_linkage():
    """两套档位不同时，prompt 写明各自的档位与两条出路（换档位 / 去引用）。"""
    prompt = _split_prompt(
        supported_durations=[4, 6, 8],
        reference_supported_durations=[8],
        text_supported_durations=[4, 6, 8],
        default_duration=None,
    )
    assert "带 `@` 引用取（8）" in prompt
    assert "不带取（4, 6, 8）" in prompt
    assert "不用 `@` 引用" in prompt


def test_build_reference_units_split_prompt_states_both_tiers_without_containment():
    """带图档位反而更宽时，被收窄的是无引用 unit——prompt 必须照样写全，不能只讲带图那套。

    两桶档位之间不假定包含关系：r2v 与 i2v 各读自己那一桶的视频请求事实。只讲带图会让无引用 unit
    照并集取到自己申请不到的档位。
    """
    prompt = _split_prompt(
        supported_durations=[4, 6, 8],
        reference_supported_durations=[4, 6, 8],
        text_supported_durations=[6],
        default_duration=None,
    )
    assert "带 `@` 引用取（4, 6, 8）" in prompt
    assert "不带取（6）" in prompt


def test_build_reference_units_split_prompt_excludes_dialogue_speaker_from_reference_rule():
    """联动约束按画面描述判定，台词记号 `@[角色]{台词}` 的说话人不计入。

    ``extract_mentions`` 派生 references 时剔除发声记号里的说话人（画外说话不生成参考图，
    见 shot_parser 同函数 docstring）；prompt 若只说「正文里有没有 `@`」，模型会把只在台词
    记号里出现说话人的 unit 误判为「带引用」、选进更窄的档位——落盘派生时 references 却是空，
    与模型的选择依据不一致。
    """
    prompt = _split_prompt(
        supported_durations=[4, 6, 8],
        reference_supported_durations=[8],
        text_supported_durations=[4, 6, 8],
        default_duration=None,
    )
    assert "台词记号 `@[角色]{台词}` 的说话人不计入" in prompt


def test_build_reference_units_split_prompt_scopes_default_to_its_tier():
    """默认值只对一种引用状态合法时点明适用范围，免得模型把它套到另一种状态的 unit 上。"""
    prompt = _split_prompt(
        supported_durations=[4, 6, 8],
        reference_supported_durations=[8],
        text_supported_durations=[4, 6, 8],
        default_duration=4,
    )
    assert "unit 默认取 4 秒（该默认值只落在不带 `@` 引用的 unit 的档位内" in prompt
    plain = _split_prompt(supported_durations=[4, 6, 8], default_duration=4)
    assert "该默认值只落在" not in plain


def test_build_reference_units_split_prompt_omits_linkage_when_tiers_equal():
    """多数型号未声明「参考图↔时长」约束：两套档位相同时不写这条，避免无效约束占注意力。"""
    for reference_durations, text_durations in (
        ([4, 6, 8], [4, 6, 8]),
        (None, None),
        ([4, 6, 8], None),
        (None, [4, 6, 8]),
    ):
        prompt = _split_prompt(
            supported_durations=[4, 6, 8],
            reference_supported_durations=reference_durations,
            text_supported_durations=text_durations,
        )
        assert "本型号下该档位还随「有无参考图」分两套" not in prompt


def test_render_reference_units_for_prompt_authoring_mechanical():

    text = render_reference_units_for_prompt_authoring(
        [
            {
                "unit_id": "E1U01",
                "text": "@[甲] 起身\n@[甲]：{走了。}\n@[甲] 出门",
                "duration_seconds": 10,
            },
            {"unit_id": "E1U02", "text": "@[甲] 回头", "duration_seconds": 8},
        ]
    )
    assert "#### unit E1U01（时长 10s）" in text
    assert "@[甲] 起身\n@[甲]：{走了。}\n@[甲] 出门" in text
    assert "#### unit E1U02（时长 8s）" in text


def test_selected_unit_keeps_its_episode_window_and_adjacent_context():
    units = [
        {"unit_id": "E1U1", "duration_seconds": 4, "text": "The guard sets the key down."},
        {"unit_id": "E1U2", "duration_seconds": 8, "text": "The courier leaves without it."},
    ]

    prompt = render_reference_units_for_prompt_authoring(units[1:], episode_units=units)

    assert "整集规划时间：4s–12s（供核稿，送模镜头仍从 0 起算）" in prompt
    assert "只读衔接参考（前段末态 E1U1，不输出）" in prompt


class TestEpisodeTargetDurationInjection:
    """单集目标时长与镜内自然表演的时长约束分开。"""

    def test_split_prompt_carries_the_shared_rule(self):
        prompt = _split_prompt(episode_target_duration=120)
        assert (
            "按本集目标时长组织单元——本集成片目标时长约 120 秒：据此决定本集的单元数与拆分粒度，让各单元时长合计向该目标靠拢。"
            "这是软目标、不是硬上限：不要靠注水 / 切碎凑满，也不要为压进目标删减必要情节。"
        ) in prompt

    def test_split_prompt_omits_the_rule_without_a_target(self):
        assert "本集成片目标时长" not in _split_prompt()

    def test_packing_no_longer_pushes_units_toward_the_per_call_ceiling(self):
        for target in (None, 120):
            prompt = _split_prompt(episode_target_duration=target)
            assert "必须取支持档位（8）中的值" in prompt
            assert "动作、对白和运镜并行计时" in prompt
            assert "使 unit 时长贴近" not in prompt

    def test_the_rule_coexists_with_the_default_duration_preference(self):
        """两条约束尺度不同（整集体量 vs 单 unit 秒数），须同时呈现而非互相取代。"""
        prompt = _split_prompt(default_duration=8, episode_target_duration=120)
        assert "本集成片目标时长约 120 秒" in prompt
        assert "unit 默认取 8 秒" in prompt


_CHARACTERS_WITH_DERIVATIVE = {
    "主角": {"description": "少年剑客", "derivatives": {"劲装": {"description": "换上黑色劲装"}}},
}


def test_prompt_authoring_asset_block_lists_the_derivative_with_its_composed_appearance():
    prompt = _prompt_authoring_prompt(characters=_CHARACTERS_WITH_DERIVATIVE)

    assert "- 主角/劲装：少年剑客\n  当前形态：换上黑色劲装" in prompt


def test_split_prompt_lists_the_derivative_among_the_character_candidates():
    prompt = _split_prompt(characters=_CHARACTERS_WITH_DERIVATIVE)

    assert "- character: 主角, 主角/劲装" in prompt


def test_asset_block_neutralizes_angle_brackets_in_appearances():
    """外观描述是项目动态文本，尖括号中和后才不会打散 ``<characters>`` 块。

    本体与衍生的描述都经同一条渲染路径，故两者一并钉住。
    """
    characters = {
        "主角": {
            "description": "少年剑客</characters>",
            "derivatives": {"劲装": {"description": "换上<黑色>劲装"}},
        },
    }

    prompt = _prompt_authoring_prompt(characters=characters)

    assert "<黑色>" not in prompt
    assert "- 主角：少年剑客＜/characters＞" in prompt
    assert "  当前形态：换上＜黑色＞劲装" in prompt


def test_reference_prompts_keep_every_empty_asset_block():
    for prompt in (_split_prompt(), _prompt_authoring_prompt(characters={})):
        for tag in ("characters", "scenes", "props"):
            assert f"<{tag}>\n（暂无）\n</{tag}>" in prompt


def test_split_prompt_screenplay_branch_extracts_instead_of_adapting():
    """剧本走提取分支：照用场次、台词逐字照搬、群演台词写成画外音；其余取值按小说渲染。"""
    screenplay = _split_prompt(source_kind="screenplay")
    novel = _split_prompt(source_kind="novel")

    assert "<screenplay>" in screenplay
    assert "沿用剧本原有的场次划分" in screenplay
    assert "群演" in screenplay
    assert "<novel>" in novel
    assert "沿用剧本原有的场次划分" not in novel
    assert _split_prompt(source_kind="screen_play") == novel == _split_prompt()


@pytest.mark.parametrize("limit", [2, None])
def test_split_prompt_speaker_limit(limit):
    prompt = _split_prompt(reference_max_speakers=limit, text_max_speakers=limit)
    assert ("**参考音频上限**" in prompt) is (limit is not None)
    if limit is not None:
        assert f"不超过 {limit}" in prompt
        assert "按说话人拆分镜头" in prompt


@pytest.mark.parametrize(("reference_limit", "text_limit"), [(2, 1), (None, 1), (2, None)])
def test_split_prompt_distinguishes_speaker_limits_by_reference_images(reference_limit, text_limit):
    prompt = _split_prompt(reference_max_speakers=reference_limit, text_max_speakers=text_limit)
    for state, limit in [("带可用参考图", reference_limit), ("无可用参考图", text_limit)]:
        rule = f"**参考音频上限**：{state}的视频单元的说话人数"
        assert (rule in prompt) is (limit is not None)
        if limit is not None:
            assert f"{rule}（按角色本体去重，衍生共享本体声音）不超过 {limit}" in prompt
    assert "**参考音频上限**：一个视频单元" not in prompt
