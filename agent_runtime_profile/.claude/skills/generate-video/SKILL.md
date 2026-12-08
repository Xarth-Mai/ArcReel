---
name: generate-video
description: Generate, quote, regenerate, restore, or recover videos for shots or self-contained units. Use for video production, final prompt previews, cost checks, and failed video batches.
---

# Generate video

Route by `generation_mode` and `content_mode`. If the script uses the wrong structure, stop and update it for the selected route.

| Mode | Script entries | Output |
| --- | --- | --- |
| `reference_video` | `video_units[]` | `reference_videos/{unit_id}.mp4` |
| `storyboard` for narration, drama, or ads | `segments[]`, `scenes[]`, or `shots[]` | `videos/scene_{id}.mp4` |

Read aspect ratio, duration, and reference limits from the project, script, and `mcp__arcreel__get_model_capabilities({"media_type": "video"})`.

| Operation | Tool |
| --- | --- |
| Fill missing videos for one episode | `mcp__arcreel__generate_videos({"script": "episode_1.json", "target": {"scope": "episode", "episode_id": 1}})` |
| Fill selected units | Use `target: {"scope": "selected", "ids": ["E1S01", "E1S05"]}`, or `scope: "scene"` for one unit |
| Fill all missing videos | Use `target: {"scope": "all"}` |
| Quote or check duration tiers without queuing | Add `"preview": true` |
| Regenerate named units at cost | Use `scene` or `selected` with `"force": true` once authorized |
| Preview exact final prompt | `mcp__arcreel__get_prompt_preview({"target_type": "script_item", "target_id": "E1S01", "script": "episode_1.json"})` |
| Inspect or restore versions without generating | `mcp__arcreel__list_resource_versions` and `mcp__arcreel__restore_resource_version` with `resource_type: "video"` |
| Recover a failed download | `mcp__arcreel__retry_task_download({"task_id": "<task_id>"})` |
| Inspect active work, cancel queued work, or check cost | `mcp__arcreel__list_active_tasks`, `mcp__arcreel__cancel_task`, `mcp__arcreel__cancel_generation_batch`, `mcp__arcreel__get_project_cost` |

Use the internal episode ID from `target.episode`, which matches the filename. External MCP hosts poll `mcp__arcreel__get_generation_batch` at `poll_after_seconds` until `done: true`; the embedded host can continue on its durable batch handle and receives a wakeup at batch completion. Reuse active tasks and do not set `force: true` while the target is in flight. After interruption, consult the durable batch: resend only `retry` targets with `selected` and `force: false`, use download recovery for `retry_artifact_download`, wait for `wait_for_task`, and repair input for `fix_input`.

## Admission and duration

Each chosen batch is atomic at admission. `admitted` queues it. `blocked` and `confirmation_required` hold it. An item with `video_reference_images_exceeded` alone may be excluded under the reference-video admission rules. For `generation_batch_admission_withheld`, report `blocked_unit_ids`, fix them, and rerun the original requested batch. Choose genuinely independent batches before preflight.

For `reference_duration_confirmation_required`, show each affected unit's planned and requested durations and cost. Once authorized, pass the same `confirmed_request_durations` returned by preflight with the original target set. Video generation does not take `narration_delivery`.

## Inputs and results

- Storyboard-to-video needs a valid storyboard and an eligible optional end frame.
- Reference video needs nonempty text, a legal duration, one speech owner, and no `needs_replan` flag. Resolve `@[asset name]` by first appearance. Use a sheet where available and a supported original where permitted. Respect `video.max_reference_images`.
- For H3 prompt authoring, preview or repair, read the [H3 production standard](references/h3-production-standard.md). For Segment storyboard-to-H3, author and preview the complete V3 execution prompt in English. Keep original dialogue, voice-over, required text visible in the scene, and registered asset names verbatim. Board and asset-sheet layouts belong to image creation. Inspect the final preview against the current attachments: each Subject locks the relevant identity, set or object, while Picture supplies ordered shot compositions. Keep sound-source and score choices aligned with the project and timeline. When adjusting Ref2VA execution, consult the [official H3 prompt-writing guide](https://github.com/MiniMax-AI/MiniMax-H3/blob/main/skills/h3-prompt-writing/references/ref-en.txt). On `script_prompt_pending`, author the formal unit and preflight again.
- Report per-ID results and their four independent status axes using the [generation results contract](../video-workflow/references/generation-results.md). Stale videos remain usable; paid regeneration follows the user's authorization.
