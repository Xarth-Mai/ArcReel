---
name: generate-grid
description: Inspect, generate, redraw, restore, or split combined storyboard grids after explicit approval.
---

# Generate conventional storyboard grids

Use this route for narration or drama with `generation_mode: "storyboard"` and `grid_storyboard: true`. Groups follow `segment_break` and provide adjacent opening frames. Use `patch_project` to toggle grid mode; it does not invalidate old boards. Ads do not use this grid route.

Check `get_model_capabilities` for `media_type: "grid"` with `episode` and `script`, then image capability. Read `large_grid_allowed`, `max_cell_count`, `image.i2i.max_reference_images` and group `reference_inputs`. For overflow, trim nonessential references, split the group, or choose a compatible model.

| Operation | Tool |
| --- | --- |
| Inspect grids | `mcp__arcreel__list_grids` with `episode`, `script` or an optional `grid_id` |
| Preview grouping | `mcp__arcreel__generate_grid` with `script` and `list_only: true` |
| Fill missing groups | `generate_grid` with `script` and no `scene_ids` |
| Redo selected groups | `generate_grid` with `scene_ids` or `regenerate_grid` with `grid_id` |
| Review or restore | `list_resource_versions` and `restore_resource_version` with `resource_type: "grid"`; restore resets `split_at` |
| Split after explicit user approval | `mcp__arcreel__split_grids` with `grid_ids` |

Generation creates only the combined grid. Show it for approval before splitting. Splitting replaces the member storyboard images and retains their old versions. Omitting `scene_ids` reuses ready, awaiting-split, and running work. Named redraws incur a new image cost and require authorization.

Only `image_reference_images_exceeded` may block one group while the rest proceed; other preflight blockers hold the batch. Read `generation_batch_admission_withheld` and `generation_active_task_conflict`, then fix or wait. Report results by shot ID, including `grid_ids_awaiting_split`. Use [storyboard review](../generate-storyboard/SKILL.md#review-images) after splitting.
