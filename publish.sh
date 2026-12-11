#!/bin/sh
# Uploads everything in DIR to the release for $HELIX_REV and NAME, creating it
# if needed. Releases are named helix-<first 12 of the commit>-<NAME>.
#   publish.sh NAME DIR
set -eu
tag="helix-$(printf %s "$HELIX_REV" | cut -c1-12)-$1"
gh release view "$tag" >/dev/null 2>&1 ||
    gh release create "$tag" --title "$tag" --notes "Built from Helix $HELIX_REV."
gh release upload "$tag" "$2"/* --clobber
