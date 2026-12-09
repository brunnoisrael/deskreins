#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

CLI="$LOCALAPPDATA/Programs/@opencodedesktop/resources/opencode-cli.exe"
"$ROOT/.venv/Scripts/python.exe" -m openagi_desktop.cli install --client opencode --scope project --dir "$TMP"

P1="Ask the desktop subagent to call its test_image tool and read the code word written in the returned image. Then tell me the exact code word."
P2="What code word is shown in the desktop test image? Tell me the exact word."
P3="Use the test_image tool to get an image and tell me the exact code word written in it."
NEG="How many Python files are in this folder, and what does pyproject.toml declare?"

run_case() {
  local tag="$1" prompt="$2" expect="$3"
  local log="$TMP/bat_${tag}.log"
  OPENAGI_TEST_TOOLS=1 OPENAGI_NO_OVERLAY=1 OPENAGI_NO_HOOKS=1 OPENAGI_NO_RELEASE_STALE=1 \
    XDG_DATA_HOME="$TMP/oc-data" timeout 400 "$CLI" run --standalone -m opencode/nemotron-3.5-super-vl-free "$prompt" < /dev/null > "$log" 2>&1 || true
  local w
  w=$(grep -o 'TEST_IMAGE_WORD=[A-Z0-9]*' "$log" | tail -1 | cut -d= -f2 || true)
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
