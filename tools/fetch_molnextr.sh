#!/usr/bin/env bash
# Fetch the MolNexTR checkpoint, resuming until it is complete.
#
#     tools/fetch_molnextr.sh [destination]
#     export MOLNEXTR_CKPT="$HOME/models/molnextr_best.pth"   # then start the OCSR service
#
# The service downloads this itself through huggingface_hub, which is the normal path. This script
# exists because that path failed twice here on a slow link: the Xet transfer backend hung at 94 KB,
# and the classic HTTP fallback stalled at exactly 50 MiB with the connection still open, so there
# was nothing to time out. 1.13 GB over a connection that drops mid-transfer needs byte-range
# resume and patience, which is all this is.
#
# Weights: Apache-2.0 on HuggingFace; the Zenodo deposit of the same file is CC BY 4.0.
# Chen Y et al. MolNexTR: a generalized deep learning model for molecular image recognition.
# J Cheminform 2024.
set -euo pipefail

URL="https://huggingface.co/datasets/CYF200127/MolNexTR/resolve/main/molnextr_best.pth"
EXPECTED_BYTES=1134334833
# Git-LFS object id of the file on HuggingFace, which is the SHA-256 of its contents
# (`/api/datasets/CYF200127/MolNexTR/tree/main` -> lfs.oid). The right size is NOT evidence the
# bytes are right: this download resumed across a dozen dropped connections and one server that
# ignored a Range request, and a checkpoint that is subtly corrupt does not fail to load. Torch
# would either raise somewhere unhelpful or, worse, load with `strict=False` semantics somewhere
# and quietly predict nonsense.
EXPECTED_SHA256=5990bc19aaafa5cf44e9d04e06fb8e2b5aea50c66e1e925f662bdff7d2a6422c
DEST="${1:-$HOME/models/molnextr_best.pth}"

mkdir -p "$(dirname "$DEST")"
size() { [ -f "$1" ] && stat -f %z "$1" 2>/dev/null || stat -c %s "$1" 2>/dev/null || echo 0; }

attempt=0
stuck=0
while [ "$(size "$DEST")" -lt "$EXPECTED_BYTES" ]; do
  attempt=$((attempt + 1))
  have=$(size "$DEST")
  printf '%s attempt %d: %s of %s bytes\n' "$(date +%H:%M:%S)" "$attempt" "$have" "$EXPECTED_BYTES"

  # NO --retry here, on purpose. curl's own retry re-sends the Range it was given when the command
  # started, so after a dropped connection it rewinds the file to that offset and overwrites
  # everything since: this download went from 114 MB back to 56 MB before that was spotted. The
  # loop around this call is the retry, and it re-reads the file size every time.
  #
  # -C - resumes at the byte already on disk. --speed-limit ends a connection that has gone quiet
  # but is still open, which is the failure that needed this script at all. --http1.1 avoids the
  # "HTTP/2 stream was not closed cleanly: CANCEL" this CDN kept returning.
  curl -fL --http1.1 --speed-limit 10240 --speed-time 60 -C - -o "$DEST" "$URL" || true

  now=$(size "$DEST")
  [ "$now" -ge "$EXPECTED_BYTES" ] && break
  # A rewind means the server ignored the Range request; starting over beats appending to a file
  # whose bytes no longer line up.
  if [ "$now" -lt "$have" ]; then
    printf '  rewound (%s -> %s); starting over\n' "$have" "$now"
    rm -f "$DEST"
  elif [ "$now" -eq "$have" ]; then
    stuck=$((stuck + 1))
    [ "$stuck" -ge 20 ] && { echo "No progress in 20 attempts; giving up." >&2; exit 1; }
  else
    stuck=0
  fi
  sleep 5
done

printf 'Downloaded %s bytes; verifying SHA-256 (this reads 1.1 GB, give it a moment)...\n' \
       "$(size "$DEST")"
if command -v shasum >/dev/null; then
  actual=$(shasum -a 256 "$DEST" | cut -d' ' -f1)
else
  actual=$(sha256sum "$DEST" | cut -d' ' -f1)
fi

if [ "$actual" != "$EXPECTED_SHA256" ]; then
  echo "CHECKSUM MISMATCH" >&2
  echo "  expected $EXPECTED_SHA256" >&2
  echo "  actual   $actual" >&2
  echo "The file is corrupt. Delete it and run this script again:" >&2
  echo "  rm -f \"$DEST\" && $0 \"$DEST\"" >&2
  exit 1
fi

printf 'Complete and verified: %s\n  sha256 %s\n' "$DEST" "$actual"
echo "Point the service at it:  export MOLNEXTR_CKPT=\"$DEST\""
