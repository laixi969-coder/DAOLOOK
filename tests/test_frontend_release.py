"""Exercise both public entry points across real release switches on one API server."""
import hashlib
from html.parser import HTMLParser
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from scripts.frontend_release import activate, build
from server import app, db
from server.frontend import ROOT
from test_app import Client


class Assets(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.urls = []
        self.feed(html.decode())

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in ("script", "link"):
            self.urls.append(attributes["src" if tag == "script" else "href"])


class FrontendReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = self.root / "store"
        env = patch.dict(os.environ, {"DAOLOOK_FRONTEND_RELEASE_ROOT": str(self.store),
                                      "DAOLOOK_MODE": "demo", "DAOLOOK_ADMIN_TOTP_SECRET": ""})
        env.start()
        self.addCleanup(env.stop)
        database = patch.object(db, "DB_PATH", str(self.root / "test.db"))
        database.start()
        self.addCleanup(database.stop)
        db.init()
        for name in ("web", "web-admin", "web-shared"):
            shutil.copytree(ROOT / name, self.root / name)
        app.RATE.clear()
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.client = Client(f"http://127.0.0.1:{server.server_port}")

    def snapshot(self, entry):
        with self.client.http.open(self.client.base + entry) as response:
            html = response.read()
            result = {entry: (response.headers["ETag"], hashlib.sha256(html).digest())}
        for path in Assets(html).urls:
            with self.client.http.open(self.client.base + path) as response:
                content = response.read()
                result[path] = (response.headers["ETag"], hashlib.sha256(content).digest())
                if entry == "/":
                    self.assertNotIn("/admin/", path)
                    self.assertNotIn(b"/api/admin", content)
        return result

    def test_admin_publish_and_rollback_preserve_product_and_session(self):
        product = build("product", self.store, self.root)
        first = build("admin", self.store, self.root)
        activate("product", self.store, product)
        activate("admin", self.store, first)
        user = self.client
        self.assertEqual(user.req("/api/admin/session")[0], 401)
        self.assertEqual(user.req("/api/auth/demo", "POST", {})[0], 200)
        self.assertEqual(user.req("/api/admin/session")[0], 403)
        account = user.req("/api/bootstrap")[1]["user"]["id"]
        before = self.snapshot("/")
        original = self.snapshot("/admin/")
        script = self.root / "web-admin/console.js"
        script.write_text(script.read_text() + "\n// next admin build\n")
        second = build("admin", self.store, self.root)
        self.assertNotEqual(first, second)
        self.assertEqual(build("product", self.store, self.root), product)
        self.assertEqual(self.snapshot("/admin/"), original)
        activate("admin", self.store, second)
        self.assertEqual(user.req("/admin/version.json")[1]["version"], second)
        self.assertNotEqual(self.snapshot("/admin/"), original)
        self.assertEqual(self.snapshot("/"), before)
        self.assertEqual(user.req("/version.json")[1]["version"], product)
        self.assertEqual(user.req("/api/bootstrap")[1]["user"]["id"], account)
        status, project = user.req("/api/projects", "POST", {"name": "发版期间创建"})
        self.assertEqual(status, 200)
        old_script = f"/admin/releases/{first}/console.js"
        self.assertEqual(hashlib.sha256(user.req(old_script, raw=True)[1]).digest(), original[old_script][1])
        activate("admin", self.store, first)
        self.assertEqual(self.snapshot("/admin/"), original)
        self.assertEqual(self.snapshot("/"), before)
        self.assertIn(project["id"], [p["id"] for p in user.req("/api/bootstrap")[1]["projects"]])
        self.assertEqual(user.req(f"/admin/releases/{second}/console.js", raw=True)[0], 200)
        for url in ("/admin-overview.js", "/admin/app.js", f"/releases/{first}/console.js",
                    "/admin/../app.js", "/admin/shared/../console.js", "/admin/releases/invalid/ui.js"):
            self.assertEqual(user.req(url, raw=True)[0], 404, url)
        with self.assertRaises(ValueError):
            activate("admin", self.store, product)
        self.assertEqual(self.snapshot("/admin/"), original)


if __name__ == "__main__":
    unittest.main()
