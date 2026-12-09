# Samples, visual briefs, and delivery

## Responsibilities

Advance each unit as its dependencies are ready: confirm shot sequence and lines, lock assets, save the board, author the execution prompt, and review the generated video. Software verifies shot order, verbatim lines, attachment indices, duration and character limits, submission, decoding, and media facts. The director decides viewpoint, coverage, blocking, causality, and sound. Judge the actual picture, track, and edit points.

Use the native R2V route. Fixed first/last frames, single-scene limits, static endings, or fixed music apply only if adopted for the project. For a true action handoff, check the prior selected version's actual ending and the next opening. Keep dialogue in its original speech window. Verify Subject, Picture, and audio indices from the request preview.

## Before submission

Trace source line to director shot, Segment, actual version, and review timestamp. Map assets to shot IDs, including first use, location or holder, anatomical side, count, and state changes. If essential contact or reaction is missing, repair the shot plan.

On the first pass, read the boards in proposed viewing order against their useful screen time and a scratch reading of dialogue-heavy beats. Resolve a missing reveal, reaction or flashback return in the plan, before buying video. Use native preflight for durations, task count, generated seconds, and cost. When a provider has no configured price, keep the preview unpriced and check the supplier's known credit basis against the authorized budget. Fill gaps or target the defective units. If the provider accepted a job and download failed, resume retrieval instead of paying for another generation. Report separately the receipt-backed video credits, repeat takes, and metered currency cost.

Inspect the final command and attachment order using `get_prompt_preview`. H3 camera, movement, performance, continuity, and sound instructions are English. Preserve exact original speech, visible story text, and asset names. Check cuts, cause and effect, speech windows, and actual references. Identify the cast from the reference sheets before checking speaker, listener, and who acts. Use a shared landmark for a passage through a doorway, and an attached-state reference when the contact matters. A complete board is a Picture reference; the video shows one full-frame moving view at a time. Carry positions, contacts, holders, eyelines, light, and sound across actual seams. For an actual last-state reference, include only the information needed and confirm the provider supports the attachment.

Use approved, isolated character speech from the project for audio references where possible. Record version and time range. Use the channel's real language, quantity, duration, source and position requirements. Drama reference-video uses the adopted base character audio for the native take.

Count Unicode characters in the full preview, including bindings and sound declarations. The workflow cap is 7,000 characters or the provider's lower cap. Around 6,500 leaves room in most cases. Consolidate repeated instructions first. If still over budget, split on a causal boundary and update shot times, board and references before compiling again.

## Word brief

Use the user's template or the [bundled template](prompt-review-template.docx). Start with specifications, visual style, continuity decisions, and the episode time index. For each Segment include ID, absolute timecode, duration, story beat, original board, asset list, copyable final prompt, ending state, and next connection. Embed images proportionally, follow actual attachment order, label asset IDs or names, purposes, and audio matches. Keep the character count outside the prompt. Render and check readability, images, numbering, page breaks, and placeholders. State any missing image or unavailable Word operation.

## Sample and full cut

Use complete units covering the trigger, action, and outcome of a continuous event. Follow [footage review](../../edit-video/references/footage-review.md#sample-and-final-delivery). Only dependent work waits for the tested ending or reference. Review the exported episode's picture, sound, dialogue, and seams. When review identifies a production defect, fix the source shot or asset for the affected units. Keep usable versions and recheck the changed seams. Call the episode deliverable only after the required real-media checks pass.

For a seam carrying a change in pose, contact, wardrobe or a prop, call `inspect_video_units` with the adjacent IDs in viewing order and `boundary_frames: true`. Compare the earlier take's last frame with the later take's first. Use `at_seconds` at actual source cut points and to check in-shot contact, speaker changes and suspected burned-in text. Spend a new take on a named defect with a concrete change to framing, performance or references. Keep a usable take when a cut can repair the seam and retain the narrative action. If the defect persists with the same effective inputs, report it before spending again. A rendered file with unresolved story or speech defects remains a review cut.

Keep a character's continuous thought in one legal video unit across picture cuts where possible. Put each utterance once in the timed shot execution as `[Native inner monologue] At MM:SS.mmm, @[character]{exact words}`; time it across the unit and direct the character's closed-mouth performance. If the thought exceeds model capacity, end each independent unit on a complete phrase, keep the base voice reference and emotional trajectory, and include only that unit's spoken words in the H3 request. Use `[Off-screen dialogue]` for actual speech heard in the scene, `[Flashback voice]` for recalled speech, and `[Character voice-over]` for character-owned narration. Review the actual native audio and apply the same subtitle alignment as for visible dialogue.
