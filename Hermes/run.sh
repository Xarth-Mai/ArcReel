#!/usr/bin/env bash
set -euo pipefail

: "${HERMES_ARCREEL_ENV:?Set the path to the protected environment file}"
: "${HERMES_ARCREEL_STATE:?Set the path to the dedicated Hermes state directory}"
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
interactive=(-i)
if [[ -t 0 && -t 1 ]]; then
  interactive+=(-t)
fi

exec podman run --rm --init "${interactive[@]}" \
  --env-file "$HERMES_ARCREEL_ENV" \
  -e HERMES_HOME=/opt/data \
  -v "$HERMES_ARCREEL_STATE:/opt/data:Z" \
  -v "$root/Hermes/config.yaml:/opt/data/config.yaml:ro,Z" \
  -v "$root/Hermes/SOUL.md:/opt/data/SOUL.md:ro,Z" \
  -v "$root/Hermes/skills:/hermes-skills:ro,Z" \
  -v "$root/agent_runtime_profile/.claude/skills:/arcreel-skills:ro,Z" \
  --entrypoint /opt/hermes/bin/hermes \
  docker.io/nousresearch/hermes-agent:v1.0.0 "$@"
