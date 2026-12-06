# Footage review

Use the script path, unit IDs, selected versions, and the user's concerns. To check a seam, use the two source in/out times; when undecided, inspect the actual tail and head. For a regenerated unit supply the prior version if available.

1. Read the formal unit and identify its narrative purpose, expected timing and sound. Inspect selected footage via `inspect_video_units`; record `video_missing` or `video_unreadable` when applicable. First describe what can be understood from the footage, then compare the source, director shot IDs, and `direction.coverage`.
2. Compare an older version only when the current take has a problem or comparison was requested. One inspection call takes one version; batch IDs that use it.
3. Identify characters from their references. Verify who acts or speaks, who listens, what is held or worn, and where the action occurs. For a seam examine the last visible frame and actual incoming frame. Check positions, gaze, contact, landmarks and sound. For a critical action check trigger, passage and consequence; inspect intermediate timestamps if a contact sheet skips them. Check that reference video shows one full-frame view: an asset sheet, repeated half-screen, inset, or storyboard panels in the footage is a generation defect.
4. Record version, time range, usable portions, defect, and the earliest repair stage. A still does not verify movement, exact speech, lip sync, or a sound bridge. Listen or replay the relevant excerpt. If an affected passage is necessary for the story, use a valid take or repair it. Black/frozen frame and cut signals only locate candidates; judge the image itself.

## Sample and final delivery

Check the actual selected versions, file parameters, and decode. When available, run `python3 .claude/skills/edit-video/scripts/audit_media.py "$(command -v ffprobe)" "$(command -v ffmpeg)" < qc-input.json` from the project root. Supply a JSON array with `unit`, `version`, `path` and `expected_seconds`; add `width`, `height`, `fps`, `audio` or `duration_tolerance` only when specified. Report unreadable or missing media.

Play the selected timeline or actual export from start to finish. Use targeted frames or replay for suspected problems. Check that the audience can follow the story, key actions, character and prop states, the full-frame picture, and the sound across edit points. Verify source dialogue, speaker, missed words, and lip sync; use focused transcription and listening if unclear. Record the actual versions, defect timestamps and impact, and the repair outcome. Mark checks without evidence as unverified.
