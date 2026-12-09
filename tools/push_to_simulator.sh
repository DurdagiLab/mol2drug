#!/usr/bin/env bash
# Put images from a Mac folder into the booted iOS simulator's photo library.
#
#     tools/push_to_simulator.sh paper_images/
#     tools/push_to_simulator.sh one.png another.jpg
#
# The simulator cannot see the Mac's filesystem, so a folder of test figures is invisible to the
# app until it is copied in. `xcrun simctl addmedia` is the only route, and it reaches the photo
# library only — the Files app cannot be populated this way, because its file provider indexes its
# own storage and ignores anything dropped into that directory from outside. Testing the Files
# picker therefore needs a real device, where the images can be saved to Files normally.
#
# The app reads these with the "Photos" button.
set -euo pipefail

if [ $# -eq 0 ]; then
  echo "usage: $0 <folder | image...>" >&2
  exit 2
fi

if ! xcrun simctl list devices booted | grep -q "(Booted)"; then
  echo "No simulator is booted. Start one first (open -a Simulator)." >&2
  exit 1
fi

files=()
for arg in "$@"; do
  if [ -d "$arg" ]; then
    while IFS= read -r f; do files+=("$f"); done < <(
      find "$arg" -maxdepth 1 -type f \
        \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.heic' -o -iname '*.webp' \) \
        | sort
    )
  elif [ -f "$arg" ]; then
    files+=("$arg")
  else
    echo "skipping (not found): $arg" >&2
  fi
done

if [ ${#files[@]} -eq 0 ]; then
  echo "No images found." >&2
  exit 1
fi

xcrun simctl addmedia booted "${files[@]}"
echo "Added ${#files[@]} image(s) to the simulator's photo library:"
printf '  %s\n' "${files[@]##*/}"
echo
echo "They appear at the top of the picker under the app's \"Photos\" button."
