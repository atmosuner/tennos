#!/usr/bin/env python3
"""Audit unresolved club aliases using i-kort sources, not current club as history.
Read-only, no player identifiers, names, birth dates or raw pages exported."""
import argparse, collections as C, hashlib, json, pathlib, re, sqlite3, tarfile, unicodedata, urllib.parse, urllib.error
from research_club_audit import norm
from research_elo_exact import write_csv, module
from scrape_clubs import BASE_URL, Fetcher, parse_club_rows

# Independently observed full-name / short-name pair from official team listing.
# Resolve to an existing directory ID by unique exact normalized full name.
OFFICIAL = {"TTASK": ("ANKARA TÜRK TELEKOM SPOR KULÜBÜ",
    "https://ikort.com.tr/takim-turnuvaya-katilanlar-listesi-ciftler/38995")}
def fold(s):
    return "".join(c for c in unicodedata.normalize("NFKD",norm(s)) if c.isascii() and c.isalnum())
def read(root,name,key):
    return json.loads((root/name).read_text(encoding="utf-8"))[key]
def split(pid):
    return int(hashlib.sha256(str(pid).encode()).hexdigest()[:8],16)%5==0

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=pathlib.Path,required=True)
    p.add_argument("--out",type=pathlib.Path,required=True)
    p.add_argument("--max-requests",type=int,default=100)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    entries=read(a.root,"club_abbrev_map.json","map")
    directory=read(a.root,"players.json","players")
    overrides=read(a.root,"player_club_overrides.json","overrides")
    con=sqlite3.connect(f"file:{a.root/'tennos.db'}?mode=ro",uri=True)
    con.row_factory=sqlite3.Row
    clubs={r["club_id"]:dict(r) for r in con.execute("SELECT club_id,name,city,abbrev FROM clubs")}
    names=C.defaultdict(set); folded_names=C.defaultdict(set)
    for cid,c in clubs.items():
        names[norm(c["name"])].add(cid);folded_names[fold(c["name"])].add(cid)
    old=C.defaultdict(set); statuses=C.defaultdict(set); spellings=C.defaultdict(set)
    for e in entries:
        k=norm(e["abbrev"]);spellings[k].add(e["abbrev"]);statuses[k].add(e.get("status"))
        if e.get("clubId") is not None:old[k].add(int(e["clubId"]))
        for m in e.get("matches") or []:
            if m.get("clubId") is not None:old[k].add(int(m["clubId"]))
    directory_by_id={int(r["playerId"]):r for r in directory if r.get("playerId")}
    def snapshot(pid,k):
        d=directory_by_id.get(pid,{})
        opts=names[norm(d.get("clubName"))]
        cid=next(iter(opts)) if len(opts)==1 else None
        if cid is not None and d.get("clubId") not in (None,cid):cid=None
        ov=overrides.get(str(pid),{})
        v=ov.get("clubId");v=int(v) if v is not None else None
        if norm(ov.get("abbrev"))!=k or v not in clubs:v=None
        if norm(d.get("clubName"))=="FERDI":return None,"independent_or_conflict"
        if cid is not None and v is not None and cid!=v:return None,"conflict"
        if cid is not None:return cid,"directory"
        if v is not None:return v,"cached_profile"
        return None,"unknown"
    mod=module({})
    counts=C.Counter(); records=C.defaultdict(C.Counter); all_tag_players=C.defaultdict(set)
    recent=C.defaultdict(C.Counter); daypairs=C.defaultdict(set)
    query="""SELECT m.match_date,mp.player_id,mp.club_abbrev
    FROM matches m JOIN match_players mp ON m.match_id=mp.match_id
    WHERE m.result_type IN ('completed','retirement') AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
    AND mp.player_id IN (m.winner_id,m.loser_id)"""
    rows=con.execute(query).fetchall()
    last=max(mod.day_ordinal(r["match_date"]) or 0 for r in rows)
    for r in rows:
        k=norm(r["club_abbrev"]);pid=r["player_id"]
        if r["club_abbrev"]:spellings[k].add(r["club_abbrev"])
        all_tag_players[k].add(pid);counts[k]+=1
        records[k][pid]+=1
        d=mod.day_ordinal(r["match_date"]) or 0
        if d>last-365:recent[k][pid]+=1
    target=[k for k in counts if k and k!="FERDI" and not old[k]]
    target.sort(key=lambda k:-counts[k])
    # Evidence from archived participant rows where same tournament explicitly links
    # the same player to a full name and the match tag. Do not read/export DOB.
    participant_support=C.defaultdict(set); participant_tours=C.defaultdict(set)
    archive_count=C.Counter()
    with tarfile.open(a.root/"outputs.tar.gz","r|gz") as tar:
        for m in tar:
            if not m.isfile() or "/tournament_details/" not in m.name or not m.name.endswith(".json"):continue
            archive_count["tournament_files"]+=1
            try:obj=json.load(tar.extractfile(m))
            except (ValueError,OSError):continue
            parts=obj.get("participants") or []
            if not parts:continue
            archive_count["files_with_participants"]+=1
            full=C.defaultdict(set)
            for v in parts:
                try:pid=int(v.get("playerId"))
                except (TypeError,ValueError):continue
                opts=names.get(norm(v.get("kulup")),set())
                if len(opts)==1:full[pid].update(opts)
            for day in obj.get("matchSchedule") or []:
                for match in day.get("matches") or []:
                    for pl in match.get("players") or []:
                        found=re.search(r"\(([^)]+)\)\s*$",str(pl.get("name") or ""))
                        if not found:continue
                        k=norm(found.group(1))
                        if k not in target:continue
                        try:pid=int(pl.get("playerId"))
                        except (TypeError,ValueError):continue
                        if len(full[pid])==1:
                            cid=next(iter(full[pid]))
                            participant_support[k,cid].add(pid);participant_tours[k,cid].add(m.name)
    # Repeat the public club directory queries with Turkish / punctuation variants.
    # Limit requests, sequential rate limit, stop on denial rather than evade it.
    cache=a.root/"alias_http_cache";fetcher=Fetcher(cache,1.5,.5,12,0,True)
    query_log=[]; web_ids=C.defaultdict(set); web_exact=C.defaultdict(set)
    req=0;failures=0;stop=False
    for k in target:
        variants=sorted(spellings[k])
        variants += [k,k.replace("I","İ"),fold(k)]
        variants=list(dict.fromkeys(v for v in variants if v))[:4]
        for v in variants:
            if stop or req>=a.max_requests:break
            req+=1
            url=BASE_URL+"/kulupler?"+urllib.parse.urlencode({"short_name":v})
            try:
                page=fetcher.get(url,cache/f"query_{req}.html")
                result={int(c["clubId"]) for c in parse_club_rows(page)}
                failures=0
                web_ids[k].update(result)
                if len(result)==1:web_exact[k].update(result)
                query_log.append({"abbrev":k,"query":v,"url":url,"status":"ok","result_count":len(result),"club_ids":"|".join(map(str,sorted(result)))})
            except Exception as e:
                failures+=1
                code=getattr(e,"code",None)
                query_log.append({"abbrev":k,"query":v,"url":url,"status":"http_error" if code else "network_error","result_count":0,"club_ids":"","http_code":code})
                if code in (401,403,429) or failures>=3:stop=True
        if stop or req>=a.max_requests:break
    # Orthographic similarity is a candidate, never standalone verification.
    folded_tags=C.defaultdict(set)
    for k,cs in old.items():
        if cs:folded_tags[fold(k)].update(cs)
    candidates=[]; report=[]; totals=C.Counter()
    for k in target:
        by_id=C.defaultdict(C.Counter)
        for pid,n in records[k].items():
            cid,source=snapshot(pid,k)
            if cid is None:continue
            v=by_id[cid];v["players"]+=1;v["sides"]+=n;v[source+"_players"]+=1
            v["heldout_players" if split(pid) else "discovery_players"]+=1
        official=set();official_url=""
        if k in OFFICIAL:
            fullname,official_url=OFFICIAL[k]
            opts=names[norm(fullname)] or folded_names[fold(fullname)]
            if len(opts)==1:official.update(opts)
        partids={cid for tag,cid in participant_support if tag==k}
        pool=set(by_id)|web_ids[k]|official|partids|folded_tags[fold(k)]
        # Keep verification separate from snapshot consistency. A query hit or
        # orthographic match alone does not establish unique alias identity.
        supported=set(official)|{c for c in partids if len(participant_support[k,c])>=2}
        supported|={c for c in web_exact[k] if by_id[c]["directory_players"]>=2}
        # If different query spellings suggest multiple IDs, preserve ambiguity.
        candidates_with_snapshot={cid for cid in pool if cid in clubs and by_id[cid]["players"]>0}
        discovery_total=sum(v["discovery_players"] for v in by_id.values())
        holdout_total=sum(v["heldout_players"] for v in by_id.values())
        possible=0;confirmed=0;cohort=0
        for cid in sorted(pool):
            v=by_id[cid];c=clubs.get(cid,{})
            dshare=v["discovery_players"]/discovery_total if discovery_total else 0
            hshare=v["heldout_players"]/holdout_total if holdout_total else 0
            strong_cohort=v["discovery_players"]>=5 and v["heldout_players"]>=2 and dshare>=.95 and hshare>=.90
            source_backed=cid in supported
            if source_backed:confirmed+=v["sides"]
            elif strong_cohort:cohort+=v["sides"]
            possible+=v["sides"]
            candidates.append({"abbrev":k,"club_id":cid,"club_name":c.get("name",""),"city":c.get("city",""),
                **v,"discovery_share":round(dshare,4),"heldout_share":round(hshare,4),
                "official_team_list":cid in official,"official_url":official_url if cid in official else "",
                "participant_players":len(participant_support[k,cid]),"participant_tournaments":len(participant_tours[k,cid]),
                "fresh_directory_search_hit":cid in web_ids[k],"fresh_single_result":cid in web_exact[k],
                "folded_existing_alias":cid in folded_tags[fold(k)],
                "classification":"source_backed_snapshot_candidate" if source_backed else "strong_cohort_candidate" if strong_cohort else "review_only"})
        totals["unmapped_sides"]+=counts[k]
        totals["snapshot_candidates"]+=possible
        totals["source_backed_snapshot_sides"]+=confirmed
        totals["strong_cohort_only_sides"]+=cohort
        totals["remaining_review_sides"]+=counts[k]-confirmed-cohort
        report.append({"abbrev":k,"sides":counts[k],"players":len(records[k]),
            "recent_sides":sum(recent[k].values()),"candidate_clubs":len(candidates_with_snapshot),
            "snapshot_candidate_sides":possible,"source_backed_snapshot_sides":confirmed,
            "strong_cohort_only_sides":cohort,"remaining_review_sides":counts[k]-confirmed-cohort})
    write_csv(a.out/"alias_summary_by_tag.csv",report)
    write_csv(a.out/"alias_candidate_evidence.csv",candidates)
    write_csv(a.out/"alias_live_query_results.csv",query_log or [{"status":"no_requests"}])
    summary={"unmapped_tags":len(target),"rated_sides":len(rows),"counts":dict(totals),
             "archive_participant_coverage":dict(archive_count),"public_requests":req,
             "public_queries_ok":sum(x["status"]=="ok" for x in query_log),
             "public_query_stop_on_errors":stop,
             "cohort_rule":"Distinct players, deterministic discovery/holdout split; >=5 discovery and >=2 holdout, >=95% and >=90% shares respectively.",
             "limitations":["Cohort agreement is not independent membership truth; directory and profiles can be contemporaneous or stale.",
              "A source-backed alias is a candidate for snapshot resolution only, not an instruction to backfill past matches.",
              "No production mapping or historical assignments changed. Missing/ambiguous cases remain unresolved.",
              "Fresh search may return substring matches; require snapshot corroboration for singleton search evidence.",
              "Archive participant lists may themselves contain retrospectively updated clubs.",
              "No player identifiers, names or birth dates are exported."]}
    (a.out/"alias_audit_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    print("Alias evidence audit complete; aggregate candidates only.",flush=True)
if __name__=="__main__":main()
