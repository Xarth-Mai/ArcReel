#!/usr/bin/env bash
set -euo pipefail

: "${HERMES_ARCREEL_ENV:?Set the path to the protected environment file}"
: "${HERMES_ARCREEL_STATE:?Set the path to the dedicated Hermes state directory}"
interactive=(-i)
if [[ -t 0 && -t 1 ]]; then
  interactive+=(-t)
fi

exec podman run --rm --init "${interactive[@]}" \
  --userns keep-id:uid=10000,gid=10000 --user 10000:10000 \
  --env-file "$HERMES_ARCREEL_ENV" \
  -e HERMES_HOME=/opt/data \
  -v "$HERMES_ARCREEL_STATE:/opt/data:Z" \
  --entrypoint /opt/hermes/bin/hermes \
  docker.io/nousresearch/hermes-agent:v1.0.0 "$@"
