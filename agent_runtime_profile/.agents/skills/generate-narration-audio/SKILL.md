---
name: generate-narration-audio
description: Configure TTS, generate or restore narration, and create and adopt character voice samples in two steps.
---

# Narration and voice samples

For drama reference-video, use only [character reference preparation](#adopt-a-character-voice). The video generates all episode human speech.

Read `mcp__arcreel__get_model_capabilities({"media_type": "audio"})` for live providers, models, and voices. Use `patch_project` to set `narration_delivery` to `use_tts` or `post_production`. Toggling preserves voice settings. An `audio_backend` override is `provider/model`. Changing it selects the first recommended voice and resets speed; if no recommendation exists, supply `narration_voice` in the same request. `audio_backend: null` follows the global model, and `narration_speed: null` uses default speed. Only later generation uses changed settings.

Use `mcp__arcreel__generate_narration_audio({"script": "episode_1.json"})` to fill missing narration from `novel_text` or unowned reference-video lines. Output goes to `generated_assets.narration_audio`. Existing stale narration is reused. Regenerate authorized items by passing their `segment_ids`, using `unit_id` for reference video. Inspect and restore versions with `list_resource_versions` and `restore_resource_version` for `narration_audio`. Fill missing TTS before the initial automated edit. The project's TTS choice authorizes missing audio. Ask for listening feedback in the Web UI as appropriate.

Poll `generation_batch` at `poll_after_seconds` until `done: true`. If interrupted, recover the existing batch and check `list_active_tasks` before filling gaps. Narration and video generation are independent.

Read the approved script to identify who owns each voice-over. For a character's inner thoughts, use the same chosen TTS voice as their character sample and keep the on-screen mouth closed. For a separate narrator, choose a voice that fits the story and its delivery. Project TTS has one active voice: when different voices are needed, submit the matching units under each voice separately and verify the generated audio, keeping the spoken words and pauses intact. Retain enough space for the line and keep dialogue, effects and room tone intelligible underneath.

## Adopt a character voice

1. With permission for the paid generation, call `generate_character_voice_sample`. In drama reference-video, pass the base `character_name`, an age, language and character-specific `description`, and short audition `text` that can be read in 2–10 seconds. The project resolves its Voice Design model. Other modes may use their preset-voice path. It returns `task_id` with `confirmed=false` and makes no change to the character's bound reference.
2. After explicit approval of the heard sample, call `confirm_character_voice_sample` with `character_name` and `task_id`. Drama reference-video already uses this reference binding; other compatible video modes can opt in through `patch_project`.
3. Build the voice roster before the first dialogue batch. Reuse each base character's adopted clip for alternate looks and subsequent episodes. Check the provider's per-request cap against actual speakers, and use the final prompt preview to verify which audio references each unit will send.

Handle failures per unit using `problem.code` and `problem.action`. `narration_delivery_post_production` requires an authorized switch to TTS before generating. For `narration_tts_*`, look up valid capability and update the authorized settings before retrying.
