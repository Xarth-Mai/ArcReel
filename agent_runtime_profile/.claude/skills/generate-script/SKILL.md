---
name: generate-script
description: Plan, confirm, and create episode scripts and author visual prompts with the project's text model. Also create an ad or short-form script from its brief when no formal script exists.
user-invocable: false
---

# Plan scripts and author prompts

Use `generate_script_plan` and `patch_script_plan` for planning, `confirm_script_review` to create the formal script, `manage_episode` for a blank script, and `generate_episode_script` to author the visual layer. Follow the [route and script structure guide](../video-workflow/references/generation-modes.md).

## Direct a shot sequence from existing material

- For complex geography, motivated camera moves or revealing information through coverage, use [Camera, space and visual priority](references/camera-and-space.md). For physical exchanges, natural performance, group blocking, sound bridges or genre effects, use [Performance, action, sound and effects](references/performance-sound-and-effects.md).

- Scope the requested sequence, scene, shot, revision, or prompt. Finish the requested scope in one pass when the material is sufficient; ask together for any missing information that changes the result. Preserve the source events, relationships, reveal order, and outcomes. Examples in references are creative material.
- For a complete sequence, deliver the scene-level audiovisual plan, shot overview, shot-by-shot direction, and continuity notes. List shot number, scene, estimated screen duration, purpose, framing, camera position and movement, action, and transition. For each shot include opening and ending states, performance, exact dialogue, sound source, and cut point. Deliver only the narrower format when the user requests one.
- Ground character choices and hook payoffs in the source. Keep the audience's reveal order distinct from what each character knows. Identify missing evidence, creative additions, and unfinished scenes. Revise affected adjacent shots when a local change alters continuity. Keep estimated timing distinct from generated results and review evidence.
- Stop at the requested deliverable. When authorized to continue with assets, boards, or video, follow [script to finished cut](../video-workflow/SKILL.md#script-to-finished-cut).

## Plan and confirm

- For a new plan or full episode revision, use the `episode_id` supplied by `get_workflow_plan` with `mcp__arcreel__generate_script_plan({"episode_id": N, "instructions": ...})`. Omit absent instructions. If the action supplies `expected_stale_script_plan_revision`, complete the rebuild with `mcp__arcreel__complete_script_plan_rebuild`.
- For a local unconfirmed-plan revision, read the current `revision` and blockers with `get_script_plan_content`, then use `patch_script_plan`. Use `set_new_assets` for asset decisions. Check video capability before changing durations.
- Confirm all `drama`, `narration`, and `reference_video` plans explicitly. Present `new_assets` decisions and use `confirm_script_review` once authorized. If `script_overwrite_required` is returned, explain its loss list and pass the approved `overwrite_revision`.
- With no source or authored script, use `manage_episode({"action": "start_blank_script", "episode_id": N})` and insert entries through `patch_episode_script`. `blank_script_formal_exists` means there is already a formal script.

### `author_prompts` · Write execution prompts

Call `mcp__arcreel__generate_episode_script({"episode_id": N})`. Pass `instructions` verbatim when supplied. Use `dry_run: true` to preview the actual text-model prompt. The script does not store a top-level `generation_mode`, entry counts, or total duration.

Author only pending visual fields by default. For Segment storyboard-to-H3, write camera, action, performance, continuity, and sound instructions in English. Preserve the original dialogue, voice-over, required visible text, and registered asset names. `entry_ids` scopes work and skips already-authored entries. Use `rewrite: true` for authorized rewrites; honor `prompt_overwrite_required` and pass the approved `params.prompt_overwrite.revision` as `overwrite_revision`. This does not replace the source text, notes, or generated media. For partial results, use `written_ids` and `failed_units` to target fixes. Resolve `prompt_authoring_dialogue_overload` and `prompt_authoring_unit_invalid` via `patch_episode_script` before submitting again.

For an ad without a formal script, the same tool builds it from `brief`, `products`, and `target_duration` and registers `new_assets`. For authorized full regeneration use `regenerate: true`. Explain any `script_overwrite_required` loss list before passing `overwrite_revision`. Existing assets are retained. `ad_script_rejected` preserves the existing script and assets.
