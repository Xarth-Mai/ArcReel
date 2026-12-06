---
name: generate-storyboard
description: Create, preview, edit, or restore storyboard images and manage optional end frames. Use when storyboard images are missing or the user asks to inspect, draw, or revise them.
---

# Generate storyboard images

Use the generation queue and the project's references. See [content and generation modes](../video-workflow/references/generation-modes.md).

## Check reference limits

Read `image.i2i.max_reference_images` from `mcp__arcreel__get_model_capabilities({"media_type": "image"})`. `null` means unlisted, and `0` means images are unsupported. Use `get_prompt_preview` to inspect the actual prompt, `prompts.storyboard_image.reference_count`, and `previous_storyboard` when diagnosing overflow. Keep essential references. For a conventional storyboard, `segment_break: true` can omit the previous board. Other fixes include splitting at an appropriate action boundary or choosing a compatible image model with `patch_project`.

| Operation | Tool |
| --- | --- |
| Fill missing boards | `mcp__arcreel__generate_storyboards({"script": "episode_1.json"})` |
| Regenerate selected boards | Add `"segment_ids": ["E1S03", "E1S05"]` |
| Preview inputs | `mcp__arcreel__get_prompt_preview({"target_type": "script_item", "target_id": "E1S05", "script": "episode_1.json"})` |
| Set or remove an optional end frame | `mcp__arcreel__manage_end_frame` with `action: "select"` or `action: "remove"` |
| Edit a saved board | `mcp__arcreel__edit_images` with `resource_type: "storyboard"`, `script_file`, and `edits` |
| View or restore versions | `mcp__arcreel__list_resource_versions` or `mcp__arcreel__restore_resource_version` with `resource_type: "storyboard"` |

`segment_ids` accepts the script's segment, scene, shot, or unit IDs. Omit it to fill missing boards. Conventional routes may reuse stale boards; refresh an affected stale Segment board before generating new H3 video. Optional end frames use PNG snapshots of project images and are available only for storyboard-to-video. Check `end_frame_unit_durations.with_end_frame` and adjust duration or remove the frame if needed. Upload new local end frames in the Web UI.

## Workflow

1. Make sure the assets used in the shot are present and within the reference limit.
2. Conventional boards use native adjacent-shot dependencies. Generate missing Segment boards in parallel and reuse valid boards. Only when a shared reference is known to be missing evidence or contradictory, verify the fix on one affected board while unrelated units proceed.
3. Conventional boards use the image-review checkpoint below. For Segment boards, use the built-in panel review and move approved boards into V3 authoring. Focus additional inspection on key boards and seam issues.

## Review images

Review saved conventional boards after any grid is split. Embedded hosts use the existing read-only `review-images` agent in adjacent groups of at most 20, with the script path, IDs, type `storyboard`, and user's concerns. External hosts use `mcp__arcreel__inspect_images` as described in the [image review guide](../generate-assets/references/image-review.md). Use direct inspection for a small follow-up. Fix evidence-backed defects within the current authorization, preserve approved panels, and check affected seams. Use `AskUserQuestion` for a requested review or decisions outside the authorized scope.

## Edit or regenerate

For a local correction within an otherwise approved composition, use `edit_images`. An edit does not change `image_prompt`, so later generation from the original prompt will omit it. For a different composition or staging, update the prompt or approved shot text with `patch_episode_script` before generating the named board again.

Conventional board references are ordered as product images, character/scene/prop sheets, and the previous storyboard when permitted. Typed asset fields determine these references. Segment boards use the assets cited in the unit's approved text. Keep registered asset names and derivative identifiers intact.

## Handle failures

Use `problem.code` and `problem.action` from the [generation results contract](../video-workflow/references/generation-results.md). One failed unit does not block unrelated boards. For `storyboard_review_rejected`, use `params.cells` and its `repair_stage`: repair the shot or missing transition for `script`, the reference for `assets`, or the specific still or version for `storyboard`. Submit the affected IDs after a concrete change.
