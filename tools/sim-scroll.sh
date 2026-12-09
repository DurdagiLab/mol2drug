#!/usr/bin/env bash
# Scroll the booted simulator by dragging with INTERMEDIATE points.
#
#   tools/sim-scroll.sh <x> <from-y> <to-y> [steps]   # device points
# A two-point drag (down, move, up) is delivered as a teleport and React Native's
# ScrollView ignores it: the pan responder needs successive moves to see velocity.
set -euo pipefail
DEV_W=${DEV_W:-393}; DEV_H=${DEV_H:-852}
geom=$(osascript -e 'tell application "System Events" to tell process "Simulator" to get {position, size} of window 1' | tr -d ' ')
IFS=, read -r WX WY WW WH <<<"$geom"
OX=$(( WX + (WW - DEV_W) / 2 )); OY=$(( WY + WH - DEV_H ))
X=${1:?x}; Y1=${2:?from}; Y2=${3:?to}; STEPS=${4:-12}
ax=$(( OX + X ))
cmds=("m:$ax,$(( OY + Y1 ))" "dd:$ax,$(( OY + Y1 ))" "w:80")
for ((i=1;i<=STEPS;i++)); do
  y=$(( Y1 + (Y2 - Y1) * i / STEPS ))
  cmds+=("m:$ax,$(( OY + y ))" "w:16")
done
cmds+=("w:60" "du:$ax,$(( OY + Y2 ))")
cliclick "${cmds[@]}" >/dev/null
