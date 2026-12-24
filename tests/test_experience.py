"""Cohort boundaries use real admissions/hand-offs and UTC timestamps."""
import unittest
from unittest.mock import patch
from server import experience
from tests import test_original as fixture


class ExperienceTests(unittest.TestCase):
    setUp = fixture.OriginalTests.setUp
    tearDown = fixture.OriginalTests.tearDown

    def test_distinct_visits_and_mature_denominators(self):
        user=self.c.req("/api/bootstrap")[1]["user"]["id"]
        sample=dict(visitor="a"*32, lane="discover")
        with patch.object(experience,"now",return_value="2026-01-01T12:00:00+00:00"):
            for event in ("visit","try","try","own"):
                experience.record(None,dict(sample,event=event))
            experience.record(user,dict(sample,event="visit"))
        with patch.object(experience,"now",return_value="2026-01-08T12:00:00+00:00"):
            experience.record(user,dict(sample,event="visit",lane="remakes"))
            with fixture.D.db() as c:
                experience.admitted(c,user,"original",{"brief":{"platform":"xhs"}})
                bounds=("2026-01-01","2026-01-10")
                early=experience.report(c,bounds,"2026-01-08T11:59:59+00:00")["visits"]
                self.assertTrue(all(r["mature"]==0 for r in early))
                guest,member,video=experience.report(c,bounds,experience.now())["visits"]
                self.assertEqual((guest["visits"],guest["trials"],guest["starts"],guest["converted"]),(1,1,1,1))
                self.assertEqual((member["mature"],member["converted"]),(1,1))
                self.assertEqual((video["mature"],video["converted"]),(0,0))

    def test_reuse_excludes_demo_unrelated_and_late_tasks(self):
        user=self.c.req("/api/bootstrap")[1]["user"]["id"]
        with fixture.D.db() as c:
            def task(ident, date, assets, mode="live"):
                payload=fixture.D.dumps(dict(assets=assets,execution_mode=mode))
                c.execute("INSERT INTO tasks VALUES (?,?,?,'original','PENDING',?,NULL,NULL,1,NULL,NULL,?,?)",
                          (ident,user,self.p,payload,date,date))
            def reuse():
                rows=experience.report(c,("2026-01-01","2026-02-01"),"2026-02-01")["reuse"]
                self.assertEqual(rows[0]["mature"],1)
                return rows[0]["reused"]
            task("origin","2026-01-01",["cafe"])
            c.execute("INSERT INTO handoffs VALUES(?,?,'a',0,'','discover','origin','2026-01-02',1)",(user,self.p))
            task("unrelated","2026-01-03",["other"])
            task("sample","2026-01-04",["cafe"],"demo")
            task("late","2026-01-10",["cafe"])
            self.assertEqual(reuse(),0)
            task("second","2026-01-05",["other","cafe"])
            self.assertEqual(reuse(),1)
