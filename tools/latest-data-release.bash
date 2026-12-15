#!/usr/bin/env bash
# Print the tag of the latest data-* release, or nothing when there is none. Needs gh with a token that can read releases.
set -euo pipefail

gh release list --exclude-drafts --limit 1000 --json tagName,createdAt \
  --jq '[.[] | select(.tagName | startswith("data-"))] | sort_by(.createdAt) | last | .tagName // empty'
