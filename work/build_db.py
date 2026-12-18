"""Build a SQLite database from the scraped JSON outputs.

Single source of truth is the outputs/ directory; the database is a derived view.
The build is idempotent: every run drops and recreates all tables, so re-running after
the scraper adds tournaments simply reflects the current JSON state.

Inputs:
    outputs/tournament_details/*.json   tournaments, matches, sets, groups
    outputs/clubs.json                  club master (539+)
    outputs/players.json                player directory (30.9k)
    outputs/player_club_overrides.json  resolved match abbreviation -> club
    outputs/club_abbrev_map.json        trusted unique abbreviation -> club

Output:
    outputs/tennos.db
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = PROJECT_ROOT / "outputs"
DETAILS_DIR = OUTPUTS / "tournament_details"
DB_PATH = OUTPUTS / "tennos.db"
# Matches ikort published only as files linked from a day's schedule (consolation draws of
# MTB / Türkiye Şampiyonası), transcribed by hand; kept in the repo, not in outputs/.
MANUAL_MATCHES = PROJECT_ROOT / "work" / "data" / "manual_matches.json"
FILE_HINT_RE = re.compile(r"consolation|teselli|dosya", re.I)
TR_DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

EVENT_AGE_RE = re.compile(r"(\d+)\s*Yaş", re.I)
GENDER_RE = re.compile(r"\b(Erkek|Kadın|Kız)\b", re.I)

SCHEMA = """
DROP TABLE IF EXISTS tournaments;
DROP TABLE IF EXISTS clubs;
DROP TABLE IF EXISTS players;
DROP TABLE IF EXISTS matches;
DROP TABLE IF EXISTS match_players;
DROP TABLE IF EXISTS sets;
DROP TABLE IF EXISTS groups;

CREATE TABLE tournaments (
    tournament_id  INTEGER PRIMARY KEY,
    name           TEXT,
    title          TEXT,
    type_text      TEXT,
    category       TEXT,
    city           TEXT,
    surface        TEXT,
    court_type     TEXT,
    region_type    TEXT,
    series_type    TEXT,
    court_count    INTEGER,
    club_id        INTEGER,
    head_referee   TEXT,
    start_date     TEXT,
    end_date       TEXT,
    reg_open_date  TEXT,
    reg_close_date TEXT,
    withdraw_date  TEXT,
    week           INTEGER,
    year           INTEGER,
    source_tab     TEXT,
    image_url      TEXT,
    scraped_at     TEXT,
    match_count    INTEGER DEFAULT 0,
    player_count   INTEGER DEFAULT 0
);

CREATE TABLE clubs (
    club_id  INTEGER PRIMARY KEY,
    name     TEXT,
    city     TEXT,
    address  TEXT,
    email    TEXT,
    phone    TEXT,
    web      TEXT,
    contact  TEXT,
    source   TEXT,
    abbrev   TEXT
);

CREATE TABLE players (
    player_id   INTEGER PRIMARY KEY,
    name        TEXT,
    birth_year  INTEGER,
    gender      TEXT,
    club_id     INTEGER,
    club_name   TEXT,
    city        TEXT,
    profile_url TEXT
);

CREATE TABLE matches (
    match_id      TEXT PRIMARY KEY,
    tournament_id INTEGER,
    day_id        INTEGER,
    day_name      TEXT,
    match_date    TEXT,
    court         TEXT,
    match_code    TEXT,
    start_time    TEXT,
    event         TEXT,
    age_group     INTEGER,
    gender        TEXT,
    stage         TEXT,
    is_double     INTEGER,
    result_type   TEXT,
    winner_id     INTEGER,
    loser_id      INTEGER,
    p1_id         INTEGER,
    p2_id         INTEGER,
    raw_text      TEXT,
    sets_json     TEXT,     -- the sets rows packed for display: [[p1,p2,p1_tb,p2_tb,match_tb],...]
    winner_rating INTEGER,  -- each side's Elo going into the match day (build_ratings.py)
    loser_rating  INTEGER
);

CREATE TABLE match_players (
    match_id    TEXT,
    player_id   INTEGER,
    name        TEXT,
    club_abbrev TEXT,
    club_id     INTEGER,
    is_winner   INTEGER,
    status      TEXT
);

CREATE TABLE sets (
    match_id    TEXT,
    set_number  INTEGER,
    set_type    TEXT,
    p1_games    INTEGER,
    p1_tiebreak INTEGER,
    p2_games    INTEGER,
    p2_tiebreak INTEGER
);

CREATE TABLE groups (
    group_id          INTEGER PRIMARY KEY,
    tournament_id     INTEGER,
    name              TEXT,
    participant_count INTEGER,
    fixture_url       TEXT
);
"""

INDEXES = """
CREATE INDEX idx_match_tournament ON matches(tournament_id);
CREATE INDEX idx_match_event ON matches(age_group, gender);
CREATE INDEX idx_match_winner ON matches(winner_id);
CREATE INDEX idx_match_loser ON matches(loser_id);
CREATE INDEX idx_mp_player ON match_players(player_id);
CREATE INDEX idx_mp_match ON match_players(match_id);
CREATE INDEX idx_sets_match ON sets(match_id);
CREATE INDEX idx_players_club ON players(club_id);
"""

ABBREV_RE = re.compile(r"\(([^)]+)\)\s*$")


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    match = re.search(r"\d+", str(value))
    return int(match.group(0)) if match else None


def match_uid(tournament_id: str, day_id: Any, court: Any, match_code: Any, raw_text: str) -> str:
    key = f"{tournament_id}|{day_id}|{court}|{match_code}|{raw_text}"
    return hashlib.md5(key.encode("utf-8")).hexdigest()[:16]


def pack_sets(sets: list[dict]) -> str | None:
    """Pack a match's sets into one JSON column so score rendering needs no sets-table
    lookup: [[p1_games, p2_games, p1_tiebreak, p2_tiebreak, 1 if match tiebreak else 0], ...]
    in set_number order (p1/p2 = the match's player order). Sets with no games are dropped,
    as every score renderer skips them anyway."""
    out = []
    for s in sorted(sets, key=lambda x: (x.get("setNumber") is not None, int_or_none(x.get("setNumber")) or 0)):
        p1, p2 = s.get("p1") or {}, s.get("p2") or {}
        g1, g2 = int_or_none(p1.get("games")), int_or_none(p2.get("games"))
        if g1 is None and g2 is None:
            continue
        out.append([g1, g2, int_or_none(p1.get("tiebreak")), int_or_none(p2.get("tiebreak")),
                    1 if s.get("type") == "matchTiebreak" else 0])
    return json.dumps(out, separators=(",", ":")) if out else None


def derive_event(event: str) -> tuple[int | None, str | None]:
    age = EVENT_AGE_RE.search(event or "")
    gender = GENDER_RE.search(event or "")
    gender_value = gender.group(1).title() if gender else None
    if gender_value == "Kız":
        gender_value = "Kadın"
    return (int(age.group(1)) if age else None, gender_value)


def parse_score(score: str | None) -> list[tuple[int, int, int | None, bool]]:
    """Winner-first score text -> [(winner_games, loser_games, loser_tiebreak, is_match_tiebreak)].
    '7-6(5)' = a 7-6 set the loser lost 7-5 in the tiebreak (ikort stores only the loser's
    tiebreak points); '[10-8]' = match tiebreak."""
    out = []
    for tok in (score or "").split():
        m = re.fullmatch(r"(\[)?(\d+)-(\d+)(?:\((\d+)\))?\]?", tok)
        if not m:
            raise ValueError(f"bad score token {tok!r} in {score!r}")
        out.append((int(m.group(2)), int(m.group(3)), int_or_none(m.group(4)), bool(m.group(1))))
    return out


def insert_manual_matches(cur: sqlite3.Cursor, overrides: dict[str, Any], unique_map: dict[str, int]) -> tuple[int, int, set[int]]:
    """Merge work/data/manual_matches.json. Winner is p1. A row is skipped when the tournament
    already has a match between the same two players on that date (ikort added it after all).
    Returns (inserted, skipped, tournament ids covered)."""
    doc = load_json(MANUAL_MATCHES, {"matches": []})
    names = {pid: name for pid, name in cur.execute("SELECT player_id, name FROM players")}
    n_in = n_skip = 0
    covered: set[int] = set()
    for m in doc.get("matches", []):
        tid, w, l, date = m["tournament_id"], m["winner_id"], m["loser_id"], m["date"]
        covered.add(tid)
        if cur.execute(
            "SELECT 1 FROM matches WHERE tournament_id=? AND match_date=? AND "
            "((winner_id=? AND loser_id=?) OR (winner_id=? AND loser_id=?) OR (p1_id=? AND p2_id=?) OR (p1_id=? AND p2_id=?))",
            (tid, date, w, l, l, w, w, l, l, w),
        ).fetchone():
            n_skip += 1
            continue
        mid = hashlib.md5(f"manual|{tid}|{m['gender']}|{m['stage']}|{m['match_code']}".encode("utf-8")).hexdigest()[:16]
        sets = parse_score(m.get("score"))
        packed = json.dumps([[a, b, None, tb, 1 if mt else 0] for a, b, tb, mt in sets], separators=(",", ":")) if sets else None
        result = {"completed": "completed", "retired": "retirement", "walkover": "walkover"}[m["result"]]
        d, mo, y = (int(x) for x in date.split("."))
        day_name = TR_DAYS[dt.date(y, mo, d).weekday()]
        event = f"{m['age_group']} Yaş {m['gender']}"
        cur.execute(
            "INSERT OR REPLACE INTO matches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
            (mid, tid, None, day_name, date, None, m["match_code"], None, event, m["age_group"], m["gender"],
             m["stage"], 0, result, w, l, w, l, f"manual: {m.get('winner')} d. {m.get('loser')} {m.get('score') or ''}".strip(), packed),
        )
        for pid, won in ((w, 1), (l, 0)):
            cur.execute(
                "INSERT INTO match_players VALUES (?,?,?,?,?,?,?)",
                (mid, pid, names.get(pid) or m.get("winner" if won else "loser"), None,
                 resolve_club(pid, None, overrides, unique_map), won, None),
            )
        for i, (a, b, tb, mt) in enumerate(sets, 1):
            cur.execute("INSERT INTO sets VALUES (?,?,?,?,?,?,?)", (mid, i, "matchTiebreak" if mt else "set", a, None, b, tb))
        n_in += 1
    return n_in, n_skip, covered


def insert_clubs(cur: sqlite3.Cursor) -> int:
    clubs = load_json(OUTPUTS / "clubs.json", {"clubs": []})["clubs"]
    cur.executemany(
        "INSERT OR REPLACE INTO clubs VALUES (:club_id,:name,:city,:address,:email,:phone,:web,:contact,:source,:abbrev)",
        [
            {
                "club_id": c["clubId"],
                "name": c.get("name"),
                "city": c.get("city"),
                "address": c.get("address"),
                "email": c.get("email"),
                "phone": c.get("phone"),
                "web": c.get("web"),
                "contact": c.get("contact"),
                "source": c.get("source", "kulupler-list"),
                "abbrev": None,
            }
            for c in clubs
        ],
    )
    return len(clubs)


def populate_club_abbrev(cur: sqlite3.Cursor, unique_map: dict[str, int]) -> int:
    """Fill clubs.abbrev: trusted unique abbrev first, else the most common
    non-FERDI abbrev seen in match_players for that club."""
    for abbrev, club_id in unique_map.items():
        cur.execute("UPDATE clubs SET abbrev=? WHERE club_id=? AND abbrev IS NULL", (abbrev, club_id))
    rows = cur.execute(
        """
        SELECT club_id, club_abbrev, count(*) c FROM match_players
        WHERE club_id IS NOT NULL AND club_abbrev IS NOT NULL AND club_abbrev<>'' AND club_abbrev<>'FERDI'
        GROUP BY club_id, club_abbrev
        """
    ).fetchall()
    best: dict[int, tuple[str, int]] = {}
    for club_id, abbrev, c in rows:
        if club_id not in best or c > best[club_id][1]:
            best[club_id] = (abbrev, c)
    cur.executemany(
        "UPDATE clubs SET abbrev=? WHERE club_id=? AND abbrev IS NULL",
        [(abbrev, club_id) for club_id, (abbrev, _) in best.items()],
    )
    return cur.execute("SELECT count(*) FROM clubs WHERE abbrev IS NOT NULL").fetchone()[0]


def populate_tournament_counts(cur: sqlite3.Cursor) -> None:
    """Denormalize match_count/player_count onto tournaments so the web frontend
    doesn't run a correlated subquery over matches per row on every list render."""
    cur.execute(
        """
        UPDATE tournaments SET match_count = (
            SELECT count(*) FROM matches m
            WHERE m.tournament_id = tournaments.tournament_id
              AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
        )
        """
    )
    cur.execute(
        """
        UPDATE tournaments SET player_count = (
            SELECT count(*) FROM (
                SELECT winner_id v FROM matches WHERE tournament_id = tournaments.tournament_id AND winner_id IS NOT NULL
                UNION
                SELECT loser_id FROM matches WHERE tournament_id = tournaments.tournament_id AND loser_id IS NOT NULL
            )
        )
        """
    )


def insert_players(cur: sqlite3.Cursor) -> int:
    players = load_json(OUTPUTS / "players.json", {"players": []})["players"]
    cur.executemany(
        "INSERT OR REPLACE INTO players VALUES (:player_id,:name,:birth_year,:gender,:club_id,:club_name,:city,:profile_url)",
        [
            {
                "player_id": p["playerId"],
                "name": p.get("name"),
                "birth_year": p.get("birthYear"),
                "gender": p.get("gender"),
                "club_id": p.get("clubId"),
                "club_name": p.get("clubName"),
                "city": p.get("city"),
                "profile_url": p.get("profileUrl"),
            }
            for p in players
        ],
    )
    return len(players)


def backfill_missing_players(cur: sqlite3.Cursor) -> int:
    """Players who only appear in old tournaments (pre-dating the current player
    directory) are missing from players.json. Recover their name/club from the
    match data itself so player_ratings.name isn't NULL."""
    cur.execute(
        """
        SELECT mp.player_id, mp.name, mp.club_id, COUNT(*) c
        FROM match_players mp
        WHERE mp.player_id IS NOT NULL
          AND mp.player_id NOT IN (SELECT player_id FROM players)
        GROUP BY mp.player_id, mp.name, mp.club_id
        """
    )
    best: dict[int, tuple[str | None, int | None, int]] = {}
    for pid, name, club_id, count in cur.fetchall():
        if pid not in best or count > best[pid][2]:
            best[pid] = (name, club_id, count)
    rows = [
        {
            "player_id": pid,
            "name": ABBREV_RE.sub("", name or "").strip() or None,
            "club_id": club_id,
        }
        for pid, (name, club_id, _count) in best.items()
    ]
    if rows:
        cur.executemany(
            "INSERT OR IGNORE INTO players (player_id, name, club_id) VALUES (:player_id, :name, :club_id)",
            rows,
        )
        cur.execute(
            "UPDATE players SET club_name=(SELECT name FROM clubs WHERE clubs.club_id=players.club_id) "
            "WHERE club_name IS NULL AND club_id IS NOT NULL"
        )
    # The directory gives gender; backfilled players have none, so gender-filtered lists
    # (rankings, players) silently dropped them. Take it from the singles events they played
    # (majority; doubles skipped since mixed doubles exist).
    missing = {r[0] for r in cur.execute("SELECT player_id FROM players WHERE gender IS NULL OR gender=''")}
    if missing:
        seen: dict[int, Counter] = defaultdict(Counter)
        for p1, p2, g in cur.execute(
            "SELECT p1_id, p2_id, gender FROM matches WHERE is_double=0 AND gender IN ('Erkek','Kadın')"
        ):
            for pid in (p1, p2):
                if pid in missing:
                    seen[pid][g] += 1
        cur.executemany(
            "UPDATE players SET gender=? WHERE player_id=?",
            [(c.most_common(1)[0][0], pid) for pid, c in seen.items()],
        )
    return len(rows)


def resolve_club(player_id: Any, abbrev: str | None, overrides: dict[str, Any], unique_map: dict[str, int]) -> int | None:
    if (abbrev or "").strip().upper().replace("İ","I") == "FERDI":
        return None
    if player_id is not None and str(player_id) in overrides:
        return overrides[str(player_id)].get("clubId")
    if abbrev and abbrev != "FERDI":
        return unique_map.get(abbrev)
    return None


def remember_affiliations(cur):
    """Preserve prior observations across directory changes, including unresolved rows."""
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE name='match_players'").fetchone():
        return False
    cur.executescript("""
        CREATE TEMP TABLE old_links AS
        SELECT match_id,player_id,club_abbrev,club_id FROM match_players WHERE player_id IS NOT NULL;
        CREATE INDEX temp.old_link_key ON old_links(match_id,player_id);
    """)
    return True


def restore_affiliations(cur):
    # Apply fresh lookups only to new records. A new current club does not establish a transfer date.
    cur.execute("""UPDATE match_players AS mp SET club_id=old.club_id
                   FROM old_links AS old
                   WHERE mp.match_id=old.match_id AND mp.player_id=old.player_id
                   AND mp.club_abbrev IS old.club_abbrev AND mp.club_id IS NOT old.club_id""")
    cur.execute("DROP TABLE old_links")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build outputs/tennos.db from scraped JSON.")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    args = parser.parse_args()

    overrides = load_json(OUTPUTS / "player_club_overrides.json", {"overrides": {}})["overrides"]
    mapping = load_json(OUTPUTS / "club_abbrev_map.json", {"map": []})["map"]
    unique_map = {
        e["abbrev"]: e["clubId"]
        for e in mapping
        if e["status"] == "unique"
    }

    conn = sqlite3.connect(args.db)
    cur = conn.cursor()
    preserve = any(e.get("observedAt") for e in mapping) and remember_affiliations(cur)
    cur.executescript(SCHEMA)

    n_clubs = insert_clubs(cur)
    n_players = insert_players(cur)

    n_tournaments = n_matches = n_match_players = n_sets = n_groups = 0
    seen_groups: set[int] = set()
    # tournaments whose schedule links result files and mentions consolation, but whose
    # match program has no Teselli match -> results likely only in the files (warned below)
    file_only: dict[int, tuple[str, int]] = {}

    for path in sorted(DETAILS_DIR.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (json.JSONDecodeError, OSError):
            continue

        tour = payload.get("tournament", {})
        fields = tour.get("fields", {})
        entry = payload.get("source", {}).get("inputEntry", {})
        club = fields.get("kulup") if isinstance(fields.get("kulup"), dict) else {}
        tid = int_or_none(tour.get("turnuvaId"))
        cur.execute(
            "INSERT OR REPLACE INTO tournaments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,0)",
            (
                tid, tour.get("name"), tour.get("title"), tour.get("typeText"), fields.get("kategori"),
                fields.get("yer"), fields.get("zemin"), fields.get("kortTipi"), fields.get("bolgeTipi"),
                fields.get("seriTipi"), int_or_none(fields.get("kortSayisi")),
                int_or_none(club.get("id")), fields.get("bashakem") if isinstance(fields.get("bashakem"), str) else None,
                fields.get("baslangicTarihi"), fields.get("bitisTarihi"), fields.get("kayitKabulBaslangic"),
                fields.get("sonKayitTarihi"), fields.get("geriCekilme"),
                int_or_none(entry.get("hafta")), int_or_none(entry.get("year")), entry.get("tab"),
                tour.get("imageUrl"), payload.get("scrapedAt"),
            ),
        )
        n_tournaments += 1

        for group in payload.get("groups", []):
            gid = int_or_none(group.get("groupId"))
            if gid is None or gid in seen_groups:
                continue
            seen_groups.add(gid)
            cur.execute(
                "INSERT OR REPLACE INTO groups VALUES (?,?,?,?,?)",
                (gid, tid, group.get("name"), int_or_none(group.get("participantCount")), group.get("fixtureUrl")),
            )
            n_groups += 1

        days = payload.get("matchSchedule", [])
        n_files = sum(len(day.get("files") or []) for day in days)
        if n_files and any(FILE_HINT_RE.search(day.get("description") or "") for day in days) \
                and not any(m.get("stage") == "Teselli" for day in days for m in day.get("matches", [])):
            file_only[tid] = (tour.get("name") or "", n_files)
        for day in days:
            for m in day.get("matches", []):
                mid = match_uid(str(tid), m.get("dayId"), m.get("court"), m.get("matchCode"), m.get("rawText", ""))
                age_group, gender = derive_event(m.get("event", ""))
                result = m.get("result", {})
                mplayers = m.get("players", [])
                p1_id = int_or_none(mplayers[0].get("playerId")) if len(mplayers) > 0 else None
                p2_id = int_or_none(mplayers[1].get("playerId")) if len(mplayers) > 1 else None
                packed = pack_sets(m.get("sets", []))
                cur.execute(
                    "INSERT OR REPLACE INTO matches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                    (
                        mid, tid, int_or_none(m.get("dayId")), m.get("dayName"), m.get("date"),
                        m.get("court"), m.get("matchCode"), m.get("startTime"), m.get("event"),
                        age_group, gender, m.get("stage"), 1 if m.get("isDouble") else 0,
                        result.get("type"),
                        int_or_none((result.get("winner") or {}).get("playerId")),
                        int_or_none((result.get("loser") or {}).get("playerId")),
                        p1_id, p2_id,
                        m.get("rawText"), packed,
                    ),
                )
                n_matches += 1

                for player in m.get("players", []):
                    name = player.get("name") or ""
                    found = ABBREV_RE.search(name)
                    abbrev = found.group(1).strip() if found else None
                    pid = int_or_none(player.get("playerId"))
                    club_id = resolve_club(pid, abbrev, overrides, unique_map)
                    cur.execute(
                        "INSERT INTO match_players VALUES (?,?,?,?,?,?,?)",
                        (
                            mid, pid, name, abbrev, club_id,
                            1 if player.get("isWinner") else (0 if player.get("isWinner") is False else None),
                            player.get("status"),
                        ),
                    )
                    n_match_players += 1

                for s in m.get("sets", []):
                    p1, p2 = s.get("p1") or {}, s.get("p2") or {}
                    cur.execute(
                        "INSERT INTO sets VALUES (?,?,?,?,?,?,?)",
                        (
                            mid, s.get("setNumber"), s.get("type"),
                            int_or_none(p1.get("games")), int_or_none(p1.get("tiebreak")),
                            int_or_none(p2.get("games")), int_or_none(p2.get("tiebreak")),
                        ),
                    )
                    n_sets += 1

    n_manual, n_manual_skip, manual_tids = insert_manual_matches(cur, overrides, unique_map)
    missing = {tid: v for tid, v in file_only.items() if tid not in manual_tids}
    for tid, (name, n_files) in sorted(missing.items()):
        print(f"WARNING: tournament {tid} ({name}) links {n_files} schedule file(s) and mentions consolation, "
              f"but has no Teselli match: results may exist only in the files -> work/data/manual_matches.json")
    if missing and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write("### Teselli sonuçları sadece dosyada olabilir\n")
            for tid, (name, n_files) in sorted(missing.items()):
                fh.write(f"- {tid} {name}: {n_files} dosya — work/data/manual_matches.json\n")

    if preserve:
        restore_affiliations(cur)
    n_backfilled_players = backfill_missing_players(cur)
    n_club_abbrev = populate_club_abbrev(cur, unique_map)
    populate_tournament_counts(cur)

    cur.executescript(INDEXES)
    conn.commit()
    conn.close()

    print(f"db={args.db}")
    print(f"clubs={n_clubs} (+{n_club_abbrev} with abbrev) players={n_players} (+{n_backfilled_players} backfilled from match data) tournaments={n_tournaments} groups={n_groups}")
    print(f"matches={n_matches} match_players={n_match_players} sets={n_sets}")
    print(f"manual matches={n_manual} (skipped {n_manual_skip}: already in ikort's program)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
