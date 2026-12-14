#!/bin/sh
# Regenerate the pinned schema from a checked-out upstream tag (with its juce_organicui submodule initialised).
#   build_schema.sh /path/to/BlinderKitten-checkout
set -e
SRC="$1"; HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$HERE/../skills/blinderkitten-show/references/schema"
TMP="$(mktemp -d)"
python3 -I "$HERE/extract_model.py" "$SRC" "$TMP/model.json"
rm -rf "$OUT"; mkdir -p "$OUT"
python3 -I "$HERE/emit_schema.py" "$TMP/model.json" "$OUT" "$SRC"
{
  echo "tag: $(git -C "$SRC" describe --tags --exact-match 2>/dev/null || echo UNTAGGED)"
  echo "commit: $(git -C "$SRC" rev-parse HEAD)"
  echo "juce_organicui: $(git -C "$SRC/Modules/juce_organicui" rev-parse HEAD)"
  echo "extractor: maintainers/ at $(git -C "$HERE" rev-parse --short HEAD 2>/dev/null || echo unknown)"
} > "$OUT/STAMP"
rm -rf "$TMP"; cat "$OUT/STAMP"
