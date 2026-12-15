#!/usr/bin/env python3
"""Dated backups of the data release assets, so a bad refresh can never destroy the only copy.

The daily workflow overwrites the `outputs-data` release assets (outputs.tar.gz,
birth_dates.json.enc) with --clobber. Before that, this script copies the previous assets
into the `outputs-backup` release under dated names, e.g. outputs-2026-12-15.tar.gz =
the state *before* the 2026-12-15 refresh. Uses the gh CLI; standard library only.

    python3 work/release_backup.py snapshot outputs.tar.gz birth_dates.json.enc
    python3 work/release_backup.py prune [--keep 14]       # newest N per name + every 1st of month
    python3 work/release_backup.py list
    python3 work/release_backup.py restore 2026-12-15 [--dir restore/]   # download one day

Restore (see docs/DEPLOYMENT.md): download the dated files, check them, then upload them
to `outputs-data` under the live names with --clobber.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RELEASE = "outputs-backup"
DATED_RE = re.compile(r"^(?P<stem>.+)-(?P<date>\d{4}-\d{2}-\d{2})(?P<ext>\..+)$")


def gh(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], check=check, text=True, capture_output=True)


def ensure_release() -> None:
    if gh("release", "view", RELEASE, check=False).returncode != 0:
        gh("release", "create", RELEASE, "--prerelease", "--title", "Data backups (dated, automatic)",
           "--notes", "Dated copies of the outputs-data assets taken before each refresh "
                      "(work/release_backup.py). birth_dates*.enc stay encrypted.")


def assets() -> list[str]:
    out = gh("release", "view", RELEASE, "--json", "assets", "-q", ".assets[].name").stdout
    return [line for line in out.splitlines() if line]


def dated_name(path: Path, day: str) -> str:
    name = path.name
    stem, dot, ext = name.partition(".")
    return f"{stem}-{day}{dot}{ext}"


def snapshot(files: list[Path], day: str) -> int:
    ensure_release()
    have = set(assets())
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            if not f.exists() or f.stat().st_size == 0:
                print(f"skip {f}: missing or empty")
                continue
            name = dated_name(f, day)
            if name in have:  # keep the first (pre-refresh) copy of the day
                print(f"keep existing {name}")
                continue
            dst = Path(tmp) / name
            shutil.copyfile(f, dst)
            gh("release", "upload", RELEASE, str(dst))
            print(f"backed up {f} -> {RELEASE}/{name}")
    return 0


def prune(keep: int) -> int:
    by_stem: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for name in assets():
        m = DATED_RE.match(name)
        if m:
            by_stem.setdefault((m["stem"], m["ext"]), []).append((m["date"], name))
    for (stem, ext), items in by_stem.items():
        items.sort(reverse=True)
        for i, (day, name) in enumerate(items):
            if i < keep or day.endswith("-01"):
                continue
            gh("release", "delete-asset", RELEASE, name, "--yes")
            print(f"pruned {name}")
    return 0


def restore(day: str, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    names = [n for n in assets() if (m := DATED_RE.match(n)) and m["date"] == day]
    if not names:
        print(f"no backup for {day}", file=sys.stderr)
        return 1
    for n in names:
        gh("release", "download", RELEASE, "--pattern", n, "--dir", str(out), "--clobber")
        print(f"downloaded {out / n}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("files", nargs="+", type=Path)
    s.add_argument("--date", default=dt.datetime.now(dt.timezone.utc).date().isoformat())
    p = sub.add_parser("prune")
    p.add_argument("--keep", type=int, default=14)
    sub.add_parser("list")
    r = sub.add_parser("restore")
    r.add_argument("date")
    r.add_argument("--dir", type=Path, default=Path("restore"))
    args = ap.parse_args()
    if args.cmd == "snapshot":
        return snapshot(args.files, args.date)
    if args.cmd == "prune":
        return prune(args.keep)
    if args.cmd == "list":
        print("\n".join(sorted(assets())))
        return 0
    return restore(args.date, args.dir)


if __name__ == "__main__":
    raise SystemExit(main())
