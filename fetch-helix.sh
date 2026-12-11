#!/bin/sh
# Checks out Helix's languages.toml, plus any extra paths, at $HELIX_REV into DIR.
#   fetch-helix.sh DIR [PATH...]
set -eu
# Git Bash on Windows would otherwise turn /languages.toml into a Windows path.
export MSYS_NO_PATHCONV=1
case "$HELIX_REV" in
    *[!0-9a-f]* | "") echo "HELIX_REV must be a full commit hash" >&2; exit 1 ;;
esac
[ ${#HELIX_REV} -eq 40 ] || { echo "HELIX_REV must be a full commit hash" >&2; exit 1; }

dir=$1
shift
git init -q "$dir"
patterns=/languages.toml
for path in "$@"; do patterns="$patterns /$path"; done
# shellcheck disable=SC2086
git -C "$dir" sparse-checkout set --no-cone $patterns
git -C "$dir" fetch -q --depth 1 --filter=blob:none https://github.com/helix-editor/helix "$HELIX_REV"
git -C "$dir" checkout -q FETCH_HEAD
