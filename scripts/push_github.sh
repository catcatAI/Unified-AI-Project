#!/usr/bin/env bash
# =============================================================================
# ANGELA-MATRIX: [L3] [β] [B] [L2]
# =============================================================================
# Push to GitHub with a Personal Access Token supplied via the environment.
# The token is never written into .git/config, a remote URL, or the shell log.
#
# Usage:
#   GITHUB_TOKEN=github_pat_xxx ./scripts/push_github.sh
#   # or with a classic PAT (needs repo scope):
#   GITHUB_TOKEN=ghp_xxx ./scripts/push_github.sh main

set -euo pipefail

branch="${1:-main}"

if [[ -z "${GITHUB_TOKEN:-}" ]]; then
  echo "GITHUB_TOKEN is not set. Create a PAT with repo access, then:" >&2
  echo "  GITHUB_TOKEN=<token> $0 ${branch}" >&2
  exit 2
fi

auth="$(printf 'x-access-token:%s' "${GITHUB_TOKEN}" | base64 -w0)"
git -c "http.extraheader=AUTHORIZATION: basic ${auth}" push origin "${branch}"
