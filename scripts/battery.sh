#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/.venv/Scripts/python.exe"

WIN_TMP="$("$PY" -c "import tempfile; print(tempfile.mkdtemp())" | tr -d '\r')"
WIN_LOCALAPPDATA="$("$PY" -c "import os; print(os.environ['LOCALAPPDATA'])" | tr -d '\r')"

if command -v wslpath >/dev/null 2>&1; then
  TMP="$(wslpath -u "$WIN_TMP")"
  CLI="$(wslpath -u "$WIN_LOCALAPPDATA")/Programs/@opencodedesktop/resources/opencode-cli.exe"
elif command -v cygpath >/dev/null 2>&1; then
  TMP="$(cygpath -u "$WIN_TMP")"
  CLI="$(cygpath -u "$WIN_LOCALAPPDATA")/Programs/@opencodedesktop/resources/opencode-cli.exe"
else
  TMP="$WIN_TMP"
  CLI="$WIN_LOCALAPPDATA/Programs/@opencodedesktop/resources/opencode-cli.exe"
fi

cleanup() { "$PY" -c "import shutil, sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" "$WIN_TMP"; }
trap cleanup EXIT

if [ ! -f "$CLI" ]; then echo "missing opencode-cli at $CLI" >&2; exit 1; fi

"$PY" -m deskreins.cli install --client opencode --scope project --dir "$WIN_TMP"

P1="Ask the desktop subagent to call its test_image tool and read the code word written in the returned image. Then tell me the exact code word."
P2="What code word is shown in the desktop test image? Tell me the exact word."
P3="Use the test_image tool to get an image and tell me the exact code word written in it."
NEG="How many Python files are in this folder, and what does pyproject.toml declare?"

export DESKREINS_TEST_TOOLS=1 DESKREINS_NO_OVERLAY=1 DESKREINS_NO_HOOKS=1 DESKREINS_NO_RELEASE_STALE=1
export DESKREINS_TEST_WORD_LOG="$WIN_TMP\\words.log"
export XDG_DATA_HOME="$WIN_TMP\\oc-data"
export WSLENV="XDG_DATA_HOME:DESKREINS_TEST_TOOLS:DESKREINS_TEST_WORD_LOG:DESKREINS_NO_OVERLAY:DESKREINS_NO_HOOKS:DESKREINS_NO_RELEASE_STALE"

run_case() {
  local tag="$1" prompt="$2" expect="$3"
  local log="$TMP/bat_${tag}.log"
  : > "$TMP/words.log"
  timeout 400 "$CLI" run --standalone -m opencode/nemotron-3.5-super-vl-free "$prompt" < /dev/null > "$log" 2>&1 || true
  local w
  w=$(grep -o 'TEST_IMAGE_WORD=[A-Z0-9]*' "$TMP/words.log" | tail -1 | cut -d= -f2 || true)
  if [ "$expect" = "neg" ]; then
    if [ -z "$w" ]; then echo "$tag: PASS (no server call)"; else echo "$tag: FAIL (unexpected server call $w)"; fi
  else
    if [ -n "$w" ] && grep -q "$w" "$log"; then echo "$tag: PASS ($w)"; else echo "$tag: FAIL (word=${w:-none})"; fi
  fi
}

cd "$TMP"
for i in 1 2 3; do
  run_case "P1_$i" "$P1" pos
  run_case "P2_$i" "$P2" pos
  run_case "P3_$i" "$P3" pos
done
run_case "NEG1" "$NEG" neg
run_case "NEG2" "List the files in this directory." neg
