"""Shared helpers for the stdlib unittest suite (python3 -m unittest discover -s tests)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
DBCORE = WORK / "web" / "dbcore.js"
if str(WORK) not in sys.path:
    sys.path.insert(0, str(WORK))

NODE = shutil.which("node")


def js_literal(source: str, name: str) -> str:
    """Text of the object literal in `const NAME={...}` (balanced braces)."""
    start = source.index(f"const {name}=") + len(f"const {name}=")
    depth = 0
    for i in range(start, len(source)):
        ch = source[i]
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
    raise ValueError(name)


def js_const(name: str, path: Path = DBCORE):
    """Evaluate a constant object literal from a JS file with node -> Python value."""
    lit = js_literal(path.read_text(encoding="utf-8"), name)
    out = subprocess.run([NODE, "-e", f"process.stdout.write(JSON.stringify(({lit})))"],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def run_node(script: str) -> str:
    return subprocess.run([NODE, "-e", script], check=True, capture_output=True, text=True,
                          cwd=ROOT).stdout
