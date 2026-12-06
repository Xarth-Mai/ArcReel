---
name: adapt-custom-endpoint
description: Write, validate, preview, test, or save an ArcReel endpoint for an image or video provider using JSON submission and polling.
---

# Adapt a custom endpoint

Use `scripts/custom_endpoint.py` and the shared ArcReel validator and API.

1. Read the provider's supplied docs, or ask for submission, polling and response examples. Verify JSON submit-then-poll. Signed authentication, multipart requests, and unsupported media-based routing need another integration.
2. Follow the [definition format](references/definition-format.md). Prepare definition and test parameters as JSON, plus real provider response samples. Reference an installed `provider_id` for credentials; keep API keys out of files, command arguments and replies.
3. Run `validate <definition.json>` until `errors` is empty. Resolve warnings or explain them, including a non-`direct` `schema_version.level`. Use `hints` for test URL and model. Run `check-response` for submit, poll, and any separate result endpoint.
4. Run `preview-request` and inspect URL, method, masked headers, body and media summaries. Supply required media through `--start-image`, `--end-image`, `--reference-images` and `--reference-audio-files`.
5. A real trial can cost money. Run `trial-run … --confirm-cost` only after explicit authorization, then poll `trial-status <run-id>`. Report request, response, extracted values and errors. Save an unverified definition only by explicit request.
6. Revalidate, then `save` as a new endpoint or a copy if the same author and name already exist. Use `save … --endpoint-id <id> --confirm-overwrite` only after explicit overwrite authorization. Verify the returned `ce-<id>`.

Run the script from the workspace root. It reads `.arcreel/settings.json` from `setup-arcreel-skills` and uses `mcp_url` to derive `/api/v1`. Run setup if missing; do not fall back to localhost. With `ARCREEL_EMBEDDED_AGENT=1`, prefer `ARCREEL_API_BASE` and `ARCREEL_API_TOKEN`. The JWT expires after 15 minutes; a 401 requires a new session. A local deployment with `AUTH_ENABLED=false` can omit the token.
