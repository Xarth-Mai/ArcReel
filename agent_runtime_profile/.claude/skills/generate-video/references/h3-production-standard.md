# H3 video prompt production standard

This reference applies when writing, previewing or repairing H3 video prompts. The confirmed screenplay, director's shots and approved assets provide the facts. The current endpoint and project specify the execution format, source language, sound strategy and technical settings.

## Choose the active format

- ArcReel's Segment storyboard route stores a V3 execution body. Keep its section names, planned Shot IDs and unit-relative cuts. The renderer derives subject, picture, voice and dialogue labels from the body and actual attachments. Preview the compiled request before submitting
- For a task that explicitly calls for the provider's three-part writing format, use `integrated_multimodal_description`, `overall_soundscape` and `non_diegetic_music`, with ordered `[Shot N]` entries in the description
- For an explicitly requested official Ref2VA rewrite, use `subject_definitions`, `summary`, `retention_analysis`, `detailed_description`, `overall_soundscape` and `non_diegetic_music`. Follow an expressly specified delivery template when the task calls for that template. These headings belong to the writing format. Submit the compiled text and attachments using the selected adapter's existing request contract
- Return only the requested artifact. Translate descriptive prose when needed and preserve field names, approved asset names and tags. Preserve the original language of spoken words and required visible text

## Prepare a self-contained unit

- Carry the approved events, relationships, causes, outcomes, reveals and final image into the take. Translate a psychological description into a moment the audience can see or hear. Use the locked plan to decide what happens and the shot description to decide how it reads on screen
- Introduce each material reference at its actual use. A character reference supplies identity, proportions and the selected costume; a set reference supplies shared geometry, entrances, landmarks and light; a prop reference supplies the identifiable object and its approved state; a storyboard supplies ordered staging and composition. Reuse the approved appearance wording for states that persist. Verify the real attachment and its role in the final preview. Resolve contradictory source instructions before submitting
- Open on the active subject, the established geometry and the current action phase. For successive takes, carry world positions, eyelines, axis, screen direction, custody, wardrobe, light and scene sound. A person behind the lens, in another room or hidden behind existing objects retains their established place. A change to time, location or physical state needs a readable cue out of the preceding beat or into the new one

## Direct one playable beat per shot

- Start with positions relative to fixed landmarks and assign visible foreground, middle ground and background. Choose the main action or change in emotion, the active and reacting people, and the actors whose stillness supports the beat. Set world-space gaze targets and match them across angles
- Describe a physical action through its initial state, initiating body part, direction and tempo, contact, transfer of weight or force, environmental response and stable result. Give story-critical hands, feet, grips and support surfaces a readable place in the frame. Show the original location of props, their exact count, the hand or holder and any state change. Separate an extraordinary event's trigger, effect and residue from ordinary actions around it
- Specify scale, height, side, framing, visual focus and perspective. For moving coverage identify the start, direction, speed, path, end framing and information revealed. Keep the camera fixed when a move would add no information. Use the approved axis and transition plan. Reestablish geometry for a motivated axis change. Give each cut a readable match in motion, gaze, geography, light or sound where appropriate
- Define source direction, softness, color, shadows and the specific material response in this angle. Preserve project style and visible anchors when changing scale or angle. Keep API output settings in request parameters and express framing as a visual result. End on a specific pose, completed or continuing action, prop state and sound that the next shot can pick up
- Keep supplied shot count, order and cuts. If multiple main beats, crowd action, effects and camera instructions compete, simplify their execution as approved, or return to the director to change the coverage. Keep the entrance of a person or prop, an exit, and a completed action accountable in later shots

## Time dialogue and sound

- Budget words, phrasing, breathing, action and reaction while planning shots. For Mandarin without a project-specific baseline, the source guide suggests a conservative starting estimate of 3.5–4 characters per second, with room to adjust for performance. Its example budgets are about 6 characters in 1.5–2 seconds, 10 in 3 seconds, 12 in 4 seconds, 14 in 5 seconds, 20 in 8 seconds and 28 in 10 seconds. These figures are planning references. Use the approved project rate and the actual line, especially when the delivery needs pauses or emphasis
- Give each spoken line an onset inside the shot where speech starts and room to finish before the next line or the take end. Continue an uninterrupted voice over a picture cut without repeating the text or driving a listener's mouth. If a director-approved split uses separate utterances, preserve consecutive verbatim phrases in order. Use a quieter posture or sound bridge when strenuous action would compete with intelligibility
- Keep in-frame speakers, off-screen speakers, phone audio, inner speech and narration distinct. Identify the actual sound source, where it is and who hears it. Keep non-speakers naturally quiet. Label only actual speech as spoken dialogue and preserve the chosen delivery route for voice-over
- Establish the ambient bed, spatial perspective and room response. Synchronize individual effects to the visible contact or event, dip the bed around dialogue, and use silence or a sound bridge when it clarifies the action. State the score decision separately, including fades and dialogue priority if music is generated, or leave space for the later mix

## Preview before submission

- Compare the actual request with the locked plan: unit duration and shot starts, exact speech and speaker, authorization for visible text, format, live attachment order and reference purpose. Check what remains in frame and in the world, physical handoffs, outgoing and incoming screen direction, sound source, and shot end state
- Start with the desired on-screen result. Limit negative instructions to likely failures that would damage this scene. Give exact typography and placement only for approved model-generated visible text, or assign it to post. For a platform restriction, preserve approved words, causes and outcomes while proposing a permitted visual treatment. If this cannot be achieved, surface the unresolved conflict before submission
