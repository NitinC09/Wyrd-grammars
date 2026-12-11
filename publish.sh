#!/bin/sh
# Publishes the archives in DIR, with their checksums, as the release for
# $HELIX_REV, named helix-<first 12 of the commit>. A rebuild replaces its files.
#   publish.sh DIR
set -eu
tag="helix-$(printf %s "$HELIX_REV" | cut -c1-12)"
cd "$1"
sha256sum -- *.tar.gz > SHA256SUMS

# gh release hides why GitHub refused a request, so look the release up directly.
if ! found=$(gh api "repos/{owner}/{repo}/releases/tags/$tag" --jq .id 2>&1); then
    case "$found" in
        *"Not Found"*) found= ;;
        *)
            echo "looking up $tag failed: $found" >&2
            gh api rate_limit --jq '.resources.core | "API calls left: \(.remaining) of \(.limit), resets \(.reset | todate)"' >&2
            exit 1 ;;
    esac
fi
if [ -n "$found" ]; then
    gh release upload "$tag" -- *.tar.gz SHA256SUMS --clobber
else
    gh release create "$tag" --title "$tag" \
        --notes "Grammars and queries built from Helix $HELIX_REV." -- *.tar.gz SHA256SUMS
fi
