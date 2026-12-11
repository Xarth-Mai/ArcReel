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
2. Generate missing boards through the native queue and reuse valid boards. Same-set continuity can use the preceding registered board. Separate sets can advance independently, including a cutaway within a dramatic scene. Verify a correction on the affected board while unrelated units proceed.
3. Save each Segment board as a single image. Use the director’s still for each panel and bind its visible subjects. An opening frame holds the pre-action state, while a chosen contact or result panel shows that specific phase. For a panel in another location, use that location’s geography and lighting. On the full production path, finish native V3 authoring before spending on boards.

## Review images

Before submitting a Segment board to H3, compare each recognizable face and body with its bound character or costume sheet. Check age and proportions as well as clothes, especially when family members or similarly dressed performers share the unit. Use the approved shot as the source for the current wardrobe and state. Check the actual reference images and the saved panel against it, including the adjoining panel when the look carries across units. Use a matching approved derivative. If a base portrait supplies identity, verify that the panel itself still shows the approved look. When an input or panel conflicts with the shot, correct the affected input or panel before H3 and continue unrelated units.

Compare neighboring panels of a plot-critical action against the planned phases. Verify who acts and reacts, the object count, anatomical side, contact point and receiving surface where visible. An extra copy, a swapped performer or a return to a completed phase changes the action. Resolve it in the affected still before H3. Check motion and the transfer result in footage.

For conversation or a held pose, check the hands, gaze, mouth and visible support against the selected phase. A raised hand belongs in the gesture panel, a resting hand belongs in the hold, and listening looks like listening. Use the next panel to check whether the same posture and prop state survive a cut.

Review saved conventional boards after any grid is split. Embedded hosts use `delegate_task(role="review")` for read-only review in adjacent groups of at most 20, with the script path, IDs, type `storyboard`, and user's concerns. External hosts use `mcp__arcreel__inspect_images` as described in the [image review guide](../generate-assets/references/image-review.md). Use direct inspection for a small follow-up. Fix evidence-backed defects within the current authorization, preserve approved panels, and check affected seams. Use `AskUserQuestion` for a requested review or decisions outside the authorized scope.

## Edit or regenerate

For a local correction within an otherwise approved composition, use `edit_images`. An edit does not change `image_prompt`, so later generation from the original prompt will omit it. For a different composition or staging, update the prompt or approved shot text with `patch_episode_script` before generating the named board again.

In the Segment route, reauthoring H3 can preserve the earlier still plan. Before buying another board, read the storyboard image prompt in `get_prompt_preview` and verify the corrected pose, landmark or prop state is in the affected panel. If the image prompt still carries the old decision, patch the source shot or edit the specific panel in the saved board.

Conventional board references are ordered as product images, character/scene/prop sheets, and the previous storyboard when permitted. Typed asset fields determine these references. Segment boards use the assets cited in the unit's approved text. Keep registered asset names and derivative identifiers intact.

## Handle failures

Use `problem.code` and `problem.action` from the [generation results contract](../video-workflow/references/generation-results.md). One failed unit does not block unrelated boards. Use the returned failure to correct the inputs or recover the request before submitting again.
