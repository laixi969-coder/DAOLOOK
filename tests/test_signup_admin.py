"""后台：注册白名单、新用户赠送积分、积分发放与扣减。"""

import importlib, json, os, tempfile, threading, unittest
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

D = importlib.import_module("server.db")
from server import app, jobs
from tests.test_app import Client

PASSWORD = "signup-test-password"


class SignupAdminTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = D.DB_PATH
        D.DB_PATH = str(Path(self.temp.name) / "db.sqlite")
        D.init()
        app.RATE.clear()
        self.env = patch.dict(os.environ, {"DAOLOOK_ADMIN_EMAIL": "boss@test.local"})
        self.env.start()
        self.queue = patch.object(jobs.Q, "put")
        self.queue.start()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        app.new_user("boss@test.local", PASSWORD, "admin")
        self.admin = Client(self.base)
        status, _ = self.admin.req(
            "/api/auth/login", "POST", {"email": "boss@test.local", "password": PASSWORD}
        )
        self.assertEqual(status, 200)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.queue.stop()
        self.env.stop()
        D.DB_PATH = self.original
        self.temp.cleanup()

    def register(self, email):
        app.RATE.clear()
        c = Client(self.base)
        status, body = c.req("/api/auth/register", "POST", {"email": email, "password": PASSWORD})
        return status, body, c

    def config(self, signup):
        return self.admin.req("/api/admin/config", "POST", {"signup": signup})

    def user(self, email):
        users = self.admin.req("/api/admin")[1]["users"]
        return next(u for u in users if u["email"] == email)

    def test_concurrent_skill_drafts_get_distinct_versions(self):
        name = "asset_facts"
        with D.db() as c:
            latest = c.execute("SELECT max(version) FROM skill_versions WHERE name=?", (name,)).fetchone()[0]
        def save(index):
            return self.admin.req("/api/admin/skills", "POST", {"name": name, "prompt": f"资料要点 {index}"})[0]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(save, range(4))), [200] * 4)
        with D.db() as c:
            versions = [row[0] for row in c.execute(
                "SELECT version FROM skill_versions WHERE name=? AND status='Draft' ORDER BY version", (name,))]
        self.assertEqual(versions, list(range(latest + 1, latest + 5)))

    def test_late_skill_test_preserves_publication_and_rollback(self):
        name, prompt = "asset_facts", "整理资料中的可核对要点"
        self.assertEqual(self.admin.req("/api/admin/skills", "POST", {"name": name, "prompt": prompt})[0], 200)
        with D.db() as c:
            versions = dict(c.execute("SELECT status,id FROM skill_versions WHERE name=? AND status IN ('Draft','Published')", (name,)))
        draft, previous = versions["Draft"], versions["Published"]
        def transition(ident, status, sample="新的资料样本内容"):
            return self.admin.req("/api/admin/skills/state", "POST", {"id": ident, "status": status, "sample": sample})[0]

        entered, release = threading.Event(), threading.Event()
        extract = app.adapters.extract_facts
        def check(asset, version, demo):
            self.assertEqual((version, demo), (prompt, True))
            if asset["content"] == "首份资料样本内容":
                entered.set()
                self.assertTrue(release.wait(10))
            return extract(asset, version, demo)

        with patch.object(app.adapters, "extract_facts", side_effect=check), ThreadPoolExecutor(max_workers=1) as pool:
            slow = pool.submit(transition, draft, "Test", "首份资料样本内容")
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(transition(draft, "Test"), 200)
                self.assertEqual(transition(draft, "Published"), 200)
            finally:
                release.set()
            self.assertEqual(slow.result(), 409)
        self.assertEqual(transition(draft, "Test"), 409)
        with D.db() as c:
            published = [r[0] for r in c.execute("SELECT id FROM skill_versions WHERE name=? AND status='Published'", (name,))]
        self.assertEqual(published, [draft])
        self.assertEqual(transition(previous, "Published"), 200)
        with D.db() as c:
            self.assertEqual(dict(c.execute("SELECT id,status FROM skill_versions WHERE id IN (?,?)", (draft, previous))),
                             {draft: "Archived", previous: "Published"})

    def test_douyin_skill_test_uses_its_platform_in_demo(self):
        self.admin.req("/api/admin/skills", "POST", {"name": "douyin_analysis", "prompt": "测试分镜分析"})
        with D.db() as c:
            draft = c.execute("SELECT id FROM skill_versions WHERE name='douyin_analysis' AND status='Draft'").fetchone()[0]
        with patch.object(app.adapters, "analyze", wraps=app.adapters.analyze) as analyze:
            self.assertEqual(self.admin.req("/api/admin/skills/state", "POST", {"id": draft, "status": "Test"})[0], 200)
        self.assertEqual(analyze.call_args.args[0]["platform"], "douyin")

    def test_default_open_signup_with_100_credits(self):
        status, _, c = self.register("new@test.local")
        self.assertEqual(status, 200)
        self.assertEqual(c.req("/api/bootstrap")[1]["credits"]["balance"], 100)
        self.assertFalse(self.admin.req("/api/public")[1]["whitelist"])

    def test_whitelist_blocks_unlisted_and_normalizes_emails(self):
        status, _ = self.config(
            {"whitelist": True, "emails": [" Invited@Test.local ", "invited@test.local", ""], "welcome_credits": 0}
        )
        self.assertEqual(status, 200)
        signup = self.admin.req("/api/admin")[1]["config"]["signup"]
        self.assertEqual(signup["emails"], ["invited@test.local"])
        self.assertTrue(self.admin.req("/api/public")[1]["whitelist"])
        status, body, _ = self.register("stranger@test.local")
        self.assertEqual(status, 403)
        self.assertIn("白名单", body["error"])
        status, _, c = self.register("INVITED@test.local")
        self.assertEqual(status, 200)
        self.assertEqual(c.req("/api/bootstrap")[1]["credits"]["balance"], 0)
        with D.db() as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT count(*) FROM credit_ledger l JOIN users u ON u.id=l.user_id WHERE u.email='invited@test.local'"
                ).fetchone()[0],
                0,
            )
        # 验证码入口同样拦截
        app.RATE.clear()
        status, _ = Client(self.base).req(
            "/api/auth/code", "POST", {"email": "stranger@test.local", "purpose": "register"}
        )
        self.assertEqual(status, 403)

    def test_admin_email_always_allowed(self):
        self.config({"whitelist": True, "emails": [], "welcome_credits": 100})
        with D.db() as c:
            c.execute("DELETE FROM sessions")
            c.execute("DELETE FROM credit_ledger")
            c.execute("DELETE FROM projects")
            c.execute("DELETE FROM credit_accounts")
            c.execute("DELETE FROM live_accounts")
            c.execute("DELETE FROM demo_accounts")
            c.execute("DELETE FROM signup_grants")
            c.execute("DELETE FROM users")
        self.assertEqual(self.register("boss@test.local")[0], 200)

    def test_invalid_signup_settings_rejected(self):
        for bad in (
            {"whitelist": True, "emails": ["not-an-email"], "welcome_credits": 0},
            {"whitelist": True, "emails": [], "welcome_credits": -1},
            {"whitelist": True, "emails": "a@b.cn", "welcome_credits": 0},
        ):
            self.assertEqual(self.config(bad)[0], 400, bad)

    def test_grant_and_deduct_with_ledger(self):
        _, _, c = self.register("user@test.local")
        uid = self.user("user@test.local")["id"]
        grant = lambda amount, note="": self.admin.req(
            "/api/admin/grant", "POST", {"user_id": uid, "amount": amount, "note": note}
        )
        self.assertEqual(grant(50)[0], 200)
        self.assertEqual(grant(-30, "发错了")[0], 200)
        self.assertEqual(c.req("/api/bootstrap")[1]["credits"]["balance"], 120)
        status, body = grant(-121)
        self.assertEqual(status, 400)
        self.assertIn("120", body["error"])
        for bad in (0, 100001, -100001, 1.5, "10"):
            self.assertEqual(grant(bad)[0], 400, bad)
        rows = self.admin.req(f"/api/admin/ledger?user_id={uid}")[1]
        deduct = next(r for r in rows if r["kind"] == "DEDUCT")
        self.assertEqual(deduct["amount"], -30)
        self.assertEqual(deduct["description"], "管理员扣减：发错了")
        self.assertEqual(c.req("/api/bootstrap")[1]["credits"]["balance"], 120)

    def test_overview_access_periods_and_full_task_count(self):
        _, _, member = self.register("member@test.local")
        self.assertEqual(member.req("/api/admin/overview")[0], 403)
        self.assertEqual(self.admin.req("/api/admin/overview?days=365")[0], 400)
        user_id = self.user("member@test.local")["id"]
        stamp = D.now()
        with D.db() as c:
            c.executemany("INSERT INTO tasks(id,user_id,kind,state,cost,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                          [(D.uid(), user_id, "original", "SUCCEEDED", 3, stamp, stamp) for _ in range(105)])
            c.execute("INSERT INTO tasks(id,user_id,kind,state,cost,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                      (D.uid(), user_id, "original", "FAILED", 3, "2001-01-01", stamp))
        for days in (7, 30, 90):
            status, report = self.admin.req(f"/api/admin/overview?days={days}")
            self.assertEqual(status, 200)
            self.assertEqual(len(report["daily"]), days)
            self.assertEqual(report["daily"][-1]["tasks"], 105)
            self.assertEqual(report["daily"][-1]["active"], 1)
            self.assertEqual(report["daily"][-1]["members"], 1)
            self.assertEqual(report["daily"][-1]["charged"], 315)
            self.assertEqual(report["states"], {"SUCCEEDED": 105})

    def test_cost_attribution_and_model_drilldown(self):
        path = "/api/admin/model-costs?days=7&end=2025-02-10"
        _, _, member = self.register("one@test.local")
        self.assertEqual(member.req(path)[0], 403)
        self.assertEqual(self.admin.req(path + "&dimension=unknown")[0], 400)
        self.register("two@test.local")
        users = [self.user(email)["id"] for email in ("one@test.local", "two@test.local")]
        with D.db() as c:
            projects = [c.execute("SELECT id FROM projects WHERE user_id=?", (u,)).fetchone()[0] for u in users]
            for t, u, p, kind in zip(("t1", "t2"), users, projects, ("original", "cover")):
                c.execute("INSERT INTO tasks(id,user_id,project_id,kind) VALUES (?,?,?,?)", (t,u,p,kind))
            # Two equal project names, different owners. Direct calls and anonymized
            # reservations must remain in each dimension's reconciliation.
            for ident, user, task, op, state, ins, outs, day in [
                ("a",users[0],"t1","model:p/alpha","responded",10,20,"2025-02-04"),
                ("b",users[0],"t1","model:p/beta","failed",None,None,"2025-02-10"),
                ("c",users[1],"t2","model:p/alpha","responded",5,6,"2025-02-08"),
                ("d",users[0],None,"model:p/alpha","responded",4,None,"2025-02-10"),
                ("e","anonymized",None,"image:p/draw","responded",None,None,"2025-02-10"),
                ("f",users[1],"t2","tikhub","responded",None,None,"2025-02-08"),
                ("g",users[0],"t1","model:p/beta","responded",50,50,"2025-02-03"),
            ]:
                c.execute("INSERT INTO external_calls VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (ident,user,task,op,day,100,state,ins,outs,day))
                if op.startswith("model:"):
                    c.execute("INSERT INTO model_call_rates VALUES (?,?,?,?)", (ident,1000000,2000000,3))

        def groups(dimension, extra=""):
            status, result = self.admin.req(path + "&dimension=" + dimension + extra)
            self.assertEqual(status, 200, result)
            return {g["id"]: g for g in result["groups"]}

        accounts, works, kinds = [groups(d) for d in ("user", "project", "kind")]
        for dimension in (accounts, works, kinds):
            self.assertEqual(sum(g["calls"] for g in dimension.values()), 5)
            self.assertEqual(sum(g["estimated"] or 0 for g in dimension.values()), 73)
            for group in dimension.values():
                self.assertEqual(sum(m["reserved"] for m in group["models"]), group["reserved"])
                self.assertEqual(sum(m["measured"] for m in group["models"]), group["measured"])
        self.assertEqual(accounts[users[0]]["name"], "one@test.local")
        alpha, beta = accounts[users[0]]["models"]
        self.assertEqual((alpha["operation"],alpha["input_tokens"],alpha["output_tokens"],alpha["estimated"]),
                         ("model:p/alpha",14,20,53))
        self.assertEqual((beta["operation"], beta["failed"], beta["estimated"]), ("model:p/beta",1,None))
        self.assertIsNone(accounts[None]["input_tokens"])
        self.assertEqual(works[projects[0]]["name"], works[projects[1]]["name"])
        self.assertEqual(works[projects[1]]["owner"], "two@test.local")
        self.assertEqual(works[projects[0]]["input_tokens"], 10)
        self.assertEqual(works[None]["calls"], 2)
        self.assertEqual(kinds["original"]["estimated"], 53)
        self.assertEqual(kinds["cover"]["estimated"], 20)
        self.assertIsNone(kinds[None]["estimated"])
        self.assertEqual(list(groups("project","&search=TWO")), [projects[1]])
        self.assertFalse(groups("user","&search=no-such-member"))

        def scoped(level, scope, **params):
            url = path + "&" + urlencode(dict(dimension=level, scope=json.dumps(scope), **params))
            status, result = self.admin.req(url)
            self.assertEqual(status, 200, result)
            return result

        a = {"user": users[0]}
        scoped_works = scoped("project", a)
        self.assertEqual({g["id"] for g in scoped_works["groups"]}, {projects[0], None})
        self.assertEqual(scoped_works["summary"]["estimated"], accounts[users[0]]["estimated"])
        scoped_kinds = scoped("kind", {**a, "project": projects[0]})
        self.assertEqual([g["id"] for g in scoped_kinds["groups"]], ["original"])
        scope = {**a, "project": projects[0], "kind": "original"}
        detail = scoped("calls", scope)
        self.assertEqual(detail["summary"]["estimated"], scoped_kinds["groups"][0]["estimated"])
        self.assertEqual([r["id"] for r in detail["records"]], ["b", "a"])
        self.assertEqual(detail["records"][1], dict(id="a", created_at="2025-02-04", operation="model:p/alpha",
                         state="responded", input_tokens=10, output_tokens=20, estimated=53))
        self.assertIsNone(detail["records"][0]["estimated"])
        self.assertEqual(scoped("calls", {**scope, "user": users[1]})["records"], [])
        self.assertEqual(scoped("calls", {**scope, "kind": "cover"})["records"], [])
        self.assertEqual(scoped("calls", {**a, "project": None, "kind": None})["records"][0]["id"], "d")
        self.assertEqual(scoped("calls", dict(user=None, project=None, kind=None))["records"][0]["id"], "e")
        self.assertEqual(scoped("calls", {"kind": "cover"})["records"][0]["id"], "c")
        for invalid in ({}, {"user": users[0], "kind": "cover"}, {"kind": ["cover"]}):
            url = path + "&" + urlencode(dict(dimension="calls", scope=json.dumps(invalid)))
            self.assertEqual(self.admin.req(url)[0], 400)
        self.assertEqual(member.req(path + "&" + urlencode(dict(dimension="calls", scope=json.dumps(scope))))[0], 403)

    def test_customer_cohorts_followups_and_previous_model_period(self):
        from datetime import date
        from server.admin_overview import overview
        path = '/api/admin/customer-followups?days=7&end=2025-02-10'
        _, _, member = self.register("member@test.local")
        self.assertEqual(member.req(path)[0], 403)
        for query in ('&segment=other', '&page=0', '&end=invalid'):
            url = path.split('&end=')[0] + query if query.startswith('&end=') else path + query
            self.assertEqual(self.admin.req(url)[0], 400)
        with D.db() as c:
            for user in ['repeat','gone','new','failed','partial','untouched','demo','old'] + [f'quiet{i}' for i in range(8)]:
                new = user in ('new','failed','partial','untouched','demo')
                c.execute('INSERT INTO users(id,email,created_at) VALUES (?,?,?)',
                          (user,user+'@example.test','2025-02-04' if new else '2024-01-01'))
            c.execute("INSERT INTO demo_accounts VALUES ('demo')")
            for user, state, stamp in [
                ('gone','SUCCEEDED','2025-01-28'), ('repeat','PARTIAL','2025-02-03'),
                ('repeat','SUCCEEDED','2025-02-04'), ('new','SUCCEEDED','2025-02-10'), ('new','SUCCEEDED','2025-02-10'),
                ('failed','FAILED','2025-02-07'), ('partial','PARTIAL','2025-02-08'),
                ('demo','FAILED','2025-02-09'), ('old','FAILED','2025-01-27'), ('gone','SUCCEEDED','2025-02-11')
            ] + [(f'quiet{i}','FAILED','2025-02-01') for i in range(8)]:
                c.execute('INSERT INTO tasks(id,user_id,kind,state,created_at,updated_at) VALUES (?,?,?,?,?,?)',
                          (D.uid(),user,'original',state,stamp,stamp))
            for i, day in enumerate(['2025-01-27','2025-01-28','2025-02-03','2025-02-04','2025-02-11']):
                c.execute('INSERT INTO external_calls VALUES (?,?,?,?,?,?,?,?,?,?)',
                          (str(i),'gone',None,'model:p/sample',day,10,'responded',5,5,day))
                if i == 2:
                    c.execute('INSERT INTO model_call_rates VALUES (?,?,?,?)', (str(i),1000000,1000000,2))
            report = overview(c, 7, date(2025,2,10))
        self.assertEqual(report['customers'], dict(registered=4, tried=3, activated=1, active=4, previous_active=10,
                                                   repeat=1, onboarding=3, quiet=9, failures=1))
        self.assertEqual((report['previous_start'],report['previous_end']),('2025-01-28','2025-02-03'))
        prev, curr = report['previous_models'][0], report['models'][0]
        self.assertEqual((prev['calls'],prev['estimated'],prev['measured']),(2,12,1))
        self.assertEqual((curr['calls'],curr['estimated']),(1,None))
        def rows(segment, page=1):
            status, data = self.admin.req(f'{path}&segment={segment}&page={page}')
            self.assertEqual(status, 200)
            return data
        self.assertEqual({x['id'] for x in rows('onboarding')['customers']}, {'failed','partial','untouched'})
        self.assertEqual([x['id'] for x in rows('failures')['customers']], ['failed'])
        first, second = rows('quiet'), rows('quiet',2)
        self.assertTrue(first['more'])
        self.assertFalse(second['more'])
        all_quiet = first['customers'] + second['customers']
        self.assertEqual(len(set(x['id'] for x in all_quiet)), 9)
        gone = next(x for x in all_quiet if x['id']=='gone')
        self.assertEqual((gone['prior'],gone['submitted'],gone['last_task']),(1,0,'2025-01-28'))

    def test_call_history_pages_keep_retries_and_equal_timestamps(self):
        from server.admin_overview import CALL_PAGE_SIZE
        stamp = "2025-02-05T01:02:03.123456+00:00"
        total = CALL_PAGE_SIZE + 3
        def insert(c, ident, time):
            c.execute("INSERT INTO external_calls VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (ident,"test-user",None,"model:p/retry","2025-02-05",42,"started",None,None,time))
        with D.db() as c:
            for i in range(total):
                insert(c, f"try-{i:03}", stamp)
        path = "/api/admin/model-costs?" + urlencode(dict(dimension="calls", end="2025-02-05", days=7,
                                                          scope=json.dumps({"kind": None})))
        status, first = self.admin.req(path)
        self.assertEqual(status, 200)
        self.assertEqual(first["summary"]["calls"], total)
        self.assertIsNone(first["summary"]["estimated"])
        self.assertEqual(len(first["records"]), CALL_PAGE_SIZE)
        with D.db() as c:
            insert(c, "new", "2025-02-05T02:00:00+00:00")
        status, second = self.admin.req(path + "&" + urlencode(dict(cursor=json.dumps(first["next_cursor"]))))
        self.assertEqual(status, 200)
        self.assertIsNone(second["next_cursor"])
        ids = [r["id"] for r in first["records"] + second["records"]]
        self.assertEqual(ids, [f"try-{i:03}" for i in reversed(range(total))])
        self.assertEqual(self.admin.req(path + "&cursor=123")[0], 400)

    def test_non_admin_cannot_adjust(self):
        _, _, c = self.register("user@test.local")
        uid = self.user("user@test.local")["id"]
        status, _ = c.req("/api/admin/grant", "POST", {"user_id": uid, "amount": 500})
        self.assertEqual(status, 403)

    def test_finance_import_access_ranges_and_account_deletion(self):
        from server import finance
        _, _, member = self.register("cash@test.local")
        base = "/api/admin/finance"
        import_path = base + "/import"
        csv = ",".join(finance.HEADERS) + "\n收款,bank,S1,2025-02-06,cash@test.local,团队,USD,19,,,,\n"
        for method, path, data in [('GET',base,None),('GET',base+'/template',None),('POST',import_path,{'csv':csv,'preview':False})]:
            self.assertEqual(member.req(path,method,data)[0],403)
        self.assertIn("美元汇率", self.admin.req(base+'/template',raw=True)[1].decode('utf-8-sig'))
        self.assertEqual(self.admin.req(import_path,'POST',{'csv':csv})[0],400)
        query = base + '?start=2025-02-06&end=2025-02-06'
        for preview, expected in [(True,0),(False,19000000)]:
            self.assertEqual(self.admin.req(import_path,'POST',{'csv':csv,'preview':preview})[0],200)
            self.assertEqual(self.admin.req(query)[1]['total']['net'],expected)
        user = self.user('cash@test.local')['id']
        self.assertEqual(self.admin.req(query+'&customer='+user)[1]['entries'][0]['ref'],'S1')
        self.assertEqual(self.admin.req(query+'&by_plan=1&'+urlencode({'plan':'团队'}))[1]['customers'][0]['id'],user)
        self.assertEqual(self.admin.req(base+'?start=2020-01-01&end=2025-01-01')[0],400)
        self.assertEqual(self.admin.req(query+'&customer='+user+'&page=0')[0],400)
        self.assertEqual(self.admin.req('/api/admin/user/delete','POST',{'user_id':user})[0],200)
        result = self.admin.req(query)[1]
        self.assertEqual(result['total']['net'],19000000)
        self.assertEqual(result['customers'][0]['name'],'已注销客户')
        self.assertNotEqual(result['customers'][0]['id'],user)


if __name__ == "__main__":
    unittest.main()
