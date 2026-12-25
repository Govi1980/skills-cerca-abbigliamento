#!/usr/bin/env bash
# Se la PR tocca il plugin (skills/ o .claude-plugin/), la versione deve essere maggiore di ogni tag esistente.
# Uso: versione.sh <ramo base>
set -euo pipefail
if git diff --quiet "$1...HEAD" -- skills .claude-plugin; then echo "plugin non toccato"; exit 0; fi
v=$(python3 -c 'import json; print(json.load(open(".claude-plugin/plugin.json"))["version"])')
ultima=$(git tag -l 'v*' | sed -nE 's/^v([0-9]+(\.[0-9]+)*)$/\1/p' | sort -V | tail -1)
if [ "$v" = "$ultima" ] || [ "$(printf '%s\n%s\n' "$ultima" "$v" | sort -V | tail -1)" != "$v" ]; then
  echo "::error::versione $v gia' usata o non successiva a $ultima: alzala in .claude-plugin/plugin.json"
  exit 1
fi
echo "versione $v ok (ultima: $ultima)"
