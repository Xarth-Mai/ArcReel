---
name: generate-assets
description: Generate, review, edit, restore, and reuse character, location, prop, product, and character-variant asset sheets. Also manage the local shared asset library.
---

# Generate and manage asset sheets

Use the project's selected image provider. Write each `description` as a coherent paragraph. ArcReel compiles the layout and quality constraints; view the actual prompt with `get_prompt_preview` when needed. Missing sheets are pending. Existing stale sheets can be reused when suitable. Queue character variants with the base character; a failed base reports `generation_dependency_failed` for dependent variants.

| Asset | Description and visual evidence |
| --- | --- |
| `character` | Age, build, face, hair, wardrobe and visible accessories. Preserve identity across front, 90-degree side, rear and face views on a landscape 16:9 white sheet. For a variant, describe only changes relative to the base. |
| `scene` | Geometry, light, doorway, landmarks and visible paths. All viewpoints share the same location and fixed geography. |
| `prop` | Size, material, structure, state and distinguishable contact surfaces or attachment points. Use the relevant views of the same object. |
| `product` | One 16:9 product view on light gray, evenly lit. Preserve branding, text, color, material, proportions and structure. |

| Operation | Tool |
| --- | --- |
| List sheets by type or episode | `mcp__arcreel__get_asset_sheet_status` with optional `type`, `only_pending` or `episode_id` |
| Preview prompt | `mcp__arcreel__get_prompt_preview` with the actual `target_type` and `target_id`. Variant IDs are `base/variant`. Optional `description` previews a draft. |
| Fill episode gaps | `mcp__arcreel__generate_assets({"episode_id": 3})`; omit `type` and `names` |
| Fill project/type gaps or pick names | `mcp__arcreel__generate_assets` with optional `type` and `names` |
| List or rename variants | `mcp__arcreel__list_character_derivatives` or `mcp__arcreel__rename_character_derivative` |
| Trash an asset or variant | `mcp__arcreel__delete_asset` using `dry_run: true` to show affected episodes before confirmation |
| Inspect or restore versions | `mcp__arcreel__list_resource_versions` or `mcp__arcreel__restore_resource_version` |
| Reuse local assets across projects | `mcp__arcreel__list_global_assets`, `mcp__arcreel__apply_global_assets` using `skip`, `overwrite` or `rename`, and `mcp__arcreel__save_asset_to_global_library` |

The local library does not upload to provider storage. Provider library uploads require explicit authorization; follow the [project operations guide](../video-workflow/references/project-operations.md#供应商素材库第三方远端托管须用户明确授权).

Check gaps and reuse existing valid images before submitting. For `asset_original_missing`, ask for a replacement upload or remove the declared source in the Web UI. Read per-ID `requested`, `succeeded`, `failed`, `blocked`, and `skipped` with `problem.code` and `problem.action`. See the [generation results contract](../video-workflow/references/generation-results.md).

## Review assets

For generated sheets use the existing read-only `review-images` agent in groups of at most 20 of the same type, or `inspect_images` from an external host. Pass asset names, type, and the user's concerns. Inspect small follow-ups directly. When multiple sheets establish the same entrance, contact, or action, inspect them together. Preserve approved assets and recheck localized fixes. Ask for requested manual review or changes outside the current authorization via `AskUserQuestion`.

Keep character face, hair, clothes, accessories, and proportions stable. Check that scene landmarks and light support the shot. Check prop material, contact and state. A product image preserves printed people on packaging without showing live hands or models. For a local correction use `edit_images`; it does not change the stored description. For a different composition or design, first update `description` with `patch_project`, then regenerate the named asset.
