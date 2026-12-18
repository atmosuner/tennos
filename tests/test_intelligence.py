import math
import unittest
from datetime import date
from _util import WORK
import club_intelligence as ci


def sample(n, pct=90, weight=.5):
    return [dict(pct=pct, weight=weight, rd=75, decay=6, gender="Kadın", age=12,
                 m30=0, m90=0, m180=1, m365=1, completed=20) for _ in range(n)]


class Activity(unittest.TestCase):
    def test_boundaries_and_opponents(self):
        d = 700000
        hist = [(d-i, i%2) for i in (1096,365,180,90,30,0)]
        a, diag = ci.activity(ci.Record(hist,7,d), d)
        self.assertEqual([a[f"m{x}"] for x in ci.HORIZONS], [1,2,3,4])
        self.assertEqual((a["prior90"],a["prior180"],a["completed"],a["rated"]), (1,1,6,7))
        self.assertAlmostEqual(a["trend"], math.log(1.5))
        self.assertLess(diag["capped"],diag["decay"])
        self.assertLess(diag["diversity"],2)

    def test_retired_only(self):
        a, _ = ci.activity(ci.Record([],1,700000),700001)
        self.assertEqual(a["trendLabel"],"insufficient")
        self.assertIsNone(a["lastCompleted"])
        self.assertEqual(a["daysRated"],1)

    def test_identity(self):
        names = {1:(" İZMİT  K ", ""),2:("Duplicate",""),3:("DUPLICATE","")}
        rows = [dict(playerId=i,clubName=name,clubId=cid) for i,(name,cid) in enumerate(
            [("izmit k",1),("İzmit K",2),("FERDİ",None),("duplicate",None),("x",1)])]
        self.assertEqual(list(ci.affiliations(rows,names).values()),
                         [(1,"directory"),(None,"conflict"),(None,"independent"),(None,"ambiguous"),(None,"unknown")])
        tags = [dict(abbrev="A",status="unique",clubId=1),dict(abbrev="B",status="ambiguous",clubId=1)]
        data = [(p,"01.01.2026",v) for p,v in [(1,"A"),(2,"A"),(2,"B"),(3,"B"),(4,"FERDİ")]]
        self.assertEqual(ci.tag_evidence(tags,names,data,date(2026,1,1).toordinal()),{1:1,4:-1})


class Club(unittest.TestCase):
    def test_ties_self_and_expansion(self):
        pool = {i:dict(anchorAge=10.5,gender="Erkek",rating=1500) for i in range(50)}
        pool[0]["anchorAge"] = 10
        self.assertFalse(ci.percentiles(pool))
        pool[50] = dict(anchorAge=11,gender="Erkek",rating=1490)
        self.assertEqual(ci.percentiles(pool)[0],51)
        pool[51] = dict(anchorAge=10.5,gender="Erkek",rating=1500)
        self.assertEqual(ci.percentiles(pool)[0],50)
        pool[51]["anchorAge"] = 11.001
        pool[50]["gender"] = "Kadın"
        self.assertNotIn(0, ci.percentiles(pool))

    def test_fixed_reference(self):
        day = date(2026,12,12).toordinal()
        records = {i:ci.Record([(day,0)]*5,5,day,"Kadın",1500+i,50 if i < 26 else 115) for i in range(52)}
        records[52] = ci.Record([(day-365,0)]*20,20,day-365,"Kadın",1800,50)
        records[53] = ci.Record([(day,0)]*5,5,day,"Kadın",1700,50)
        a, players, ref = ci.population(records,dict.fromkeys(range(53),2015),day)
        self.assertEqual(ref["peerCount"],52)
        self.assertEqual(ref["peerMean"],50)
        self.assertNotIn(53,players)
        self.assertNotIn("pct",players[52])
        self.assertEqual(players[0]["weight"],1)
        self.assertLess(players[51]["weight"],1)
        self.assertNotIn("weight",a[0])
        self.assertEqual(ci.quantile([1,3],.2),1.4)
        self.assertIsNone(ci.variance(None))
        self.assertEqual(ci.clip(.01),.25)

    def test_mass_and_interval(self):
        ps = sample(10,80)+sample(10,40)
        r = ci.summarize(ps,50,ci.PRIMARY,123)
        self.assertEqual(r["rawMean"],60)
        self.assertEqual(r["effectiveN"],20)
        self.assertEqual(r["evidenceMass"],10)
        self.assertAlmostEqual(r["weightedShrunk"],1600/30)
        self.assertEqual(r["strong"]["ratio"],.5)
        self.assertIsNone(r["elite"]["count"])
        self.assertEqual(r,ci.summarize(ps,50,ci.PRIMARY,123))

    def test_grades(self):
        for args, label in [((25,20,.8,20,5),"high"),((15,12,.65,30,10),"moderate"),
                            ((10,8,.5,50,15),"limited"),((10,7.9,1,0,0),"insufficient")]:
            self.assertEqual(ci.grade(*args),label)
        self.assertEqual(ci.grade(25,20,.8,20,5,1.25),"moderate")
        self.assertEqual(ci.grade(25,20,.8,25,6,.8),"high")

    def test_complements_and_ranks(self):
        ps = sample(20,80,1)+sample(20,80,1)+sample(20,20,1)
        ps[0].update(gender="Erkek",pct=95)
        ps[1]["pct"] = 65
        ps[20]["m180"] = 0
        ids = {i:(1+i//20,"directory") for i in range(60)}
        groups = ci.club_rows(dict(enumerate(ps)),ids,{},50)
        a,sg = groups[1]
        self.assertNotIn("Kadın",sg)
        self.assertIsNone(a[ci.PRIMARY]["strong"]["count"])
        self.assertIsNone(groups[2][0]["equal180"]["n"])
        self.assertEqual(groups[2][0][ci.PRIMARY]["confidence"]["grade"],
                         groups[3][0][ci.PRIMARY]["confidence"]["grade"])
        self.assertEqual([groups[i][0][ci.PRIMARY]["rank"] for i in (1,2,3)],[1,2,3])
        self.assertIsNone(ci.summarize(ps[:4],50,ci.PRIMARY)["n"])
