#!/usr/bin/env bash
# Hook PostToolUse: dopo la modifica di un .py del plugin lancia i test (circa 1 secondo). Uscita 2 = errore a Claude.
f=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))')
case "$f" in "$CLAUDE_PROJECT_DIR"/*.py) ;; *) exit 0 ;; esac
cd "$CLAUDE_PROJECT_DIR" || exit 0
out=$(python3 -m unittest discover -s tests 2>&1) || { echo "$out" | tail -30 >&2; exit 2; }
