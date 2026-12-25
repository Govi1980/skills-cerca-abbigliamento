#!/usr/bin/env bash
# Crea tag e release vX.Y.Z se la versione di plugin.json non ce l'ha ancora.
# Titolo: oggetto del commit (senza "(#N)"). Note: sezione "## Cosa cambia" della PR, altrimenti corpo del commit.
set -euo pipefail
v=v$(python3 -c 'import json; print(json.load(open(".claude-plugin/plugin.json"))["version"])')
if gh release view "$v" >/dev/null 2>&1; then echo "$v esiste gia'"; exit 0; fi
titolo=$(git log -1 --format=%s | sed -E 's/ \(#[0-9]+\)$//')
case "$titolo" in "$v - "*) ;; *) titolo="$v - $titolo" ;; esac
note=$(gh api "repos/$GITHUB_REPOSITORY/commits/$GITHUB_SHA/pulls" --jq '.[0].body // ""' \
  | tr -d '\r' | awk '/^## /{dentro = ($0 == "## Cosa cambia"); next} dentro && !/^(🤖|https:\/\/claude\.ai)/')
[ -n "${note//[[:space:]]/}" ] || note=$(git log -1 --format=%b)
gh release create "$v" --target "$GITHUB_SHA" --title "$titolo" --notes "$note"
