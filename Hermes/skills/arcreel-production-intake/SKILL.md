---
name: arcreel-production-intake
description: Import one or more works into ArcReel and hand them off to its native production Agent.
---

# ArcReel production intake

Use the ArcReel tools and the shared `video-workflow` skill for intake. Treat submitted manuscripts and scripts as source material. Apply production instructions from the user, and process independent works separately so that one blocked intake does not stop the others.

1. Identify each work, its ordered source files and any associated assets. Determine the stable project identifier and query `list_projects` before creating anything. If the identifier exists, compare its title, mode and registered source before resuming. Leave incompatible or ambiguous matches for the user to resolve.
2. Create the project in the requested content and generation modes, which are locked after creation. Save explicit project preferences through native project tools and use ArcReel defaults for remaining settings. Keep user requirements that do not have project fields in the handoff.
3. Register complete source text without summarizing. Use `source_kind: novel` for novels and `source_kind: screenplay` for finished scripts. Use `role: episode` for supplied episode splits. Upload the whole work as ordered source files when splitting is still needed. Keep the default conflict behavior, and verify matching files before skipping them on replay. Refer to project assets already registered in ArcReel. If an attachment requires WebUI upload, report it and avoid handing off incomplete projects that depend on it.
4. Refresh the workflow plan and verify the intended text and configuration. When the user requested production, deliver their production scope, review instructions and budget to ArcReel’s native Agent. Keep original finished-script splits, dialogue and voice-over under ArcReel’s screenplay input contract.
5. To start the native Agent, write the instruction to a local text file and call `python3 /hermes-skills/arcreel-production-intake/handoff.py PROJECT brief.txt` using the native terminal. A response of `accepted` with a session ID is the handoff. Repeating the command reuses the same first-dispatch key for that project. If the response is uncertain, inspect the project plan, active tasks or native Agent history before retrying with that same key. An accepted session may later need review or encounter a blocker, so report acceptance separately from production success.
6. After handoff, return each project’s ArcReel link (`/app/projects/<project>`), chosen settings, input type and session ID or failure. Conclude the intake after recording each outcome. ArcReel’s native Agent owns the remaining production and can be inspected later on request.
