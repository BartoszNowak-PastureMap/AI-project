#!/usr/bin/env python3
"""PreToolUse hook: block any modification/removal under ledgerline-data-room/."""
import json, os, re, sys

PROTECTED_NAME = "ledgerline-data-room"
root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
PROTECTED = os.path.realpath(os.path.join(root, PROTECTED_NAME))

def deny(msg):
    print(f"BLOCKED: {msg} ({PROTECTED_NAME}/ is read-only for Claude.)", file=sys.stderr)
    sys.exit(2)

def is_protected(path, cwd):
    if not path:
        return False
    p = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
    return p == PROTECTED or p.startswith(PROTECTED + os.sep)

data = json.load(sys.stdin)
tool = data.get("tool_name", "")
inp = data.get("tool_input", {}) or {}
cwd = data.get("cwd") or root

if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
    path = inp.get("file_path") or inp.get("notebook_path")
    if is_protected(path, cwd):
        deny(f"{tool} on {path} is not allowed")

elif tool == "Bash":
    cmd = inp.get("command", "")
    if PROTECTED_NAME in cmd:
        mutating = re.compile(
            r"(\brm\b|\brmdir\b|\bmv\b|\bcp\b|\binstall\b|\btouch\b|\btruncate\b|\bshred\b|\bdd\b|"
            r"\bchmod\b|\bchown\b|\bln\b|\btee\b|\bsed\b[^|;&]*\s-\w*i|\bperl\b[^|;&]*\s-\w*i|"
            r"\bmkdir\b|\bunlink\b|\brsync\b|\bgit\s+(rm|mv|checkout|restore|clean|reset|stash|apply|add)\b|"
            r"\bfind\b[^|;&]*(-delete|-exec)|>|\bpython3?\b|\bnode\b|\bsh\b|\bbash\b)"
        )
        if mutating.search(cmd):
            deny("Bash command referencing the data room looks like it modifies it")
    # also catch `cd ledgerline-data-room && <mutating cmd>` style via cwd already inside
    if is_protected(cwd, cwd) and re.search(r"(\brm\b|\bmv\b|\bcp\b|\btee\b|\btouch\b|\btruncate\b|\bsed\b[^|;&]*\s-\w*i|>)", cmd):
        deny("Bash command run inside the data room looks like it modifies it")

sys.exit(0)
