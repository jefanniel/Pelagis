#!/bin/sh
# Run before building a deployment: sh scripts/deploy_check.sh [.env]
#
# A public demo (PELAGIS_DEMO_DATA=1) with the agent off starts without an error:
# mandates are accepted, then nothing ever happens. This stops it instead.
set -eu

ENV_FILE="${1:-.env}"

if [ ! -f "$ENV_FILE" ]; then
  echo "DEPLOY CHECK FAILED: $ENV_FILE not found. Copy .env.example and fill it in." >&2
  exit 1
fi

# The last assignment wins, as in Compose. Drops CR, quotes, and a trailing comment.
value() {
  sed -n "s/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}$1[[:space:]]*=//p" "$ENV_FILE" | tail -n 1 \
    | tr -d '\r' | sed -e 's/[[:space:]]#.*$//' -e "s/[\"' 	]//g" | tr '[:upper:]' '[:lower:]'
}

is_on() {
  case "$(value "$1")" in
    1|true|yes|on|t|y) return 0 ;;
    *) return 1 ;;
  esac
}

failed=0
if is_on PELAGIS_DEMO_DATA; then
  for key in PELAGIS_AGENT_ENABLED PELAGIS_AGENT_WORKER_ENABLED; do
    if ! is_on "$key"; then
      echo "DEPLOY CHECK FAILED: $key must be 1 in $ENV_FILE when PELAGIS_DEMO_DATA=1; without it the agent never runs." >&2
      failed=1
    fi
  done
fi

if [ "$failed" -eq 1 ]; then
  exit 1
fi
echo "deploy check passed"
