#!/usr/bin/env bash
# Restore a data set directory (manifest, index, documents and records) from the latest data-* release:
#   tools/restore-dataset.bash DIR
# Needs gh with a token that can read releases. Fails if there is no data release, or the latest has no index.json
# (releases made before index.json was published don't), since refresh.py --offline-index needs it. The records come as
# JSON Lines only: refresh.py writes the Parquet files from them.
set -euo pipefail

dataset=${1:?usage: restore-dataset.bash DIR}
tag=$("$(dirname "$0")/latest-data-release.bash")
if [ -z "$tag" ]; then
  echo "No data release to restore from" >&2
  exit 1
fi
echo "Restoring $dataset from $tag"
mkdir -p "$dataset"
gh release download "$tag" --pattern manifest.json --pattern index.json --pattern documents.tar.gz --dir "$dataset"
gh release download "$tag" --pattern '*.jsonl.gz' --dir "$dataset/records"
if [ ! -f "$dataset/index.json" ]; then
  echo "$tag has no index.json; run the refresh workflow so the next release carries one" >&2
  exit 1
fi
tar -xzf "$dataset/documents.tar.gz" -C "$dataset" --no-same-owner documents
rm "$dataset/documents.tar.gz"
