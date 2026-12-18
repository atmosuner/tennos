"""Rate-limited public directory collection. No profiles or tournament writes."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shutil
import sqlite3
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from club_intelligence import norm
from scrape_clubs import BASE_URL, atomic_write_json, parse_club_rows
from scrape_players import parse_rows

ROOT = Path(__file__).resolve().parents[1]
TAG = re.compile(r"[A-ZÇŞÜĞİÖ0-9.\-]{2,12}")
FILES = ("clubs.json","players.json","club_abbrev_map.json")


class Invalid(Exception):
    pass


class Client:
    """A fresh cache per run, scoped to the complete query, no name or profile requests."""
    def __init__(self, cache, seconds):
        self.start = time.monotonic()
        self.until = self.start + seconds
        self.next = 0.
        self.cache = cache
        self.requests = 0

    def get(self, route, **params):
        url = BASE_URL+"/"+route+"?"+urlencode(params)
        path = self.cache/hashlib.sha256(url.encode()).hexdigest()
        if path.exists():
            return path.read_text(encoding="utf8")
        for attempt in range(4):
            if max(time.monotonic(), self.next) + 20 > self.until:
                raise Invalid("time budget exceeded")
            time.sleep(max(0, self.next-time.monotonic()))
            self.next = time.monotonic()+.6+random.random()*.15
            self.requests += 1
            try:
                req = Request(url, headers={"User-Agent":"Mozilla/5.0","Accept-Language":"tr-TR,tr;q=0.9"})
                with urlopen(req, timeout=20) as response:
                    if not response.url.startswith(BASE_URL+"/"+route):
                        raise Invalid("unexpected directory redirect")
                    text = response.read().decode(response.headers.get_content_charset() or "utf-8")
                if "</html>" not in text.lower():
                    raise Invalid("incomplete directory response")
                path.write_text(text, encoding="utf8")
                return text
            except (HTTPError, URLError, TimeoutError, ConnectionError) as error:
                retry = 2**(attempt+1)
                if isinstance(error, HTTPError):
                    if error.code == 429:
                        value = error.headers.get("Retry-After","")
                        retry = max(60, int(value) if value.isdigit() else 60)
                    elif error.code < 500:
                        break
                self.next = time.monotonic()+retry
        raise Invalid("public request failed after backoff")


def pages(client, route, parse, **params):
    """Follow observed page links. Reject empty or repeated intermediate pages."""
    seen = set()
    for page in range(1,5001):
        html = client.get(route, **params, page=page)
        rows = parse(html)
        key = "playerId" if route == "oyuncular" else "clubId"
        current = {r[key] for r in rows}
        if not current or current <= seen or len(current) != len(rows):
            raise Invalid("empty or repeated directory page")
        seen.update(current)
        yield from rows
        if page%100 == 0:
            print(f"{route} pages={page} distinct={len(seen)}",flush=True)
        links = {int(i) for i in re.findall(r"[?&](?:amp;)?page=(\d+)",html)}
        if not links or max(links) <= page:
            return
    raise Invalid("pagination safety cap")


def read(path):
    return json.loads(path.read_bytes())


def cohorts(today, full):
    # Include the boundary birth year and seven-year-old entrants.
    years = list(range(today.year-15, today.year-6))
    return years if full else [years[today.toordinal()%(len(years)-1)],years[-1]]


def collect(source, client, years, full):
    old = {f:read(source/f) for f in FILES}
    clubs = {c["clubId"]:c for c in old["clubs.json"]["clubs"]}
    public = list(pages(client,"kulupler",parse_club_rows))
    if len(public) < .9*sum(not c.get("source") for c in clubs.values()):
        raise Invalid("short public club directory")
    for c in public:
        cid = c["clubId"]
        clubs[cid] = {**clubs.get(cid,{}),**{k:v for k,v in c.items() if v}}
    print(f"public={len(public)} merged={len(clubs)}",flush=True)
    names = defaultdict(set)
    for cid,c in clubs.items():
        names[norm(c["name"])].add(cid)
    lookup = {k:next(iter(v)) for k,v in names.items() if k and k!="FERDI" and len(v)==1}
    players = {p["playerId"]:p for p in old["players.json"]["players"]}
    before = len(players)
    fetched = {}
    now = datetime.now(timezone.utc).isoformat()
    for year in years:
        existing = {pid for pid,r in players.items() if r.get("birthYear")==year}
        results = list(pages(client,"oyuncular",lambda text:parse_rows(text,{}),name="",surname="",gender="",
                             birth_start=f"01-01-{year}",birth_end=f"31-12-{year}"))
        current = {p["playerId"] for p in results}
        if (len(current) < max(1,.95*len(existing)) or len(current & existing) < .90*len(existing)
                or len(current) < .99*len(results)):
            raise Invalid("short or inconsistent player cohort")
        for p in results:
            pid = p["playerId"]
            if (not p["name"] or p["birthYear"] != year or p["gender"] not in ("Erkek","Kadın")
                    or players.get(pid,{}).get("birthYear") not in (None,year)):
                raise Invalid("invalid player identity or year")
            p["clubId"] = lookup.get(norm(p["clubName"]))
            if pid in fetched and p != fetched[pid]:
                raise Invalid("conflicting duplicate directory identity")
            fetched[pid] = p
        for pid in existing-current:
            players[pid]["directoryMissing"] = True
        print(f"cohort={year} count={len(current)} previous={len(existing)}",flush=True)
    for p in fetched.values():
        p["directoryObservedAt"] = now
    players.update(fetched)
    print(f"directory={before}->{len(players)} observed={len(fetched)}",flush=True)
    mapping = {r["abbrev"]:r for r in old["club_abbrev_map.json"]["map"]}
    with closing(sqlite3.connect((source/"tennos.db").resolve().as_uri()+"?mode=ro",uri=True)) as conn:
        counts = dict(conn.execute("SELECT club_abbrev,count(*) FROM match_players WHERE club_abbrev IS NOT NULL GROUP BY club_abbrev"))
    tags = sorted(k for k in set(counts)|set(mapping) if norm(k)!="FERDI" and (k in mapping or TAG.fullmatch(k)))
    if not full:
        tags = sorted(tags, key=lambda k:(mapping.get(k,{}).get("observedAt",""),-counts.get(k,0),k))[:60]
    for index,tag in enumerate(tags,1):
        html = client.get("kulupler",short_name=tag)
        if "short_name" not in html:
            raise Invalid("club search form missing")
        results = [{k:c.get(k) for k in ("clubId","name","city")} for c in parse_club_rows(html)]
        status = "unique" if len(results)==1 and results[0]["clubId"] in clubs else "ambiguous" if results else "none"
        mapping[tag] = dict(abbrev=tag, occurrences=counts.get(tag,0), status=status, matches=results,
                            clubId=results[0]["clubId"] if status=="unique" else None, observedAt=now)
        if index%50==0:
            print(f"tag searches={index}/{len(tags)}",flush=True)
    for tag in mapping:
        if norm(tag)=="FERDI":
            mapping[tag].update(status="none",matches=[],clubId=None)
    stats = Counter(r["status"] for r in mapping.values())
    previous = old["club_abbrev_map.json"]["stats"]["unique"]
    if stats["unique"] < previous*.8:
        raise Invalid("abbreviation coverage dropped")
    dates = [p["birthYear"] for p in players.values() if p.get("birthYear")]
    result = {"clubs.json":dict(clubs=list(clubs.values())),
              "players.json":dict(total=len(players), players=[players[k] for k in sorted(players)],
                 birthRange=[f"01-01-{min(dates)}",f"31-12-{max(dates)}"],
                 clubIdMatched=sum(bool(p.get("clubId")) for p in players.values())),
              "club_abbrev_map.json":dict(stats=stats,total=len(mapping),map=list(mapping.values()))}
    print(f"tags checked={len(tags)} total={len(mapping)} {dict(stats)}",flush=True)
    return result


def validate(source, data):
    """Reject partial inputs, historical losses and invalid joins before any rename."""
    old = {f:read(source/f) for f in FILES}
    for filename,key,field in zip(FILES, ("clubs","players","map"), ("clubId","playerId","abbrev")):
        before = {r[field] for r in old[filename][key]}
        rows = data[filename][key]
        ids = {r[field] for r in rows}
        if not before or not before <= ids or len(ids) != len(rows) or None in ids:
            raise Invalid("missing or duplicate directory keys")
    clubs = {r["clubId"] for r in data["clubs.json"]["clubs"]}
    old_rows = {p["playerId"]:p for p in old["players.json"]["players"]}
    persons = data["players.json"]["players"]
    for p in persons:
        if p.get("directoryObservedAt") and not p.get("directoryMissing"):
            if p.get("clubId") is not None and (p["clubId"] not in clubs or norm(p.get("clubName"))=="FERDI"):
                raise Invalid("unresolved or independent player has club id")
            prior = old_rows.get(p["playerId"],{})
            if prior.get("birthYear") not in (None,p.get("birthYear")):
                raise Invalid("player cohort conflict")
    if data["players.json"]["total"] != len(persons):
        raise Invalid("player total mismatch")
    old_known = sum(bool(p.get("clubId")) for p in old_rows.values())
    if sum(bool(p.get("clubId")) for p in persons) < old_known*.90:
        raise Invalid("directory affiliation coverage dropped")
    entries = data["club_abbrev_map.json"]["map"]
    if data["club_abbrev_map.json"]["total"] != len(entries):
        raise Invalid("abbreviation total mismatch")
    for e in entries:
        if e.get("status") not in ("unique","none","ambiguous"):
            raise Invalid("invalid abbreviation status")
        if e.get("status") == "unique":
            if (norm(e["abbrev"]) == "FERDI" or e.get("clubId") not in clubs or len(e["matches"]) != 1
                    or e["matches"][0]["clubId"] != e["clubId"]):
                raise Invalid("untrusted abbreviation mapping")
        elif e.get("clubId") is not None:
            raise Invalid("ambiguous abbreviation assigned")
    stats = Counter(r["status"] for r in entries)
    if stats != Counter(data["club_abbrev_map.json"]["stats"]):
        raise Invalid("invalid abbreviation totals")
    if stats["unique"] < .8*old["club_abbrev_map.json"]["stats"]["unique"]:
        raise Invalid("abbreviation coverage dropped")


def install(source, staged):
    data = {name:read(staged/name) for name in FILES}
    validate(source,data)
    # Only these three validated files may be promoted. Keep rollback copies outside
    # outputs/ and on the same filesystem for atomic replacement of individual files.
    with tempfile.TemporaryDirectory(dir=source.parent) as temp:
        tmp = Path(temp)
        for name in FILES:
            shutil.copyfile(source/name,tmp/name)
            atomic_write_json(tmp/("new-"+name),data[name])
        changed = []
        try:
            for name in FILES:
                (tmp/("new-"+name)).replace(source/name)
                changed.append(name)
        except BaseException:
            for name in changed:
                (tmp/name).replace(source/name)
            raise


def stage_db(source, staged):
    """Apply directory fields only. The local tournament JSON may predate the source DB."""
    from build_db import populate_club_abbrev
    if staged.resolve().is_relative_to(ROOT) or (staged/"tennos.db").exists():
        raise Invalid("expected a private directory without a database")
    data = {f:read(staged/f) for f in FILES}
    validate(source,data)
    with tempfile.TemporaryDirectory(dir=staged) as tmp:
        target = Path(tmp)/"tennos.db"
        with closing(sqlite3.connect((source/"tennos.db").resolve().as_uri()+"?mode=ro",uri=True)) as src, \
                closing(sqlite3.connect(target)) as db:
            src.backup(db)
            db.executemany("""INSERT INTO clubs(club_id,name,city,address,email,phone,web,contact,source)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(club_id) DO UPDATE SET
                name=excluded.name, city=coalesce(excluded.city,clubs.city)""",
                ((c["clubId"],c["name"],c.get("city"),c.get("address"),c.get("email"),c.get("phone"),
                  c.get("web"),c.get("contact"),c.get("source","kulupler-list")) for c in data["clubs.json"]["clubs"]))
            db.executemany("""INSERT INTO players(player_id,name,birth_year,gender,club_id,club_name,city,profile_url)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(player_id) DO UPDATE SET
                name=excluded.name,birth_year=coalesce(excluded.birth_year,players.birth_year),
                gender=coalesce(excluded.gender,players.gender),club_id=excluded.club_id,
                club_name=excluded.club_name,city=excluded.city,profile_url=excluded.profile_url""",
                ((p["playerId"],p["name"],p.get("birthYear"),p.get("gender"),p.get("clubId"),
                  p.get("clubName"),p.get("city"),p.get("profileUrl")) for p in data["players.json"]["players"]
                 if p.get("directoryObservedAt") and not p.get("directoryMissing")))
            # Match the scheduled build's display labels. Historical per-match links
            # remain untouched, including ambiguous and independent observations.
            db.execute("UPDATE clubs SET abbrev=NULL")
            unique = {r["abbrev"]:r["clubId"] for r in data["club_abbrev_map.json"]["map"]
                      if r["status"] == "unique"}
            print("club labels", populate_club_abbrev(db.cursor(), unique))
            db.commit()
            for table in ("matches","klasman_puan","match_players","tournaments","clubs","players"):
                sql = f"SELECT count(*) FROM {table}"
                before, after = (conn.execute(sql).fetchone()[0] for conn in (src, db))
                if after < before or table not in ("clubs","players") and before != after:
                    raise Invalid("staged table count mismatch")
                print(f"{table} {before} -> {after}")
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise Invalid("staged integrity check failed")
        os.link(target,staged/"tennos.db")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,default=ROOT/"outputs")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--full",action="store_true")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--install",action="store_true",help="validated runner-local promotion only")
    action.add_argument("--stage-db",action="store_true",help="combine a new directory with an isolated SQLite copy")
    parser.add_argument("--seconds",type=int,default=3000)
    a = parser.parse_args()
    os.umask(0o077)
    if a.stage_db:
        stage_db(a.source,a.out)
        return
    if a.install:
        install(a.source,a.out)
        return
    a.out.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=a.out) as cache:
        client = Client(Path(cache),a.seconds)
        try:
            data = collect(a.source,client,cohorts(date.today(),a.full),a.full)
            validate(a.source,data)
            for f in FILES:
                atomic_write_json(a.out/f,data[f])
        finally:
            print(f"requests={client.requests} elapsed={time.monotonic()-client.start:.1f}s",flush=True)


if __name__=="__main__":
    main()
