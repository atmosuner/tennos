"""Scrape full player birth dates from İ-KORT tournament participant lists.

Player profiles only show the birth *year* anonymously, but each tournament group's
participant list (POST /home-filter-tournumant-participant-list, CSRF token from the
tournament page) shows the full date (DD-MM-YYYY) — no login needed.

A player's birth date is the same in every list, so one sighting is enough. The scrape is
greedy: tournaments newest first, and a singles group is fetched only if it contains a
player (from our match data for that group's gender/age) whose date we don't know yet.
Stops once every rated player has a date or every tournament has been tried.

Outputs (both resumable — rerun to continue / to pick up new tournaments):
    outputs/birth_dates.json          {"<playerId>": "YYYY-MM-DD", ...}
    outputs/birth_dates_groups.json   ["<groupId>", ...]  groups already fetched

Usage:
    python3 work/scrape_birth_dates.py                 # full greedy run
    python3 work/scrape_birth_dates.py --limit 20      # at most 20 tournaments
    python3 work/scrape_birth_dates.py --dry-run       # plan only, no requests
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import re
import sqlite3
import ssl
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = PROJECT_ROOT / "outputs"
DB_PATH = OUTPUTS / "tennos.db"
DETAILS_DIR = OUTPUTS / "tournament_details"
DATES_PATH = OUTPUTS / "birth_dates.json"
GROUPS_PATH = OUTPUTS / "birth_dates_groups.json"

BASE = "https://www.ikort.com.tr"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
DATE_RE = re.compile(r"(\d{2})-(\d{2})-(\d{4})")
ROW_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
PID_RE = re.compile(r"oyuncu-profil/(\d+)")
AGE_RE = re.compile(r"(\d{1,2})\s*Yaş", re.I)
DOUBLES = ("çift", "cift", "double", "takım", "takim", "karışık", "karisik")


class Client:
    def __init__(self, delay: float, verify_ssl: bool = True):
        self.delay = delay
        self.jar = http.cookiejar.CookieJar()
        handlers = [urllib.request.HTTPCookieProcessor(self.jar)]
        if not verify_ssl:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        self.opener = urllib.request.build_opener(*handlers)
        self.requests = 0

    def fetch(self, url: str, data: dict | None = None, headers: dict | None = None) -> str:
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        last = None
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, data=body, headers={"User-Agent": UA, **(headers or {})})
                with self.opener.open(req, timeout=40) as resp:
                    text = resp.read().decode("utf-8", "ignore")
                self.requests += 1
                time.sleep(self.delay)
                return text
            except Exception as exc:  # network hiccup / 5xx: back off and retry
                last = exc
                time.sleep(self.delay * (3 ** attempt) + 1)
        raise RuntimeError(f"fetch failed {url}: {last}")


def group_key(name: str) -> tuple[str | None, int | None] | None:
    """(gender, age) of a singles group from its name; None for doubles/team groups."""
    low = (name or "").lower()
    if any(k in low for k in DOUBLES):
        return None
    gender = "Erkek" if "erkek" in low else "Kadın" if ("kadın" in low or "kadin" in low or "kız" in low) else None
    m = AGE_RE.search(name or "")
    return gender, int(m.group(1)) if m else None


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(dates: dict, groups_done: set) -> None:
    DATES_PATH.write_text(json.dumps(dict(sorted(dates.items(), key=lambda kv: int(kv[0]))),
                                     ensure_ascii=False, indent=0), encoding="utf-8")
    GROUPS_PATH.write_text(json.dumps(sorted(groups_done, key=int)), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=0, help="max tournaments to fetch (0 = no limit)")
    ap.add_argument("--delay", type=float, default=0.8, help="seconds between requests")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-ssl-verify", action="store_true")
    args = ap.parse_args()

    conn = sqlite3.connect(DB_PATH)
    # players of each (tournament, gender, age_group) from completed/any singles matches
    tgroup_players: dict[tuple, set] = defaultdict(set)
    rated: set[int] = set()
    for tid, gender, ag, w, l, p1, p2, rt in conn.execute(
            "SELECT tournament_id, gender, age_group, winner_id, loser_id, p1_id, p2_id, result_type "
            "FROM matches WHERE COALESCE(is_double,0)=0"):
        for pid in (w, l, p1, p2):
            if pid:
                tgroup_players[(tid, gender, ag)].add(pid)
                if rt == "completed":
                    rated.add(pid)
    tournaments = [r[0] for r in conn.execute("SELECT tournament_id FROM tournaments ORDER BY tournament_id DESC")]
    conn.close()

    dates: dict[str, str] = load_json(DATES_PATH, {})
    groups_done: set[str] = set(load_json(GROUPS_PATH, []))
    known = lambda: {int(p) for p in dates}
    missing = rated - known()
    print(f"rated players={len(rated)} with date={len(rated & known())} missing={len(missing)} "
          f"groups already fetched={len(groups_done)}", flush=True)

    client = Client(args.delay, verify_ssl=not args.no_ssl_verify)
    fetched_t = 0
    planned = 0
    t0 = time.time()
    for idx, tid in enumerate(tournaments, 1):
        if not missing:
            print("every rated player has a birth date — done", flush=True)
            break
        if args.limit and fetched_t >= args.limit:
            break
        detail = load_json(DETAILS_DIR / f"{tid}.json", None)
        if not detail:
            continue
        todo = []
        for g in detail.get("groups") or []:
            gid = str(g.get("groupId") or "")
            if not gid or gid in groups_done:
                continue
            key = group_key(g.get("name") or "")
            if key is None:
                continue
            gender, age = key
            players = set()
            for (t, gg, ag), ps in tgroup_players.items():
                if t == tid and (gender is None or gg == gender) and (age is None or ag == age):
                    players |= ps
            if players & missing:
                todo.append((gid, g.get("name")))
        if not todo:
            continue
        planned += len(todo)
        if args.dry_run:
            continue
        try:
            page = client.fetch(f"{BASE}/turnuva-detay/{tid}")
            m = re.search(r'name="csrf-token" content="([^"]+)"', page)
            if not m:
                print(f"  T{tid}: csrf token yok, atlandı", flush=True)
                continue
            token = m.group(1)
            new = 0
            for gid, gname in todo:
                html = client.fetch(f"{BASE}/home-filter-tournumant-participant-list",
                                    data={"tournamentid": tid, "tournamentgroup": gid},
                                    headers={"X-CSRF-TOKEN": token, "X-Requested-With": "XMLHttpRequest",
                                             "Referer": f"{BASE}/turnuva-detay/{tid}"})
                for row in ROW_RE.findall(html):
                    pm, dm = PID_RE.search(row), DATE_RE.search(row)
                    if pm and dm:
                        pid = pm.group(1)
                        if pid not in dates:
                            dates[pid] = f"{dm.group(3)}-{dm.group(2)}-{dm.group(1)}"
                            new += 1
                groups_done.add(gid)
        except RuntimeError as exc:
            print(f"  T{tid}: {exc}", flush=True)
            continue
        fetched_t += 1
        missing = rated - known()
        if fetched_t % 10 == 0:
            save(dates, groups_done)
            el = time.time() - t0
            print(f"[{idx}/{len(tournaments)}] T{tid} +{new} | tarihli={len(dates)} eksik={len(missing)} "
                  f"| istek={client.requests} {el / 60:.1f}dk", flush=True)
    if args.dry_run:
        print(f"dry-run: {planned} groups would be fetched (upper bound; greedy skips more as dates fill)")
        return 0
    save(dates, groups_done)
    print(f"bitti: tarihli={len(dates)} eksik(rated)={len(missing)} istek={client.requests} "
          f"süre={(time.time() - t0) / 60:.1f}dk", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
