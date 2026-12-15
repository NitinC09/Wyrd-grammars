#!/bin/sh
# Publishes the archives in DIR, with their checksums, as release v$VERSION.
# A published version is never replaced, since Wyrd pins its checksums; a rebuild
# gets the next patch version instead.
#   publish.sh DIR
set -eu
case "$VERSION" in
    *[!0-9.]* | .* | *. | *..*) echo "VERSION must look like 0.1.0" >&2; exit 1 ;;
esac
[ "$(printf %s "$VERSION" | tr -cd . | wc -c)" -eq 2 ] ||
    { echo "VERSION must look like 0.1.0" >&2; exit 1; }
tag="v$VERSION"
cd "$1"
sha256sum -- *.tar.gz > SHA256SUMS

# gh release hides why GitHub refused a request, so look the release up directly.
if found=$(gh api "repos/{owner}/{repo}/releases/tags/$tag" --jq .id 2>&1); then
    echo "$tag is already published; use the next patch version" >&2
    exit 1
fi
case "$found" in
    *"Not Found"*) ;;
    *)
        echo "looking up $tag failed: $found" >&2
        gh api rate_limit --jq '.resources.core | "API calls left: \(.remaining) of \(.limit), resets \(.reset | todate)"' >&2
        exit 1 ;;
esac
# Tag the commit that was built, not whatever the default branch points at.
gh release create "$tag" --target "$GITHUB_SHA" --title "Wyrd grammars $VERSION" --notes "Tree-sitter grammars and highlight queries for Wyrd ${VERSION%.*}, built from Helix $HELIX_REV.

Wyrd downloads the archive for its platform the first time it needs a grammar, and Helix's themes once, and checks each against the checksums pinned in its own repository. Each grammar archive carries THIRD_PARTY_LICENSES.txt; the queries and themes are Helix's, under MPL-2.0." -- *.tar.gz SHA256SUMS
