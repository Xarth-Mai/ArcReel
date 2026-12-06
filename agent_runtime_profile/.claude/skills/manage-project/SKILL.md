---
name: manage-project
description: Configure projects, manage episodes and assets, reuse local assets, restore media, inspect tasks and costs, and query provider capabilities.
user-invocable: false
---

# Manage projects

Use [project operations](../video-workflow/references/project-operations.md) for data and trash rules. Use `mcp__arcreel__patch_project` instead of editing project JSON. Each call uses exactly one of `table` with `entries`, `settings`, or `overview`.

- Asset tables are `characters`, `scenes`, `props` and `products`. Merge updates by name. Change existing descriptions only within the requested revision. Aliases assist recognition; keep registered reference names stable. Character variants merge by name and describe changes from the base.
- Overview fields are `synopsis`, `genre`, `theme` and `world_setting`. Settings use the same validation as the Web API. They include title, style, aspect ratio, media model and reasoning overrides, style asset settings, supported grid and audio modes, language and speech speed, ad `target_duration` and `brief`, and narration and character voice settings.
- `episode_target_units` takes priority over `episode_target_duration` (a 10–600 second soft target converted by speech rate when units are absent). `content_mode` and `generation_mode` are locked after creation.

Use `manage_episode` with `action: "create"`, `"move"`, `"start_blank_script"` or `"delete"`. Creation accepts `title`, `hook`, `source_text`, `source_kind` and `after`. Moving with `after: null` puts it first; respect `cut_order_locked`. A blank script requires no existing formal script. To trash, first omit `revision` and present `impact.text`, then submit the approved `impact.revision`. An active task blocks deletion. Use `patch_episode_meta` to change an episode title.

- `rename_asset` follows references and histories. `merge_asset` supports `dry_run: true` and `as_derivative: true`; confirm impact before applying. Use `list_character_derivatives` and `rename_character_derivative` for variants, and `delete_asset` with impact preview for deletion.
- Inspect sheets with `get_asset_sheet_status` and prompt inputs with `get_prompt_preview`. `list_global_assets`, `apply_global_assets` and `save_asset_to_global_library` share local files across projects; provider asset operations are separate.
- `list_resource_versions` and `restore_resource_version` cover video, character, scene, prop, product, character variant, storyboard, grid, and narration audio. `list_active_tasks` shows project jobs. Cancel only queued jobs in the same project via `cancel_task` and resume `artifact_download_failed` through `retry_task_download`.
- Use `get_project_cost({ "view": "estimate" })` for totals and `view: "usage"` for paginated item-level usage.

Query `get_model_capabilities` by `image`, `video`, `grid` or `audio`. For images, read `t2i` / `i2i` and `max_reference_images`. For video, read `supported_durations`, `duration_constraints`, `end_frame_unit_durations`, `reference_unit_durations` and `max_reference_audio_count`. With native voice and audio generation on, enforce a positive audio cap against speakers deduplicated by base character. For grids, check `large_grid_allowed`, `max_cell_count` and group `reference_inputs` from the episode and script. For audio, check configuration, provider, model, capabilities and voices.
