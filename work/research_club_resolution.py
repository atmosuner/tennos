#!/usr/bin/env python3
"""Resolve *snapshot* club identity from i-kort directory evidence.
Not a historical membership reconstruction. Export club-level aggregates only."""
import argparse, collections as C, json, pathlib, sqlite3
from research_club_audit import norm
from research_elo_exact import write_csv, module

def read(path, key):
    if not path.is_file(): raise RuntimeError("Missing required source: "+path.name)
    return json.loads(path.read_text(encoding="utf-8"))[key]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=pathlib.Path,required=True)
    p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args(); a.out.mkdir(parents=True,exist_ok=True)
    entries=read(a.root/"club_abbrev_map.json","map")
    directory=read(a.root/"players.json","players")
    overrides=read(a.root/"player_club_overrides.json","overrides")
    con=sqlite3.connect(f"file:{a.root/'tennos.db'}?mode=ro",uri=True)
    con.row_factory=sqlite3.Row
    clubs={r["club_id"]:dict(r) for r in con.execute("SELECT club_id,name,city,abbrev FROM clubs")}
    names=C.defaultdict(set)
    for cid,c in clubs.items():
        if norm(c["name"]):names[norm(c["name"])].add(cid)
    candidates=C.defaultdict(set); status=C.defaultdict(set)
    for e in entries:
        k=norm(e["abbrev"]);status[k].add(e.get("status","unknown"))
        if e.get("clubId") is not None:candidates[k].add(int(e["clubId"]))
        for m in e.get("matches") or []:
            if m.get("clubId") is not None:candidates[k].add(int(m["clubId"]))
    directory_by_id={int(r["playerId"]):r for r in directory if r.get("playerId")}
    mod=module({})
    rows=con.execute("""SELECT m.match_id,m.match_date,m.result_type,mp.player_id,mp.club_abbrev,mp.club_id
    FROM matches m JOIN match_players mp ON m.match_id=mp.match_id
    WHERE m.result_type IN ('completed','retirement') AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
    AND mp.player_id IN (m.winner_id,m.loser_id)""").fetchall()
    last=max(mod.day_ordinal(r["match_date"]) or 0 for r in rows)
    active={r["player_id"] for r in rows if r["result_type"]=="completed" and (mod.day_ordinal(r["match_date"]) or 0)>last-365}
    counts=C.Counter(); bytag=C.defaultdict(C.Counter); byclub=C.defaultdict(C.Counter)
    players_by_status=C.defaultdict(set); tagplayers=C.defaultdict(set); assigned=C.defaultdict(set)
    current_roster=C.defaultdict(set); current_source=C.Counter()
    # Directory names are source observations, not imputed players table fields.
    def direct(pid):
        d=directory_by_id.get(pid,{})
        full=norm(d.get("clubName"))
        opts=names.get(full,set())
        if full=="FERDI":return None,"directory_independent"
        if len(opts)==1:
            cid=next(iter(opts))
            if d.get("clubId") is None or d.get("clubId")==cid:return cid,"directory_full_name"
        return None,"directory_missing_or_conflict"
    for pid in active:
        cid,src=direct(pid)
        if cid is not None:
            current_roster[cid].add(pid);current_source[src]+=1
        else:current_source[src]+=1
    for r in rows:
        pid=r["player_id"];k=norm(r["club_abbrev"]);opts=candidates[k]&clubs.keys()
        direct_id,source=direct(pid)
        ov=overrides.get(str(pid),{})
        ov_id=ov.get("clubId")
        if ov_id is not None:ov_id=int(ov_id)
        # A cached profile link is distinct evidence, possibly stale.
        profile_valid=ov_id in clubs and norm(ov.get("abbrev"))==k
        conflict=direct_id is not None and profile_valid and direct_id!=ov_id
        recent=(mod.day_ordinal(r["match_date"]) or 0)>last-365
        hist_unique=len(opts)==1 and status[k]=={"unique"}
        cid=None
        if k=="FERDI":decision="independent"
        elif not k:decision="missing_tag"
        elif hist_unique:
            cid=next(iter(opts));decision="unique_tag"
        elif conflict:decision="snapshot_sources_conflict"
        elif len(opts)>1 and direct_id in opts:
            cid=direct_id;decision="ambiguous_directory_match"
        elif len(opts)>1 and profile_valid and ov_id in opts:
            cid=ov_id;decision="ambiguous_cached_profile_match"
        elif len(opts)>1:
            # City-only is a diagnostic, never accepted identity.
            city=norm(directory_by_id.get(pid,{}).get("city"))
            cityopts={c for c in opts if city and norm(clubs[c]["city"])==city}
            decision="ambiguous_city_candidate_only" if len(cityopts)==1 else "ambiguous_unresolved"
        elif direct_id is not None:
            decision="unmapped_directory_candidate_only"
        elif profile_valid:decision="unmapped_cached_profile_candidate_only"
        else:decision="unmapped_unresolved"
        counts["sides"]+=1;counts[decision]+=1
        players_by_status[decision].add(pid)
        if recent:counts["recent_sides"]+=1;counts["recent_"+decision]+=1
        if k:
            bytag[k]["sides"]+=1;bytag[k][decision]+=1;tagplayers[k].add(pid)
        if cid is not None:
            assigned[cid].add(pid);byclub[cid][decision]+=1
        if hist_unique and direct_id is not None:
            counts["unique_tag_directory_comparable"]+=1
            counts["unique_tag_directory_disagree"]+=direct_id!=next(iter(opts))
        if direct_id is not None and profile_valid:
            counts["directory_profile_comparable"]+=1
            counts["directory_profile_disagree"]+=conflict
    base=counts["unique_tag"]+counts["independent"]
    add=counts["ambiguous_directory_match"]+counts["ambiguous_cached_profile_match"]
    summary={"sides":len(rows),"directory_player_records":len(directory_by_id),"active_players":len(active),
       "active_directory_sources":dict(current_source),"counts":dict(counts),
       "players_by_status":{k:len(v) for k,v in players_by_status.items()},
       "raw_tag_coverage":base/len(rows),"snapshot_compatible_candidate_coverage":(base+add)/len(rows),
       "additional_snapshot_compatible_sides":add,
       "limitations":["Directory and cached profile links are snapshot evidence, not historical membership.",
       "Candidate agreement with raw abbreviation does not prove historic club identity.",
       "Cached overrides may be stale; conflicting sources and city-only candidates are not accepted.",
       "Unmapped raw tags are never assigned by current club alone.",
       "No new player requests or individual records exported."]}
    (a.out/"club_resolution_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    write_csv(a.out/"club_resolution_by_tag.csv",[
        {"abbrev":k,"candidate_count":len(candidates[k]),"players":len(tagplayers[k]),**v}
        for k,v in sorted(bytag.items(),key=lambda x:-x[1]["sides"]) if len(tagplayers[k])>=5 and k in status])
    write_csv(a.out/"club_candidate_directory.csv",[
        {"abbrev":k,"club_id":cid,"club_name":clubs[cid]["name"],"city":clubs[cid]["city"]}
        for k in sorted(candidates) if len(candidates[k])>1 for cid in sorted(candidates[k]&clubs.keys())])
    write_csv(a.out/"club_snapshot_roster.csv",[
        {"club_id":cid,"name":clubs[cid]["name"],"city":clubs[cid]["city"],"active_directory_players":len(ps)}
        for cid,ps in sorted(current_roster.items(),key=lambda x:-len(x[1])) if len(ps)>=5])
    print("Snapshot resolution audit complete; no historical assignment applied.",flush=True)
if __name__=="__main__":main()
