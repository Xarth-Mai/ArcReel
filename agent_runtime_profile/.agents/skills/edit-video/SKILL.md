---
name: edit-video
description: Review footage, edit an episode timeline, choose versions, mix music, undo timeline changes, render a final cut, or export a Jianying draft.
---

# Edit and deliver video

The timeline is the source for playback, rendered cuts, and exported drafts. Use ArcReel tools.

1. **Find the timeline.** Use `mcp__arcreel__get_timeline` with `view: "list"` and the internal episode ID. Use the named timeline or the latest relevant one. Resolve ambiguity before editing. If none exists, create one with `mcp__arcreel__manage_timeline` using `action: "create"`, `from: "script"`, and the episode.
2. **Read it.** Use `get_timeline` with `view: "detail"`. Map the request and `issues` to clip IDs. If this is an initial edit and `narration_missing` applies, follow [narration](../generate-narration-audio/SKILL.md) and reload. For a render-only request, follow the delivery checks below.
3. **Review and decide.** On the first pass, review current footage for every selected unit. See the [footage review](references/footage-review.md). Embedded hosts use `delegate_task(role="review")` for read-only review in adjacent groups of six to ten units; external hosts use `inspect_video_units`. For a focused follow-up, inspect the affected units directly. Consult older versions where they can repair an identified problem. Keep each selected version, usable range and evidence, defect timestamp, and reason for the edit. Check the picture and sound across the actual cut. Preserve the reaction, landing, landmark, or sound cue that explains the next action. Cut repetition and dead time. If essential footage is missing, find a valid take or repair the shot plan or generation. `BLACK` and `FREEZE` are leads; `CUT` is a candidate edit point.
4. **Apply.** Copy the timeline via `manage_timeline` with `action: "create"` and `from: "timeline"` before a major restructuring and tell the user its name. Apply one batch via `mcp__arcreel__edit_timeline` with the current `base_revision`, and a short reason for clip additions, removals or trims. If `revision_conflict` occurs, read the latest timeline and recalculate the patch.
5. **Report.** List changes, chosen media versions, remaining blockers and warnings. Link to each relevant point with `/app/projects/{project}/episodes/{episode}?view=edit&tl={timeline}&t={seconds}`, or `/app/projects/{project}/episodes/{episode}?unit={unit}&t={seconds}` for source footage outside the timeline. URL-encode the project name. Compute timeline time as clip start plus source issue time minus source in-point.

## Repair and versions

Restoring a video version changes the selected media on every timeline using that unit. Basis-mismatched trims on other timelines can fall back to the full take. For a single timeline, use `restore_resource_version` with `resource_type: "video"` and then reread. If multiple timelines are affected, inspect and explain the impact and obtain approval before changing the shared version.

Collect pending regeneration or narration changes once. Use `generate_videos` with `preview: true` and selected IDs to quote the proposed work. Offer the affected units, timestamps, proposed prompt changes, cost, and duration differences. Omit blocked units from selectable options and report them. For narration rewrites, show proposed before/after lines and duration effect.

For any new paid decision outside the current scope, use `AskUserQuestion` with `multiSelect: true` to collect choices together. For authorized regeneration, note the current version, use `patch_episode_script` only if the prompt needs repair, and submit selected IDs with `force: true` and approved `confirmed_request_durations`. Reconfirm changes to the quote or tier. Review the successful new takes against the saved old versions. Restore the earlier valid take when it is stronger and reread the timeline before setting trims. To regenerate authorized narration changes, edit the approved text and call `generate_narration_audio` with specific `segment_ids`.

## Audio and timeline maintenance

`narration_overrun` and `narration_source_collision` are warnings. Within timeline editing, adjust trims, add an eligible clip or end hold, move the narration with `place_narration`, or lower source volume. Rewrites or re-generating longer video follow their own confirmation and quote rules.

Choose one suitable commercially cleared instrumental cue from `get_timeline` with `view: "bgm"`. Add a second cue when the dramatic shift calls for it. Use `insert_bgm` in absolute timeline time, keep the bed under speech, and apply short fades on nonoverlapping ranges. Check the mix with dialogue audible. With no cleared cue, keep the scene sound.

For history use `get_timeline` with `view: "revisions"` and `manage_timeline` with `action: "restore_revision"`. For naming use `action: "rename"`. Only trash a timeline with explicit approval via `action: "delete"`. If rendering blocks deletion, wait for the current job.

## Deliver

Treat a timeline seeded from the script as a rough assembly. For each story-critical cut, use the actual sound and source frames to choose picture in/out points. Compare the proposed source range against every required line, including short offscreen lines after the visual action. Use the recorded word times when available and confirm the last words on the delivered audio. If a cut removes required speech, keep the audio through the line or retain the source range when the timeline cannot edit picture and sound separately. A later cut can recover words present in the source; missing words need a better take or authorized dubbing over a suitable angle.

Use `mcp__arcreel__render_final_cut` for a video and `mcp__arcreel__export_jianying_draft` only when a draft is requested. Reread issues and the actual selected takes and seams. Fix authorized substantive issues first. `applies_to: "with_narration"` blocks only the matching variant. Follow the requested narration and subtitle settings. When the master has H3 dialogue and subtitle timing is still estimated from the script, pass `burn_subtitles: false` for the clean master. If burned subtitles are required, check their cues against the delivered audio. External MCP hosts poll to `done: true`, then verify the actual export. A requested review cut with a known defect should be explicitly labeled and include timestamps; delivery success means the required checks pass. Provide the output or the draft's Web download and import guidance. If unsuccessful, report actual status and the recovery path.
