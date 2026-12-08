---
name: video-workflow
description: Run ArcReel production end to end for drama, narration, and advertising. Use for creating or continuing projects, planning episodes, checking progress, and completing production. Use the dedicated skill for a standalone asset, storyboard, or editing task.
---

# ArcReel production workflow

Read `mcp__arcreel__get_workflow_plan`, perform `next_action` or an authorized operation admitted by `status.operations`, verify the result, and refresh the plan. Advance independent units as soon as their required inputs are ready. Pause for explicit review, consent, or a decision outside the authorized scope.

## Host and tool contracts

`mcp__arcreel__<tool>` names the ArcReel MCP tool. The embedded host already has the project root and omits `project`. Use `Read` or project content tools. The external host locates the project via `list_projects` or `create_project` and supplies `project` on each project call. Generation tools return durable batch handles immediately. In an embedded session, do ready independent work, then end the turn so the durable batch completion wakes the same session. Polling and shell sleeps while waiting consume additional model turns. In an external session, read `get_generation_batch` at `poll_after_seconds` when the result is needed. Start another episode's ready work when it has the creative context it needs, while the preceding episode renders or is reviewed. For `wait_for_task` without a completion event, recheck the workflow plan up to `max_poll_attempts`, then report task IDs.

For authorized rolling production, query `get_workflow_plan` with `rolling: true` and an explicit episode ID. Use the server's `next_action` and advance the independent `ready_actions` alongside it. On `[Async Generation Artifact Ready]`, use the named unit and supplied review entry point directly. Avoid polling for that result. Keep the full director plan and scene context with each task. Use `ready_narration_ids` to start authorized character-owned TTS with `reuse_existing: true`. Check and split each completed grid by its own ID after the required approval. Review and assemble completed takes while other units run. For paid video, submit only reviewed IDs with a `generate` outcome from preflight using `scope: "selected"`, `ready_only: true` and `force: false`. Honor the user's episode window, budget, prices and durations. Use `reuse_existing: true` to fill storyboard gaps. Wait only for the specified previous board or approved take when a real continuity dependency requires it. Redraw when an input changes or review identifies a defect.

The embedded host uses the existing read-only `review-images` and `review-footage` staff for batches. External hosts use `inspect_images` and `inspect_video_units`. For lengthy source reading or independent preparation across episodes, delegate only the file path, target IDs, input version, and deliverable; keep summaries in the main context.

- [Workflow plan contract](references/workflow-plan.md) covers fields, next actions, admission, and migration.
- [Content and generation modes](references/generation-modes.md) covers structures, durations, and prompts.
- [Generation results](references/generation-results.md) covers target selection, per-ID results, and four independent statuses.
- [Project operations](references/project-operations.md) covers project, source, episode, shared assets, rollback, and recovery.
- [Ad and short-form projects](references/ad-mode.md) have their own brief, product fidelity, and script path.

## Read the plan and route the request

Refresh `get_workflow_plan` when entering, checking progress, continuing, or after each state change. Resolve episode numbers or titles through `episodes[]` and preserve valid `confirmed_request_durations`. Report `status.content`, blockers, and `next_action` for progress-only requests. For continuation, use `next_action.type`; present `next_alternatives` when there is a choice. For a named operation, use `status.operations`: execute `admitted`, explain `refused` with the remedy, and explain `not_applicable`. Resolve blockers first, including `retry_project_migration` for a failed upgrade.

Use the internal episode ID from `next_action.args.episode_id` or `status.target.episode`. Pass `status.target.script_filename` as a bare filename. Omit an ID-list parameter when `requested_ids` is empty.

## Register input and plan episodes

Ads and short-form projects follow their own route. For other projects:

- During `collect_project_input`, confirm `content_mode` and `generation_mode`, which are locked after creation. Use `upload_source` or the Web UI for `role: "whole_source"`. Add `source_kind: "screenplay"` for a finished drama script. Register pre-split episodes verbatim with `role: "episode"`, outside episode splitting. Use `manage_episode` to create, reorder, delete, or start a blank script.
- On `reset_episode_planning`, use `mcp__arcreel__reset_episode_planning` with the action arguments. Omitting `episode_id` resets all eligible plans. For consumed episodes, show affected content and obtain approval before adding `confirm_consumed: true`.
- Before `plan_episodes`, verify the source language against the actual text. Apply explicit user settings first; resolve mismatches with `patch_project`. `episode_target_units` takes precedence over the estimate from `episode_target_duration`. Either may be omitted. Pass the user's instructions verbatim on every batch, since they are not persisted. The server reads whole-source files in order.
- Show each episode title, hook, and boundary excerpts during batch review unless fully autonomous production was authorized. Reset from the earliest affected episode when adjusting boundaries, and save project-wide preferences before replanning.

## Script to finished cut

Use supplied scripts and reference material as input and stop at the requested deliverable. For Segment storyboard-to-H3:

1. **Plan the shots.** Follow [generate-script](../generate-script/SKILL.md#direct-a-shot-sequence-from-existing-material). Plan whole scenes and consecutive shots before dividing them by H3 capability. Check observer position, landmarks, causal actions, speech, and emotional beats against the source. When a new episode resumes the previous scene's action, inspect the last story-bearing frame of the selected cut before drawing the first board. Use a tight angle to carry the required state when a wide setup would expose inconsistent geography. Report omitted coverage. Return failed segmentation to planning.
2. **Prepare assets.** Use `get_project_content` and `get_asset_sheet_status` to identify the confirmed episode scope. Map cast looks, locations, recurring or stateful props and fixed set dressing to their shot IDs. Record first appearance, repeated uses, position or holder, state changes, and the sheet that establishes the evidence. Reuse approved assets and the established project style; confirm a genuinely missing style once. Register missing entries via [manage-project](../manage-project/SKILL.md), generate missing sheets, and read their statuses and versions. Report partial coverage.
3. **Author V3.** Use `generate_episode_script` with the approved `entry_ids`. Complete native authoring for the selected units before drawing their boards, so text and character-budget corrections happen before image work. Write H3 instructions in English and preserve dialogue, voice-over, required on-screen text and registered asset names verbatim.
4. **Build boards and submit.** Start each board when its authored prompt and referenced sheets are ready. Use the approved camera, visible cast and item states. For an authorized episode with independent units, preflight and submit with the same `ready_only: true` to start units while missing dependencies are resolved. If a unit depends on the actual prior ending, submit independent units by ID and hold that unit for the selected footage. For an isolated wording or length problem, reauthor the affected unit from its approved still plan using the native authoring tool and the current revision. Let ArcReel maintain the plan digest. After a change use the ready plan for the affected IDs. Redraw the units whose approved visual plan or effective references changed.

Prepare the project's [character voice references and TTS](../generate-narration-audio/SKILL.md) while visual work runs. In multi-episode production, move the next ready episode forward while a completed episode's read-only review runs. Wait for shared assets, an actual continuity dependency, or provider capacity where needed. Record review findings against the reviewed episode and version so they can be acted on without stopping unrelated work.

### Native planning actions

- `prepare_script_plan` uses the action’s `episode_id`, `script_plan_kind` and `required_artifact`. Call `mcp__arcreel__generate_script_plan`. When the batch succeeds, inspect `generation_result.blocking_issues` and read the saved plan with `get_script_plan_content`. Repair the affected entries with `patch_script_plan`, preserving the rest. For mixed speech, place the voice windows on either side of a motivated picture cut and verify the original lines and coverage. Read `new_assets` and call `mcp__arcreel__complete_script_plan_rebuild` with the supplied revision when a stale plan needs rebuilding. For episodes with source, continue from the saved plan. Use a blank script for direct authoring requested by the user or when no source was supplied.
- Use `get_script_plan_content` and `patch_script_plan` when a revision to a saved plan is requested. Fix the shot or asset that owns the decision before drawing the board.
- For `confirm_script_plan`, review the plan and `new_assets`. Compare its intended edit time with the project target and total requested generation seconds before confirming. If substantially over target, find the earlier causal breakpoint in unlocked prose or replan redundant coverage; preserve locked speech and events and surface any unavoidable overage. Fully authorized episode production includes confirmation of a new plan once its blockers are resolved. Set asset decisions with `set_new_assets`. For `script_overwrite_required`, report the loss list before passing the approved `overwrite_revision`.
- For `generate_script` or `author_prompts`, use [generate-script](../generate-script/SKILL.md). The default fills pending work. After confirmation, edit the formal script via `mcp__arcreel__get_episode_script` and `mcp__arcreel__patch_episode_script`. Edit drama `utterances` or `source_text`, narration `novel_text`, or reference-video `text` or `source_text` as appropriate.

## Generate assets and boards

For `generate_asset_sheets`, call `mcp__arcreel__generate_assets({"episode_id": N})` to fill missing referenced sheets, including product and derivative sheets. Empty asset categories are valid. Report per-ID outcomes and supply missing descriptions before retrying. Use the [asset review](../generate-assets/SKILL.md#review-assets) for successful renders.

For `generate_storyboards`, use the native queue and only name affected boards when repairing. Follow [product fidelity](references/ad-mode.md#商品保真检查分镜图--参考生视频前) in ad projects. For `generate_grid`, omit `scene_ids` to fill missing grids. Show the combined result before explicitly authorized `split_grids`. Use `list_grids`, `regenerate_grid`, or `restore_resource_version` when needed. A `grid_storyboard` toggle does not invalidate old conventional boards; name the IDs when regenerating them in a new layout. Conventional boards use read-only image review. Segment boards proceed when the full image is saved and any plot-critical transfer or identity has passed read-only image review. Fix a wrong receiver, performer or attachment before using that board. After a provider capability rejection, inspect the submitted references and configured limits before repeating.

## Generate video and edit

Use [production delivery](references/production-delivery.md). Preflight and submit ready, reviewed units as they arrive. Use free video slots while other boards are still drawing or being corrected. Group units that are ready together. For a continuous action, review the shortest set of complete units that covers it; only direct dependencies wait for the actual prior ending. At a voice handoff or off-screen entrance, listen to the first line against the speaker's registered audio. If only an off-screen line is wrong, preserve the approved picture and use the established character voice on the native timeline when the original line can be replaced cleanly. Obtain sample approval only when the user requests it.

For `repair_video_units` or `patch_episode_script`, read the script or provided `base_revision` and submit one focused patch. Admit each chosen batch before submitting. For `confirm_request_duration` show `admission.confirmation.tiers[]` and reuse the approved `confirmed_request_durations`. For `blocked`, resolve the named issue and rerun that submitted target set. For an authorized named redo, call `mcp__arcreel__generate_videos({"script": script_filename, "target": {"scope": "selected", "ids": requested_ids}, "force": true})`, using the script filename from the plan. An empty request uses `target.scope: "episode"` and fills gaps. Use explicit independent selected batches in `generate-video` without forcing approved units. Report each unit as `succeeded`, `failed`, or `blocked` and recover downloads using the [generation contract](references/generation-results.md).

At `create_edit_timeline`, fill missing TTS with `generate_narration_audio` if `plan.status.artifacts.audio.missing_ids` is nonempty. A TTS setting authorizes filling missing audio; specify `segment_ids` to redo stale audio. Create the timeline with `manage_timeline({"action": "create", "from": "script", "episode": target.episode, "name": "完整版"})`, then follow [edit-video](../edit-video/SKILL.md).

For `render_final_cut`, follow [edit-video](../edit-video/SKILL.md) and export the approved current timeline revision with the native tool. Use the successful current export as the delivery result.

Show material impacts before out-of-scope paid rework, destructive overwrites, or creative forks. Use `AskUserQuestion` in the embedded host for required choices. While a job is in flight, report its `task_id`, `status` and `provider_checkpoint` and recheck the same plan.
