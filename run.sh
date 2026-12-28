#!/usr/bin/env bash
# PLE runner. All caches, reports, credentials and run directories live outside the entry.
set -eo pipefail
root=$(cd "$(dirname "$0")" && pwd -P)
parent=$(dirname "$root")
kit="$parent/ple"
pin=40357c967e22240509792623c54ffd4a61e044d3
cd "$root"

case "${1:-help}" in
  test)
    exec uv run --no-project --python 3.12 --with-requirements requirements.txt \
      --with pymupdf --with openpyxl --with ezdxf python -m unittest discover -s tests -v ;;
  setup)
    if [ ! -d "$kit" ]; then
      git init -q "$kit"
      git -C "$kit" fetch --depth=1 https://github.com/google-research/ple.git "$pin"
      git -C "$kit" checkout -q --detach "$pin"
    fi
    [ -f "$kit/kit/spec.py" ] || { echo "Expected Google's PLE kit in $kit" >&2; exit 1; }
    uv run --directory "$kit" --python 3.12 python -m kit validate "$root"
    envdir="$parent/.rivet-harbor"
    if [ ! -x "$envdir/bin/python" ]; then uv venv --python 3.12 "$envdir"; fi
    uv pip install --python "$envdir/bin/python" harbor==0.20.0 websockets
    PYTHONPATH="$kit" "$envdir/bin/python" -c 'import kit.harbor_agent, websockets'
    exit ;;
  validate|check|pilot|full|artifacts|compare) ;;
  *) echo 'Usage: ./run.sh test | setup | validate | check | pilot | full | artifacts | compare MODEL CALLS'
     exit 2 ;;
esac

cd "$kit"
entry="$root"
config=()
if [ -f "$parent/local.env" ]; then config=(--env-file "$parent/local.env"); fi
if [ -x "$parent/.rivet-harbor/bin/harbor" ]; then export HARBOR="$parent/.rivet-harbor/bin/harbor"; fi
run_ple() { uv run --python 3.12 python "$@"; }
case "$1" in
  validate|artifacts) run_ple -m kit "$1" "$entry"; exit ;;
  check) run_ple -m kit check "$entry" --cancel-test "${config[@]}"; exit ;;
esac

# Comparing in a disposable clone keeps the target config and artifact digest intact.
options=()
case "$1" in
  pilot) options=(--tasks data-hall-mep-routing --no-export) ;;
  compare)
    if [ "$#" != 3 ] || ! [[ "$2" =~ ^[a-z0-9.-]+$ && "$3" =~ ^[1-9][0-9]*$ ]]; then
      echo 'Example: ./run.sh compare claude-opus-5-5 180' >&2; exit 2
    fi
    entry=$(mktemp -d "$parent/rivet-comparison.XXXXXXXX")
    echo "Comparison copy at $entry"
    git clone -q --no-local "$root" "$entry"
    run_ple - "$entry/submission.yaml" "$2" "$3" <<'PY'
from pathlib import Path
import sys
import yaml

path = Path(sys.argv[1])
settings = yaml.safe_load(path.read_text())
settings["model_api"] = "google-cloud/" + sys.argv[2]
settings["env"]["RIVET_TARGET"] = sys.argv[2]
settings["env"]["MAX_CALLS"] = sys.argv[3]
settings["name"] = "rivet-comparison"
path.write_text(yaml.safe_dump(settings, sort_keys=False))
PY
    options=(--no-export) ;;
esac
run_ple -m kit validate "$entry"
run_ple eval/run.py "$entry" --trials 1 "${config[@]}" "${options[@]}"
if [ "$1" = full ]; then run_ple -m kit artifacts "$entry"; fi
