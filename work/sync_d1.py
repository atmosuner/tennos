"""Keep the Cloudflare D1 copy of the detail data in step with the web DB.

The browser fetches match-level pages (profile, tournament, h2h, Analiz, ...) from the
worker's /db/* routes, which run work/web/dbcore.js on D1 — so a first visit never
downloads the ~50 MB detail db. This script builds the D1 snapshot and the SQL that
brings D1 from the previous snapshot to the new one.

    python3 work/sync_d1.py build  [--src work/web/tennos-web-detail.db] [--out outputs/d1.db]
    python3 work/sync_d1.py diff   PREV.db NEW.db  > diff.sql   # only what changed
    python3 work/sync_d1.py full   NEW.db          > full.sql   # schema + every row

then `npx wrangler d1 execute tennos --remote --file X.sql`.

Why a diff: D1 bills (and on the free plan caps at 100k/day) rows *written*, index
updates included. A full reload is ~5.5M rows; a normal day changes a few thousand
matches/history rows plus the ~24k player_ratings rows whose age-adjusted Elo moves.
Changed rows are UPDATEd column-wise (an unchanged indexed column costs no index write).
player_rating_history has no key, and dbcore orders it by rowid, so a player whose
history changed gets all their rows deleted and re-inserted in order.

The snapshot keeps only what dbcore.js queries, plus the indexes those queries use.
"""

from __future__ import annotations

import argparse
import hashlib
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DEFAULT = ROOT / "work" / "web" / "tennos-web-detail.db"
# The web detail db is slimmed for the browser (build_web_db.slim_detail); D1 keeps the
# full columns of these two tables, so they come from the pipeline db.
FULL_SRC_DEFAULT = ROOT / "outputs" / "tennos.db"
FULL_TABLES = ("matches", "klasman_puan")
OUT_DEFAULT = ROOT / "outputs" / "d1.db"

# table -> key columns (None = player_rating_history, replaced per player)
TABLES = {
    "clubs": ("club_id",),
    "tournaments": ("tournament_id",),
    "players": ("player_id",),
    "player_ratings": ("player_id",),
    "matches": ("match_id",),
    "klasman_puan": ("year", "week", "type", "gender", "detay_id"),
    "player_rating_history": None,
    "rating_model": ("id",),
    "meta": ("key",),
}
DROP_COLS = {"klasman_puan": {"id"},  # autoincrement id differs between builds
             "matches": {"raw_text"}}  # dropped from the web dbs too
INDEXES = """
CREATE INDEX IF NOT EXISTS idx_match_winner ON matches(winner_id);
CREATE INDEX IF NOT EXISTS idx_match_loser ON matches(loser_id);
CREATE INDEX IF NOT EXISTS idx_match_tournament ON matches(tournament_id);
CREATE INDEX IF NOT EXISTS idx_rh_player ON player_rating_history(player_id);
CREATE INDEX IF NOT EXISTS idx_kp_player ON klasman_puan(player_id);
CREATE INDEX IF NOT EXISTS idx_players_club ON players(club_id);
CREATE INDEX IF NOT EXISTS idx_ratings_cohort ON player_ratings(birth_year, gender);
"""


def lit(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, bytes):
        return "X'" + v.hex() + "'"
    return "'" + str(v).replace("'", "''") + "'"


def cols_of(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")') if r[1] not in DROP_COLS.get(table, ())]


def build(src: Path, out: Path, full_src: Path = FULL_SRC_DEFAULT) -> None:
    import json
    if out.exists():
        out.unlink()
    web = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    full = sqlite3.connect(f"file:{full_src}?mode=ro", uri=True)
    d = sqlite3.connect(out)
    for t in TABLES:
        if t == "meta":
            continue
        s = full if t in FULL_TABLES else web
        sql = s.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()[0]
        if t == "klasman_puan":  # without the id column, keyed by the list identity
            cols = cols_of(s, t)
            decl = {r[1]: r[2] for r in s.execute('PRAGMA table_info("klasman_puan")')}
            sql = ("CREATE TABLE klasman_puan (" + ", ".join(f"{c} {decl[c]}" for c in cols)
                   + ", UNIQUE(year, week, type, gender, detay_id))")
        elif t == "matches":
            decl = {r[1]: r[2] for r in s.execute('PRAGMA table_info("matches")')}
            sql = ("CREATE TABLE matches (" + ", ".join(
                f"{c} {decl[c]}" + (" PRIMARY KEY" if c == "match_id" else "") for c in cols_of(s, t)) + ")")
        d.execute(sql)
        cols = cols_of(s, t)
        rows = s.execute(f'SELECT {",".join(cols)} FROM "{t}"' + (" ORDER BY rowid" if t == "player_rating_history" else ""))
        d.executemany(f'INSERT INTO "{t}" ({",".join(cols)}) VALUES ({",".join("?" * len(cols))})', rows)
    meta = json.loads(web.execute("SELECT json FROM web_precomputed WHERE key='meta'").fetchone()[0])
    d.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    d.execute("INSERT INTO meta VALUES ('version', ?)", (meta["version"],))
    d.executescript(INDEXES)
    d.commit()
    d.execute("VACUUM")
    d.close()
    print(f"d1 snapshot -> {out} ({out.stat().st_size / 1e6:.1f} MB, version {meta['version']})", file=sys.stderr)


def row_hashes(conn, table, key, cols, sel=None):
    sel = ",".join(sel or cols)
    out = {}
    for r in conn.execute(f'SELECT {sel} FROM "{table}"'):
        k = tuple(r[cols.index(c)] for c in key)
        out[k] = hashlib.blake2b(repr(r).encode(), digest_size=12).digest()
    return out


def hist_hashes(conn):
    h: dict[int, "hashlib._Hash"] = {}
    for r in conn.execute("SELECT * FROM player_rating_history ORDER BY rowid"):
        h.setdefault(r[0], hashlib.blake2b(digest_size=12)).update(repr(r).encode())
    return {k: v.digest() for k, v in h.items()}


def diff(prev: Path, new: Path, w) -> dict:
    a = sqlite3.connect(f"file:{prev}?mode=ro", uri=True)
    b = sqlite3.connect(f"file:{new}?mode=ro", uri=True)
    stats = {}
    for t, key in TABLES.items():
        if t == "meta":
            continue
        if t == "rating_model" and not cols_of(a, t):
            w.write(b.execute("SELECT sql FROM sqlite_master WHERE name='rating_model'").fetchone()[0] + ";\n")
            w.write("INSERT INTO rating_model VALUES (1," + lit(b.execute(
                "SELECT payload FROM rating_model WHERE id=1").fetchone()[0]) + ");\n")
            stats[t] = {"new": 1}
            continue
        if key is None:  # player_rating_history: replace changed players
            old, new_cols = cols_of(a, t), cols_of(b, t)
            if new_cols[:len(old)] != old:
                raise SystemExit(f"{t}: incompatible columns")
            for _, name, typ, *_ in b.execute("PRAGMA table_info(player_rating_history)"):
                if name not in old:
                    w.write(f"ALTER TABLE player_rating_history ADD COLUMN {name} {typ};\n")
            ha, hb = hist_hashes(a), hist_hashes(b)
            changed = sorted(p for p in hb if ha.get(p) != hb[p]) + sorted(p for p in ha if p not in hb)
            cols = cols_of(b, t)
            n = 0
            for p in changed:
                w.write(f"DELETE FROM player_rating_history WHERE player_id={lit(p)};\n")
                rows = b.execute(f"SELECT {','.join(cols)} FROM player_rating_history WHERE player_id=? ORDER BY rowid", (p,)).fetchall()
                for i in range(0, len(rows), 50):
                    w.write(f"INSERT INTO player_rating_history ({','.join(cols)}) VALUES "
                            + ",".join("(" + ",".join(lit(v) for v in r) + ")" for r in rows[i:i + 50]) + ";\n")
                n += len(rows)
            stats[t] = {"players": len(changed), "rows": n}
            continue
        cols, cols_a = cols_of(b, t), cols_of(a, t)
        # New columns appended at the end (e.g. player_ratings.elo_conf): ALTER TABLE ADD COLUMN
        # and treat them as NULL in the previous snapshot, so only rows with a value are
        # updated instead of a full reload. Any other column change still needs a full sync.
        if cols[:len(cols_a)] != cols_a:
            raise SystemExit(f"{t}: columns changed — run a full sync")
        decl = {r[1]: r[2] for r in b.execute(f'PRAGMA table_info("{t}")')}
        for c in cols[len(cols_a):]:
            w.write(f'ALTER TABLE "{t}" ADD COLUMN {c} {decl[c]};\n')
        sel_a = cols_a + [f"NULL AS {c}" for c in cols[len(cols_a):]]
        ha, hb = row_hashes(a, t, key, cols, sel_a), row_hashes(b, t, key, cols)
        where = lambda k: " AND ".join(f"{c}={lit(v)}" if v is not None else f"{c} IS NULL" for c, v in zip(key, k))
        fetch = lambda conn, k: conn.execute(f'SELECT {",".join(sel_a if conn is a else cols)} FROM "{t}" WHERE ' + where(k)).fetchone()
        new_k = [k for k in hb if k not in ha]
        del_k = [k for k in ha if k not in hb]
        chg_k = [k for k in hb if k in ha and ha[k] != hb[k]]
        for k in del_k:
            w.write(f'DELETE FROM "{t}" WHERE {where(k)};\n')
        for k in chg_k:
            ra, rb = fetch(a, k), fetch(b, k)
            sets = [f"{c}={lit(y)}" for c, x, y in zip(cols, ra, rb) if x != y]
            if sets:
                w.write(f'UPDATE "{t}" SET {",".join(sets)} WHERE {where(k)};\n')
        for i in range(0, len(new_k), 50):
            rows = [fetch(b, k) for k in new_k[i:i + 50]]
            w.write(f'INSERT INTO "{t}" ({",".join(cols)}) VALUES '
                    + ",".join("(" + ",".join(lit(v) for v in r) + ")" for r in rows) + ";\n")
        stats[t] = {"new": len(new_k), "deleted": len(del_k), "changed": len(chg_k)}
    ver = b.execute("SELECT value FROM meta WHERE key='version'").fetchone()[0]
    w.write(f"INSERT OR REPLACE INTO meta VALUES ('version',{lit(ver)});\n")  # last: marks D1 current
    return stats


def full(new: Path, w) -> None:
    b = sqlite3.connect(f"file:{new}?mode=ro", uri=True)
    for t in TABLES:
        w.write(f'DROP TABLE IF EXISTS "{t}";\n')
    for (sql,) in b.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        w.write(sql + ";\n")
    for t in TABLES:
        if t == "meta":
            continue
        cols = cols_of(b, t)
        batch = []
        for r in b.execute(f'SELECT {",".join(cols)} FROM "{t}"' + (" ORDER BY rowid" if t == "player_rating_history" else "")):
            batch.append("(" + ",".join(lit(v) for v in r) + ")")
            if len(batch) == 50:
                w.write(f'INSERT INTO "{t}" ({",".join(cols)}) VALUES ' + ",".join(batch) + ";\n")
                batch = []
        if batch:
            w.write(f'INSERT INTO "{t}" ({",".join(cols)}) VALUES ' + ",".join(batch) + ";\n")
    w.write(INDEXES)
    ver = b.execute("SELECT value FROM meta WHERE key='version'").fetchone()[0]
    w.write(f"INSERT INTO meta VALUES ('version',{lit(ver)});\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pb = sub.add_parser("build")
    pb.add_argument("--src", type=Path, default=SRC_DEFAULT)
    pb.add_argument("--out", type=Path, default=OUT_DEFAULT)
    pb.add_argument("--full-src", type=Path, default=FULL_SRC_DEFAULT)
    pd = sub.add_parser("diff")
    pd.add_argument("prev", type=Path)
    pd.add_argument("new", type=Path)
    pf = sub.add_parser("full")
    pf.add_argument("new", type=Path)
    a = ap.parse_args()
    if a.cmd == "build":
        build(a.src, a.out, a.full_src)
    elif a.cmd == "diff":
        stats = diff(a.prev, a.new, sys.stdout)
        print(f"d1 diff: {stats}", file=sys.stderr)
    else:
        full(a.new, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
