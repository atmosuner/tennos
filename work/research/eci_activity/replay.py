"""Replay build_ratings' loop on a DB copy, recording RD before/after per player-match.
Verifies the replayed rating_before/after against the stored player_rating_history.
Output: eci/replay.pkl  (list of per-player-match records, chronological)."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import sys, math, bisect, pickle, sqlite3
from collections import defaultdict, Counter, deque
from datetime import date
import build_ratings as br

DB = sys.argv[1]
conn = sqlite3.connect(DB); conn.row_factory = sqlite3.Row; cur = conn.cursor()
rows = cur.execute("""
  SELECT m.match_id, m.tournament_id, m.match_date, m.age_group, m.gender,
         m.winner_id, m.loser_id, m.p1_id, t.category, m.result_type, m.stage, m.start_time, m.match_code
  FROM matches m LEFT JOIN tournaments t ON t.tournament_id = m.tournament_id
  WHERE m.result_type IN ('completed','retirement') AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL""").fetchall()
rows.sort(key=lambda r: (br.date_key(r["match_date"]), r["tournament_id"] or 0)
          + br.day_order(r["stage"], r["start_time"], r["match_code"]) + (r["match_id"],))
games = defaultdict(lambda: [0, 0])
for mid, st, g1, g2 in cur.execute("SELECT match_id, set_type, p1_games, p2_games FROM sets"):
    if g1 is None or g2 is None: continue
    g = games[mid]
    if st == "matchTiebreak": g[0 if g1 > g2 else 1] += 1
    else: g[0] += g1; g[1] += g2
known = {p: b for p, b in cur.execute("SELECT player_id, birth_year FROM players") if b}
inferred = {}
for r in rows:
    y = br.date_key(r["match_date"])[0]
    if r["age_group"] and y != 9999:
        for p in (r["winner_id"], r["loser_id"]): inferred[p] = max(inferred.get(p, 0), y - r["age_group"])
birth = {**inferred, **known}
gender = {p: g for p, g in cur.execute("SELECT player_id, gender FROM players") if g}

rating, last_day, rd = {}, {}, {}
match_days = defaultdict(list); played_up = defaultdict(lambda: deque(maxlen=br.UP_WINDOW))
out = []
for r in rows:
    w, l = r["winner_id"], r["loser_id"]
    day = br.day_ordinal(r["match_date"]); year = br.date_key(r["match_date"])[0]
    drift = {}
    for pid in (w, l):
        b = birth.get(pid); nat = br.natural_category(b, year)
        is_up = bool(nat and r["age_group"] and r["age_group"] > nat)
        drift[pid] = 0.0
        if pid not in rating:
            rating[pid] = br.START_RATING + (br.age_offset(br.age_at(b, day)) if b and day else 0.0)
            rd[pid] = br.RD_START
        elif day and pid in last_day:
            dt = day - last_day[pid]
            if b:
                days = match_days[pid]; n_recent = len(days) - bisect.bisect_right(days, day - 365)
                up = played_up[pid]; ups = sum(up) / len(up) if up else 0.0
                d = (br.age_offset(br.age_at(b, day)) - br.age_offset(br.age_at(b, last_day[pid]))) \
                    * br.activity_factor(n_recent) * (1.0 + br.UP_GROWTH * ups)
                rating[pid] += d; drift[pid] = d
            rd[pid] = min(br.RD_START, math.sqrt(rd[pid] ** 2 + br.RD_GROWTH ** 2 * dt))
        if day: last_day[pid] = day
        played_up[pid].append(is_up)
    rw, rl = rating[w], rating[l]; ew = br.expected(rw, rl)
    g = games.get(r["match_id"]); share = None
    if g and sum(g) > 0:
        gw, gl = (g[0], g[1]) if r["p1_id"] == w else (g[1], g[0]); share = gw / (gw + gl)
    ret = r["result_type"] == "retirement"
    mult = br.TIER_MULT[br.tier_of(r["category"])] * br.margin_mult(share) * (br.RETIRE_WEIGHT if ret else 1.0)
    rdw, rdl = rd[w], rd[l]; sw = br.match_score(1, share)
    rating[w], rd[w] = br.glicko_step(rw, rdw, rl, rdl, 1, sw, mult)
    rating[l], rd[l] = br.glicko_step(rl, rdl, rw, rdw, 0, 1.0 - sw, mult)
    for pid, opp, won, e, sh, rb, rdb, ro, rdo in ((w, l, 1, ew, share, rw, rdw, rl, rdl),
                                                   (l, w, 0, 1 - ew, None if share is None else 1 - share, rl, rdl, rw, rdw)):
        if day: match_days[pid].append(day)
        out.append(dict(pid=pid, opp=opp, day=day, tid=r["tournament_id"], mid=r["match_id"], won=won, e=e,
                        share=sh, ret=ret, rb=rb, ra=rating[pid], drift=drift[pid], rdb=rdb, rda=rd[pid],
                        ro=ro, rdo=rdo, ag=r["age_group"], g=r["gender"] or gender.get(pid),
                        by=(birth.get(pid) if isinstance(birth.get(pid), int) else None), cat=r["category"]))
# verify vs stored history (rowid order == chronological order)
st = cur.execute("SELECT player_id, rating_before, rating_after, expected FROM player_rating_history ORDER BY rowid").fetchall()
bad = sum(1 for a, b in zip(out, st) if a["pid"] != b[0] or abs(round(a["rb"], 1) - b[1]) > 0.051 or abs(round(a["ra"], 1) - b[2]) > 0.051)
print("rows", len(out), "stored", len(st), "mismatch", bad)
pickle.dump(out, open(WORK + 'replay.pkl', 'wb'))
