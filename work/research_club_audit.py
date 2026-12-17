#!/usr/bin/env python3
"""Club provenance audit. Read-only SQLite; export aggregate counts only.
Raw match abbreviation is evidence of a recorded affiliation, not proof of
membership at match date. Never use current player profile overrides to resolve
historical affiliations. No player names, IDs, dates of birth or rows exported.
"""
from __future__ import annotations
import argparse
import collections as C
import datetime as dt
import json
import pathlib
import sqlite3
import unicodedata
import research_elo_exact as ex

def norm(v):
    return " ".join(unicodedata.normalize("NFKC",str(v or "")).strip().upper().replace("İ","I").split())

def load(path,default):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db",type=pathlib.Path,required=True)
    p.add_argument("--map",type=pathlib.Path,required=True)
    p.add_argument("--overrides",type=pathlib.Path,required=True)
    p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args(); a.out.mkdir(parents=True,exist_ok=True)
    mod=ex.module({})
    mapping=load(a.map,{"map":[]})["map"]
    overrides=load(a.overrides,{"overrides":{}})["overrides"]
    exact={str(e["abbrev"]):int(e["clubId"]) for e in mapping if e.get("status")=="unique" and e.get("clubId") is not None}
    map_candidates=C.defaultdict(set)
    map_status=C.defaultdict(set)
    for e in mapping:
        k=norm(e["abbrev"])
        map_status[k].add(str(e.get("status")))
        if e.get("clubId") is not None:map_candidates[k].add(int(e["clubId"]))
        for m in e.get("matches") or []:
            if m.get("clubId") is not None:map_candidates[k].add(int(m["clubId"]))
    unique={k:next(iter(v)) for k,v in map_candidates.items() if len(v)==1 and map_status[k]=={"unique"}}
    con=sqlite3.connect(f"file:{a.db}?mode=ro",uri=True)
    con.row_factory=sqlite3.Row
    clubs={r["club_id"]:dict(r) for r in con.execute("SELECT club_id,name,city,abbrev,source FROM clubs")}
    players={r["player_id"]:r["club_id"] for r in con.execute("SELECT player_id,club_id FROM players")}
    meta=ex.match_metadata(a.db,mod)
    rated_players=set(x for m in meta for x in m[:2])
    last=max(m[3] for m in meta if m[3])
    active=set(x for m in meta if m[3] and m[3]>last-365 and m[4]=="completed" for x in m[:2])
    # Collapse exact duplicate rows, retain conflicting tags for separate diagnosis.
    sql="""SELECT DISTINCT m.match_id,m.tournament_id,m.match_date,m.age_group,m.gender,
           m.winner_id,m.loser_id,m.result_type,mp.player_id,mp.club_abbrev,mp.club_id,
           t.scraped_at
           FROM matches m JOIN match_players mp ON m.match_id=mp.match_id
           LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
           WHERE m.result_type IN ('completed','retirement')
             AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
             AND mp.player_id IN (m.winner_id,m.loser_id)"""
    rows=C.defaultdict(list)
    for r in con.execute(sql):
        rows[(r["match_id"],r["player_id"])].append(r)
    # Canonical rated match list has no match_id; use SQL's exact eligible universe
    # to include explicit missing player sides.
    matchrows=con.execute("""SELECT match_id,tournament_id,match_date,age_group,gender,winner_id,loser_id,result_type
          FROM matches WHERE result_type IN ('completed','retirement')
          AND winner_id IS NOT NULL AND loser_id IS NOT NULL""").fetchall()
    counts=C.Counter(); coverage=C.defaultdict(C.Counter); tags=C.defaultdict(C.Counter)
    observed=C.defaultdict(set); observed_raw=C.defaultdict(set)
    events=C.defaultdict(lambda:C.defaultdict(set))
    days=C.defaultdict(lambda:C.defaultdict(set))
    club_obs=C.defaultdict(set); club_active=C.defaultdict(set)
    club_history=C.defaultdict(C.Counter); latest=C.defaultdict(lambda:(0,set()))
    match_cov=C.Counter(); by_year_match=C.defaultdict(C.Counter)
    # Compare historical raw-to-map resolution to actual stored ID and override behavior.
    for m in matchrows:
        day=mod.day_ordinal(m["match_date"])
        year=dt.date.fromordinal(day).year if day else "undated"
        pair=[]
        for pid in (m["winner_id"],m["loser_id"]):
            rr=rows.get((m["match_id"],pid),[])
            raw={norm(r["club_abbrev"]) for r in rr}
            ids={r["club_id"] for r in rr if r["club_id"] is not None}
            stored=next(iter(ids)) if len(ids)==1 else None
            key=next(iter(raw)) if len(raw)==1 else ""
            conflict=len(raw)>1 or len(ids)>1
            if conflict:status="conflicting_match_side"
            elif not key:status="missing_tag"
            elif key=="FERDI":status="independent"
            elif key in unique and unique[key] in clubs:status="unique_raw_map"
            elif key in map_status and (len(map_candidates[key])>1 or "ambiguous" in map_status[key]):status="ambiguous_tag"
            else:status="unmapped_tag"
            hist=unique.get(key) if status=="unique_raw_map" else None
            # Independent is meaningful evidence but not a club.
            identity=hist if hist is not None else "FERDI" if status=="independent" else None
            pair.append(identity)
            dimensions=[("all","all"),("year",str(year)),("age",str(m["age_group"] or "unknown")),
                        ("year_age",f"{year}|{m['age_group'] or 'unknown'}"),
                        ("gender",str(m["gender"] or "unknown"))]
            for g in dimensions:
                c=coverage[g]; c["sides"]+=1;c[status]+=1
                c["stored_club"]+=stored in clubs
                c["current_profile_club"]+=players.get(pid) in clubs
                c["both_ids_disagree"]+=hist is not None and stored is not None and hist!=stored
                c["ferdi_stored_club"]+=status=="independent" and stored is not None
                c["override_player"]+=str(pid) in overrides
            counts["sides"]+=1;counts[status]+=1
            counts["missing_side_rows"]+=not rr
            counts["multiple_distinct_side_rows"]+=len(rr)>1
            counts["stored_club"]+=stored in clubs
            counts["override_player_sides"]+=str(pid) in overrides
            counts["raw_mapped_stored_disagree"]+=hist is not None and stored is not None and hist!=stored
            counts["raw_mapped_stored_missing"]+=hist is not None and stored is None
            counts["raw_mapped_current_disagree"]+=hist is not None and players.get(pid) is not None and hist!=players[pid]
            counts["ferdi_with_stored_club"]+=status=="independent" and stored is not None
            counts["stored_only_without_raw_map"]+=stored is not None and identity is None
            if key:
                tags[key]["sides"]+=1
                tags[key][status]+=1
                tags[key]["stored_conflict"]+=hist is not None and stored is not None and hist!=stored
                observed_raw[pid].add(key)
            if identity is not None:
                observed[pid].add(identity)
                if day:
                    events[pid][(m["tournament_id"],year)].add(identity)
                    days[pid][day].add(identity)
                    if day>latest[pid][0]:latest[pid]=(day,{identity})
                    elif day==latest[pid][0]:latest[pid][1].add(identity)
                if hist is not None:
                    club_obs[hist].add(pid)
                    club_history[hist]["sides"]+=1
                    if day and day>last-365 and m["result_type"]=="completed":
                        club_active[hist].add(pid)
                        club_history[hist]["recent_sides"]+=1
            # Historical scrape timestamp may postdate match. Do not infer that
            # a late scrape preserved the match-date affiliation.
            stamps={str(r["scraped_at"] or "") for r in rr}
            for stamp in stamps:
                try: sd=dt.datetime.fromisoformat(stamp.replace("Z","+00:00")).date().toordinal()
                except ValueError:continue
                if day:
                    counts["scrape_timestamp_available_sides"]+=1
                    counts["scraped_over_365d_after_match_sides"]+=sd-day>365
                break
        for c in (match_cov,by_year_match[str(year)]):
            c["matches"]+=1
            c["both_affiliations_resolved_including_ferdi"]+=all(x is not None for x in pair)
            c["both_clubs_resolved"]+=all(isinstance(x,int) for x in pair)
            c["cross_club"]+=all(isinstance(x,int) for x in pair) and pair[0]!=pair[1]
            c["same_club"]+=all(isinstance(x,int) for x in pair) and pair[0]==pair[1]
    # Changes in observed labels are candidate transitions, NOT confirmed transfers.
    transitions=C.Counter(); by_year_trans=C.defaultdict(C.Counter)
    for pid,dd in days.items():
        transitions["players_with_dated_resolved_affiliation"]+=1
        transitions["players_with_conflicting_same_day"]+=any(len(v)>1 for v in dd.values())
        transitions["players_with_conflicting_same_tournament"]+=any(len(v)>1 for v in events[pid].values())
        seq=[(d,next(iter(v))) for d,v in sorted(dd.items()) if len(v)==1]
        runs=[]
        for d,c in seq:
            if runs and runs[-1][0]==c:runs[-1][1].append(d)
            else:runs.append((c,[d]))
        nclub=sum(1 for x in observed[pid] if isinstance(x,int))
        transitions["players_multiple_clubs"]+=nclub>1
        transitions["players_multiple_affiliations_including_ferdi"]+=len(observed[pid])>1
        transitions["players_multiple_raw_tags"]+=len(observed_raw[pid])>1
        has_repeat=False;has_club=False
        for (c1,d1),(c2,d2) in zip(runs,runs[1:]):
            y=dt.date.fromordinal(d2[0]).year
            bothclub=isinstance(c1,int) and isinstance(c2,int)
            repeat=len(d1)>=2 and len(d2)>=2 and d2[-1]-d2[0]>=7
            for c in (transitions,by_year_trans[str(y)]):
                c["observed_change_events"]+=1
                c["club_to_club_events"]+=bothclub
                c["repeated_day_supported_events"]+=repeat
                c["repeated_day_supported_club_to_club_events"]+=repeat and bothclub
            has_repeat|=repeat
            has_club|=repeat and bothclub
        transitions["players_repeated_day_supported_change"]+=has_repeat
        transitions["players_repeated_day_supported_club_change"]+=has_club
    current=C.Counter(players[p] for p in active if players.get(p) in clubs)
    latest_counts=C.Counter(next(iter(v)) for p,(d,v) in latest.items() if p in active and len(v)==1 and isinstance(next(iter(v)),int))
    roster=[]
    for cid,c in clubs.items():
        # club-level public labels only; suppress small player counts.
        if max(current[cid],len(club_obs[cid]),len(club_active[cid]),latest_counts[cid])<5:continue
        roster.append({"club_id":cid,"name":c["name"],"city":c["city"],"directory_source":c["source"],
                       "directory_abbrev":c["abbrev"],"active_profile_players":current[cid] if current[cid]>=5 else None,
                       "active_latest_observed_players":latest_counts[cid] if latest_counts[cid]>=5 else None,
                       "historical_observed_players":len(club_obs[cid]) if len(club_obs[cid])>=5 else None,
                       "last365_observed_players":len(club_active[cid]) if len(club_active[cid])>=5 else None})
    roster.sort(key=lambda r:-(r["active_latest_observed_players"] or 0))
    duplicate_names=C.defaultdict(list)
    for cid,c in clubs.items():
        if norm(c["name"]):duplicate_names[norm(c["name"])].append(cid)
    dup=[{"normalized_name":k,"club_ids":"|".join(map(str,ids)),"count":len(ids)}
         for k,ids in duplicate_names.items() if len(ids)>1]
    def csv(name,rs):ex.write_csv(a.out/name,rs)
    csv("coverage.csv",[{"dimension":k[0],"group":k[1],**v} for k,v in sorted(coverage.items())])
    csv("match_coverage.csv",[{"year":"all",**match_cov}]+[{"year":k,**v} for k,v in sorted(by_year_match.items())])
    csv("abbreviation_quality.csv",[{"abbrev":k,"map_status":"|".join(sorted(map_status[k])),
        "candidate_count":len(map_candidates[k]),"unique_club_id":unique.get(k),**v}
        for k,v in sorted(tags.items(),key=lambda kv:-kv[1]["sides"]) if v["sides"]>=20 and k in map_status])
    csv("club_roster_coverage.csv",roster)
    csv("duplicate_club_names.csv",dup or [{"normalized_name":"","club_ids":"","count":0}])
    csv("observed_transitions_by_year.csv",[{"year":k,**v} for k,v in sorted(by_year_trans.items())] or [{"year":"none"}])
    latest_compare=C.Counter()
    for pid,(d,v) in latest.items():
        if len(v)!=1:continue
        h=next(iter(v)); cur=players.get(pid)
        latest_compare["comparable_club_ids"]+=isinstance(h,int) and cur in clubs
        latest_compare["different_club_ids"]+=isinstance(h,int) and cur in clubs and cur!=h
        latest_compare["latest_ferdi_profile_club"]+=h=="FERDI" and cur in clubs
    summary={"rated_matches":len(meta),"rated_players":len(rated_players),"active_completed_365d_players":len(active),
       "last_match":dt.date.fromordinal(last).isoformat(),"directory_clubs":len(clubs),
       "clubs_with_observed_mapped_players":sum(bool(v) for v in club_obs.values()),
       "clubs_with_recent_observed_players":sum(bool(v) for v in club_active.values()),
       "rated_players_current_club":sum(players.get(p) in clubs for p in rated_players),
       "active_players_current_club":sum(players.get(p) in clubs for p in active),
       "active_players_with_latest_unique_club":sum(latest_counts.values()),
       "rated_players_with_raw_tag":len(observed_raw),"rated_players_with_resolved_affiliation":len(observed),
       "map_present":a.map.is_file(),"overrides_present":a.overrides.is_file(),
       "map_records":len(mapping),"map_status":dict(C.Counter(str(e.get("status")) for e in mapping)),
       "unique_normalized_map_keys":len(unique),"override_records":len(overrides),
       "normalized_duplicate_club_names":len(dup),"side_counts":dict(counts),"match_coverage":dict(match_cov),
       "observed_transition_diagnostics":dict(transitions),"latest_vs_profile":dict(latest_compare),
       "policy":{"historical_club":"unique raw tag mapping only; no player-profile overrides or directory backfill",
       "independent":"FERDI explicit, distinct from missing","ambiguous":"unknown, no imputation",
       "transfer":"candidate changes in recorded tags; repeated days not proof of membership or transfer",
       "active":"completed match in 365 days before latest observed match, not current roster",
       "limitations":["Raw tags may have been regenerated from current memberships on a later scrape.",
       "Directory and abbreviation mapping are present-day snapshot metadata, not versioned historical mapping.",
       "Unresolved and conflicting labels are excluded from historical mapping.",
       "No verified training attendance, coach, or membership start/end dates.",
       "No birth date asset or external calls beyond downloading the release. No individual records exported."]}}
    (a.out/"club_audit_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    print("Club audit complete; aggregate counts only.",flush=True)
    con.close()
if __name__=="__main__":main()
