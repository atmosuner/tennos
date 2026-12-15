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


# ---- a small synthetic database + a node bridge to run dbcore.js on it ----

def make_db(path: Path, seed: int = 7, n_players: int = 30, n_matches: int = 600) -> None:
    """Tiny tennos-like DB (players, clubs, tournaments, matches, player_rating_history) with
    a plain Elo walk, enough for the matchup/h2h routes. Not real data."""
    import math
    import random
    import sqlite3
    from datetime import date, timedelta
    rnd = random.Random(seed)
    conn = sqlite3.connect(path)
    conn.executescript("""
      CREATE TABLE clubs (club_id INTEGER PRIMARY KEY, name TEXT, abbrev TEXT);
      CREATE TABLE players (player_id INTEGER PRIMARY KEY, name TEXT, birth_year INTEGER, gender TEXT,
        club_id INTEGER, club_name TEXT, city TEXT, profile_url TEXT, kp INTEGER);
      CREATE TABLE tournaments (tournament_id INTEGER PRIMARY KEY, name TEXT, category TEXT, city TEXT,
        start_date TEXT, end_date TEXT, club_id INTEGER);
      CREATE TABLE matches (match_id TEXT PRIMARY KEY, tournament_id INTEGER, match_date TEXT,
        match_code TEXT, start_time TEXT, event TEXT, age_group INTEGER, gender TEXT, stage TEXT,
        is_double INTEGER, result_type TEXT, winner_id INTEGER, loser_id INTEGER, p1_id INTEGER,
        p2_id INTEGER, sets_json TEXT, winner_rating INTEGER, loser_rating INTEGER);
      CREATE TABLE player_rating_history (player_id INTEGER NOT NULL, match_date TEXT,
        rating_before REAL NOT NULL, rating_after REAL NOT NULL, opponent_id INTEGER, won INTEGER,
        expected REAL NOT NULL, game_share REAL);
      CREATE TABLE player_ratings (player_id INTEGER PRIMARY KEY, name TEXT, gender TEXT, birth_year INTEGER,
        club_id INTEGER, club_name TEXT, rating REAL, peak_rating REAL, matches INTEGER, wins INTEGER,
        losses INTEGER, age_group INTEGER, overall_rank INTEGER, gender_rank INTEGER, age_group_rank INTEGER,
        adj_rating REAL, adj_pct INTEGER);
      CREATE TABLE klasman_puan (player_id INTEGER, year INTEGER, week INTEGER, type TEXT, puan INTEGER);
      -- as in the real DB: serve.py's per-pair OR queries return rows in this index order
      CREATE INDEX idx_match_tournament ON matches(tournament_id);
      CREATE INDEX idx_match_winner ON matches(winner_id);
      CREATE INDEX idx_match_loser ON matches(loser_id);
      CREATE INDEX idx_rh_player ON player_rating_history(player_id);
    """)
    conn.executemany("INSERT INTO clubs VALUES (?,?,?)", [(c, f"Club {c}", f"C{c}") for c in range(1, 6)])
    pids = list(range(1001, 1001 + n_players))
    for p in pids:
        c = rnd.randint(1, 5)
        conn.execute("INSERT INTO players VALUES (?,?,?,?,?,?,?,?,?)",
                     (p, f"PLAYER {p}", rnd.choice([2012, 2013, 2014, 2015]), "Erkek", c, f"Club {c}", "X", None, None))
    rating = {p: 1500 + rnd.uniform(-200, 200) for p in pids}
    d0 = date(2024, 1, 6)
    for i in range(n_matches):
        tid = 100 + i // 30
        if i % 30 == 0:
            conn.execute("INSERT INTO tournaments VALUES (?,?,?,?,?,?,?)", (tid, f"T{tid}", "Kat.2", "X", None, None, None))
        day = d0 + timedelta(days=7 * (i // 30) + (i % 3))
        md = day.strftime("%d.%m.%Y")
        a, b = rnd.sample(pids, 2)
        ea = 1 / (1 + 10 ** ((rating[b] - rating[a]) / 190))
        w, l = (a, b) if rnd.random() < ea else (b, a)
        ew = ea if w == a else 1 - ea
        share = rnd.choice([None, round(rnd.uniform(0.5, 0.8), 3)])
        conn.execute("INSERT INTO matches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (f"m{i}", tid, md, f"M{i % 30 + 1}", None, "12 Yaş Erkek", 12, "Erkek", "Ana Tablo", 0,
                      "completed", w, l, a, b, None, None, None))
        k = 30 * (1 - ew)
        for p, o, won, e, sh in ((w, l, 1, ew, share), (l, w, 0, 1 - ew, None if share is None else 1 - share)):
            before = rating[p]
            rating[p] += k if won else -k
            conn.execute("INSERT INTO player_rating_history VALUES (?,?,?,?,?,?,?,?)",
                         (p, md, before, rating[p], o, won, e, sh))
    for i, p in enumerate(sorted(pids, key=lambda x: -rating[x])):
        w = conn.execute("SELECT COUNT(*) FROM matches WHERE winner_id=?", (p,)).fetchone()[0]
        l = conn.execute("SELECT COUNT(*) FROM matches WHERE loser_id=?", (p,)).fetchone()[0]
        conn.execute("INSERT INTO player_ratings SELECT player_id, name, gender, birth_year, club_id, club_name, "
                     "?, ?, ?, ?, ?, 12, ?, ?, ?, ?, 50 FROM players WHERE player_id=?",
                     (rating[p], rating[p] + 20, w + l, w, l, i + 1, i + 1, i + 1, rating[p], p))
    conn.commit()
    conn.close()


_BRIDGE = r"""
const fs = require('fs');
require('./work/web/dbcore.js');
let buf = '';
function readLine() {
  for (;;) {
    const i = buf.indexOf('\n');
    if (i >= 0) { const l = buf.slice(0, i); buf = buf.slice(i + 1); return l; }
    const b = Buffer.alloc(1 << 16); let n;
    try { n = fs.readSync(0, b, 0, b.length, null); } catch (e) { if (e.code === 'EAGAIN') continue; throw e; }
    if (!n) throw new Error('eof');
    buf += b.toString('utf8', 0, n);
  }
}
const send = o => fs.writeSync(1, JSON.stringify(o) + '\n');
const core = makeDbCore({ all: async (sql, p) => { send({ sql, p: p || [] }); return JSON.parse(readLine()); } });
const [parts, q] = JSON.parse(process.argv[1]);
dbCoreCall(core, parts, q).then(r => send({ result: r }), e => send({ error: String(e && e.stack || e) }));
"""


def dbcore_call(db_path: Path, parts: list, q: dict | None = None):
    """Run a dbcore.js route under node; its SQL is answered from db_path by Python."""
    import sqlite3
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    proc = subprocess.Popen([NODE, "-e", _BRIDGE, json.dumps([parts, q or {}])], cwd=ROOT,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        for line in proc.stdout:
            msg = json.loads(line)
            if "sql" in msg:
                rows = [dict(r) for r in conn.execute(msg["sql"], msg["p"])]
                proc.stdin.write(json.dumps(rows) + "\n")
                proc.stdin.flush()
            elif "error" in msg:
                raise RuntimeError(msg["error"])
            else:
                return msg["result"]
        raise RuntimeError("node bridge ended without a result")
    finally:
        proc.kill()
        proc.wait()
        conn.close()


def assert_close(test, a, b, path="$", tol=1e-6):
    """Deep compare JSON-like values; floats within tol."""
    if isinstance(a, dict) and isinstance(b, dict):
        test.assertEqual(sorted(a), sorted(b), f"keys differ at {path}")
        for k in a:
            assert_close(test, a[k], b[k], f"{path}.{k}", tol)
    elif isinstance(a, list) and isinstance(b, list):
        test.assertEqual(len(a), len(b), f"length differs at {path}")
        for i, (x, y) in enumerate(zip(a, b)):
            assert_close(test, x, y, f"{path}[{i}]", tol)
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        test.assertAlmostEqual(float(a), float(b), delta=tol, msg=f"value differs at {path}")
    else:
        test.assertEqual(a, b, f"differs at {path}")
