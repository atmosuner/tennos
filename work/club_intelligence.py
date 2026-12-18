"""Frozen, descriptive competition metrics. Inputs are private, outputs aggregate."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
import math
import random
from statistics import fmean, median
import unicodedata

import build_ratings as br
import player_experience as px

PRIMARY = "learned_weighted"
MODES = ("equal365", "equal180", "equal90", "rd_weighted", PRIMARY, "decay_weighted")
SEGMENTS = ("7-8", "9-10", "11-12", "13-14", "Erkek", "Kadın", "5-19", "20+")
HORIZONS = (30, 90, 180, 365)
EVIDENCE = (.3823786879181222, 1.1800717636077804)
SEED = 20261217
PRIOR = 20


@dataclass
class Record:
    history: list = field(default_factory=list)
    rated: int = 0
    last: int = 0
    gender: str | None = None
    rating: float | None = None
    rd: float | None = None

    def observe(self, opponent, day, gender, completed, rating, rd):
        self.rated += 1
        self.last, self.gender, self.rating, self.rd = day, gender, rating, rd
        if completed:
            self.history.append((day, opponent))


def activity(record, day):
    hist = [(d, o) for d, o in record.history if d <= day]
    dates = [d for d, o in hist]
    n = len(dates)
    counts = {f"m{h}": n-bisect_right(dates, day-h) for h in HORIZONS}
    prior = counts["m180"]-counts["m90"]
    trend = math.log((counts["m90"]+1)/(prior+1))
    label = ("insufficient" if not counts["m180"] or day-dates[0] < 90 else
             "increasing" if trend > math.log(2) else "declining" if trend < -math.log(2) else "stable")
    opp = defaultdict(float)
    for d, o in hist:
        if day-d <= 1095:
            opp[o] += 2**(-(day-d)/180)
    mass = sum(opp.values())
    diagnostics = dict(decay=mass, capped=sum(min(2., w) for w in opp.values()),
                       diversity=mass**2/sum(w*w for w in opp.values()) if mass else 0.)
    last = dates[-1] if dates else None
    key, tr = px.level(n)
    public = dict(**counts, completed=n, rated=record.rated, prior90=prior,
                  prior180=counts["m365"]-counts["m180"], trend=trend, trendLabel=label,
                  experience=dict(key=key, label=tr, version="pxp-1"),
                  lastCompleted=date.fromordinal(last).isoformat() if last else None,
                  lastRated=date.fromordinal(record.last).isoformat() if record.last else None,
                  daysCompleted=day-last if last else None, daysRated=day-record.last if record.last else None)
    return public, diagnostics


def norm(text):
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).upper().replace("İ", "I").split())


def affiliations(directory, clubs):
    names = defaultdict(set)
    for cid, (name, _) in clubs.items():
        if norm(name):
            names[norm(name)].add(cid)
    out = {}
    for row in directory:
        if row.get("playerId") is None:
            continue
        pid = int(row["playerId"])
        tag = norm(row.get("clubName"))
        options = names[tag]
        cid = next(iter(options)) if len(options) == 1 else None
        if row.get("directoryMissing"):
            value = (None, "stale")
        elif tag == "FERDI":
            value = (None, "independent")
        elif cid is None:
            value = (None, "ambiguous" if options else "unknown")
        elif row.get("clubId") not in (None, cid):
            value = (None, "conflict")
        else:
            value = (cid, "directory")
        out[pid] = value if out.get(pid, value) == value else (None, "conflict")
    return out


def tag_evidence(entries, clubs, rows, day):
    ids, statuses = defaultdict(set), defaultdict(set)
    for entry in entries:
        k = norm(entry["abbrev"])
        statuses[k].add(entry.get("status"))
        for item in [entry, *(entry.get("matches") or [])]:
            if item.get("clubId") is not None:
                ids[k].add(int(item["clubId"]))
    unique = {k: next(iter(v)) for k,v in ids.items()
              if len(v) == 1 and statuses[k] == {"unique"} and next(iter(v)) in clubs}
    unique["FERDI"] = -1
    latest = {}
    for pid, md, raw in rows:
        d = br.day_ordinal(md)
        if not d or d > day:
            continue
        if pid not in latest or latest[pid][0] < d:
            latest[pid] = d, {norm(raw)}
        elif latest[pid][0] == d:
            latest[pid][1].add(norm(raw))
    return {pid: unique[tag] for pid, (_, tags) in latest.items()
            if len(tags) == 1 and (tag := next(iter(tags))) in unique}


def quantile(values, p):
    v = sorted(values)
    if not v:
        return None
    x = (len(v)-1)*p
    i = int(x)
    return v[i]+(v[math.ceil(x)]-v[i])*(x-i)


def variance(rd):
    if rd is None or not math.isfinite(rd) or rd <= 0:
        return None
    a, b = EVIDENCE
    return math.exp(max(-2.3, min(2.3, a+b*math.log(max(rd,1)/75))))


def clip(x):
    return min(1., max(.25, x))


def percentiles(pool):
    groups = defaultdict(list)
    for pid, row in pool.items():
        groups[row["gender"]].append((row["anchorAge"], pid, row["rating"]))
    result = {}
    for group in groups.values():
        group.sort()
        ages = [a for a,p,r in group]
        for age, pid, r in group:
            for span in (.5, 1.):
                left, right = bisect_left(ages, age-span), bisect_right(ages, age+span)
                n = right-left-1
                if n >= 50:
                    peers = sorted(v for _,p,v in group[left:right] if p != pid)
                    result[pid] = 50*(bisect_left(peers, r)+bisect_right(peers, r))/n
                    break
    return result


def population(records, years, day):
    players, activities, eligible = {}, {}, {}
    for pid, rec in records.items():
        a, diagnostic = activity(rec, day)
        activities[pid] = a
        year = years.get(pid)
        if not year or rec.gender not in ("Erkek", "Kadın") or not rec.last:
            continue
        age, now = br.age_at(year, rec.last), br.age_at(year, day)
        if not (7 <= age < 15 and 7 <= now < 15):
            continue
        rd = (min(br.COMBINED.start_rd, math.sqrt(rec.rd**2 + br.RD_GROWTH**2*(day-rec.last)))
              if variance(rec.rd) is not None else None)
        row = dict(**a, **diagnostic, gender=rec.gender, anchorAge=age, age=now,
                   rd=rd, rating=rec.rating, variance=variance(rd))
        players[pid] = row
        if a["m365"] and a["completed"] >= 5:
            eligible[pid] = row
    scores = percentiles(eligible)
    variances = [eligible[p]["variance"] for p in scores]
    benchmark = None if None in variances else quantile(variances, .2)
    for pid, pct in scores.items():
        row = players[pid]
        row.update(pct=pct, weight=clip(benchmark/row["variance"]) if benchmark else None)
    info = dict(peerCount=len(scores), peerMean=fmean(scores.values()) if scores else None,
                benchmark=benchmark, method="club-evidence-rd-1", eligible=len(eligible),
                missingPeer=len(eligible)-len(scores), observed=len(players))
    return activities, players, info


def interval(z, w, seed):
    rng = random.Random(seed)
    sample = list(zip(z, w))
    means = []
    for _ in range(1500):
        rows = rng.choices(sample, k=len(z))
        means.append(sum(x*v for x,v in rows)/sum(v for _,v in rows))
    return [quantile(means, .025), quantile(means, .975)]


def grade(n, ess, coverage, width, spread, factor=1.):
    for label, limits in (("high", (25,20,.8,20,5)), ("moderate", (15,12,.65,30,10)),
                          ("limited", (10,8,.5,math.inf,math.inf))):
        if (n >= limits[0] and ess >= limits[1] and coverage >= limits[2]
                and width*factor <= limits[3] and spread*factor <= limits[4]):
            return label
    return "insufficient"


def weight(p, mode):
    if mode == PRIMARY:
        return p["weight"]
    if mode == "rd_weighted":
        return clip((50/p["rd"])**2) if p["rd"] else None
    if mode == "decay_weighted":
        return clip(p["decay"]/8)
    return 1.


def summarize(ps, mu, mode, seed=None):
    n = len(ps)
    if n < 5:
        return {"status":"suppressed", "n":None}
    z = [p["pct"] for p in ps]
    w = [weight(p, mode) for p in ps]
    raw = fmean(z)
    if None in w:
        return dict(status="missingRD", n=n, rawMean=raw, weightedMean=None, weightedShrunk=None)
    mass = sum(w)
    value = sum(a*b for a,b in zip(z,w))
    out = dict(status="available", n=n, evidenceMass=mass, effectiveN=mass**2/sum(v*v for v in w),
               rawMean=raw, rawShrunk=(sum(z)+PRIOR*mu)/(n+PRIOR), weightedMean=value/mass,
               weightedShrunk=(value+PRIOR*mu)/(mass+PRIOR), rank=None)
    if seed is not None:
        out["interval"] = interval(z,w,seed)
    for key, threshold in (("strong",75), ("elite",90)):
        values = [v for a,v in zip(z,w) if a >= threshold]
        k = len(values)
        out[key] = (dict(status="available", count=k, mass=sum(values), ratio=k/n, weightedRatio=sum(values)/mass)
                    if min(k,n-k) >= 5 else hidden_depth())
    if out["elite"]["count"] and (not out["strong"]["count"] or
                                  out["strong"]["count"]-out["elite"]["count"] < 5):
        out["elite"] = hidden_depth()
    return out


def hidden_depth():
    return dict(status="suppressed", count=None, mass=None, ratio=None, weightedRatio=None)


def confidence(cid, ps, active, modes, tags):
    main = modes[PRIMARY]
    n = len(ps)
    ess, cov = main["effectiveN"], n/active
    low, high = main["interval"]
    means = [modes[m]["weightedMean"] for m in MODES if m not in ("equal90","equal180")]
    spread = max(means)-min(means)
    recent = [abs(modes[m]["weightedMean"]-main["weightedMean"]) for m in ("equal90","equal180")
              if modes[m]["status"] == "available"]
    args = (n, ess, cov, high-low, spread)
    g = grade(*args)
    limits = {"moderate":(25,20,.8,20,5), "limited":(15,12,.65,30,10),
              "insufficient":(10,8,.5,math.inf,math.inf)}
    reasons = []
    if g in limits:
        for i,key in enumerate(("sample","effectiveN","coverage","width","spread")):
            if (args[i] < limits[g][i] if i < 3 else args[i] > limits[g][i]):
                reasons.append(key)
    comparable = len(tags)
    agree = tags.count(cid)
    return dict(grade=g, stricter=grade(*args,1.25), looser=grade(*args,.8), reasons=reasons,
                width=high-low, spread=spread, recentShift=max(recent) if recent else None,
                meanWeight=main["evidenceMass"]/n, medianRD=median(p["rd"] for p in ps),
                comparable=comparable if comparable >= 5 and safe_gap(n,comparable) else None,
                agreement=agree/comparable if comparable >= 10 and safe_gap(n,comparable)
                and safe_gap(comparable,agree) and agree >= 5 else None)


def safe_gap(a, b):
    return a == b or abs(a-b) >= 5


def potential(ps):
    counts, masses = [], []
    for p in ps:
        peers = [q["weight"] for q in ps if q is not p and q["gender"] == p["gender"]
                 and abs(q["age"]-p["age"]) <= 1 and q["pct"] >= 75]
        counts.append(len(peers))
        masses.append(sum(peers))
    return dict(median=median(counts), mass=median(masses))


def segment_groups(ps):
    for dimension, key in (("gender",lambda p:p["gender"]),
                           ("age",lambda p:SEGMENTS[int((p["age"]-7)//2)]),
                           ("experience",lambda p:"20+" if p["completed"] >= 20 else "5-19")):
        groups = defaultdict(list)
        for p in ps:
            groups[key(p)].append(p)
        # Withhold a partition together so one missing cell cannot be subtracted.
        if min(map(len, groups.values())) >= 5:
            for label, group in groups.items():
                yield dimension, label, group


def club_rows(players, roster, tags, mu, audit=None):
    grouped = defaultdict(list)
    for pid, (cid, status) in roster.items():
        if cid and pid in players:
            grouped[cid].append(pid)
    clubs = {}
    for cid, ids in grouped.items():
        scored = [i for i in ids if "pct" in players[i]]
        if len(scored) < 5:
            continue
        ps = [players[i] for i in scored]
        n = len(ps)
        modes, segments = {}, {}
        visible = {n}
        for mode in MODES:
            key = {"equal90":"m90", "equal180":"m180"}.get(mode, "m365")
            group = [p for p in ps if p[key]]
            safe = all(safe_gap(len(group), v) for v in visible)
            row = summarize(group, mu, mode, SEED+cid if mode == PRIMARY else None)
            if audit is not None and row["status"] == "available":
                audit[cid,mode] = row
            if not safe:
                row = {"status":"suppressed", "n":None}
            if row["status"] == "available":
                visible.add(row["n"])
                if len(group) != n:
                    row["strong"] = hidden_depth()
                    row["elite"] = hidden_depth()
            modes[mode] = row
        main = modes[PRIMARY]
        if main["status"] != "available":
            continue
        active = sum(players[i]["m365"] > 0 for i in ids)
        conf = confidence(cid, ps, active, modes, [tags[i] for i in scored if i in tags])
        conf["recent90Fraction"] = (modes["equal90"]["n"]/n if modes["equal90"]["n"] else None)
        counts = {}
        for label, k in [
                (f"active{h}",sum(players[i][f"m{h}"] > 0 for i in ids)) for h in reversed(HORIZONS)]+[("observed",len(ids))]:
            counts[label] = k if k >= 5 and all(safe_gap(k,v) for v in visible) else None
            if counts[label] is not None:
                visible.add(k)
        counts.update(coverage=n/active if counts["active365"] else None,
                      status="partial" if None in counts.values() else "available")
        main.update(confidence=conf, roster=counts,
                    potential=potential(ps) if main["strong"]["count"] else None)
        for dim, label, group in segment_groups(ps):
            row = summarize(group, mu, PRIMARY, SEED+cid+len(group))
            row["dimension"] = dim
            segments[label] = row
        # Protect depth complements even when a whole segment is publishable.
        for key in ("strong","elite"):
            for dim in ("age","gender","experience"):
                partition = [r for r in segments.values() if r["dimension"] == dim]
                if not main[key]["count"] or any(not r[key]["count"] for r in partition):
                    for row in partition:
                        row[key] = hidden_depth()
        clubs[cid] = modes, segments
    for mode in MODES:
        ranked = [c for c,(m,_) in clubs.items() if (m[mode]["n"] or 0) >= 10]
        ranked.sort(key=lambda c:(-clubs[c][0][mode]["weightedShrunk"], c))
        for rank,cid in enumerate(ranked,1):
            clubs[cid][0][mode]["rank"] = rank
    return clubs


def aggregate(conn, records, day, directory, mapping):
    """Build the public club view using exactly the ratings from this replay."""
    clubs = {cid: (name, city) for cid, name, city in conn.execute("SELECT club_id,name,city FROM clubs")}
    years = dict(conn.execute("SELECT player_id,birth_year FROM players"))
    roster = affiliations(directory, clubs)
    rows = conn.execute("""SELECT mp.player_id,m.match_date,mp.club_abbrev FROM matches m
        JOIN match_players mp ON mp.match_id=m.match_id WHERE m.result_type IN ('completed','retirement')
        AND coalesce(m.is_double,0)=0 AND mp.player_id IN (m.winner_id,m.loser_id)
        AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL""")
    tags = tag_evidence(mapping, clubs, rows, day)
    _, players, ref = population(records, years, day)
    groups = club_rows(players, roster, tags, ref["peerMean"])
    # Only already-suppressed club aggregates leave this calculation.
    return dict(version="club-strength-1", ratingModelVersion=br.COMBINED.version,
                asOf=date.fromordinal(day).isoformat(), peerCount=ref["peerCount"],
                clubs=[dict(clubId=cid, name=clubs[cid][0], city=clubs[cid][1],
                            modes=modes, segments=segments)
                       for cid, (modes, segments) in sorted(groups.items())])


def persist(conn, records, day, source):
    import json
    directory = json.loads((source / "players.json").read_bytes())["players"]
    mapping = json.loads((source / "club_abbrev_map.json").read_bytes())["map"]
    data = aggregate(conn, records, day, directory, mapping)
    if not data["clubs"]:
        raise ValueError("no eligible clubs in the directory")
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    conn.execute("CREATE TABLE club_strength(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
    conn.execute("INSERT INTO club_strength VALUES(1,?)", (payload,))
    print(f"club strength: {len(data['clubs'])} clubs, {data['peerCount']} peers")
