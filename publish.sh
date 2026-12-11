#!/bin/sh
# Publishes the archives in DIR, with their checksums, as the release for
# $HELIX_REV, named helix-<first 12 of the commit>. A rebuild replaces its files.
#   publish.sh DIR
set -eu
tag="helix-$(printf %s "$HELIX_REV" | cut -c1-12)"
cd "$1"
sha256sum -- *.tar.gz > SHA256SUMS
if gh release view "$tag" >/dev/null 2>&1; then
    gh release upload "$tag" -- *.tar.gz SHA256SUMS --clobber
else
    gh release create "$tag" --title "$tag" \
        --notes "Grammars and queries built from Helix $HELIX_REV." -- *.tar.gz SHA256SUMS
fi
