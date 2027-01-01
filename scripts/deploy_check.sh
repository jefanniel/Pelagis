#!/bin/sh
# Run before building a deployment: sh scripts/deploy_check.sh [.env]
#
# A public demo (PELAGIS_DEMO_DATA=1) with the agent off starts without an error:
# mandates are accepted, then nothing ever happens. This stops it instead.
#
# It also stops a model name that is longer than the column it is saved in: the
# site would start, then fail on every photo or agent run.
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

# fits KEY LIMIT COLUMN
fits() {
  configured="$(value "$1")"
  if [ "${#configured}" -gt "$2" ]; then
    echo "DEPLOY CHECK FAILED: $1 in $ENV_FILE is ${#configured} characters; $3 holds at most $2." >&2
    failed=1
  fi
}

# evals/tests/unit/test_deploy_check.py keeps these equal to apps/main_api/db/models.py.
fits PELAGIS_CV_MODEL_VERSION 160 predictions.model_version
fits PELAGIS_EMBEDDING_MODEL_NAME 160 knowledge_chunks.embedding_model
# Saved as provider/model/transport in 200 characters; the longest provider and
# transport with both slashes take 35.
for key in PELAGIS_AGENT_MODEL PELAGIS_LLM_MODEL PELAGIS_OPENCODE_GO_MODEL PELAGIS_GEMINI_MODEL; do
  fits "$key" 165 agent_runs.model
done

if [ "$failed" -eq 1 ]; then
  exit 1
fi
echo "deploy check passed"
