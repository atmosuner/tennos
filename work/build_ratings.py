"""Compute Elo ratings from completed matches and write them into tennos.db.

Single rating pool, chronological by match date. result_type='completed' matches with
both winner and loser ids are rated; so are retirements, as a loss for the retiring
player at RETIRE_WEIGHT (game share = the score when they quit). Walkover, bye and
scheduled carry no score signal and are skipped. Retirements never count in W-L.

The default is COMBINED, the December 18 core with adaptive age growth.
The independent paired layer in estimated_elo changes forecasts only. The
constants below retain the legacy baseline for reproducible comparisons.
See docs/ELO_MODEL.md for the full formula and held-out scores.

The rating scale is SCALE (not 400) so numbers stay in a familiar range despite the wide
age spread; expected() and anything that turns a rating gap into a probability (serve.py
/ dbApi matchup model) must use the same SCALE.

player_rating_history stores, per player per match, rating_before (incl. age drift),
rating_after, the Elo expected score and the player's own game share (NULL if unknown),
so downstream code reads residuals (won - E, share-based) directly instead of
reverse-engineering K.

Idempotent: drops and rebuilds the player_ratings table on every run.

Output table player_ratings:
    player_id, name, birth_year, age_group, club_id, club_name,
    rating, peak_rating, matches, wins, losses,
    first_match_date, last_match_date, overall_rank, gender_rank, age_group_rank, rating_rd,
    adj_rating, adj_pct, adj_n   (adj_rating = displayed Elo = rating aged to today; adj_pct = percentile vs +-6 months peers)
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass
import bisect
import math
import re
import sqlite3
from collections import Counter, defaultdict, deque
from datetime import date
from pathlib import Path

import elo_confidence as ec


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "outputs" / "tennos.db"

START_RATING = 1500.0
SCALE = 190.0            # Elo scale: rating gap of SCALE = 10:1 odds (100 pts ≈ 77%)
REF_AGE = 11.0           # a new player of this age starts at START_RATING
A_YOUNG = 120.0          # Elo gained per year of age up to AGE_BREAK
A_OLD = 96.0             # ... and after it
AGE_BREAK = 12.5
ACT_NSAT = 8             # matches in the last 365 days for full-speed growth
ACT_FMIN = 0.85          # growth factor with no recent matches
ACT_FMAX = 1.5           # ... and with >= ACT_NSAT
# Kids who play up (a category above their birth year's) improve faster than the age curve
# says: growth is x(1 + UP_GROWTH * share of their last UP_WINDOW matches played up).
# Categories in practice are 8, 9, 10, 12 (ages 11-12) and 14 (13-14) — 11 yaş barely
# exists — so an 11-year-old in 12 yaş is *not* playing up (NATURAL_CATEGORIES). Backtest
# (11 Dec 2026, fit 18-6 months ago, test = last 6 months): Elo log-loss 0.4088 -> 0.4069.
# Flagging the younger year of a two-year category instead made it worse; a head start for
# newcomers playing up and a penalty for long breaks ("rusty favourite") were dropped too.
NATURAL_CATEGORIES = (8, 9, 10, 12, 14)
# Retirement (started match, one side quits) = loss for the quitter, step x RETIRE_WEIGHT.
# 82% of quitters were behind on games; skipping them let a losing kid dodge the loss.
# Backtest (Dec 2026): test log-loss 0.40685 -> 0.40644 (fit 0.41365 -> 0.41322);
# weights 0.25/0.35/0.75 and "only after a full set" were worse.
RETIRE_WEIGHT = 0.5
UP_GROWTH = 0.3
UP_WINDOW = 10
RD_START = 100.0         # rating deviation of a new player
RD_MIN = 60.0            # floor after many matches
RD_GROWTH = 4.8          # RD^2 grows by RD_GROWTH^2 per idle day
KAPPA = 1.4              # step-size scale on the Glicko update
RANK_ACTIVE_DAYS = 365   # ranks (overall/gender/age group) only for players active this recently
ADJ_ACTIVE_DAYS = 365    # display only: percentile pool = played within this many days
ADJ_WINDOW_YEARS = 0.5   # ... and born within +-6 months of the player (same gender)
ADJ_MIN_N = 15           # smaller pools get no percentile
MOV_BETA = 0.4
SCORE_ALPHA = 0.5        # weight of the game share in the match score (rest = win/loss)
SCORE_GAMMA = 1.25       # game share -> score stretch: clip(0.5 + GAMMA * (share - 0.5))
SCORE_FLOOR = 0.2        # winner gains / loser loses at least this x the plain win/loss step
MOV_MEAN = 0.53          # mean game-share margin (2*share-1) of a completed match
TIER_GAMMA = 0.05
TIER_BASE = 1.3         # step multiplier on every match (weekend = TIER_BASE)
TIER_WEIGHT = {"super": 1.0, "k1": 0.68, "k2": 0.5, "hs": 0.22}
SUPER_CATEGORIES = {"MTB", "Milli Takım Belirleme", "Türkiye Şampiyonası", "Super kategori",
                    "Süper Kategori"}
AGE_GROUPS = (8, 9, 10, 11, 12, 14)

@dataclass(frozen=True)
class Model:
    version: str
    initial: float
    brk: float
    max_factor: float
    saturation: int
    up: float
    window: int
    start_rd: float
    min_rd: float
    alpha: float
    floor: float
    margin_floor: float | None
    retirement: float
    half_life: int | None
    adapt_start: int | None
    adapt_end: int | None
    beta: float | None = None

    def config(self):
        return dict(asdict(self), start=START_RATING, scale=SCALE, ref=REF_AGE, young=A_YOUNG,
                    old=A_OLD, min_factor=ACT_FMIN, activity_window=365, growth=RD_GROWTH,
                    kappa=KAPPA, gamma=SCORE_GAMMA, beta=MOV_BETA if self.beta is None else self.beta, margin_mean=MOV_MEAN,
                    tier_base=TIER_BASE, tier_gamma=TIER_GAMMA, weights=dict(TIER_WEIGHT),
                    super_categories=sorted(SUPER_CATEGORIES), categories=list(NATURAL_CATEGORIES))

    def digest(self):
        return hashlib.sha256(json.dumps(self.config(), sort_keys=True).encode()).hexdigest()


def legacy():
    # Resolve at build time for the existing isolated backtest.py overrides.
    return Model("elo-legacy", 1., AGE_BREAK, ACT_FMAX, ACT_NSAT, UP_GROWTH, UP_WINDOW,
                 RD_START, RD_MIN, SCORE_ALPHA, SCORE_FLOOR, None, RETIRE_WEIGHT, None, None, None)


LEGACY = legacy()
ADAPTIVE = Model("elo-adaptive-1", .5, 11.5, 1.7, 4, .15, 4, 115., 50.,
                 .65, .1, .2, .75, 90, 10, 30)


COMBINED = Model("elo-combined-1", .5, 12.5, 1.7, 4, .15, 4, 115., 50.,
                 .8, .1, .2, .75, 90, 10, 30, beta=.2)


def initial_rating(age, model):
    return START_RATING if age is None else START_RATING + model.initial * age_offset(age, model)


def transition(n, model=ADAPTIVE):
    x = min(1., max(0., (n - model.adapt_start) / (model.adapt_end - model.adapt_start)))
    return x*x*(3-2*x)


def drift_factor(days, completed, day, model):
    """Sorted prior rated days, including earlier results on this day."""
    lo = bisect.bisect_right(days, day - 365)
    hi = bisect.bisect_right(days, day)
    span = model.max_factor - ACT_FMIN
    old = ACT_FMIN + span * min(1., (hi-lo) / model.saturation)
    if not model.half_life or completed <= model.adapt_start:
        return old
    mass = sum(2 ** (-(day-d)/model.half_life) for d in days[lo:hi])
    decay = ACT_FMIN + span * min(1., mass / model.saturation)
    return old + transition(completed, model) * (decay-old)


DATE_RE = re.compile(r"(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})")


# Order of a player's matches within one day (same in dbcore.js dayOrder / serve.py day_order):
# stage (qualifying and weekend group rounds first, then main draw / weekend final day, then
# consolation — an eleme winner enters the main draw, a QF loser the consolation, the same day),
# then start time, then match number. Many rows have no time ("müteakip"); those go after the
# timed ones of their stage. Match numbers restart per stage, so stage comes first.
DAY_STAGE_RANK = {"Eleme": 0, "Haftasonu Grup": 0, "Ana Tablo": 1, "Final": 1, "Teselli": 2}
_TIME_RE = re.compile(r"^\s*0?(\d{1,2})[:.](\d{2})")
_CODE_RE = re.compile(r"M(\d+)")


def day_order(stage: str | None, start_time: str | None, match_code: str | None) -> tuple[int, int, int]:
    t = _TIME_RE.match(start_time or "")
    c = _CODE_RE.match(match_code or "")
    return (DAY_STAGE_RANK.get(stage or "", 1),
            int(t.group(1)) * 60 + int(t.group(2)) if t else 9999,
            int(c.group(1)) if c else 9999)


def date_key(value: str | None) -> tuple[int, int, int]:
    """Sortable (year, month, day); undated matches sort last."""
    if value:
        m = DATE_RE.search(value)
        if m:
            day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return (year, month, day)
    return (9999, 99, 99)


def day_ordinal(value: str | None) -> int | None:
    y, m, d = date_key(value)
    if y == 9999:
        return None
    try:
        return date(y, m, d).toordinal()
    except ValueError:
        return None


def expected(rating_a: float, rating_b: float) -> float:
    return 1.0 / (1.0 + 10 ** ((rating_b - rating_a) / SCALE))


def age_offset(age: float, model=LEGACY) -> float:
    """Rating offset vs a REF_AGE-year-old, piecewise linear in age."""
    return A_YOUNG * (min(age, model.brk) - REF_AGE) + A_OLD * max(age - model.brk, 0.0)


BIRTH_DATES_PATH = PROJECT_ROOT / "outputs" / "birth_dates.json"


def natural_category(birth: int | date | None, year: int) -> int | None:
    """Youngest age group a player born in `birth`'s year may play in `year`."""
    if not birth or year == 9999:
        return None
    age = year - (birth.year if isinstance(birth, date) else birth)
    return next((ag for ag in NATURAL_CATEGORIES if ag >= age), None)


def age_at(birth: int | date, day: int) -> float:
    """Age in years on ordinal `day`. birth: exact date, or year only (assume 1 July)."""
    born = birth if isinstance(birth, date) else date(birth, 7, 1)
    return (day - born.toordinal()) / 365.25


def load_birth_dates(path: Path = BIRTH_DATES_PATH) -> dict[int, date]:
    """Full birth dates from scrape_birth_dates.py (decrypted by CI). Used only inside the
    formula — never written to the DB, so the site keeps showing the birth year alone."""
    import json
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    out = {}
    for pid, iso in raw.items():
        try:
            y, m, d = map(int, iso.split("-"))
            out[int(pid)] = date(y, m, d)
        except ValueError:
            continue
    return out


CATEGORY_WINDOW_DAYS = 365


def current_category(played: list[tuple[int, int]], today: int) -> int | None:
    """The category a player currently plays in: the age group of most of their matches
    in the last CATEGORY_WINDOW_DAYS (tie -> the one played most recently); with no
    recent match, the age group of their last match. A one-off match in an older
    category doesn't move a child out of the category they actually play."""
    if not played:
        return None
    recent = [ag for d, ag in played if d and today - d <= CATEGORY_WINDOW_DAYS]
    if not recent:
        return played[-1][1]
    cnt = Counter(recent)
    last_seen = {ag: i for i, ag in enumerate(recent)}
    return max(cnt, key=lambda ag: (cnt[ag], last_seen[ag]))


def tier_of(category: str | None) -> str:
    if category in SUPER_CATEGORIES:
        return "super"
    if category == "Kategori 1":
        return "k1"
    if category == "Kategori 2":
        return "k2"
    return "hs"  # Haftasonu-A/B/2X4 and anything unknown


TIER_MULT = {t: TIER_BASE * (w / TIER_WEIGHT["hs"]) ** TIER_GAMMA for t, w in TIER_WEIGHT.items()}


Q = math.log(10) / SCALE


def g_rd(rd: float) -> float:
    return 1.0 / math.sqrt(1.0 + 3.0 * Q * Q * rd * rd / math.pi ** 2)


def activity_factor(n_recent: int) -> float:
    return ACT_FMIN + (ACT_FMAX - ACT_FMIN) * min(1.0, n_recent / ACT_NSAT)


def match_score(won: int, share: float | None, model=LEGACY) -> float:
    """Result as a score in [0, 1]: win/loss blended with own game share (see module doc)."""
    if share is None:
        return float(won)
    f = min(1.0, max(0.0, 0.5 + SCORE_GAMMA * (share - 0.5)))
    return (1.0 - model.alpha) * won + model.alpha * f


def glicko_step(r: float, rd: float, r_opp: float, rd_opp: float, won: int, score: float,
                mult: float, model=LEGACY, report=None) -> tuple[float, float]:
    """One-match Glicko-1 update, step scaled by KAPPA * mult (tier x margin), bounded so the
    winner gains / the loser loses at least SCORE_FLOOR x the plain win/loss step. -> (r, rd)."""
    g = g_rd(rd_opp)
    e = 1.0 / (1.0 + 10 ** (-g * (r - r_opp) / SCALE))
    denom = 1.0 / (rd * rd) + Q * Q * g * g * e * (1.0 - e)
    k = KAPPA * Q * g / denom * mult
    step = k * (score - e)
    floor = model.floor * k * (won - e)
    if report is not None:
        report.append((int(step < floor if won else step > floor), round(KAPPA * Q * g / denom, 2)))
    step = max(step, floor) if won else min(step, floor)
    return r + step, max(model.min_rd, math.sqrt(1.0 / denom))


def margin_mult(share: float | None, model=LEGACY) -> float:
    if share is None:
        return 1.0
    beta = MOV_BETA if model.beta is None else model.beta
    value = (1.0 - beta) + beta * (2.0 * share - 1.0) / MOV_MEAN
    return value if model.margin_floor is None else max(model.margin_floor, value)


def write_match_ratings(cur: sqlite3.Cursor, history: list[tuple]) -> None:
    """matches.winner_rating / loser_rating = each side's rating_after of their last rated
    match on an earlier day (no age drift), i.e. "Elo going into that day". Same rule the
    profile / tournament pages used to evaluate per match with a history lookup; stored so
    they read it straight off the match row. Walkovers get it too."""
    cols = [r[1] for r in cur.execute("PRAGMA table_info(matches)")]
    for c in ("winner_rating", "loser_rating"):
        if c not in cols:
            cur.execute(f"ALTER TABLE matches ADD COLUMN {c} INTEGER")
    dk = lambda md: md[6:10] + md[3:5] + md[0:2] if md and len(md) >= 10 else None
    keys: dict[int, list[str]] = defaultdict(list)
    vals: dict[int, list[float]] = defaultdict(list)
    for pid, md, _before, after, *_ in history:  # chronological = rowid order
        k = dk(md)
        if k:
            keys[pid].append(k)
            vals[pid].append(after)
    def at(pid, k):
        ks = keys.get(pid)
        if pid is None or not k or not ks:
            return None
        i = bisect.bisect_left(ks, k)  # history keys are non-decreasing; i-1 = last earlier day
        return math.floor(vals[pid][i - 1] + 0.5) if i else None  # = JS Math.round
    upd = []
    for mid, md, w, l in cur.execute(
        "SELECT match_id, match_date, winner_id, loser_id FROM matches "
        "WHERE winner_id IS NOT NULL AND loser_id IS NOT NULL"
    ).fetchall():
        k = dk(md)
        upd.append((at(w, k), at(l, k), mid))
    cur.executemany("UPDATE matches SET winner_rating=?, loser_rating=? WHERE match_id=?", upd)


def write_latest_kp(cur: sqlite3.Cursor) -> None:
    """players.kp = latest İ-KORT klasman puanı (rankings column), precomputed so list
    pages don't run a per-row subquery on klasman_puan."""
    cols = [r[1] for r in cur.execute("PRAGMA table_info(players)")]
    if "kp" not in cols:
        cur.execute("ALTER TABLE players ADD COLUMN kp INTEGER")
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE name='klasman_puan'").fetchone():
        return
    cur.execute(
        "UPDATE players SET kp=(SELECT puan FROM klasman_puan k WHERE k.player_id=players.player_id "
        "ORDER BY year DESC, week DESC, type DESC LIMIT 1)"
    )


SCHEMA = """
DROP TABLE IF EXISTS player_rating_history;
DROP TABLE IF EXISTS player_ratings;
CREATE TABLE player_ratings (
    player_id        INTEGER PRIMARY KEY,
    name             TEXT,
    birth_year       INTEGER,
    age_group        INTEGER,
    gender           TEXT,
    club_id          INTEGER,
    club_name        TEXT,
    rating           REAL,
    peak_rating      REAL,
    matches          INTEGER,
    wins             INTEGER,
    losses           INTEGER,
    first_match_date TEXT,
    last_match_date  TEXT,
    overall_rank     INTEGER,
    gender_rank      INTEGER,
    age_group_rank   INTEGER,
    rating_rd        REAL,
    adj_rating       REAL,
    adj_pct          INTEGER,
    adj_n            INTEGER,
    ag_wins          INTEGER,  -- completed wins/losses in age_group (rankings' category W-L)
    ag_losses        INTEGER,
    elo_conf         REAL      -- Elo confidence index 0-100 as of the build day (elo_confidence.py)
);
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Elo ratings into tennos.db.")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--top", type=int, default=20, help="How many to print.")
    args = parser.parse_args()

    source = args.db.resolve().parent
    include_clubs = args.db.resolve() == DB_PATH.resolve() or (source / "players.json").exists()
    return rebuild(args.db, COMBINED, top=args.top, as_of=date.today().toordinal(),
                   club_source=source if include_clubs else None)


def rebuild(db, model, *, top=0, as_of=None, observe=None, club_source=None):
    """Research variants may run only on a private copy."""
    if model != COMBINED and Path(db).resolve() == DB_PATH.resolve():
        raise ValueError("shadow replay requires a private copy")
    conn = sqlite3.connect(db)
    try:
        if club_source is None:
            return _replay(conn, model, top, as_of, observe)
        if model != COMBINED or observe is not None:
            raise ValueError("club strength requires the Combined Elo build")
        import club_intelligence as ci
        records = defaultdict(ci.Record)
        def collect(pid, *args):
            records[pid].observe(*args)
        result = _replay(conn, model, top, as_of, collect)
        with conn:
            ci.persist(conn, records, as_of or date.today().toordinal(), club_source)
        return result
    finally:
        conn.close()


def _replay(conn, model, top, as_of, observe):
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    detailed = model in (ADAPTIVE, COMBINED)
    if cur.execute("SELECT 1 FROM sqlite_master WHERE name='rating_snapshot'").fetchone():
        raise ValueError("rebuild a clean source copy, never mix snapshots")
    rows = cur.execute(
        """
        SELECT m.match_id, m.tournament_id, m.match_date, m.age_group, m.gender,
               m.winner_id, m.loser_id, m.p1_id, t.category, m.result_type,
               m.stage, m.start_time, m.match_code
        FROM matches m LEFT JOIN tournaments t ON t.tournament_id = m.tournament_id
        WHERE m.result_type IN ('completed','retirement') AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
        """ + (" AND coalesce(m.is_double,0)=0" if detailed else "")
    ).fetchall()
    if as_of:
        rows = [r for r in rows if (day_ordinal(r["match_date"]) or 0) <= as_of]
    rows.sort(key=lambda r: (date_key(r["match_date"]), r["tournament_id"] or 0)
              + day_order(r["stage"], r["start_time"], r["match_code"]) + (r["match_id"],))

    # games per match from the sets table (p1/p2 order); a match tiebreak counts as 1 game
    games: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for mid, set_type, g1, g2 in cur.execute("SELECT match_id, set_type, p1_games, p2_games FROM sets"):
        if g1 is None or g2 is None:
            continue
        g = games[mid]
        if set_type == "matchTiebreak":
            g[0 if g1 > g2 else 1] += 1
        else:
            g[0] += g1
            g[1] += g2

    # birth years: player directory first, else inferred from the age groups played
    # (age group X means "at most X years old that year", so birth >= year - X).
    known_birth = {pid: by for pid, by in cur.execute("SELECT player_id, birth_year FROM players") if by}
    inferred: dict[int, int] = {}
    for r in rows:
        y = date_key(r["match_date"])[0]
        if r["age_group"] and y != 9999:
            for pid in (r["winner_id"], r["loser_id"]):
                inferred[pid] = max(inferred.get(pid, 0), y - r["age_group"])
    birth: dict[int, int | date] = {**inferred, **known_birth}
    exact = load_birth_dates()
    for pid, bd in exact.items():
        if known_birth.get(pid) in (None, bd.year):  # directory year, if any, must agree
            birth[pid] = bd
    print(f"birth: exact dates={sum(isinstance(b, date) for b in birth.values())} "
          f"year-only={sum(not isinstance(b, date) for b in birth.values())}")

    rating: dict[int, float] = {}
    peak: dict[int, float] = {}
    last_day: dict[int, int] = {}
    rd: dict[int, float] = {}
    srd: dict[int, float] = {}  # shadow RD for the Elo confidence index only (elo_confidence.py)
    match_days: dict[int, list[int]] = defaultdict(list)
    history: list[tuple] = []
    completed = Counter()
    games_played = Counter()
    wins = Counter()
    losses = Counter()
    ag_wl: dict[tuple, list[int]] = defaultdict(lambda: [0, 0])  # (pid, age_group) -> [w, l]
    age_groups: dict[int, Counter] = defaultdict(Counter)
    ag_played: dict[int, list] = defaultdict(list)  # (day ordinal, age group) per match, chronological
    genders_seen: dict[int, Counter] = defaultdict(Counter)
    first_date: dict[int, str] = {}
    last_date: dict[int, str] = {}
    played_up: dict[int, deque] = defaultdict(lambda: deque(maxlen=model.window))

    for r in rows:
        w, l = r["winner_id"], r["loser_id"]
        day = day_ordinal(r["match_date"])
        year = date_key(r["match_date"])[0]
        for pid in (w, l):
            b = birth.get(pid)
            nat = natural_category(b, year)
            is_up = bool(nat and r["age_group"] and r["age_group"] > nat)
            if pid not in rating:
                rating[pid] = initial_rating(age_at(b, day) if b and day else None, model)
                peak[pid] = rating[pid]
                rd[pid] = model.start_rd
                srd[pid] = ec.SH_START
            elif day and pid in last_day:
                dt = day - last_day[pid]
                if b:
                    days = match_days[pid]
                    up = played_up[pid]
                    up_share = sum(up) / len(up) if up else 0.0
                    rating[pid] += (age_offset(age_at(b, day), model) - age_offset(age_at(b, last_day[pid]), model)) \
                        * drift_factor(days, completed[pid], day, model) * (1.0 + model.up * up_share)
                rd[pid] = min(model.start_rd, math.sqrt(rd[pid] ** 2 + RD_GROWTH ** 2 * dt))
                srd[pid] = ec.shadow_grow(srd[pid], dt)
            if day:
                last_day[pid] = day
            played_up[pid].append(is_up)

        rw, rl = rating[w], rating[l]
        ew = expected(rw, rl)
        g = games.get(r["match_id"])
        share = None
        if g and sum(g) > 0:
            gw, gl = (g[0], g[1]) if r["p1_id"] == w else (g[1], g[0])
            share = gw / (gw + gl)
        retired = r["result_type"] == "retirement"
        mult = TIER_MULT[tier_of(r["category"])] * margin_mult(share, model) * (model.retirement if retired else 1.0)

        rdw, rdl = rd[w], rd[l]
        sw = match_score(1, share, model)
        report = [] if detailed else None
        rating[w], rd[w] = glicko_step(rw, rdw, rl, rdl, 1, sw, mult, model, report)
        rating[l], rd[l] = glicko_step(rl, rdl, rw, rdw, 0, 1.0 - sw, mult, model, report)
        # confidence only: never feeds rating or rd
        sdw, sdl = srd[w], srd[l]
        srd[w] = ec.shadow_after(sdw, sdl, rw, rl, SCALE)
        srd[l] = ec.shadow_after(sdl, sdw, rl, rw, SCALE)
        for pid in (w, l):
            games_played[pid] += 1
            if day:
                match_days[pid].append(day)
                if not retired:
                    completed[pid] += 1
                if observe:
                    observe(pid, l if pid == w else w, day, r["gender"], not retired, rating[pid], rd[pid])
            peak[pid] = max(peak[pid], rating[pid])
            md = r["match_date"]
            if md:
                first_date.setdefault(pid, md)
                last_date[pid] = md
            if r["age_group"]:
                age_groups[pid][r["age_group"]] += 1
                ag_played[pid].append((day or 0, r["age_group"]))
            if r["gender"]:
                genders_seen[pid][r["gender"]] += 1
        if not retired:  # retirements move the rating but never count in W-L
            wins[w] += 1
            losses[l] += 1
            ag_wl[(w, r["age_group"])][0] += 1
            ag_wl[(l, r["age_group"])][1] += 1
        md = r["match_date"]
        sh = None if share is None else round(share, 3)
        history.append((w, md, round(rw, 1), round(rating[w], 1), l, 1, round(ew, 4), sh))
        history.append((l, md, round(rl, 1), round(rating[l], 1), w, 0, round(1.0 - ew, 4),
                        None if sh is None else round(1.0 - sh, 3)))

        if detailed:
            for i in (0, 1):
                history[i-2] += (int(not retired), *report[i])

    # player metadata
    meta = {
        row["player_id"]: row
        for row in cur.execute("SELECT player_id, name, birth_year, gender, club_id, club_name FROM players").fetchall()
    }

    today_ord = as_of or date.today().toordinal()
    records = []
    for pid in rating:
        info = meta.get(pid)
        primary_age = current_category(ag_played[pid], today_ord)
        gender = (info["gender"] if info and info["gender"] else None) or (
            genders_seen[pid].most_common(1)[0][0] if genders_seen[pid] else None
        )
        wl = ag_wl.get((pid, primary_age), [0, 0]) if primary_age is not None else [None, None]
        records.append(
            {
                "player_id": pid,
                "ag_wins": wl[0],
                "ag_losses": wl[1],
                "name": info["name"] if info else None,
                "birth_year": info["birth_year"] if info else None,
                "age_group": primary_age,
                "gender": gender,
                "club_id": info["club_id"] if info else None,
                "club_name": info["club_name"] if info else None,
                "rating": round(rating[pid], 1),
                "peak_rating": round(peak[pid], 1),
                "matches": games_played[pid],
                "wins": wins[pid],
                "losses": losses[pid],
                "first_match_date": first_date.get(pid),
                "last_match_date": last_date.get(pid),
                # uncertainty as of today: grows while idle, like before the next match
                "rating_rd": round(min(model.start_rd, math.sqrt(rd[pid] ** 2 + RD_GROWTH ** 2 * max(
                    0, today_ord - last_day.get(pid, today_ord)))), 1),
                # Elo confidence index as of today (display only; elo_confidence.py)
                "elo_conf": round(ec.score(ec.shadow_grow(srd[pid], max(
                    0, today_ord - last_day.get(pid, today_ord)))), 1),
            }
        )

    # Displayed Elo (column adj_rating) = the model rating aged forward to today with the
    # same activity-scaled drift the model uses (= Analiz's ratingNow). One number
    # everywhere, like Tennis Abstract: the owner rejected showing a separate
    # age-adjusted "Elo" next to the absolute "güç" (Dec 2026). Age comparison lives
    # only in adj_pct = share of active same-gender players born within
    # +-ADJ_WINDOW_YEARS (sliding window on exact age) with a lower age-adjusted
    # rating (rating_today - age_offset(age_today), never stored).
    today = today_ord
    adj: dict[int, float] = {}
    age_now: dict[int, float] = {}
    for rec in records:
        pid = rec["player_id"]
        b, ld = birth.get(pid), last_day.get(pid)
        if not b or not ld:
            continue
        days = match_days[pid]
        f = drift_factor(days, completed[pid], today, model)
        a_now = age_at(b, today)
        r_today = rating[pid] + (age_offset(a_now, model) - age_offset(age_at(b, ld), model)) * f
        adj[pid], age_now[pid] = r_today - age_offset(a_now, model), a_now
    pool: dict[str, list[tuple[float, float]]] = defaultdict(list)  # gender -> [(age, adj)]
    for rec in records:
        pid = rec["player_id"]
        if pid in adj and rec["gender"] and today - last_day[pid] <= ADJ_ACTIVE_DAYS:
            pool[rec["gender"]].append((age_now[pid], adj[pid]))
    for v in pool.values():
        v.sort()
    pool_ages = {g: [a for a, _ in v] for g, v in pool.items()}
    for rec in records:
        pid = rec["player_id"]
        rec["adj_rating"] = round(adj[pid] + age_offset(age_now[pid], model), 1) if pid in adj else None
        rec["adj_pct"] = rec["adj_n"] = None
        if pid in adj and rec["gender"] in pool:
            ages, v = pool_ages[rec["gender"]], pool[rec["gender"]]
            lo = bisect.bisect_left(ages, age_now[pid] - ADJ_WINDOW_YEARS)
            hi = bisect.bisect_right(ages, age_now[pid] + ADJ_WINDOW_YEARS)
            peers = sorted(x for _, x in v[lo:hi])
            if len(peers) >= ADJ_MIN_N:
                rec["adj_pct"] = round(100 * bisect.bisect_left(peers, adj[pid]) / len(peers))
                rec["adj_n"] = len(peers)

    # Ranks only among active players (a match within RANK_ACTIVE_DAYS): a kid who stopped
    # in 2023 keeps an aged-forward guess of a rating, but must not hold a top spot today.
    # Inactive players keep their rating; their ranks are NULL (listed after the ranked).
    # Ordered by the displayed Elo (rating aged to today), so the list reads top-down;
    # players with no age info fall back to the rating as of their last match.
    records.sort(key=lambda x: x["adj_rating"] if x["adj_rating"] is not None else x["rating"], reverse=True)
    gender_counter: Counter = Counter()
    cat_counter: Counter = Counter()  # (gender, age_group)
    index = 0
    for rec in records:  # already sorted by displayed Elo desc
        if today - last_day.get(rec["player_id"], 0) > RANK_ACTIVE_DAYS:
            rec["overall_rank"] = rec["gender_rank"] = rec["age_group_rank"] = None
            continue
        index += 1
        rec["overall_rank"] = index
        g = rec["gender"]
        gender_counter[g] += 1
        rec["gender_rank"] = gender_counter[g]
        cat_counter[(g, rec["age_group"])] += 1
        rec["age_group_rank"] = cat_counter[(g, rec["age_group"])]

    cur.execute("DROP TABLE IF EXISTS club_strength")
    cur.execute("DROP TABLE IF EXISTS rating_model")
    cur.executescript(SCHEMA)
    cur.executemany(
        """INSERT INTO player_ratings VALUES
        (:player_id,:name,:birth_year,:age_group,:gender,:club_id,:club_name,:rating,:peak_rating,
         :matches,:wins,:losses,:first_match_date,:last_match_date,:overall_rank,:gender_rank,:age_group_rank,:rating_rd,:adj_rating,:adj_pct,:adj_n,:ag_wins,:ag_losses,:elo_conf)""",
        records,
    )
    cur.executescript(
        "CREATE INDEX idx_ratings_cat ON player_ratings(gender, age_group, age_group_rank);"
        "CREATE INDEX idx_ratings_gender ON player_ratings(gender, gender_rank);"
        "CREATE INDEX idx_ratings_rating ON player_ratings(rating DESC);"
        # rankings filter by category with the gender on players: without this the
        # planner scans all of idx_ratings_cat (gender-first) instead of one age group
        "CREATE INDEX idx_ratings_ag ON player_ratings(age_group, age_group_rank);"
    )
    cur.execute(
        "CREATE TABLE player_rating_history (player_id INTEGER NOT NULL, match_date TEXT, "
        "rating_before REAL NOT NULL, rating_after REAL NOT NULL, opponent_id INTEGER, won INTEGER, "
        "expected REAL NOT NULL, game_share REAL"
        + (", completed INTEGER, clipped INTEGER, base_k REAL" if detailed else "") + ")"
    )
    cur.executemany(
        "INSERT INTO player_rating_history VALUES (" + ",".join("?" * (11 if detailed else 8)) + ")", history
    )
    cur.execute("CREATE INDEX idx_rh_player ON player_rating_history(player_id)")
    conn.commit()
    write_match_ratings(cur, history)
    write_latest_kp(cur)
    if model == COMBINED:
        from estimated_elo import forecast_config
        meta = dict(config=model.config(), configHash=model.digest(),
                    asOf=date.fromordinal(today_ord).isoformat(), ratingModelVersion=model.version,
                    forecast=forecast_config())
        cur.execute("CREATE TABLE rating_model(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        cur.execute("INSERT INTO rating_model VALUES (1,?)", (json.dumps(meta),))
    conn.commit()

    print(f"rated players={len(records)} matches_used={len(rows)}")
    if top:
        print(f"\nTop {top} (genel):")
    for rec in [r for r in records if r["overall_rank"]][:top]:
        print(
            f"  {rec['overall_rank']:3} {rec['rating']:6.0f}  {(rec['name'] or '?')[:26]:26} "
            f"{(str(rec['birth_year']) if rec['birth_year'] else '?'):4} "
            f"{rec['wins']:3}-{rec['losses']:<3} {(rec['club_name'] or '')[:22]}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
