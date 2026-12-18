"""Read-only JSON API + static frontend for tennos.db, using only the standard library.

Run:  python3 work/serve.py            (serves on http://localhost:8001)

Endpoints:
    GET /api/stats                       overview counts
    GET /api/rankings?age_group=&gender=&q=&club_id=&limit=&offset=
    GET /api/player/{id}                 profile, record, recent matches, top opponents
    GET /api/h2h/{a}/{b}                 head-to-head match list
    GET /api/clubs?q=&limit=             clubs with player/match counts
    GET /api/search?q=                   players + clubs by name
    GET /api/matchup?p=ID&opps=1,2,3[&asof=YYYY-MM-DD][&t=TID]  win probability of p vs each opponent
                                         (Analiz); asof = only matches before that day, ratings aged to it;
                                         t = also cut at that tournament's first match (eleme starts
                                         days before ikort's start date)
    GET /api/cat_stats?ag=12&g=Erkek       Elo spread of a category's ranked players (profile gauge)
    GET /api/club_strength               Kulüp Gücü payload (club_strength, Combined Elo build)
    GET /api/field_strength?ag=12&g=Erkek  top-16 mean rating of each tournament field, last 365 days
    GET /api/peer_map?ag=12&g=Erkek        Elo raporu quadrant/distribution: [pid, pct, 6m change, 12m matches, Elo, birth year]
    GET /api/age_bench?g=Erkek&y=2026      Elo raporu: today's 20 best 14-year-olds' Elo at calendar ages 8–14
Everything else is served from work/web/ (index.html is the SPA).
"""

from __future__ import annotations

import build_ratings as br
import estimated_elo as ee
import json
import math
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "outputs" / "tennos.db"
WEB_DIR = Path(__file__).resolve().parent / "web"
PORT = 8001


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def rows_to_dicts(rows) -> list[dict]:
    return [dict(r) for r in rows]


# Turkish-aware, case-insensitive search folding (works in SQLite + sql.js identically).
_TR_FOLD = str.maketrans("ıİşŞğĞçÇöÖüÜ", "IISSGGCCOOUU")
_FOLD_PAIRS = [("ı", "I"), ("İ", "I"), ("ş", "S"), ("Ş", "S"), ("ğ", "G"), ("Ğ", "G"),
               ("ç", "C"), ("Ç", "C"), ("ö", "O"), ("Ö", "O"), ("ü", "U"), ("Ü", "U")]


def fold(s: str | None) -> str:
    return (s or "").translate(_TR_FOLD).upper()


def foldsql(col: str) -> str:
    expr = col
    for a, b in _FOLD_PAIRS:
        expr = f"REPLACE({expr},'{a}','{b}')"
    return f"UPPER({expr})"


def match_sets(conn: sqlite3.Connection, match_id: str) -> list[dict]:
    """A match's sets from the packed matches.sets_json column (build_db.pack_sets): one PK
    lookup instead of a sets-table query. p1/p2 = the match's player order."""
    row = conn.execute("SELECT sets_json FROM matches WHERE match_id=?", (match_id,)).fetchone()
    return [{"p1_games": a, "p2_games": b, "p1_tiebreak": ta, "p2_tiebreak": tb,
             "set_type": "matchTiebreak" if mt else None}
            for a, b, ta, tb, mt in json.loads(row[0] if row and row[0] else "[]")]


def build_score(conn: sqlite3.Connection, match_id: str, player_is_first: bool) -> str:
    """Render a match score from the player's perspective (player games - opponent games)."""
    sets = match_sets(conn, match_id)
    parts = []
    for s in sets:
        a, b = (s["p1_games"], s["p2_games"]) if player_is_first else (s["p2_games"], s["p1_games"])
        ta, tb = (s["p1_tiebreak"], s["p2_tiebreak"]) if player_is_first else (s["p2_tiebreak"], s["p1_tiebreak"])
        if a is None and b is None:
            continue
        piece = f"{a if a is not None else '-'}-{b if b is not None else '-'}"
        if ta is not None or tb is not None:
            piece += f"({ta if ta is not None else 0}-{tb if tb is not None else 0})"
        parts.append(piece)
    return " ".join(parts)


def build_set_cols(conn: sqlite3.Connection, match_id: str, player_is_first: bool) -> list[dict]:
    """Per-set games/tiebreak from the player's perspective, for column-style score display."""
    sets = match_sets(conn, match_id)
    out = []
    for s in sets:
        w, l = (s["p1_games"], s["p2_games"]) if player_is_first else (s["p2_games"], s["p1_games"])
        tw, tl = (s["p1_tiebreak"], s["p2_tiebreak"]) if player_is_first else (s["p2_tiebreak"], s["p1_tiebreak"])
        if w is None and l is None:
            continue
        out.append({"w": w, "l": l, "tw": tw, "tl": tl})
    return out


def build_set_score(conn: sqlite3.Connection, match_id: str, first_is_winner: bool) -> str:
    """Set count from the winner's perspective, e.g. '2-1'."""
    sets = match_sets(conn, match_id)
    w = l = 0
    for s in sets:
        wg, lg = (s["p1_games"], s["p2_games"]) if first_is_winner else (s["p2_games"], s["p1_games"])
        if wg is None and lg is None:
            continue
        if (wg or 0) > (lg or 0):
            w += 1
        elif (lg or 0) > (wg or 0):
            l += 1
    return f"{w}-{l}" if (w + l) else ""


DAY_STAGE_RANK = {"Eleme": 0, "Haftasonu Grup": 0, "Ana Tablo": 1, "Final": 1, "Teselli": 2}


def chrono_key(r) -> tuple:
    """Date, tournament, then build_ratings.day_order (stage, start time, match number) —
    mirrors dbcore.js dayOrder."""
    mm = re.search(r"(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})", r["match_date"] or "")
    t = re.match(r"^\s*0?(\d{1,2})[:.](\d{2})", r["start_time"] or "")
    c = re.match(r"M(\d+)", r["match_code"] or "")
    return ((int(mm.group(3)), int(mm.group(2)), int(mm.group(1))) if mm else (0, 0, 0),
            r["tournament_id"] or 0, DAY_STAGE_RANK.get(r["stage"] or "", 1),
            int(t.group(1)) * 60 + int(t.group(2)) if t else 9999, int(c.group(1)) if c else 9999)


def player_matches(conn: sqlite3.Connection, player_id: int, limit: int | None = None) -> list[dict]:
    sql = """
        SELECT m.match_id, m.match_date, m.event, m.stage, m.result_type, m.start_time, m.match_code,
               m.winner_id, m.loser_id, m.p1_id, m.tournament_id, t.name AS tournament_name, t.city
        FROM matches m LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
        WHERE (m.winner_id=? OR m.loser_id=?) AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
    """
    rows = conn.execute(sql, (player_id, player_id)).fetchall()
    rows.sort(key=chrono_key, reverse=True)  # newest first, same-day matches in playing order
    out = []
    names = {}
    for r in rows:
        won = r["winner_id"] == player_id
        opp_id = r["loser_id"] if won else r["winner_id"]
        if opp_id not in names:
            nm = conn.execute("SELECT name FROM players WHERE player_id=?", (opp_id,)).fetchone()
            names[opp_id] = nm["name"] if nm else f"#{opp_id}"
        out.append(
            {
                "matchId": r["match_id"],
                "date": r["match_date"],
                "event": r["event"],
                "stage": r["stage"],
                "won": won,
                "opponentId": opp_id,
                "opponentName": names[opp_id],
                "score": build_score(conn, r["match_id"], player_is_first=(r["p1_id"] == player_id)),
                "tournamentId": r["tournament_id"],
                "tournamentName": r["tournament_name"],
                "city": r["city"],
            }
        )
    return out[:limit] if limit else out


# ---------- Matchup model (Analiz screen) ----------
# Legacy win probability and descriptive summaries. Combined forecasts override
# the legacy p, pElo, adj and shrink fields. Mirrored by matchupModel() in
# web/dbcore.js (matchupModel) — keep the constants and steps identical.
#
# Every correction is built from Elo *residuals*: for each past match,
# resid = actual result - Elo-expected result. Elo already credits plain wins/losses,
# so only "did better/worse than Elo predicted" is new information; this avoids
# counting H2H / common-opponent results twice. build_ratings.py stores each match's
# rating_before and expected score in player_rating_history, so residuals are read
# directly. Ratings use build_ratings.SCALE (190), not 400 — keep MU_SCALE equal.
MU_START = 1500.0
MU_SCALE = 190.0
# build_ratings.py constants the Elo report needs (tier + score-margin multipliers);
# mirrored by ELO_RPT in web/dbcore.js (tests/test_mirrors.py checks them).
ELO_RPT = {"RETIRE": 0.5, "MOV_BETA": 0.4, "MOV_MEAN": 0.53, "GAMMA": 0.05, "BASE": 1.3, "SCORE_ALPHA": 0.5, "SCORE_GAMMA": 1.25, "SCORE_FLOOR": 0.2,
           "W": {"super": 1.0, "k1": 0.68, "k2": 0.5, "hs": 0.22},
           "SUPER": {"MTB", "Milli Takım Belirleme", "Türkiye Şampiyonası", "Super kategori", "Süper Kategori"}}
# Age growth, = build_ratings REF_AGE / A_YOUNG / A_OLD / AGE_BREAK. A rating is the
# player's strength at their last match; it is aged forward to "today", and a player with
# no history starts at MU_START + offset(age) like a newcomer in build_ratings.
MU_AGE = {"ref": 11.0, "young": 120.0, "old": 96.0, "brk": 12.5,
          "act_nsat": 8, "act_fmin": 0.85, "act_fmax": 1.5}  # = build_ratings A_*/ACT_*
MU_PROVISIONAL = 30
MU_HALF_LIFE = 180.0  # days; older evidence counts half as much every 6 months
# (weight, pseudo-count) per correction; pseudo-count shrinks thin evidence toward 0.
# Re-tuned by backtest after the Elo rework (7 Dec 2026; fit on 12-6 months ago, checked
# on 8k matches of the last 6): log-loss 0.539 -> 0.460, accuracy 72.3% -> 77.1% vs the
# old Elo+corrections. The new Elo already absorbs most of what these corrections used to
# add, so weights are smaller and the club correction tuned to 0 (stats still shown).
MU_W = {"h2h": (0.3, 1.5), "common": (0.4, 3.0), "club": (0.0, 3.0), "form": (0.4, 4.0)}
MU_ADJ_CAP = 0.8    # max log-odds shift per correction
MU_TOTAL_CAP = 0.8  # max total shift
MU_FORM_N = 10
# Score-aware residuals for the h2h / common-opponent / form corrections: how much better
# or worse the player did than expected *in games*, not just win/loss. MU_GEXP[i] = mean own
# game share when the Elo expectation is in [i/20, (i+1)/20) (fit on older matches);
# MU_SHARE_C scales the share residual to the spread of (won - expected). Backtest (8 Dec
# 2026, last 6 months, 8k matches): log-loss 0.4365 -> 0.4301 on top of score-aware Elo;
# matches with a common opponent 0.4049 -> 0.3979. Club correction keeps win/loss.
MU_GEXP = [0.14, 0.243, 0.287, 0.326, 0.362, 0.386, 0.414, 0.439, 0.462, 0.491, 0.509, 0.538, 0.561, 0.586, 0.614, 0.638, 0.674, 0.713, 0.757, 0.86]
MU_SHARE_C = 1.77


def day_num(d: str | None) -> int | None:
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", d or "")
    if not m:
        return None
    from datetime import date
    return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).toordinal()


def mu_history(rows) -> list[dict]:
    """rows: (match_date, rating_before, rating_after, opponent_id, won, expected[, game_share]),
    chronological. resid = won - expected; sres = score-aware residual (falls back to resid)."""
    out = []
    for row in rows:
        md, before, after, opp, won, exp = row[:6]
        share = row[6] if len(row) > 6 else None
        e = min(max(exp, 0.02), 0.98)
        sres = (MU_SHARE_C * (share - MU_GEXP[min(19, max(0, int(exp * 20)))])
                if share is not None else won - exp)
        out.append({"day": day_num(md), "completed": row[7] if len(row) > 7 else 0, "opp": opp, "won": won, "resid": won - exp, "sres": sres, "expected": exp, "share": share,
                    "before": before, "after": after,
                    "oppR": before + MU_SCALE * math.log10(1 / e - 1)})
    return out


def mu_finals(conn, tid: int) -> list:
    """Main-draw final of each event: the highest-numbered 'Ana Tablo' match (M31 in a 32 draw,
    M63 in 64 ...), only when that number fits a full draw (2^k - 1) and it has been played.
    Cup tournaments have no 'Final' stage in the data; weekend tournaments' 'Final' stage is the
    final day's group round (one per group), so they get no champion. = finalsOf in dbcore.js."""
    return conn.execute("SELECT m.event,m.winner_id,m.loser_id FROM matches m WHERE m.tournament_id=? AND m.stage='Ana Tablo' AND m.winner_id IS NOT NULL AND m.match_code GLOB 'M[0-9]*' AND CAST(substr(m.match_code,2) AS INT) IN (3,7,15,31,63,127) AND CAST(substr(m.match_code,2) AS INT)=(SELECT max(CAST(substr(x.match_code,2) AS INT)) FROM matches x WHERE x.tournament_id=m.tournament_id AND x.event=m.event AND x.stage='Ana Tablo' AND x.match_code GLOB 'M[0-9]*')", (tid,)).fetchall()


def snapshot(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='rating_model'").fetchone():
        return None
    row = conn.execute("SELECT payload FROM rating_model WHERE id=1").fetchone()
    meta = json.loads(row[0]) if row else {}
    if (meta.get("ratingModelVersion") != br.COMBINED.version
            or meta.get("configHash") != br.COMBINED.digest()
            or meta.get("config") != br.COMBINED.config()
            or meta.get("forecast") != ee.forecast_config()):
        raise ValueError("incompatible snapshot")
    return meta


def snapshot_date(conn):
    from datetime import date
    meta = snapshot(conn)
    return date.fromisoformat(meta["asOf"]) if meta else date.today()


def mu_age_offset(by, day, model=br.LEGACY):
    return br.age_offset(br.age_at(by, day), model)


def mu_rating_now(h, by, today, model=br.LEGACY):
    if not h:
        return br.initial_rating(br.age_at(by, today) if by else None, model)
    r = h[-1]["after"]
    if by and h[-1]["day"]:
        days = [x["day"] for x in h if x["day"]]
        completed = sum(x.get("completed", 0) for x in h if x["day"])
        factor = br.drift_factor(days, completed, today, model)
        r += (mu_age_offset(by, today, model) - mu_age_offset(by, days[-1], model)) * factor
    return r


def js_round(x: float) -> int:
    """Math.round semantics (half up), so serve.py and dbApi agree to the unit."""
    return math.floor(x + 0.5)


def mu_shrunk(items, n0: float) -> float:
    sw = sum(w for w, _ in items)
    return sum(w * r for w, r in items) / (sw + n0) if items else 0.0


def mu_summary(h: list[dict], today: int) -> dict:
    last = h[-MU_FORM_N:]
    return {
        "rating": js_round(h[-1]["after"]) if h else None,
        "matches": len(h),
        "inactiveDays": (today - h[-1]["day"]) if h and h[-1]["day"] else None,
        "formW": sum(1 for r in last if r["won"]),
        "formL": sum(1 for r in last if not r["won"]),
        "formOppAvg": js_round(sum(r["oppR"] for r in last) / len(last)) if last else None,
        "formResid": round(sum(r["resid"] for r in last) / len(last), 3) if last else None,
    }


def matchup_model(ha: list[dict], hb: list[dict], a: int, b: int,
                  club_a, club_b, club_of: dict, today: int,
                  by_a: int | None = None, by_b: int | None = None, model=br.LEGACY) -> dict:
    """Win probability of a over b. ha/hb: mu_history() of each (already cut to 'as of')."""
    def w(r):
        return 0.5 ** ((today - r["day"]) / MU_HALF_LIFE) if r["day"] else 0.5

    ra = mu_rating_now(ha, by_a, today, model)
    rb = mu_rating_now(hb, by_b, today, model)
    base = (ra - rb) * math.log(10) / MU_SCALE
    feats = {}

    h2h = [r for r in ha if r["opp"] == b]
    feats["h2h"] = mu_shrunk([(w(r), r["sres"]) for r in h2h], MU_W["h2h"][1])

    common = ({r["opp"] for r in ha} & {r["opp"] for r in hb}) - {a, b}
    cma = [r for r in ha if r["opp"] in common]
    cmb = [r for r in hb if r["opp"] in common]
    feats["common"] = (mu_shrunk([(w(r), r["sres"]) for r in cma], MU_W["common"][1])
                       - mu_shrunk([(w(r), r["sres"]) for r in cmb], MU_W["common"][1]))

    ca = [r for r in ha if club_b and r["opp"] != b and club_of.get(r["opp"]) == club_b]
    cb = [r for r in hb if club_a and r["opp"] != a and club_of.get(r["opp"]) == club_a]
    feats["club"] = (mu_shrunk([(w(r), r["resid"]) for r in ca], MU_W["club"][1])
                     - mu_shrunk([(w(r), r["resid"]) for r in cb], MU_W["club"][1]))

    feats["form"] = (mu_shrunk([(1, r["sres"]) for r in ha[-MU_FORM_N:]], MU_W["form"][1])
                     - mu_shrunk([(1, r["sres"]) for r in hb[-MU_FORM_N:]], MU_W["form"][1]))

    adj = {k: max(-MU_ADJ_CAP, min(MU_ADJ_CAP, MU_W[k][0] * 4 * v)) for k, v in feats.items()}
    total = max(-MU_TOTAL_CAP, min(MU_TOTAL_CAP, sum(adj.values())))

    # Long-inactive ratings pull the estimate slightly toward 50%. Few matches no longer
    # shrink (Dec 2026 backtest, last 6 months: the 0.8/0.9 shrink cost 0.002-0.005 log-loss
    # in both the old and the SCALE-190 model); they only lower the confidence label.
    shrink, conf = 1.0, 2
    for h in (ha, hb):
        n = len(h)
        idle = (today - h[-1]["day"]) if h and h[-1]["day"] else 9999
        if n < 10:
            conf = min(conf, 0)
        elif n < MU_PROVISIONAL:
            conf = min(conf, 1)
        if idle > 180:
            shrink *= 0.95; conf = min(conf, 1)
    logit = (base + total) * shrink
    sig = lambda x: 1 / (1 + math.exp(-x))
    hw = sum(1 for r in h2h if r["won"])
    return {
        # Math.round(x*1e4)/1e4 as in dbcore.js (Python's round() is half-even: 0.9025 -> 0.902)
        "p": js_round(sig(logit) * 1e4) / 1e4,
        "pElo": js_round(sig(base) * 1e4) / 1e4,
        "adj": {k: js_round(v * 1e3) / 1e3 for k, v in adj.items()},
        "shrink": js_round(shrink * 1e3) / 1e3,
        "confidence": ["düşük", "orta", "yüksek"][conf],
        "h2hW": hw, "h2hL": len(h2h) - hw,
        "commonCount": len(common),
        "commonAW": sum(1 for r in cma if r["won"]), "commonAL": sum(1 for r in cma if not r["won"]),
        "commonBW": sum(1 for r in cmb if r["won"]), "commonBL": sum(1 for r in cmb if not r["won"]),
        **mu_common_list(cma, cmb),
        "clubW": sum(1 for r in ca if r["won"]), "clubL": sum(1 for r in ca if not r["won"]),
        "clubBW": sum(1 for r in cb if r["won"]), "clubBL": sum(1 for r in cb if not r["won"]),
    }


def mu_common_list(cma: list[dict], cmb: list[dict]) -> dict:
    """Per common opponent W-L of a and b, plus who did better (higher win rate)."""
    cl: dict[int, list[int]] = {}
    for r in cma:
        cl.setdefault(r["opp"], [0, 0, 0, 0])[0 if r["won"] else 1] += 1
    for r in cmb:
        cl.setdefault(r["opp"], [0, 0, 0, 0])[2 if r["won"] else 3] += 1
    rows, ab, bb = [], 0, 0
    for o, (aw, al, bw, bl) in cl.items():
        ra, rb = aw / (aw + al), bw / (bw + bl)
        better = "a" if ra > rb else "b" if rb > ra else ""
        ab += better == "a"
        bb += better == "b"
        rows.append({"opp": o, "aW": aw, "aL": al, "bW": bw, "bL": bl, "better": better})
    rows.sort(key=lambda x: (-(x["aW"] + x["aL"] + x["bW"] + x["bL"]), x["opp"]))
    return {"commonList": rows, "commonABetter": ab, "commonBBetter": bb}


def mu_load_history(conn: sqlite3.Connection, pid: int, adaptive=False) -> list[dict]:
    rows = conn.execute(
        "SELECT match_date, rating_before, rating_after, opponent_id, won, expected, game_share"
        + (", completed" if adaptive else "") + " FROM player_rating_history "
        "WHERE player_id=? ORDER BY rowid", (pid,)).fetchall()
    return mu_history([tuple(r) for r in rows])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # quiet
        pass

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path):
        if not path.exists() or not path.is_file():
            self.send_error(404)
            return
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".json": "application/json; charset=utf-8",
        }.get(path.suffix, "application/octet-stream")
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        q = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        try:
            if path.startswith("/api/"):
                self.route_api(path, q)
            elif path == "/" or not path.startswith("/"):
                self.send_file(WEB_DIR / "index.html")
            else:
                candidate = (WEB_DIR / path.lstrip("/")).resolve()
                if WEB_DIR in candidate.parents or candidate == WEB_DIR:
                    self.send_file(candidate)
                else:
                    self.send_file(WEB_DIR / "index.html")
        except Exception as exc:  # noqa: BLE001
            self.send_json({"error": str(exc)}, status=500)

    def route_api(self, path: str, q: dict):
        conn = db()
        try:
            if path == "/api/stats":
                self.send_json(self.api_stats(conn))
            elif path == "/api/homeInsights":
                self.send_json(self.api_home_insights(conn))
            elif path == "/api/rankings":
                self.send_json(self.api_rankings(conn, q))
            elif path.startswith("/api/player/"):
                self.send_json(self.api_player(conn, int(path.rsplit("/", 1)[1])))
            elif path.startswith("/api/elo_report/"):
                self.send_json(self.api_elo_report(conn, int(path.rsplit("/", 1)[1])))
            elif path.startswith("/api/h2h/"):
                a, b = path.split("/")[3:5]
                self.send_json(self.api_h2h(conn, int(a), int(b)))
            elif path.startswith("/api/common/"):
                a, b = path.split("/")[3:5]
                self.send_json(self.api_common(conn, int(a), int(b)))
            elif path == "/api/players":
                self.send_json(self.api_players(conn, q))
            elif path == "/api/tournaments":
                self.send_json(self.api_tournaments(conn, q))
            elif path.startswith("/api/tournament/"):
                self.send_json(self.api_tournament(conn, int(path.rsplit("/", 1)[1])))
            elif path == "/api/clubs":
                self.send_json(self.api_clubs(conn, q))
            elif path.startswith("/api/club/"):
                self.send_json(self.api_club(conn, int(path.rsplit("/", 1)[1])))
            elif path.startswith("/api/club_brief/"):
                row = conn.execute("SELECT club_id,name,abbrev,city FROM clubs WHERE club_id=?",
                                   (int(path.rsplit("/", 1)[1]),)).fetchone()
                self.send_json(dict(zip(("club_id", "name", "abbrev", "city"), row)) if row else {"error": "not found"})
            elif path == "/api/search":
                self.send_json(self.api_search(conn, q))
            elif path == "/api/club_opponents":
                self.send_json(self.api_club_opponents(conn, q))
            elif path == "/api/club_vs_club":
                self.send_json(self.api_club_vs_club(conn, q))
            elif path == "/api/matchup":
                self.send_json(self.api_matchup(conn, q))
            elif path == "/api/peer_map":
                import build_web_db as bw  # = web_precomputed 'peerMap', computed live here
                pm = bw.compute_peer_map(conn)
                pts = pm.get(f"{int(q.get('ag') or 0)}|{q.get('g') or ''}", [])
                by = dict(conn.execute("SELECT player_id, birth_year FROM players WHERE player_id IN (SELECT value FROM json_each(?))",
                                       (json.dumps([x[0] for x in pts]),)).fetchall())
                self.send_json({"points": [x + [by.get(x[0])] for x in pts]})
            elif path == "/api/age_bench":
                self.send_json(self.api_age_bench(conn, q))
            elif path == "/api/club_strength":
                self.send_json(self.api_club_strength(conn))
            elif path == "/api/field_strength":
                self.send_json(self.api_field_strength(conn, q))
            elif path == "/api/cat_stats":
                self.send_json(self.api_cat_stats(conn, q))
            elif path.startswith("/api/ikort/") and path.endswith("/klasman"):
                self.send_json(self.api_ikort_klasman(int(path.split("/")[-2])))
            elif path.startswith("/api/ikort/"):
                self.send_json(self.api_ikort(int(path.rsplit("/", 1)[1])))
            else:
                self.send_json({"error": "not found"}, status=404)
        finally:
            conn.close()

    # ---- endpoints ----
    def api_stats(self, conn):
        from datetime import date, timedelta
        g = lambda sql, p=(): conn.execute(sql, p).fetchone()[0]
        cutoff = (date.today() - timedelta(days=183)).strftime("%Y%m%d")
        af = "SUBSTR(last_match_date,7,4)||SUBSTR(last_match_date,4,2)||SUBSTR(last_match_date,1,2)>=?"
        ages = rows_to_dicts(conn.execute(
            f"SELECT age_group, count(*) n FROM player_ratings WHERE age_group IS NOT NULL AND {af} GROUP BY age_group ORDER BY age_group",
            (cutoff,)
        ).fetchall())
        return {
            "players": g("SELECT count(*) FROM players"),
            "ratedPlayers": g("SELECT count(*) FROM player_ratings"),
            "activeRatedPlayers": g(f"SELECT count(*) FROM player_ratings WHERE {af}", (cutoff,)),
            "clubs": g("SELECT count(*) FROM clubs"),
            "tournaments": g("SELECT count(*) FROM tournaments"),
            "matches": g("SELECT count(*) FROM matches"),
            "completed": g("SELECT count(*) FROM matches WHERE result_type='completed'"),
            "scored": g("SELECT count(*) FROM matches WHERE result_type IN ('completed','retirement')"),
            "byAgeGroup": ages,
        }

    def api_home_insights(self, conn):
        one = lambda sql, p=(): (lambda r: dict(r) if r else None)(conn.execute(sql, p).fetchone())
        many = lambda sql, p=(): rows_to_dicts(conn.execute(sql, p).fetchall())
        scal = lambda sql, p=(): conn.execute(sql, p).fetchone()[0]
        MONTHS = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
        from datetime import date, timedelta
        acs = (date.today() - timedelta(days=183)).strftime("%Y%m%d")
        af = lambda p="": (f"SUBSTR({p}last_match_date,7,4)||SUBSTR({p}last_match_date,4,2)||SUBSTR({p}last_match_date,1,2)>='{acs}'")
        year = scal("SELECT MAX(SUBSTR(match_date,7,4)) FROM matches WHERE match_date<>''") or ""
        yf = "SUBSTR(match_date,7,4)=?"
        busiest = one(f"SELECT SUBSTR(match_date,4,2) mo,count(*) n FROM matches WHERE {yf} AND match_date<>'' GROUP BY mo ORDER BY n DESC LIMIT 1", (year,))
        top_cat = one(f"SELECT age_group,gender,count(*) n FROM matches WHERE {yf} AND age_group IS NOT NULL AND gender<>'' GROUP BY age_group,gender ORDER BY n DESC LIMIT 1", (year,))
        season = {
            "year": year,
            "matches": scal(f"SELECT count(*) FROM matches WHERE {yf}", (year,)),
            "completed": scal(f"SELECT count(*) FROM matches WHERE {yf} AND result_type='completed'", (year,)),
            "tournaments": scal("SELECT count(*) FROM tournaments WHERE year=?", (int(year) if year else 0,)),
            "busiestMonth": MONTHS[int(busiest["mo"])] if busiest else "—",
            "topCategory": f"{top_cat['age_group']} Yaş {top_cat['gender']}" if top_cat else "—",
        }
        records = {
            "peak": one("SELECT player_id,name,round(peak_rating) v FROM player_ratings ORDER BY peak_rating DESC LIMIT 1"),
            "mostMatches": one("SELECT player_id,name,matches v FROM player_ratings ORDER BY matches DESC LIMIT 1"),
            "youngest": one("SELECT player_id,name,birth_year v,round(rating) rating FROM player_ratings WHERE matches>=5 AND birth_year IS NOT NULL ORDER BY birth_year DESC,rating DESC LIMIT 1"),
            "bestPct": one("SELECT player_id,name,wins,losses,round(wins*100.0/matches) v FROM player_ratings WHERE matches>=30 ORDER BY wins*1.0/matches DESC LIMIT 1"),
            "mostTournaments": one(
                """WITH pt AS (SELECT player_id,count(DISTINCT tournament_id) v FROM (
                        SELECT winner_id player_id,tournament_id FROM matches WHERE winner_id IS NOT NULL AND tournament_id IS NOT NULL
                        UNION ALL SELECT loser_id player_id,tournament_id FROM matches WHERE loser_id IS NOT NULL AND tournament_id IS NOT NULL
                    ) GROUP BY player_id)
                    SELECT pr.player_id,pr.name,pt.v FROM player_ratings pr JOIN pt ON pt.player_id=pr.player_id ORDER BY pt.v DESC LIMIT 1"""
            ),
        }
        rise = one(
            """WITH h AS (SELECT player_id,rating_after,SUBSTR(match_date,7,4)||SUBSTR(match_date,4,2)||SUBSTR(match_date,1,2) dk
                    FROM player_rating_history),
                strt AS (SELECT player_id,count(*) c,MIN(dk) mindk FROM h GROUP BY player_id)
                SELECT pr.player_id,pr.name,CAST(round(pr.rating-(SELECT rating_after FROM h WHERE h.player_id=strt.player_id AND h.dk=strt.mindk LIMIT 1)) AS INTEGER) v
                FROM strt JOIN player_ratings pr ON pr.player_id=strt.player_id WHERE strt.c>=5 ORDER BY v DESC LIMIT 1"""
        )
        if rise and rise.get("v") is not None:
            rise["v"] = (f"+{rise['v']}" if rise["v"] > 0 else str(rise["v"]))
        records["biggestRise"] = rise
        top_clubs = many(f"SELECT club_id,club_name,sum(wins) w,sum(losses) l,round(sum(wins)*100.0/(sum(wins)+sum(losses))) pct,count(*) n FROM player_ratings WHERE club_id IS NOT NULL AND club_name<>'' AND matches>=5 AND {af()} GROUP BY club_id HAVING n>=20 AND (w+l)>0 ORDER BY pct DESC LIMIT 8")
        max_birth = scal(f"SELECT MAX(birth_year) FROM player_ratings WHERE matches>=5 AND {af()}")
        young_talents = many(f"SELECT player_id,name,birth_year,rating,adj_rating,club_name FROM player_ratings WHERE birth_year>=? AND matches>=5 AND {af()} ORDER BY coalesce(adj_rating,rating) DESC LIMIT 10", (max_birth - 1,))
        upsets = many(
            f"""SELECT m.winner_id,wr.name wn,round(wr.rating) wrating,m.loser_id,lr.name ln,round(lr.rating) lrating,round(lr.rating-wr.rating) gap,m.match_date,m.event
               FROM matches m JOIN player_ratings wr ON wr.player_id=m.winner_id JOIN player_ratings lr ON lr.player_id=m.loser_id
               WHERE m.result_type='completed' AND wr.matches>=10 AND lr.matches>=10 AND {af('wr.')} AND {af('lr.')} AND lr.rating-wr.rating>0
               ORDER BY gap DESC LIMIT 6"""
        )
        cohorts = many(f"SELECT birth_year,round(avg(rating)) avg,count(*) n FROM player_ratings WHERE birth_year IS NOT NULL AND matches>=5 AND {af()} GROUP BY birth_year HAVING n>=20 ORDER BY birth_year DESC LIMIT 8")
        cities = many("SELECT p.city,count(*) n FROM player_ratings pr JOIN players p ON p.player_id=pr.player_id WHERE p.city<>'' AND p.city IS NOT NULL GROUP BY p.city ORDER BY n DESC LIMIT 10")
        return {"season": season, "records": records, "topClubs": top_clubs, "youngTalents": young_talents, "upsets": upsets, "cohorts": cohorts, "cities": cities}

    def api_rankings(self, conn, q):
        where, params = ["1=1"], []
        if q.get("age_group"):
            where.append("pr.age_group=?"); params.append(int(q["age_group"]))
        if q.get("club_id"):
            where.append("p.club_id=?"); params.append(int(q["club_id"]))
        if q.get("gender"):
            where.append("p.gender=?"); params.append(q["gender"])
        if q.get("birth_year"):
            ys = [int(x) for x in str(q["birth_year"]).split(",") if x.strip().isdigit()]
            if ys:
                where.append(f"p.birth_year IN ({','.join('?' * len(ys))})"); params.extend(ys)
        if q.get("city"):
            where.append("p.city=?"); params.append(q["city"])
        if q.get("q"):
            where.append(f"{foldsql('p.name')} LIKE ?"); params.append(f"%{fold(q['q'])}%")
        if q.get("active_only"):
            from datetime import date, timedelta
            cutoff = (date.today() - timedelta(days=183)).strftime("%Y%m%d")
            where.append(f"SUBSTR(pr.last_match_date,7,4)||SUBSTR(pr.last_match_date,4,2)||SUBSTR(pr.last_match_date,1,2)>='{cutoff}'")
        if q.get("min_matches") is not None:
            where.append("pr.matches>=?"); params.append(int(q["min_matches"]))
        limit = min(int(q.get("limit", 50)), 500)
        offset = int(q.get("offset", 0))
        if q.get("age_group") and q.get("gender"):
            order_col = "pr.age_group_rank"
        elif q.get("age_group"):
            order_col = "pr.overall_rank"  # both genders: Elo order; UI numbers rows 1..n
        elif q.get("gender"):
            order_col = "pr.gender_rank"
        else:
            order_col = "pr.overall_rank"
        ag = int(q["age_group"]) if q.get("age_group") else None
        ag_sel = ",pr.ag_wins,pr.ag_losses" if ag else ""  # precomputed in build_ratings (age_group = filter)
        sql = f"""
            SELECT p.player_id, p.name, p.birth_year, p.gender, p.club_id, p.club_name, p.city AS player_city, cl.abbrev AS club_abbrev,
                   pr.rating, pr.peak_rating, pr.matches, pr.wins, pr.losses, pr.age_group,
                   pr.first_match_date, pr.last_match_date, pr.overall_rank, pr.gender_rank, pr.age_group_rank, pr.adj_rating, pr.adj_pct,
                   p.kp{ag_sel}
            FROM players p LEFT JOIN player_ratings pr ON pr.player_id=p.player_id
            LEFT JOIN clubs cl ON cl.club_id=p.club_id
            WHERE {' AND '.join(where)} ORDER BY ({order_col} IS NULL),{order_col},(pr.rating IS NULL),pr.rating DESC,p.name LIMIT ? OFFSET ?
        """
        rows = rows_to_dicts(conn.execute(sql, (*params, limit, offset)).fetchall())
        if ag:
            for r in rows:
                r["wins"] = r.pop("ag_wins", r["wins"])
                r["losses"] = r.pop("ag_losses", r["losses"])
        total = conn.execute(
            f"SELECT count(*) FROM players p LEFT JOIN player_ratings pr ON pr.player_id=p.player_id WHERE {' AND '.join(where)}",
            params,
        ).fetchone()[0]
        years = [r[0] for r in conn.execute("SELECT DISTINCT birth_year FROM players WHERE birth_year IS NOT NULL ORDER BY birth_year").fetchall()]
        return {"total": total, "limit": limit, "offset": offset, "years": years, "rankings": rows}

    def api_elo_report(self, conn, pid):
        """Every rated match with the factors build_ratings applied (mirrors dbcore.js elo_report)."""
        pr = conn.execute("SELECT * FROM player_ratings WHERE player_id=?", (pid,)).fetchone()
        if not pr:
            return {"error": "no rating"}
        meta = snapshot(conn)
        model = br.COMBINED if meta else br.LEGACY
        R = ELO_RPT
        hist = conn.execute("SELECT match_date,rating_before,rating_after,opponent_id,won,expected"
                            + (", clipped, base_k" if meta else "") + " FROM player_rating_history WHERE player_id=? ORDER BY rowid", (pid,)).fetchall()
        by_key: dict = {}
        for m in conn.execute(
                "SELECT m.match_id,m.match_date,m.winner_id,m.loser_id,m.p1_id,m.stage,m.age_group,m.tournament_id,"
                "m.start_time,m.match_code,m.result_type,t.name tname,t.category FROM matches m LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id "
                "WHERE m.result_type IN ('completed','retirement') AND (m.winner_id=? OR m.loser_id=?)"
                + (" AND coalesce(m.is_double,0)=0" if meta else ""), (pid, pid)):
            o = m["loser_id"] if m["winner_id"] == pid else m["winner_id"]
            by_key.setdefault((m["match_date"], o), []).append(m)
        for group in by_key.values():
            group.sort(key=lambda m: (chrono_key(m), m["match_id"]))
        names: dict = {}
        rows, prev = [], None
        for h in hist:
            cands = by_key.get((h["match_date"], h["opponent_id"]), [])
            i = next((j for j, m in enumerate(cands) if (m["winner_id"] == pid) == bool(h["won"])), 0)
            m = cands.pop(i) if cands else None
            e = min(max(h["expected"], 1e-9), 1 - 1e-9)
            cat = m["category"] if m else None
            tier = "super" if cat in R["SUPER"] else "k1" if cat == "Kategori 1" else "k2" if cat == "Kategori 2" else "hs"
            tier_mult = R["BASE"] * (R["W"][tier] / R["W"]["hs"]) ** R["GAMMA"]
            share = None
            if m:
                a = b = 0
                for st, g1, g2 in ((x["set_type"], x["p1_games"], x["p2_games"]) for x in match_sets(conn, m["match_id"])):
                    if g1 is None or g2 is None:
                        continue
                    if st == "matchTiebreak":
                        if g1 > g2:
                            a += 1
                        else:
                            b += 1
                    else:
                        a += g1
                        b += g2
                if a + b > 0:
                    share = a / (a + b) if m["p1_id"] == m["winner_id"] else b / (a + b)  # winner's share, as build_ratings
            retired = bool(m and m["result_type"] == "retirement")
            ret_mult = model.retirement if retired else 1.0
            margin_mult = br.margin_mult(share, model)
            delta = h["rating_after"] - h["rating_before"]
            won = int(h["won"])
            own = share if won or share is None else 1-share
            mscore = br.match_score(won, own, model)
            res = mscore - h["expected"]
            floor = model.floor * (won - h["expected"])
            clipped = bool(h["clipped"]) if meta else (res < floor if won else res > floor)
            opp = h["opponent_id"]
            if opp not in names:
                nm = conn.execute("SELECT name FROM players WHERE player_id=?", (opp,)).fetchone()
                names[opp] = nm[0] if nm else None
            rows.append({
                "date": h["match_date"], "won": bool(h["won"]), "expected": h["expected"],
                "before": h["rating_before"], "after": h["rating_after"], "delta": delta,
                "drift": 0 if prev is None else h["rating_before"] - prev,
                "opponentId": opp, "opponentName": names[opp],
                "opponentRating": h["rating_before"] + MU_SCALE * math.log10(1 / e - 1),
                "tournamentId": m["tournament_id"] if m else None, "tournamentName": m["tname"] if m else None,
                "category": cat, "tier": tier, "stage": m["stage"] if m else None, "ageGroup": m["age_group"] if m else None,
                "score": build_score(conn, m["match_id"], m["p1_id"] == pid) if m else "",
                "share": share, "tierMult": tier_mult, "marginMult": margin_mult,
                "matchScore": mscore, "clipped": clipped,
                "k": h["base_k"] if meta else (lambda d: delta / (d * tier_mult * margin_mult * ret_mult) if abs(d) > 0.004 else None)(floor if clipped else res),
                "retired": retired,
            })
            prev = h["rating_after"]
        cohort = active = []
        if pr["birth_year"]:
            cohort = [r[0] for r in conn.execute(
                "SELECT player_id FROM player_ratings WHERE birth_year=? AND gender IS ? ORDER BY rating DESC",
                (pr["birth_year"], pr["gender"]))]
            from datetime import date, timedelta
            cut = snapshot_date(conn) - timedelta(days=182)
            active = [r[0] for r in conn.execute(
                "SELECT player_id FROM player_ratings WHERE birth_year=? AND gender IS ? AND "
                "CAST(SUBSTR(last_match_date,7,4)||SUBSTR(last_match_date,4,2)||SUBSTR(last_match_date,1,2) AS INTEGER)>=? "
                "ORDER BY rating DESC", (pr["birth_year"], pr["gender"], int(cut.strftime("%Y%m%d"))))]
        rk = lambda xs: xs.index(pid) + 1 if pid in xs else 0
        return {"snapshot": meta, "rating": dict(pr), "rows": rows,
                "cohort": {"rank": rk(cohort), "total": len(cohort), "activeRank": rk(active), "activeTotal": len(active)}}

    def api_player(self, conn, pid):
        rating = conn.execute("SELECT * FROM player_ratings WHERE player_id=?", (pid,)).fetchone()
        base = conn.execute("SELECT * FROM players WHERE player_id=?", (pid,)).fetchone()
        if not rating and not base:
            return {"error": "player not found"}
        matches = player_matches(conn, pid)
        # record by stage
        stages = {}
        opp = {}
        for m in matches:
            st = m["stage"] or "—"
            d = stages.setdefault(st, {"w": 0, "l": 0})
            d["w" if m["won"] else "l"] += 1
            o = opp.setdefault(m["opponentId"], {"name": m["opponentName"], "w": 0, "l": 0})
            o["w" if m["won"] else "l"] += 1
        top_opponents = sorted(
            [{"playerId": k, **v, "total": v["w"] + v["l"]} for k, v in opp.items()],
            key=lambda x: x["total"], reverse=True,
        )[:8]
        kh = conn.execute(
            "SELECT year, week, type, puan FROM klasman_puan WHERE player_id=? ORDER BY year, week",
            (pid,),
        ).fetchall()
        rh = conn.execute(
            "SELECT match_date, rating_before, rating_after FROM player_rating_history WHERE player_id=? ORDER BY rowid",
            (pid,),
        ).fetchall()
        return {
            "player": dict(base) if base else None,
            "rating": dict(rating) if rating else None,
            "ratingHistory": [dict(r) for r in rh],
            "lastFinals": [{"event": r["event"], "winnerId": r["winner_id"], "loserId": r["loser_id"]}
                           for r in (mu_finals(conn, matches[0]["tournamentId"]) if matches and matches[0].get("tournamentId") else [])],
            "recentMatches": matches[:25],
            "totalMatches": len(matches),
            "stageRecord": stages,
            "topOpponents": top_opponents,
            "klasmanHistory": [dict(r) for r in kh],
        }

    def api_h2h(self, conn, a, b):
        rows = conn.execute(
            """SELECT m.match_id, m.match_date, m.event, m.stage, m.age_group, m.winner_id, m.loser_id, m.p1_id,
                      m.tournament_id, m.start_time, m.match_code, t.name AS tname
               FROM matches m LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
               WHERE m.result_type='completed'
               AND ((m.winner_id=? AND m.loser_id=?) OR (m.winner_id=? AND m.loser_id=?))""",
            (a, b, b, a),
        ).fetchall()
        rows.sort(key=chrono_key, reverse=True)  # newest first, as player_matches
        na = conn.execute("SELECT name FROM players WHERE player_id=?", (a,)).fetchone()
        nb = conn.execute("SELECT name FROM players WHERE player_id=?", (b,)).fetchone()
        wins_a = sum(1 for r in rows if r["winner_id"] == a)
        out = []
        for r in rows:
            out.append({
                "date": r["match_date"], "event": r["event"], "stage": r["stage"], "ageGroup": r["age_group"],
                "winnerId": r["winner_id"], "aWon": r["winner_id"] == a,
                "tournamentId": r["tournament_id"], "tournamentName": r["tname"],
                "score": build_score(conn, r["match_id"], player_is_first=(r["p1_id"] == a)),
                "sets": build_set_cols(conn, r["match_id"], player_is_first=(r["p1_id"] == r["winner_id"])),
            })
        return {
            "a": {"playerId": a, "name": na["name"] if na else f"#{a}", "wins": wins_a},
            "b": {"playerId": b, "name": nb["name"] if nb else f"#{b}", "wins": len(rows) - wins_a},
            "total": len(rows), "matches": out,
        }

    def _opponent_record(self, conn, pid):
        rows = conn.execute(
            """SELECT winner_id, loser_id FROM matches
               WHERE result_type='completed' AND winner_id IS NOT NULL AND loser_id IS NOT NULL
               AND (winner_id=? OR loser_id=?)""",
            (pid, pid),
        ).fetchall()
        rec = {}
        for r in rows:
            won = r["winner_id"] == pid
            opp = r["loser_id"] if won else r["winner_id"]
            d = rec.setdefault(opp, {"w": 0, "l": 0})
            d["w" if won else "l"] += 1
        return rec

    def _matches_between(self, conn, p, opp):
        rows = conn.execute(
            """SELECT m.match_id, m.match_date, m.event, m.stage, m.winner_id, m.p1_id,
                      m.tournament_id, t.name AS tname
               FROM matches m LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
               WHERE m.result_type='completed'
               AND ((m.winner_id=? AND m.loser_id=?) OR (m.winner_id=? AND m.loser_id=?))""",
            (p, opp, opp, p),
        ).fetchall()
        out = []
        for r in rows:
            won = r["winner_id"] == p
            out.append({
                "date": r["match_date"], "event": r["event"], "stage": r["stage"],
                "won": won, "tournamentId": r["tournament_id"], "tournamentName": r["tname"],
                "score": build_score(conn, r["match_id"], player_is_first=(r["p1_id"] == p)),
            })
        return out

    def api_common(self, conn, a, b):
        ra, rb = self._opponent_record(conn, a), self._opponent_record(conn, b)
        common_ids = (set(ra) & set(rb)) - {a, b}
        na = conn.execute("SELECT name FROM players WHERE player_id=?", (a,)).fetchone()
        nb = conn.execute("SELECT name FROM players WHERE player_id=?", (b,)).fetchone()
        names = {}
        for oid in common_ids:
            row = conn.execute("SELECT name FROM players WHERE player_id=?", (oid,)).fetchone()
            names[oid] = row["name"] if row else f"#{oid}"
        common = []
        a_sum = {"w": 0, "l": 0}
        b_sum = {"w": 0, "l": 0}
        a_better = b_better = even = 0
        for oid in sorted(common_ids):  # id order before the stable sort: ties as dbcore.js (Object.keys)
            aw, al = ra[oid]["w"], ra[oid]["l"]
            bw, bl = rb[oid]["w"], rb[oid]["l"]
            a_sum["w"] += aw; a_sum["l"] += al
            b_sum["w"] += bw; b_sum["l"] += bl
            ar = aw / (aw + al) if aw + al else 0
            br = bw / (bw + bl) if bw + bl else 0
            if ar > br: a_better += 1
            elif br > ar: b_better += 1
            else: even += 1
            common.append({
                "opponentId": oid, "name": names[oid],
                "aW": aw, "aL": al, "bW": bw, "bL": bl,
                "total": aw + al + bw + bl,
                "aMatches": self._matches_between(conn, a, oid),
                "bMatches": self._matches_between(conn, b, oid),
            })
        common.sort(key=lambda x: x["total"], reverse=True)
        return {
            "a": {"playerId": a, "name": na["name"] if na else f"#{a}"},
            "b": {"playerId": b, "name": nb["name"] if nb else f"#{b}"},
            "commonCount": len(common_ids),
            "aVsCommon": a_sum, "bVsCommon": b_sum,
            "aBetter": a_better, "bBetter": b_better, "even": even,
            "common": common,
        }

    def api_players(self, conn, q):
        where, params = ["1=1"], []
        if q.get("q"):
            where.append(f"{foldsql('p.name')} LIKE ?"); params.append(f"%{fold(q['q'])}%")
        if q.get("gender"):
            where.append("p.gender=?"); params.append(q["gender"])
        if q.get("birth_year"):
            ys = [int(x) for x in str(q["birth_year"]).split(",") if x.strip().isdigit()]
            if ys:
                where.append(f"p.birth_year IN ({','.join('?' * len(ys))})"); params.extend(ys)
        if q.get("city"):
            where.append("p.city=?"); params.append(q["city"])
        if q.get("club_id"):
            where.append("p.club_id=?"); params.append(int(q["club_id"]))
        if q.get("rated") == "1":
            where.append("pr.player_id IS NOT NULL")
        limit = min(int(q.get("limit", 50)), 200)
        offset = int(q.get("offset", 0))
        wc = " AND ".join(where)
        sql = f"""
            SELECT p.player_id, p.name, p.birth_year, p.gender, p.club_id, p.club_name, p.city,
                   pr.rating, pr.adj_rating, pr.matches, pr.age_group,
                   p.kp
            FROM players p LEFT JOIN player_ratings pr ON pr.player_id=p.player_id
            WHERE {wc}
            ORDER BY (pr.rating IS NULL), pr.rating DESC, p.name
            LIMIT ? OFFSET ?
        """
        rows = rows_to_dicts(conn.execute(sql, (*params, limit, offset)).fetchall())
        total = conn.execute(
            f"SELECT count(*) FROM players p LEFT JOIN player_ratings pr ON pr.player_id=p.player_id WHERE {wc}",
            params,
        ).fetchone()[0]
        years = [r[0] for r in conn.execute("SELECT DISTINCT birth_year FROM players WHERE birth_year IS NOT NULL ORDER BY birth_year").fetchall()]
        return {"total": total, "limit": limit, "offset": offset, "years": years, "players": rows}

    def api_tournaments(self, conn, q):
        where, params = ["1=1"], []
        if q.get("include_ongoing"):
            where.append("t.source_tab IN ('gecmis','guncel')")
        else:
            where.append("t.source_tab='gecmis'")
        if q.get("q"):
            where.append(f"({foldsql('t.name')} LIKE ? OR {foldsql('t.title')} LIKE ?)"); params += [f"%{fold(q['q'])}%", f"%{fold(q['q'])}%"]
        if q.get("city"):
            where.append("t.city=?"); params.append(q["city"])
        if q.get("year"):
            where.append("t.year=?"); params.append(int(q["year"]))
        if q.get("age_group"):
            where.append("t.age_group=?"); params.append(int(q["age_group"]))
        limit = min(int(q.get("limit", 700)), 700)
        dord = "SUBSTR(REPLACE(t.start_date,' ',''),7,4)||SUBSTR(REPLACE(t.start_date,' ',''),4,2)||SUBSTR(REPLACE(t.start_date,' ',''),1,2)"
        order = f"t.match_count DESC, {dord} DESC, t.tournament_id DESC" if q.get("sort") == "size" else f"{dord} DESC, t.tournament_id DESC"
        sql = f"""
            SELECT t.tournament_id, t.name, t.title, t.city, t.start_date, t.year, t.type_text, t.surface, t.court_type,
                   t.source_tab, c.name AS club_name, t.match_count, t.player_count
            FROM tournaments t LEFT JOIN clubs c ON c.club_id=t.club_id
            WHERE {' AND '.join(where)} AND (t.match_count>0 OR t.source_tab='guncel')
            ORDER BY {order} LIMIT ?
        """
        rows = rows_to_dicts(conn.execute(sql, (*params, limit)).fetchall())
        years = [r[0] for r in conn.execute("SELECT DISTINCT year FROM tournaments WHERE year IS NOT NULL ORDER BY year DESC").fetchall()]
        age_groups = [r[0] for r in conn.execute("SELECT DISTINCT age_group FROM tournaments WHERE age_group IS NOT NULL ORDER BY age_group").fetchall()]
        cities = [r[0] for r in conn.execute("SELECT DISTINCT city FROM tournaments WHERE city IS NOT NULL AND city<>'' ORDER BY city").fetchall()]
        return {"total": len(rows), "years": years, "age_groups": age_groups, "cities": cities, "tournaments": rows}

    def api_tournament(self, conn, tid):
        t = conn.execute("SELECT * FROM tournaments WHERE tournament_id=?", (tid,)).fetchone()
        if not t:
            return {"error": "tournament not found"}
        club = conn.execute("SELECT name, city FROM clubs WHERE club_id=?", (t["club_id"],)).fetchone() if t["club_id"] else None
        cats = rows_to_dicts(conn.execute(
            """SELECT event, age_group, gender, count(*) n,
                      sum(CASE WHEN result_type='completed' THEN 1 ELSE 0 END) completed
               FROM matches WHERE tournament_id=? AND event<>'' GROUP BY event ORDER BY n DESC""",
            (tid,),
        ).fetchall())
        # champion / finalist per event from the main-draw final (mu_finals; = finalsOf in dbcore)
        champs, finals = {}, {}
        for r in mu_finals(conn, tid):
            champs[r["event"]] = r["winner_id"]
            finals[r["event"]] = r["loser_id"]
        # matches
        mrows = conn.execute(
            """SELECT match_id, event, stage, gender, day_name, match_date, court, start_time, match_code, result_type,
                      winner_id, loser_id, p1_id, winner_rating, loser_rating FROM matches WHERE tournament_id=?""",
            (tid,),
        ).fetchall()
        ids = set()
        for r in mrows:
            ids.update([r["winner_id"], r["loser_id"]])
        ids |= set(champs.values()) | set(finals.values())
        names = {}
        for pid in ids:
            if pid is None:
                continue
            row = conn.execute("SELECT name FROM players WHERE player_id=?", (pid,)).fetchone()
            names[pid] = row["name"] if row else f"#{pid}"

        matches = []
        for r in mrows:
            if r["winner_id"] is None or r["loser_id"] is None:
                continue
            matches.append({
                "event": r["event"], "stage": r["stage"], "gender": r["gender"], "dayName": r["day_name"],
                "date": r["match_date"], "court": r["court"], "startTime": r["start_time"], "matchCode": r["match_code"],
                "resultType": r["result_type"],
                "winnerId": r["winner_id"], "winnerName": names.get(r["winner_id"]),
                "loserId": r["loser_id"], "loserName": names.get(r["loser_id"]),
                "winnerRating": r["winner_rating"], "loserRating": r["loser_rating"],
                "score": build_score(conn, r["match_id"], player_is_first=(r["p1_id"] == r["winner_id"])),
                "sets": build_set_cols(conn, r["match_id"], player_is_first=(r["p1_id"] == r["winner_id"])),
            })
        for c in cats:
            cid = champs.get(c["event"])
            fid = finals.get(c["event"])
            c["championId"] = cid
            c["championName"] = names.get(cid) if cid else None
            c["finalistId"] = fid
            c["finalistName"] = names.get(fid) if fid else None
        return {"tournament": dict(t), "club": dict(club) if club else None,
                "categories": cats, "matches": matches}

    def api_clubs(self, conn, q):
        where, params = ["1=1"], []
        if q.get("q"):
            where.append(f"{foldsql('c.name')} LIKE ?"); params.append(f"%{fold(q['q'])}%")
        if q.get("city"):
            where.append("c.city=?"); params.append(q["city"])
        limit = min(int(q.get("limit", 100)), 600)
        order_map = {
            "elo": "pr.avg_rating IS NULL, pr.avg_rating DESC",
            "pct": "((coalesce(total_wins,0)+coalesce(total_losses,0))>=20) DESC, coalesce(total_wins,0)*1.0/nullif(coalesce(total_wins,0)+coalesce(total_losses,0),0) DESC",
            "rated": "rated_count DESC",
            "players": "player_count DESC",
        }
        order = order_map.get(q.get("sort"), order_map["players"])
        sql = f"""
            SELECT c.club_id, c.name, c.abbrev, c.city,
                   coalesce(pc.n, 0) AS player_count,
                   coalesce(pr.rated_count, 0) AS rated_count,
                   coalesce(pr.total_wins, 0) AS total_wins,
                   coalesce(pr.total_losses, 0) AS total_losses,
                   pr.avg_rating
            FROM clubs c
            LEFT JOIN (SELECT club_id, count(*) n FROM players GROUP BY club_id) pc ON pc.club_id=c.club_id
            LEFT JOIN (SELECT club_id, count(*) rated_count, sum(wins) total_wins, sum(losses) total_losses, round(avg(coalesce(adj_rating,rating))) avg_rating FROM player_ratings GROUP BY club_id) pr ON pr.club_id=c.club_id
            WHERE {' AND '.join(where)}
            ORDER BY {order} LIMIT ?
        """
        cities = [r[0] for r in conn.execute("SELECT DISTINCT city FROM clubs WHERE city IS NOT NULL AND city<>'' ORDER BY city").fetchall()]
        return {"clubs": rows_to_dicts(conn.execute(sql, (*params, limit)).fetchall()), "cities": cities}

    def api_club(self, conn, club_id):
        c = conn.execute("""
            SELECT c.club_id, c.name, c.abbrev, c.city,
                   coalesce(pc.n, 0) AS player_count,
                   coalesce(pr.rated_count, 0) AS rated_count,
                   coalesce(pr.total_wins, 0) AS total_wins,
                   coalesce(pr.total_losses, 0) AS total_losses,
                   pr.avg_rating
            FROM clubs c
            LEFT JOIN (SELECT club_id, count(*) n FROM players GROUP BY club_id) pc ON pc.club_id=c.club_id
            LEFT JOIN (SELECT club_id, count(*) rated_count, sum(wins) total_wins, sum(losses) total_losses, round(avg(coalesce(adj_rating,rating))) avg_rating FROM player_ratings GROUP BY club_id) pr ON pr.club_id=c.club_id
            WHERE c.club_id=?""", (club_id,)).fetchone()
        if not c:
            return {"error": "not found"}
        c = dict(c)
        c["tournament_count"] = conn.execute("SELECT count(*) FROM tournaments WHERE club_id=?", (club_id,)).fetchone()[0]
        from datetime import date, timedelta
        cutoff = (date.today() - timedelta(days=183)).strftime("%Y%m%d")
        players = rows_to_dicts(conn.execute("""
            SELECT p.player_id, p.name, p.birth_year, p.gender,
                   pr.rating, pr.age_group, pr.overall_rank, pr.age_group_rank, pr.gender_rank, pr.adj_rating, pr.adj_pct,
                   pr.wins, pr.losses, pr.matches
            FROM players p JOIN player_ratings pr ON pr.player_id=p.player_id
            WHERE p.club_id=?
            AND pr.last_match_date IS NOT NULL
            AND SUBSTR(pr.last_match_date,7,4)||SUBSTR(pr.last_match_date,4,2)||SUBSTR(pr.last_match_date,1,2)>=?
            ORDER BY coalesce(pr.adj_rating,pr.rating) DESC""", (club_id, cutoff)).fetchall())
        tournaments = rows_to_dicts(conn.execute("""
            SELECT tournament_id, name, city, start_date, year, type_text
            FROM tournaments WHERE club_id=? ORDER BY year DESC, tournament_id DESC LIMIT 20""", (club_id,)).fetchall())
        return {"club": dict(c), "players": players, "tournaments": tournaments}

    def api_ikort(self, pid):
        import urllib.request, re as _re, ssl
        url = f"https://ikort.com.tr/oyuncu-profil/{pid}?page=genelbilgi"
        ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"})
            with urllib.request.urlopen(req, timeout=8, context=ctx) as r:
                html = r.read().decode("utf-8", errors="replace")
        except Exception as e:
            return {"error": str(e)}
        def extract(label):
            # Skip HTML tags (attrs may contain numbers) to reach the visible text value
            m = _re.search(label + r'(?:[^<\d]|<[^>]*>)*?(\d+)', html, _re.I)
            return int(m.group(1)) if m else None
        # profile photo, as in the worker: <img src="/public/profile/..." class="playerp_img">;
        # the placeholder empty_pp.png means none
        ph = _re.search(r'<img[^>]*src="([^"]+)"[^>]*class="playerp_img', html, _re.I)
        photo = None
        if ph and "empty_pp" not in ph.group(1):
            from urllib.parse import urljoin
            photo = urljoin("https://ikort.com.tr", ph.group(1))
        return {
            "playerId": pid,
            "ikortUrl": url,
            "photo": photo,
            "klasmanPuan": extract(r"Genel Klasman Puan"),
            "klasmanSira": extract(r"Genel Klasman S[ıi]ra"),
            # WTN (World Tennis Number, 40 → 1, lower is better), as in the worker
            "wtn": (lambda m: float(m.group(1).replace(",", ".")) if m else None)(
                _re.search(r"WTN Puan[ıi]\s*</div>\s*<div[^>]*>\s*(\d{1,2}(?:[.,]\d+)?)\s*<", html, _re.I)),
        }

    def api_ikort_klasman(self, pid):
        import urllib.request, re as _re, ssl
        url = f"https://ikort.com.tr/oyuncu-profil/{pid}?page=genelklasman"
        ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"})
            with urllib.request.urlopen(req, timeout=10, context=ctx) as r:
                html = r.read().decode("utf-8", errors="replace")
        except Exception as e:
            return {"error": str(e)}
        def xnum(label):
            m = _re.search(label + r'(?:[^<\d]|<[^>]*>)*?(\d+)', html, _re.I)
            return int(m.group(1)) if m else None
        def clean(s):
            return ' '.join(_re.sub(r'<[^>]+>', ' ', s).split())
        summary = {
            "puan": xnum(r"Genel Klasman Puan"),
            "sira": xnum(r"Genel Klasman S[ıi]ra"),
            "ulusal": xnum(r"Ulusal Puan"),
            "uluslararasi": xnum(r"Uluslararas[ıi] Puan"),
        }
        # Collect section headings (h2-h5) and data rows by position, then sort
        items = []
        for m in _re.finditer(r'<h[2-5]\b[^>]*>(.*?)</h[2-5]>', html, _re.S | _re.I):
            t = clean(m.group(1))
            if t and len(t) < 120:
                items.append((m.start(), "header", [t]))
        for m in _re.finditer(r'<tr\b([^>]*)>(.*?)</tr>', html, _re.S | _re.I):
            tr_attrs, tr_html = m.group(1), m.group(2)
            ths = [clean(th) for th in _re.findall(r'<th\b[^>]*>(.*?)</th>', tr_html, _re.S | _re.I)]
            raw_tds = _re.findall(r'<td\b[^>]*>(.*?)</td>', tr_html, _re.S | _re.I)
            tds = [clean(td) for td in raw_tds]
            if ths and not tds:
                pass  # skip column-header rows
            elif tds and any(_re.search(r'\d{2}[-./]\d{2}[-./]\d{4}', c) for c in tds):
                # counted: check tr class or first td raw content
                tr_cls = (_re.search(r'class=["\']([^"\']+)', tr_attrs) or _re.search(r'$', '')).group(1) if _re.search(r'class=', tr_attrs) else ''
                sayilan_raw = raw_tds[0] if raw_tds else ''
                counted = bool(_re.search(r'pointsticked', sayilan_raw, _re.I))
                items.append((m.start(), "data", tds, sayilan_raw[:800], counted))
        items.sort(key=lambda x: x[0])
        rows = []
        for item in items:
            if item[1] == "header":
                rows.append({"type": "header", "cells": item[2]})
            else:
                rows.append({"type": "data", "cells": item[2], "sayilan": item[3], "counted": item[4]})
        return {"summary": summary, "rows": rows}

    def api_club_opponents(self, conn, q):
        pid = int(q.get("player", 0) or 0)
        cid = int(q.get("club_id", 0) or 0)
        if not pid or not cid:
            return {"opponents": []}
        rows = conn.execute(
            """SELECT m.match_id, m.match_date, m.event, m.stage, m.winner_id, m.loser_id, m.p1_id,
                      m.tournament_id, t.name AS tournament_name,
                      opp.player_id AS opp_id, opp.name AS opp_name
               FROM matches m
               LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
               JOIN players opp ON opp.player_id=CASE WHEN m.winner_id=? THEN m.loser_id ELSE m.winner_id END
               WHERE (m.winner_id=? OR m.loser_id=?) AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
                 AND opp.club_id=?
               ORDER BY SUBSTR(REPLACE(m.match_date,' ',''),7,4)||SUBSTR(REPLACE(m.match_date,' ',''),4,2)||SUBSTR(REPLACE(m.match_date,' ',''),1,2) DESC""",
            (pid, pid, pid, cid),
        ).fetchall()
        by_opp: dict = {}
        for r in rows:
            oid = r["opp_id"]
            if oid not in by_opp:
                by_opp[oid] = {"oppId": oid, "oppName": r["opp_name"], "w": 0, "l": 0, "matches": []}
            won = r["winner_id"] == pid
            by_opp[oid]["w" if won else "l"] += 1
            by_opp[oid]["matches"].append({
                "date": r["match_date"], "event": r["event"], "stage": r["stage"], "won": won,
                "score": build_score(conn, r["match_id"], r["p1_id"] == pid),
                "tournamentId": r["tournament_id"], "tournamentName": r["tournament_name"],
            })
        opponents = sorted(by_opp.values(), key=lambda x: x["w"] + x["l"], reverse=True)
        return {"opponents": opponents}

    def api_club_vs_club(self, conn, q):
        ca = int(q.get("club_a", 0) or 0)
        cb = int(q.get("club_b", 0) or 0)
        lim = min(int(q.get("limit", 150) or 150), 400)
        if not ca or not cb:
            return {"matches": [], "aWins": 0, "bWins": 0, "total": 0, "byGender": {}}
        rows = rows_to_dicts(conn.execute(
            """SELECT m.match_id, m.match_date, m.event, m.stage, m.winner_id, m.loser_id,
                      m.p1_id, m.tournament_id, t.name AS tournament_name,
                      pw.name AS winner_name, pw.club_id AS winner_club,
                      pl.name AS loser_name, pl.club_id AS loser_club,
                      pr.gender AS match_gender
               FROM matches m
               LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
               JOIN players pw ON pw.player_id=m.winner_id
               JOIN players pl ON pl.player_id=m.loser_id
               LEFT JOIN player_ratings pr ON pr.player_id=m.winner_id
               WHERE m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
                 AND ((pw.club_id=? AND pl.club_id=?) OR (pw.club_id=? AND pl.club_id=?))
               ORDER BY SUBSTR(REPLACE(m.match_date,' ',''),7,4)||SUBSTR(REPLACE(m.match_date,' ',''),4,2)||SUBSTR(REPLACE(m.match_date,' ',''),1,2) DESC
               LIMIT ?""",
            (ca, cb, cb, ca, lim),
        ).fetchall())
        a_wins = 0
        b_wins = 0
        by_gender: dict = {}
        for r in rows:
            aw = r["winner_club"] == ca
            if aw:
                a_wins += 1
            else:
                b_wins += 1
            g = r.get("match_gender") or "Diğer"
            if g not in by_gender:
                by_gender[g] = {"aWins": 0, "bWins": 0, "total": 0}
            by_gender[g]["total"] += 1
            if aw:
                by_gender[g]["aWins"] += 1
            else:
                by_gender[g]["bWins"] += 1
        for r in rows:
            first_is_winner = r["winner_id"] == r["p1_id"]
            r["score"] = build_set_score(conn, r["match_id"], first_is_winner)
            r["fullScore"] = build_score(conn, r["match_id"], player_is_first=first_is_winner)
            r["sets"] = build_set_cols(conn, r["match_id"], player_is_first=first_is_winner)
        return {"matches": rows, "aWins": a_wins, "bWins": b_wins, "total": len(rows), "byGender": by_gender}

    def api_matchup(self, conn, q):
        """/api/matchup?p=ID&opps=1,2,3 — win probability of p vs each opponent."""
        from datetime import date
        pid = int(q["p"])
        opps = [int(x) for x in (q.get("opps") or "").split(",") if x.strip().isdigit() and int(x) != pid]
        asof = q.get("asof")
        if q.get("t"):
            first = conn.execute(
                "SELECT MIN(substr(match_date,7,4)||'-'||substr(match_date,4,2)||'-'||substr(match_date,1,2)) "
                "FROM matches WHERE tournament_id=?", (int(q["t"]),)).fetchone()[0]
            if first and (not asof or first < asof):
                asof = first
        today = date.fromisoformat(asof).toordinal() if asof else date.today().toordinal()

        meta = snapshot(conn)
        model = br.COMBINED if meta else br.LEGACY
        if meta and not asof:
            today = date.fromisoformat(meta["asOf"]).toordinal()

        def hist(x):
            h = mu_load_history(conn, x, bool(meta))
            return [r for r in h if r["day"] and r["day"] < today] if asof else h

        info = {r["player_id"]: dict(r) for r in conn.execute(
            f"""SELECT p.player_id, p.name, p.club_id, p.birth_year, cl.abbrev club_abbrev, cl.name club_name
                FROM players p LEFT JOIN clubs cl ON cl.club_id=p.club_id
                WHERE p.player_id IN ({','.join('?' * (len(opps) + 1))})""", [pid, *opps])}
        ha = hist(pid)
        me = info.get(pid, {"player_id": pid})
        hbs = {o: hist(o) for o in opps}
        # club correction only asks "was this opponent from club X": look up just the
        # opponents in these histories (= muClubMap in dbcore.js), not the whole players table
        need = {pid, *opps} | {r["opp"] for h in [ha, *hbs.values()] for r in h if r["opp"] is not None}
        club_of = {r[0]: r[1] for r in conn.execute(
            "SELECT player_id, club_id FROM players WHERE player_id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(need)),))}
        # Historical forecasts never read today's projected rating.
        projected = {}
        if meta and not asof:
            projected = dict(conn.execute(
                "SELECT player_id,coalesce(adj_rating,rating) FROM player_ratings "
                "WHERE player_id IN (SELECT value FROM json_each(?))", (json.dumps([pid, *opps]),)))

        def rating(x, history):
            if x in projected:
                return projected[x]
            return mu_rating_now(history, info.get(x, {}).get("birth_year"), today, model)

        ra = rating(pid, ha)
        da = ee.correction(ha, today, ra) if meta else None
        out = []
        for o in opps:
            hb = hbs[o]
            oi = info.get(o, {})
            m = matchup_model(ha, hb, pid, o, me.get("club_id"), oi.get("club_id"), club_of, today,
                              me.get("birth_year"), oi.get("birth_year"), model)
            rb = rating(o, hb)
            if meta:
                m.update(ee.forecast(ra, rb, da, ee.correction(hb, today, rb)))
            out.append({"playerId": o, "name": oi.get("name"), "clubId": oi.get("club_id"),
                        "clubAbbrev": oi.get("club_abbrev"), **mu_summary(hb, today),
                        "ratingNow": js_round(rb), **m})
        ids = sorted({c["opp"] for r in out for c in r["commonList"]})
        names = {r[0]: r[1] for r in conn.execute(
            f"SELECT player_id, name FROM players WHERE player_id IN ({','.join('?' * len(ids))})", ids)} if ids else {}
        for r in out:
            for c in r["commonList"]:
                c["name"] = names.get(c["opp"])
        out.sort(key=lambda r: r["p"])
        return {"snapshot": meta, "player": {**me, **mu_summary(ha, today),
                           "ratingNow": js_round(ra),
                           "asof": asof or None},
                "opponents": out}

    def api_cat_stats(self, conn, q):
        """/api/cat_stats?ag=12&g=Erkek — Elo spread of the ranked (active) players of one
        category, for the profile rank-card gauge: n, min, median, 10th-best, max."""
        v = [r[0] for r in conn.execute(
            "SELECT coalesce(adj_rating,rating) r FROM player_ratings WHERE gender=? AND age_group=? "
            "AND age_group_rank IS NOT NULL ORDER BY r", (q.get("g") or "", int(q.get("ag") or 0)))]
        n = len(v)
        if not n:
            return {"n": 0}
        med = v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
        return {"n": n, "min": js_round(v[0]), "median": js_round(med),
                "top10": js_round(v[max(0, n - 10)]), "max": js_round(v[-1])}

    def api_age_bench(self, conn, q):
        """= dbcore age_bench: today's 20 best players aged 14 (birth year y-14, gender g, ranked,
        by adj_rating) and their Elo (last rating_after) at each calendar age 8-14."""
        from datetime import date as _date
        y = int(q.get("y") or _date.today().year)
        g = q.get("g") or ""
        by = y - 14
        ids = [r[0] for r in conn.execute(
            """SELECT player_id FROM player_ratings WHERE gender=? AND birth_year=? AND age_group_rank IS NOT NULL
               ORDER BY coalesce(adj_rating,rating) DESC, player_id LIMIT 20""", (g, by))]
        last: dict = {}
        if ids:
            for pid, md, ra in conn.execute(
                    "SELECT player_id,match_date,rating_after FROM player_rating_history WHERE player_id IN (SELECT value FROM json_each(?)) ORDER BY rowid",
                    (json.dumps(ids),)):
                last.setdefault(pid, {})[int(str(md)[6:10]) - by] = ra
        ages = []
        for a in range(8, 15):
            v = sorted(last[i][a] for i in ids if a in last.get(i, {}))
            n = len(v)
            if n < 5:
                continue
            qt = lambda f: v[math.floor((n - 1) * f)]
            med = v[n >> 1] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
            ages.append({"age": a, "n": n, "min": js_round(v[0]), "p25": js_round(qt(.25)), "median": js_round(med),
                         "p75": js_round(qt(.75)), "max": js_round(v[-1])})
        return {"cohort": by, "gender": g, "n": len(ids), "ages": ages}

    def api_club_strength(self, conn):
        """/api/club_strength — the published club aggregates; = ep.club_strength in index.html."""
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='club_strength'").fetchone():
            return {"clubs": []}
        return json.loads(conn.execute("SELECT payload FROM club_strength WHERE id=1").fetchone()[0])

    def api_field_strength(self, conn, q):
        """/api/field_strength?ag=12&g=Erkek — Analiz 'saha gücü' baseline: for each singles
        tournament of that age group/gender in the last 365 days, the mean rating_before
        (at their first match there) of the 16 strongest players who played."""
        from datetime import date, timedelta
        cutoff = (date.today() - timedelta(days=365)).strftime("%Y%m%d")
        rows = conn.execute(
            """WITH m AS (SELECT tournament_id t, match_date d, winner_id a, loser_id b FROM matches
                          WHERE result_type='completed' AND is_double=0 AND age_group=? AND gender=?
                            AND substr(match_date,7,4)||substr(match_date,4,2)||substr(match_date,1,2) >= ?),
                    pl AS (SELECT t, a pid, d FROM m UNION ALL SELECT t, b, d FROM m)
               SELECT pl.t, pl.pid, MIN(h.rating_before) r FROM pl
               JOIN player_rating_history h ON h.player_id=pl.pid AND h.match_date=pl.d
               GROUP BY pl.t, pl.pid""",
            (int(q.get("ag") or 0), q.get("g") or "", cutoff)).fetchall()
        by_t: dict = {}
        for t, _, r in rows:
            by_t.setdefault(t, []).append(r)
        top16 = []
        for rs in by_t.values():
            if len(rs) >= 8:
                rs.sort(reverse=True)
                top = rs[:16]
                top16.append(js_round(sum(top) / len(top)))
        return {"top16": sorted(top16)}

    def api_search(self, conn, q):
        term = q.get("q", "").strip()
        if len(term) < 2:
            return {"players": [], "clubs": []}
        like = f"%{fold(term)}%"
        players = rows_to_dicts(conn.execute(
            f"""SELECT pr.player_id, pr.name, pr.age_group, pr.rating, pr.adj_rating, pr.club_name, cl.abbrev AS club_abbrev
               FROM player_ratings pr LEFT JOIN clubs cl ON cl.club_id=pr.club_id
               WHERE {foldsql('pr.name')} LIKE ? ORDER BY pr.rating DESC LIMIT 15""",
            (like,),
        ).fetchall())
        clubs = rows_to_dicts(conn.execute(
            f"SELECT club_id, name, city FROM clubs WHERE {foldsql('name')} LIKE ? LIMIT 10", (like,)
        ).fetchall())
        return {"players": players, "clubs": clubs}


def main():
    if not DB_PATH.exists():
        raise SystemExit(f"DB yok: {DB_PATH} — önce build_db.py + build_ratings.py çalıştır")
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"tennos http://localhost:{PORT}  (Ctrl+C ile dur)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
