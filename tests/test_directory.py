"""Runner-local validation and recovery. No network or real directory files."""
from datetime import date
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from _util import ROOT
import build_db
import refresh_current
import refresh_directory as rd


class Directory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name)/"old"
        self.stage = self.source.parent/"new"
        self.source.mkdir()
        self.stage.mkdir()
        self.old = {
            "players.json":dict(total=1,players=[dict(playerId=1,name="A",birthYear=2012,clubId=1)]),
            "clubs.json":dict(clubs=[dict(clubId=1,name="İzmir"),dict(clubId=2,name="Other",source="profile")]),
            "club_abbrev_map.json":dict(total=1,map=[dict(abbrev="IZ",status="unique",clubId=1,matches=[dict(clubId=1)])],
                                       stats={"unique":1})}
        for name,data in self.old.items():
            rd.atomic_write_json(self.source/name,data)
        db = sqlite3.connect(self.source/"tennos.db")
        db.executescript("""
          CREATE TABLE players(player_id INTEGER PRIMARY KEY,name,birth_year,gender,club_id,club_name,city,profile_url);
          CREATE TABLE clubs(club_id INTEGER PRIMARY KEY,name,city,address,email,phone,web,contact,source,abbrev);
          CREATE TABLE match_players(club_abbrev,club_id);
          INSERT INTO match_players VALUES ('IZ',1),('FERDI',NULL);
          CREATE TABLE matches(match_id);
          CREATE TABLE tournaments(tournament_id);
          CREATE TABLE klasman_puan(puan);
          INSERT INTO klasman_puan VALUES(77);
        """)
        db.close()

    def collect(self):
        club = '<tr><td><a href="kulup-detay/1">İzmir</a></td></tr><input name="short_name">'
        def player(i,tag):
            return (f'<tr><th class="d-none"><a href="oyuncu-profil/{i}">Test</a></th>'
                    f'<td>2012</td><td>Erkek</td><td>{tag}</td><td>İzmir</td></tr>')
        client = Mock()
        client.get.side_effect=[club,player(1,"IZMIR")+player(2,"FERDİ"),club]
        data = rd.collect(self.source,client,[2012],True)
        self.assertEqual(client.get.call_count,3)
        for f,obj in data.items():
            rd.atomic_write_json(self.stage/f,obj)
        return data

    def test_historical_links(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE match_players(match_id,player_id,club_abbrev,club_id);
            INSERT INTO match_players VALUES ('x',1,'IZ',1),('y',2,'IZ',NULL);
        """)
        cur = db.cursor()
        self.assertTrue(build_db.remember_affiliations(cur))
        db.execute("UPDATE match_players SET club_id=2")
        db.execute("INSERT INTO match_players VALUES ('z',3,'IZ',2)")
        build_db.restore_affiliations(cur)
        self.assertEqual(list(db.execute("SELECT club_id FROM match_players ORDER BY player_id")),
                         [(1,), (None,), (2,)])
        overrides = {"1":{"clubId":3}}
        self.assertIsNone(build_db.resolve_club(1,"FERDİ",overrides,{}))
        self.assertEqual(build_db.resolve_club(1,"IZ",overrides,{"IZ":2}),3)

    def test_dynamic(self):
        self.assertEqual(rd.cohorts(date(2027,1,1),True),list(range(2012,2021)))
        self.assertEqual(rd.cohorts(date(2027,1,1),False)[-1],2020)
        self.assertEqual(len({rd.cohorts(date(2027,1,i),False)[0] for i in range(1,9)}),8)

    def test_merge_preserves_independent_and_nonpublic(self):
        data=self.collect()
        self.assertEqual([p["clubId"] for p in data["players.json"]["players"]],[1,None])
        self.assertEqual(len(data["clubs.json"]["clubs"]),2)
        rd.stage_db(self.source,self.stage)
        c=sqlite3.connect(self.stage/"tennos.db")
        self.assertEqual(c.execute("SELECT count(*) FROM players").fetchone()[0],2)
        self.assertEqual(c.execute("SELECT puan FROM klasman_puan").fetchone()[0],77)
        self.assertEqual(c.execute("SELECT abbrev FROM clubs WHERE club_id=1").fetchone()[0],"IZ")
        c.close()
        overrides = self.source/"player_club_overrides.json"
        overrides.write_text("original")
        rd.install(self.source,self.stage)
        self.assertEqual(overrides.read_text(),"original")

    def test_reject_and_restore(self):
        data=self.collect()
        data["clubs.json"]["clubs"].pop()
        with self.assertRaises(rd.Invalid):
            rd.validate(self.source,data)
        original = Path.replace
        def fail(path,target):
            if path.name == "new-players.json":
                raise OSError("simulated full volume")
            return original(path,target)
        with patch.object(Path,"replace",fail),self.assertRaises(OSError):
            rd.install(self.source,self.stage)
        self.assertEqual({f:rd.read(self.source/f) for f in rd.FILES},self.old)

    def test_page_loop_and_deadline(self):
        client=Mock()
        client.get.return_value='<a href="?page=2">next</a>'
        with self.assertRaises(rd.Invalid):
            list(rd.pages(client,"oyuncular",lambda h:[{"playerId":1}]))
        with patch.object(rd,"urlopen") as remote,self.assertRaises(rd.Invalid):
            rd.Client(self.stage,1).get("oyuncular")
        remote.assert_not_called()

    def test_quiet_day(self):
        with (patch.object(sys,"argv",["refresh_current","--dry-run"]),
              patch.object(refresh_current,"fetch_html",return_value=""),
              patch.object(refresh_current,"parse_tournaments_html",return_value=[{"turnuvaId":1,"tab":"gecmis"}]),
              patch.object(refresh_current,"load_existing",return_value={}),
              patch.object(refresh_current,"get_db_guncel_ids",return_value=set()),
              patch.object(refresh_current,"run",return_value=True) as run):
            self.assertEqual(refresh_current.main(),0)
            calls=[Path(c.args[0][1]).name for c in run.call_args_list]
            self.assertNotIn("scrape_tournament_details.py",calls)
            self.assertIn("build_ratings.py",calls)
            self.assertIn("build_web_db.py",calls)

    def test_schedule_guards(self):
        workflow=(ROOT/".github/workflows/daily-refresh.yml").read_text()
        self.assertLess(workflow.index("id: baseline"),workflow.index("id: directory"))
        self.assertLess(workflow.index("id: directory"),workflow.index("name: Refresh data"))
        for value in ("-u +%u","timeout-minutes: 60","2250","--full","--install","$RUNNER_TEMP"):
            self.assertIn(value,workflow)
