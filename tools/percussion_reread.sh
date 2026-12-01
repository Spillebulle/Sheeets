#!/usr/bin/env bash
# Read a copied percussion work folder again with another evidence model and
# hold it against the run it was copied from.
#   tools/percussion_reread.sh <model.pt> <base workdir> <new workdir> [picked dir]
set -e
model="$1"; base="$2"; new="$3"; picked="${4:-fleet/datasets/pdmx/picked}"
PY="${SHEEETS_PYTHON:-C:/Users/spill/.venvs/sheeets/Scripts/python.exe}"
export SHEEETS_COPISTERIA_MODEL="$model"
"$PY" tools/percussion.py --two --picked "$picked" --workdir "$new" --tag clean > "$new/run-clean.txt" 2>&1
"$PY" tools/percussion.py --two --picked "$picked" --workdir "$new" --degrade photocopy --tag photocopy > "$new/run-photocopy.txt" 2>&1
unset SHEEETS_COPISTERIA_MODEL
"$PY" tools/percussion_compare.py "$base" "$new" --tag clean > "$new/compare-clean.txt"
"$PY" tools/percussion_compare.py "$base" "$new" --tag photocopy > "$new/compare-photocopy.txt"
tail -3 "$new/compare-clean.txt" "$new/compare-photocopy.txt"
