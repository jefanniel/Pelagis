#!/bin/sh
# Rewrite requirements/*.txt, the pinned versions the Docker images install.
# Needs uv. Run it after changing dependencies in pyproject.toml.
#
#   sh scripts/lock_requirements.sh            # keep current pins, add or drop what changed
#   sh scripts/lock_requirements.sh --upgrade  # move every package to its newest version
#
# Resolved for the images (Linux x86-64, Python 3.12), not for this machine.
set -eu
cd "$(dirname "$0")/.."

lock() { # output name, extra, torch build, then any uv options
  name=$1; extra=$2; backend=$3; shift 3
  uv pip compile pyproject.toml --extra "$extra" --torch-backend "$backend" \
    --python-version 3.12 --python-platform x86_64-manylinux_2_28 \
    --generate-hashes --no-annotate --quiet \
    --custom-compile-command "sh scripts/lock_requirements.sh" \
    -o "requirements/$name.txt" "$@"
}

lock api gemini cpu "$@"
lock cv cv cpu "$@"
lock cv-gpu cv cu126 "$@"
