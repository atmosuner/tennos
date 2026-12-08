"""Klasman puanı for players missing from İ-KORT's klasman lists, read from profile pages.

The public klasman lists (scrape_klasman_puan.py) only cover the two birth years of each
category (KLASMAN_12 = the 12-yaş years), so a younger child playing up (e.g. 2016-born in
12 yaş) has points but no list row. Every player profile (/oyuncu-profil/{id}) shows
"Genel Klasman Puanı" and "Genel Klasman Sırası" — the same numbers as the list's puan /
ulusal sıra (checked on list players). This stores them as type KLASMAN_GENEL rows for
the latest list week, only for players who played 12/14 yaş in the last 365 days and are
not on that week's lists. Idempotent: players already stored for that week are skipped,
so the daily refresh effectively fetches once per published week.

Usage:
  python work/scrape_klasman_profiles.py [--workers 5] [--limit N] [--no-ssl-verify] [--dry-run]
"""

from __future__ import annotations

import argparse
import html
import random
import re
import sqlite3
import ssl
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "outputs" / "tennos.db"
PROFILE_URL = "https://ikort.com.tr/oyuncu-profil/{}"
TYPE = "KLASMAN_GENEL"
LIST_TYPES = ("KLASMAN_12", "KLASMAN_14")
RE_KP = re.compile(r"Genel Klasman Puanı\s*(\d+)\s*Genel Klasman Sırası\s*(\d+)?")


def fetch(pid: int, timeout: float, ctx: ssl.SSLContext | None, stagger: float) -> tuple[int, str | None, str | None]:
    if stagger > 0:
        time.sleep(random.uniform(0, stagger))
    req = urllib.request.Request(PROFILE_URL.format(pid), headers={
        "User-Agent": "Mozilla/5.0 (compatible; tennos-scraper/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return pid, resp.read().decode("utf-8", errors="replace"), None
    except Exception as e:  # noqa: BLE001 — report and continue
        return pid, None, str(e)


def parse(page: str) -> tuple[int, int | None] | None:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)))
    m = RE_KP.search(text)
    if not m:
        return None
    return int(m.group(1)), (int(m.group(2)) if m.group(2) else None)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--stagger", type=float, default=0.5)
    ap.add_argument("--no-ssl-verify", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    ctx = None
    if args.no_ssl_verify:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

    con = sqlite3.connect(DB_PATH, timeout=60)
    cur = con.cursor()
    row = cur.execute(
        f"SELECT year, week FROM klasman_puan WHERE type IN ({','.join('?' * len(LIST_TYPES))}) "
        "ORDER BY year DESC, week DESC LIMIT 1", LIST_TYPES).fetchone()
    if not row:
        print("klasman listesi yok — önce scrape_klasman_puan.py")
        return 0
    year, week = row
    cutoff = (date.today() - timedelta(days=365)).strftime("%Y%m%d")
    candidates = [r[0] for r in cur.execute(
        f"""
        SELECT DISTINCT x.pid FROM (
            SELECT winner_id pid, match_date d, age_group FROM matches WHERE result_type='completed'
            UNION ALL
            SELECT loser_id, match_date, age_group FROM matches WHERE result_type='completed'
        ) x
        WHERE x.pid IS NOT NULL AND x.age_group IN (12, 14)
          AND substr(x.d,7,4)||substr(x.d,4,2)||substr(x.d,1,2) >= ?
          AND x.pid NOT IN (SELECT player_id FROM klasman_puan
                            WHERE year=? AND week=? AND player_id IS NOT NULL)
        ORDER BY x.pid
        """, (cutoff, year, week))]
    if args.limit:
        candidates = candidates[: args.limit]
    print(f"klasman profiles: list week {year}w{week:02d}, {len(candidates)} players to fetch")
    if args.dry_run or not candidates:
        return 0

    meta = {pid: (name, by, g) for pid, name, by, g in cur.execute(
        "SELECT player_id, name, birth_year, gender FROM players")}
    ok = zero = miss = err = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(fetch, pid, args.timeout, ctx, args.stagger) for pid in candidates]
        for f in as_completed(futs):
            pid, page, e = f.result()
            if e or page is None:
                err += 1
                continue
            got = parse(page)
            if got is None:
                miss += 1
                continue
            puan, sira = got
            name, by, g = meta.get(pid, (None, None, None))
            gender = 2 if g == "Kadın" else 1
            # store zeros too, so the player isn't refetched every day of the week
            cur.execute(
                """INSERT OR REPLACE INTO klasman_puan
                   (year, week, type, gender, klasman_sira, ulusal_sira, raw_name, puan,
                    ulusal_puan, uluslar_puan, kulup_adi, birth_year, detay_id, player_id)
                   VALUES (?,?,?,?,NULL,?,?,?,NULL,NULL,NULL,?,?,?)""",
                (year, week, TYPE, gender, sira, name, puan, by, pid, pid))
            ok += 1
            zero += puan == 0
            if ok % 100 == 0:
                con.commit()
    con.commit()
    con.close()
    print(f"done  stored={ok} (puan>0: {ok - zero})  no-klasman-on-page={miss}  errors={err}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
