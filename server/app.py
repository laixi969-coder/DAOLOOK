import base64
import urllib.error
import os, json, re, time, secrets, hashlib, hmac, csv, io, zipfile, html, urllib.parse, socket, threading, http.client, datetime
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler
from http.cookies import SimpleCookie
from .db import db, init, uid, now, dumps, setting, ledger
from . import pack_studio, publish_pack, result_imports, jobs, adapters, maintenance, covers, catalog, mailer, documents, production, content_quality, draft_sources, editing, overseas, overseas_library, overseas_daily, overseas_feed, questions
from .ranking import score
from .skills import SKILL_NAMES
from . import audit, secret_store, spending, resource_limits, workspace, access, intake, account_deletion, mfa
from .config import load_env, database_path
from . import workbench, experience, remakes, model_platforms, admin_overview, finance, pack_library, ad_ideas
from .defaults import ENDPOINTS, REMAKE_PRICES, REMAKE_ROUTES
from .frontend import static_file
from .http_security import BoundedHTTPServer, RateLimiter, StaticCache, Rejected, client_ip, validate_request

RATE = RateLimiter()
STATIC_CACHE = StaticCache()
VIDEO_UPLOADS = threading.BoundedSemaphore(2)

# 参与结构化整理的资料类型（图片没有文字，禁用词不是业务事实）
FACT_KINDS = jobs.FACT_KINDS


def queue_facts(user, project, asset_id):
    """保存文本资料后自动整理结构化要点；排队失败不影响资料保存。"""
    try:
        # 真实模式未配置可用模型时必然失败，直接不排队
        if setting("mode") == "live" and not adapters.candidates("analyze"):
            return None
        return jobs.submit(user, project, "facts", {"asset_id": asset_id})
    except (jobs.TaskAdmissionError, ValueError):
        return None


def comment_layout_text(layout):
    if not isinstance(layout, dict):
        return ""
    pinned = layout.get("pinned") if isinstance(layout.get("pinned"), dict) else {}
    lines = [f"【气氛】{x}" for x in layout.get("atmosphere") or []]
    lines += [f"【知识】{x}" for x in layout.get("knowledge") or []]
    if pinned.get("text"):
        lines.append(f"【置顶】{pinned['text']}")
    if pinned.get("goal"):
        lines.append(f"置顶目标：{pinned['goal']}")
    if pinned.get("keep_on_top"):
        lines.append(f"保持置顶：{pinned['keep_on_top']}")
    if layout.get("first_hour"):
        lines.append(f"发布后一小时：{layout['first_hour']}")
    return "\n".join(str(x) for x in lines)


def tracking_columns(r):
    return [
        "已发布" if r["track_status"] == "published" else "待发布",
        r["account_name"] or "",
        r["published_at"] or "",
    ]


def reject_nonfinite_json(value):
    raise ValueError("JSON 数字必须有限")


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + ":"
        + hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 240000).hex()
    )


def signup_allowed(email):
    """白名单开启时，只有名单内邮箱和 .env 里的管理员邮箱可以注册。"""
    rule = setting("signup")
    admin = os.environ.get("DAOLOOK_ADMIN_EMAIL", "").strip().lower()
    return not rule.get("whitelist") or email in rule.get("emails", []) or email == admin


def new_user(email, password=None, role="user", demo=False, verified=False, bootstrap=False, *, connection=None):
    ident = uid()
    project = uid()
    digest = password_hash(password) if password else None
    welcome = 300 if demo else setting("signup").get("welcome_credits", 100)
    with (db() if connection is None else nullcontext(connection)) as c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        if not c.execute(
            "INSERT INTO users VALUES (?,?,?,?,?) ON CONFLICT(email) DO NOTHING",
            (ident, email, digest, role, now()),
        ).rowcount:
            raise ValueError("该邮箱已注册，请直接登录")
        if welcome and not demo and role != 'admin' and setting('mode') == 'live':
            day=now()[:10]
            daily=c.execute('SELECT COALESCE(SUM(amount),0) FROM signup_grants WHERE created_at>=?',(day,)).fetchone()[0]
            lifetime=c.execute('SELECT COALESCE(SUM(amount),0) FROM signup_grants').fetchone()[0]
            if daily+welcome>int(os.environ.get('DAOLOOK_SIGNUP_DAILY_CREDITS','1000')) or lifetime+welcome>int(os.environ.get('DAOLOOK_SIGNUP_TOTAL_CREDITS','10000')):
                welcome=0
            else:
                c.execute('INSERT INTO signup_grants VALUES (?,?,?)',(ident,welcome,now()))
        c.execute("INSERT INTO credit_accounts VALUES (?,?,0)", (ident, welcome))
        access.create(c, ident, demo=demo, verified=verified and setting("mode")=="live", role=role)
        if welcome:
            ledger(c, ident, None, "GRANT", welcome, "欢迎积分")
        c.execute(
            "INSERT INTO projects VALUES (?,?,?,?,?)",
            (project, ident, "我的灵感空间", "从好内容出发，找到自己的表达。", now()),
        )
        if demo:
            for i in range(6):
                sid = uid()
                p = "douyin" if i == 3 else "xhs"
                content = adapters.demo_content(i, p)
                analysis, _ = adapters.analyze(content, "")
                c.execute(
                    "INSERT INTO source_contents VALUES (?,?,?,?,?,?,?)",
                    (sid, project, p, "", dumps(content), 1 if i < 2 else 0, now()),
                )
                c.execute(
                    "INSERT INTO analysis_outputs VALUES (?,?,?,?,?,?)",
                    (uid(), sid, dumps(analysis), "demo-v1", None, now()),
                )
        resource_limits.check_storage(c,ident)
        if bootstrap:audit.record(c,ident,'admin.bootstrap',ident)
    return ident


class Error(Exception):
    def __init__(self, message, status=400):
        self.message = message
        self.status = status


class Handler(BaseHTTPRequestHandler):
    server_version = "DAOLOOK"
    sys_version = ""
    request_read_timeout = 15

    def setup(self):
        self.request.settimeout(self.request_read_timeout)
        super().setup()
        # Absolute header/body deadline also stops clients that trickle bytes forever.
        self.read_deadline = threading.Timer(self.request_read_timeout, self.expire_read)
        self.read_deadline.daemon = True
        self.read_deadline.start()

    def expire_read(self):
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def finish(self):
        self.read_deadline.cancel()
        super().finish()

    def parse_request(self):
        original = self.rfile
        class HeaderReader:
            def __init__(self):
                self.remaining = 32768
            def readline(self, limit=-1):
                line = original.readline(min(limit if limit >= 0 else 32769, self.remaining + 1))
                self.remaining -= len(line)
                if self.remaining < 0:
                    raise http.client.LineTooLong('request headers')
                return line
        self.rfile = HeaderReader()
        try:
            return super().parse_request()
        finally:
            self.rfile = original

    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        messages = {431: "请求头过大", 414: "请求地址过长", 501: "不支持的操作"}
        self.send({"error": messages.get(code, "请求格式不正确")}, code)

    def log_message(self, fmt, *args):
        # BaseHTTPRequestHandler passes raw paths; never log them or query/body data.
        return

    def audit(self, c, actor, action, target='', details=None):
        return audit.record(c, actor, action, target, details, getattr(self,'request_id',''))

    def send(
        self,
        data,
        status=200,
        headers=None,
        content_type="application/json; charset=utf-8",
        body_length=None,
    ):
        body = (
            dumps(data).encode()
            if isinstance(data, (dict, list))
            else data
            if isinstance(data, bytes)
            else str(data).encode()
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if status != 304:
            self.send_header("Content-Length", str(len(body) if body_length is None else body_length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cache-Control", (headers or {}).get("Cache-Control", "private, no-store"))
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Request-ID", getattr(self,"request_id",""))
        self.response_status = status
        for k, v in (headers or {}).items():
            if k.lower() != "cache-control":
                self.send_header(k, v)
        try:
            self.end_headers()
            if self.command != "HEAD" and status != 304:
                self.wfile.write(body)
        except (ConnectionError, TimeoutError):
            # The peer or our read deadline may already have closed the socket.
            self.close_connection = True

    def session(self, c, user, mfa_verified=False):
        token = secrets.token_urlsafe(32)
        c.execute(
            "INSERT INTO sessions(token,user_id,expires,mfa_verified,mfa_fingerprint) VALUES (?,?,?,?,?)",
            (hashlib.sha256(token.encode()).hexdigest(), user, time.time() + 604800,
             int(mfa_verified), mfa.fingerprint() if mfa_verified else ""),
        )
        secure = "; Secure" if os.environ.get("DAOLOOK_SECURE_COOKIE") == "1" else ""
        return {
            "Set-Cookie": f"daolook_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=604800{secure}"
        }

    def user(self):
        cookies = SimpleCookie(self.headers.get("Cookie", ""))
        token = cookies.get("daolook_session")
        with db() as c:
            u = c.execute(
                "SELECT u.id,u.email,u.role,s.mfa_verified,s.mfa_fingerprint FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?",
                (
                    hashlib.sha256(token.value.encode()).hexdigest() if token else "",
                    time.time(),
                ),
            ).fetchone()
        if not u:
            raise Error("请先登录", 401)
        value = dict(u)
        if value['role'] == 'admin' and (mfa.configured() or setting('mode') == 'live') and (not value['mfa_verified'] or not mfa.configured() or not hmac.compare_digest(value['mfa_fingerprint'], mfa.fingerprint())):
            raise Error('管理员需要使用动态验证码重新登录', 401)
        value.pop('mfa_verified')
        value.pop('mfa_fingerprint')
        return value

    def project(self, ident, user):
        with db() as c:
            p = c.execute(
                "SELECT * FROM projects WHERE id=? AND user_id=?", (ident, user["id"])
            ).fetchone()
        if not p:
            raise Error("项目不存在或无访问权限", 404)
        return dict(p)

    def do_GET(self):
        self.handle_request("GET")

    def do_HEAD(self):
        self.handle_request("HEAD")

    def do_POST(self):
        self.handle_request("POST")

    def do_PATCH(self):
        self.handle_request("PATCH")

    def do_DELETE(self):
        self.handle_request("DELETE")

    def handle_request(self, method):
        self.request_id=uid()
        self.response_status=500
        started=time.monotonic()
        try:
            if len(self.path) > 8192:
                raise Error("请求地址过长", 414)
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.scheme or parsed.netloc:
                raise Error("请求地址无效")
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query, max_num_fields=100)
            video_upload = method == 'POST' and path == '/api/remakes/upload'
            length = validate_request(self.headers, method, video_upload)
            self.remote_ip = client_ip(self.client_address[0], self.headers)
            RATE.check(("request", self.remote_ip), 1200)
            if path.startswith("/api/"):
                RATE.check(("api", self.remote_ip), 900)
            if path in ("/api/auth/login", "/api/auth/register", "/api/auth/code", "/api/auth/reset") and method == "POST":
                RATE.check(("auth", self.remote_ip), 15)
            if path == "/api/auth/demo" and method == "POST":
                RATE.check(("demo", self.remote_ip), 30)
            data = {}
            if length and not video_upload:
                body = self.rfile.read(length)
                if len(body) != length:
                    raise Error("请求未接收完整，请重试")
                data = json.loads(body, parse_constant=reject_nonfinite_json)
                if not isinstance(data, dict):
                    raise Error("请求内容必须是 JSON 对象")
            if not video_upload:
                self.read_deadline.cancel()
            if path.startswith("/api/"):
                with spending.scope():
                    return self.api(method, path, query, data)
            if method not in ("GET", "HEAD"):
                raise Error("不支持的操作", 405)
            if path == "/admin":
                return self.send(b"", 308, headers={"Location": "/admin/"})
            target = static_file(path)
            if target is None:
                raise Error("页面不存在", 404)
            types = {
                ".html": "text/html; charset=utf-8",
                ".json": "application/json; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".svg": "image/svg+xml",
                ".webp": "image/webp",
                ".mp4": "video/mp4",
                ".jpg": "image/jpeg",
            }
            body, etag = STATIC_CACHE.read(target)
            tags = [tag.strip().removeprefix("W/") for tag in self.headers.get("If-None-Match", "").split(",")]
            return self.send(
                b"" if etag in tags or "*" in tags else body,
                status=304 if etag in tags or "*" in tags else 200,
                content_type=types.get(target.suffix, "application/octet-stream"),
                headers={
                    "Cache-Control": "public, no-cache",
                    "ETag": etag,
                    "Content-Security-Policy": "default-src 'self'; media-src 'self' blob:; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-src https://www.youtube-nocookie.com https://www.instagram.com https://www.tiktok.com https://v.qq.com; frame-ancestors 'none'"
                },
            )
        except (Error, Rejected) as e:
            self.send({"error": e.message}, e.status, headers=getattr(e, "headers", None))
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except jobs.TaskAdmissionError as e:
            headers = {"Retry-After": str(e.retry_after)} if e.retry_after is not None else None
            self.send({"error": str(e)}, e.status, headers=headers)
        except editing.EditError as e:
            self.send({"error": str(e)}, e.status)
        except (ValueError, KeyError, TypeError, RecursionError) as e:
            self.send({"error": str(e)}, 400)
        except Exception:
            audit.event('request.error',request_id=self.request_id,error_type=__import__('sys').exc_info()[0].__name__)
            self.send({"error": "服务处理失败，请稍后重试，参考编号："+self.request_id}, 500)
        finally:
            audit.event('request.completed',request_id=self.request_id,method=method,status=self.response_status,
                        elapsed_ms=round((time.monotonic()-started)*1000),user_id=getattr(self,'actor_id',None))

    def api(self, method, path, q, data):
        if path == "/api/health":
            health=jobs.worker_health()
            healthy=not health['settlement_errors'] and health['alive']==health['workers']
            try:
                with db() as c:c.execute('SELECT 1 FROM settings LIMIT 1').fetchone()
            except Exception as exc:
                healthy=False
                audit.event("health.database_unavailable",error_type=type(exc).__name__)
            return self.send({"ok":healthy,"name":"DAOLOOK","version":"1.1"},200 if healthy else 503)
        if path == "/api/auth/demo" and method == "POST":
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                if setting("mode") != "demo":
                    raise Error("演示入口已关闭", 403)
                ident = new_user("demo-" + uid()[:12] + "@daolook.local", demo=True, connection=c)
                headers = self.session(c, ident)
            return self.send({"ok": True}, headers=headers)
        if path in (
            "/api/auth/login",
            "/api/auth/register",
            "/api/auth/code",
            "/api/auth/reset",
        ) and method == "POST":
            email = str(data.get("email", "")).strip().lower()
            if len(email) > 254 or len(str(data.get("password", ""))) > 1024:
                raise Error("邮箱或密码过长")
            if email:
                RATE.check(("auth-account", hashlib.sha256(email.encode()).hexdigest()), 15)
            if path == "/api/auth/code":
                if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                    raise Error("请输入有效邮箱")
                purpose = data.get("purpose")
                if purpose == "verify":
                    account = self.user()
                    if account["email"] != email:
                        raise Error("只能验证当前账号的邮箱",403)
                    with db() as c:
                        if c.execute("SELECT 1 FROM demo_accounts WHERE user_id=?",(account["id"],)).fetchone():
                            raise Error("演示账号请注册正式邮箱",403)
                with db() as c:
                    exists = c.execute(
                        "SELECT 1 FROM users WHERE email=?", (email,)
                    ).fetchone()
                if purpose == "register" and exists:
                    raise Error("该邮箱已注册，请直接登录")
                if purpose == "register" and not signup_allowed(email):
                    raise Error("该邮箱不在注册白名单内，请联系管理员开通", 403)
                # 找回密码时不暴露邮箱是否注册：未注册也返回成功，但不发信。
                if purpose == "reset":
                    if not mailer.enabled():
                        raise Error("管理员尚未配置邮件服务，请联系管理员重置密码")
                    if exists:
                        try:
                            mailer.issue(email, purpose)
                        except mailer.DeliveryError:
                            audit.event('mail.reset_delivery_failed', request_id=self.request_id)
                    return self.send({"ok": True})
                mailer.issue(email, purpose)
                return self.send({"ok": True})
            if path == "/api/auth/reset":
                password = str(data.get("password", ""))
                if len(password) < 8:
                    raise Error("新密码至少 8 位")
                with db() as c:
                    mailer.verify(email, "reset", data.get("code"), connection=c)
                    u = c.execute(
                        "SELECT id,role FROM users WHERE email=?", (email,)
                    ).fetchone()
                    if not u:
                        raise Error("验证码已过期，请重新获取")
                    c.execute(
                        "UPDATE users SET password=? WHERE id=?",
                        (password_hash(password), u["id"]),
                    )
                    c.execute("DELETE FROM sessions WHERE user_id=?", (u["id"],))
                    require_login = u["role"] == "admin" and (mfa.configured() or setting("mode") == "live")
                    headers = {} if require_login else self.session(c, u["id"])
                if require_login:
                    return self.send({"ok": True, "login_required": True})
                return self.send({"ok": True}, headers=headers)
            password = str(data.get("password", ""))
            if (
                not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                or len(password) < 8
            ):
                raise Error("请输入有效邮箱和至少 8 位密码")
            with db() as c:
                u = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if path.endswith("register"):
                if u:
                    raise Error("该邮箱已注册，请直接登录")
                with db() as c:
                    c.execute("BEGIN IMMEDIATE")
                    if not signup_allowed(email):
                        raise Error("该邮箱不在注册白名单内，请联系管理员开通", 403)
                    verified = mailer.enabled()
                    if setting('mode') == 'live' and not verified:
                        raise Error('真实服务注册需验证邮箱，请联系管理员配置邮件服务', 403)
                    if verified:
                        mailer.verify(email, "register", data.get("code"), connection=c)
                    ident = new_user(email, password, verified=verified, connection=c)
                    headers = self.session(c, ident)
            else:
                if (
                    not u
                    or not u["password"]
                    or not hmac.compare_digest(
                        u["password"],
                        password_hash(password, u["password"].split(":")[0]),
                    )
                ):
                    raise Error("邮箱或密码不正确", 401)
                ident = u["id"]
                with db() as c:
                    c.execute('BEGIN IMMEDIATE')
                    # A reset may have committed while the password hash was being checked.
                    current = c.execute('SELECT role FROM users WHERE id=? AND password=?',
                                        (ident, u['password'])).fetchone()
                    if not current:
                        raise Error("邮箱或密码不正确", 401)
                    require_mfa = current['role'] == 'admin' and (mfa.configured() or setting('mode') == 'live')
                    if require_mfa and not mfa.verify(c, ident, data.get('totp', '')):
                        raise Error('管理员动态验证码不正确或已使用', 401)
                    headers = self.session(c, ident, mfa_verified=require_mfa)
            return self.send({"ok": True}, headers=headers)
        if path == "/api/auth/logout" and method == "POST":
            token = SimpleCookie(self.headers.get("Cookie", "")).get("daolook_session")
            if token:
                with db() as c:
                    c.execute(
                        "DELETE FROM sessions WHERE token=?",
                        (hashlib.sha256(token.value.encode()).hexdigest(),),
                    )
            return self.send(
                {"ok": True},
                headers={
                    "Set-Cookie": "daolook_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
                },
            )
        if path == "/api/experience" and method == "POST":
            if setting("mode") == "live" and self.headers.get("DNT") != "1" and self.headers.get("Sec-GPC") != "1":
                RATE.check(("experience", self.remote_ip), 120)
                try:
                    user = self.user()["id"]
                except Error as exc:
                    if exc.status != 401:
                        raise
                    user = None
                experience.record(user, data)
            return self.send({"ok":True})
        if path == "/api/public":
            return self.send(
                {
                    "mode": setting("mode"),
                    "mail": mailer.enabled(),
                    "whitelist": bool(setting("signup").get("whitelist")),
                }
            )
        u = self.user()
        self.actor_id=u["id"]
        spending.identify(u["id"])
        RATE.check(("account", u["id"]), 600)
        if method not in ("GET", "HEAD"):
            RATE.check(("write", u["id"]), 120)
        if (method == 'POST' and path.startswith(('/api/remakes', '/api/remake-actors'))) or path in ("/api/analyze", "/api/create", "/api/original", "/api/cover", "/api/cover/preview", "/api/extract", "/api/export", "/api/admin/test", "/api/admin/tikhub-test", "/api/admin/skills/state", "/api/admin/mail-test", "/api/admin/retry", "/api/overseas/search"):
            RATE.check(("expensive-account", u["id"]), 30)
            RATE.check(("expensive-ip", self.remote_ip), 120)
        if path == "/api/auth/verify" and method == "POST":
            with db() as c:
                mailer.verify(u['email'], 'verify', data.get('code'), connection=c)
                access.approve(c,u['id'],u['id'],'mailbox_verified',request_id=self.request_id)
            return self.send({'ok':True})
        if path == '/api/auth/logout-others' and method == 'POST':
            token = SimpleCookie(self.headers.get('Cookie', '')).get('daolook_session')
            current = hashlib.sha256(token.value.encode()).hexdigest() if token else ''
            with db() as c:
                c.execute('DELETE FROM sessions WHERE user_id=? AND token<>?', (u['id'], current))
                self.audit(c, u['id'], 'session.revoke_others', u['id'])
            return self.send({'ok': True})
        if path == "/api/bootstrap":
            with db() as c:
                projects = [
                    dict(r)
                    for r in c.execute(
                        "SELECT * FROM projects WHERE user_id=? ORDER BY created_at",
                        (u["id"],),
                    )
                ]
                credits = dict(
                    c.execute(
                        "SELECT * FROM credit_accounts WHERE user_id=?", (u["id"],)
                    ).fetchone()
                )
                u['live_access']=u['role']=='admin' or bool(c.execute('SELECT 1 FROM live_accounts WHERE user_id=?',(u['id'],)).fetchone())
                u['demo_account']=bool(c.execute('SELECT 1 FROM demo_accounts WHERE user_id=?',(u['id'],)).fetchone())
            return self.send(
                {
                    "user": u,
                    "projects": projects,
                    "credits": credits,
                    "mode": setting("mode"),
                    "rules": setting("rules"),
                    "discover_pick": jobs.discover_pick(),
                    "mail": mailer.enabled(),
                }
            )
        if path=='/api/account/platforms' or path.startswith('/api/account/platforms/'):
            return self.platform_api(method,path,data,u,False)
        if path.startswith("/api/admin"):
            return self.admin(method, path, data, u, q)
        if path == "/api/extract" and method == "POST":
            return self.send(
                {"text": documents.extract(data.get("name"), data.get("data"))}
            )
        if path == "/api/projects" and method == "POST":
            name, description = data.get("name"), data.get("description", "")
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
                raise Error("项目名称需要填写 1 到 100 字")
            if not isinstance(description, str) or len(description) > 2000:
                raise Error("项目介绍最多 2000 字")
            name = name.strip()
            ident = uid()
            with db() as c:
                c.execute('BEGIN IMMEDIATE')
                if c.execute('SELECT COUNT(*) FROM projects WHERE user_id=?',(u['id'],)).fetchone()[0]>=50:raise Error('最多创建 50 个项目')
                c.execute(
                    "INSERT INTO projects VALUES (?,?,?,?,?)",
                    (
                        ident,
                        u["id"],
                        name,
                        description.strip(),
                        now(),
                    ),
                )
            return self.send({"id": ident})
        project_match = re.fullmatch(r"/api/projects/([a-f0-9]+)", path)
        if project_match and method == "PATCH":
            ident = project_match.group(1)
            self.project(ident, u)
            name, description = data.get("name"), data.get("description", "")
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
                raise Error("项目名称需要填写 1 到 100 字")
            if not isinstance(description, str) or len(description) > 2000:
                raise Error("项目介绍最多 2000 字")
            with db() as c:
                c.execute("UPDATE projects SET name=?,description=? WHERE id=? AND user_id=?",
                          (name.strip(), description.strip(), ident, u["id"]))
            return self.send({"ok": True})
        if path == "/api/credits":
            with db() as c:
                rows = [
                    dict(r)
                    for r in c.execute(
                        "SELECT l.*,t.kind task_kind,t.project_id,t.state task_state FROM credit_ledger l "
                        "LEFT JOIN tasks t ON t.id=l.task_id AND t.user_id=l.user_id "
                        "WHERE l.user_id=? AND (l.created_at,l.id)<(?,?) ORDER BY l.created_at DESC,l.id DESC LIMIT 200",
                        (u["id"],q.get("before",["9999"])[0],q.get("before_id",["~"])[0]),
                    )
                ]
            return self.send(rows)
        if path == "/api/tasks/cancel" and method == "POST":
            jobs.cancel(data.get("id"), u["id"])
            return self.send({"ok": True})
        if path == "/api/tasks":
            with db() as c:
                rows = [
                    dict(r)
                    for r in c.execute(
                        "SELECT id,user_id,project_id,kind,state,result,error,cost,model,skill_version,created_at,updated_at FROM tasks WHERE user_id=? AND (created_at,id)<(?,?) ORDER BY created_at DESC,id DESC LIMIT 100",
                        (u["id"],q.get("before",["9999"])[0],q.get("before_id",["~"])[0]),
                    )
                ]
            return self.send(rows)
        if path == "/api/reviews" and method == "GET":
            return self.send(workbench.inbox(u["id"]))
        review = re.fullmatch(r"/api/reviews/([a-f0-9]{32})(/video)?", path)
        if review:
            if review[2] and method == 'GET':
                return self.remake_media(None, None, 'final', False, review=(u['id'],review[1]))
            if not review[2] and method in ('GET','POST'):
                return self.send(workbench.inbox(u["id"], review[1], data if method == "POST" else None))
            raise Error("不支持的审阅操作",405)
        project_id = data.get("project_id") or q.get("project_id", [""])[0]
        self.project(project_id, u)
        if path == "/api/workbench" and method == "POST":
            return self.send(workbench.change(project_id, u["id"], data))
        batch = re.fullmatch(r"/api/batches/([a-f0-9]{32})", path)
        if batch and method == "GET":
            with db() as c:
                c.execute("BEGIN")
                selected = editing.creation(c, batch[1], project_id)
                rows = c.execute("""SELECT * FROM creation_outputs WHERE project_id=? AND deleted_at IS NULL
                                    AND coalesce(task_id,id)=? ORDER BY created_at DESC,id DESC LIMIT 50""",
                                 (project_id,selected["task_id"] or selected["id"])).fetchall()
                versions = {}
                return self.send([workspace.creation_view(c,r,source_versions=versions) for r in rows])
        preview = re.fullmatch(r"/api/creations/([a-f0-9]{32})/check", path)
        if preview and method == "POST":
            with db() as c:
                c.execute("BEGIN")
                ident = preview[1]
                row = editing.creation(c, ident, project_id)
                if type(data.get("revision")) is not int or editing.revision(c,ident) != data["revision"]:
                    raise Error("版本已变化，请重新打开稿件",409)
                assets = draft_sources.for_creation(c, ident, project_id)
                draft = editing.edited_data(json.loads(row["data"]),data.get("changes"),row["platform"],assets)
                return self.send(editing.recheck(draft,row["platform"],assets)["quality"])

        if path.startswith(('/api/remakes', '/api/remake-actors')):
            return self.remake_api(method, path, q, data, project_id, u['id'])
        if path == '/api/overseas/ideas' and method == 'GET':
            query = q.get('query', [''])[0]
            if len(query)>100: raise Error('搜索词最多100字')
            saved=q.get('saved',['0'])[0]=='1'
            offset = q.get('offset',['0'])[0]
            if not re.fullmatch(r'[0-9]{1,8}',offset): raise Error('分页位置无效')
            scope = q.get('scope',['selected'])[0]
            archive = scope == 'archive' and not saved
            edition = overseas_daily.edition(overseas_feed.now(), q.get('edition',[''])[0] if archive else None)
            items = overseas_library.recommendations(project_id, query, q.get('category',[''])[0], saved,
                        q.get('platform',['all'])[0], 'today' if archive else scope, q.get('industry',[''])[0],
                        q.get('publisher_type',[''])[0], edition)
            size = 120
            offset = min(int(offset) // size, max(0,len(items)-1) // size) * size
            return self.send({'items':items[offset:offset+size], 'total':len(items), 'offset':offset,
                              'next_offset':offset+size if offset+size<len(items) else None,
                              'previous_offset':offset-size if offset else None,
                              'categories':overseas_library.CATEGORIES, 'platforms':overseas.PLATFORMS,
                              'industries':overseas_library.INDUSTRIES, 'publisher_types':overseas_library.PUBLISHER_TYPES,
                              'daily':{**{k:edition[k] for k in ('day','front_page','key','archive','repeated_front') if k in edition},
                                       'count':len(edition['picks'])},
                              'search_available':setting('mode')!='demo' and bool(setting('tikhub').get('api_key')),
                              'refresh':overseas_feed.status(),
                              'translation_pending':overseas_library.overseas_translation.pending(),
                              'skill':{'name':overseas.VISUAL_NAME,'version':'2026-11-20','legacy_archetypes':60,'reference_videos':len(overseas_library.REFERENCE_VIDEOS)}})
        if path == '/api/overseas/ideas' and method == 'POST':
            return self.send(overseas_library.collect(project_id,data))
        if path == '/api/overseas/refresh' and method == 'POST':
            RATE.check(('overseas-refresh',u['id']),3)
            return self.send(overseas_feed.refresh(force=True))
        overseas_match=re.fullmatch(r'/api/overseas/ideas/([a-f0-9]+)',path)
        if overseas_match and method == 'PATCH':
            ident=overseas_match.group(1)
            if type(data.get('saved')) is not bool: raise Error('收藏状态无效')
            with db() as c:
                if not c.execute('UPDATE overseas_ideas SET saved=?,updated_at=? WHERE id=? AND project_id=? AND deleted_at IS NULL',(int(data['saved']),now(),ident,project_id)).rowcount:
                    raise Error('创意不存在',404)
            return self.send({'ok':True})
        if path == '/api/overseas/search' and method == 'POST':
            RATE.check(('overseas-search',u['id']),20)
            platform=data.get('platform')
            query=overseas_library.text(data.get('query'),'搜索词',100,True)
            if platform not in overseas_library.PLATFORMS:raise Error('请选择海外平台')
            if setting('mode')=='demo' or not setting('tikhub').get('api_key'):raise Error('未启用海外搜索，请管理员配置 TikHub 并启用真实服务')
            return self.send({'task_ids':[jobs.submit(u['id'],project_id,'search',{'platform':platform,'query':query})]},202)
        requested_overseas = path == '/api/overseas/create'
        if requested_overseas and method == 'POST':
            if data.get('platform') not in overseas.PLATFORMS and not data.get('brief_id'):
                raise Error('请选择TikTok、Instagram Reels或YouTube Shorts')
            path='/api/original'
        if path == '/api/workspace':
            return self.send(workspace.page(project_id,q.get('cursor',[''])[0],int(q.get('limit',['25'])[0])))
        if path == '/api/assets/trash' and method == 'GET':
            cutoff = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=setting('limits').get('temporary_ttl_hours', 24))).isoformat()
            with db() as c:
                rows = [{'id': r['id'], 'name': json.loads(r['data'])['asset']['name'], 'deleted_at': r['deleted_at']}
                        for r in c.execute('SELECT id,data,deleted_at FROM asset_trash WHERE project_id=? AND deleted_at>=? ORDER BY deleted_at DESC LIMIT 100', (project_id, cutoff))]
            return self.send(rows)
        restore_asset = re.fullmatch(r'/api/assets/([a-f0-9]{32})/restore', path)
        if restore_asset and method == 'POST':
            cutoff = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=setting('limits').get('temporary_ttl_hours', 24))).isoformat()
            with db() as c:
                c.execute('BEGIN IMMEDIATE')
                row = c.execute('SELECT data FROM asset_trash WHERE id=? AND project_id=? AND deleted_at>=?', (restore_asset[1], project_id, cutoff)).fetchone()
                if not row: raise Error('资料不存在或已超过保留期限', 404)
                resource_limits.check_asset_capacity(c, u['id'])
                saved = json.loads(row['data'])
                a = saved['asset']
                c.execute('INSERT INTO assets(id,project_id,name,kind,content,created_at) VALUES (?,?,?,?,?,?)', (a['id'],project_id,a['name'],a['kind'],a['content'],a['created_at']))
                for f in saved['facts']:
                    c.execute('INSERT INTO asset_facts VALUES (?,?,?,?,?,?,?,?)', (f['id'],f['asset_id'],project_id,f['category'],f['fact'],f['quote'],f['demo'],f['updated_at']))
                c.execute('DELETE FROM asset_trash WHERE id=?', (a['id'],))
            return self.send({'ok': True})
        media=re.fullmatch(r'/api/media/(assets|images)/([a-f0-9]{32})',path)
        if media and method in ('GET','HEAD'):
            kind,ident=media.groups()
            with db() as c:
                if kind=='assets':
                    row=c.execute("SELECT content FROM assets WHERE id=? AND project_id=? AND kind='图片'",(ident,project_id)).fetchone()
                    url=row[0] if row else ''
                else:
                    row=c.execute('SELECT data FROM generated_images WHERE id=? AND project_id=?',(ident,project_id)).fetchone()
                    artwork=json.loads(row[0]) if row else {}
                    pack_library.check_cover(c,project_id,artwork)
                    url=artwork.get('url','')
            if not row:raise Error('图片不存在',404)
            match=re.fullmatch(r'data:image/(png|jpeg|webp|svg\+xml);base64,([A-Za-z0-9+/=]+)',url)
            if match:
                return self.send(base64.b64decode(match[2],validate=True),content_type='image/'+match[1],
                                 headers={'Content-Security-Policy':"default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox"})
            if kind=='images' and url.startswith('https://') and not any(ord(ch)<=32 or ord(ch)==127 for ch in url):
                return self.send(b'',302,headers={'Location':url})
            raise Error('图片格式无效')
        studio = re.fullmatch(r'/api/creations/([a-f0-9]{32})/publish-pack/studio', path)
        if studio and method == 'POST':
            if data.get('action') in ('quote','submit','upload','import'):
                RATE.check(('pack',u['id']),30)
            result = pack_studio.handle(u['id'],project_id,studio[1],data)
            if isinstance(result,bytes):
                return self.send(result,content_type='video/mp4')
            return self.send(result)
        pack = re.fullmatch(r'/api/creations/([a-f0-9]{32})/publish-pack', path)
        if pack and method == 'GET':
            raw_revision = q.get('revision', [''])[0]
            if not re.fullmatch(r'[0-9]{1,12}', raw_revision):
                raise Error('需要有效的稿件版本')
            with db() as c:
                c.execute('BEGIN')
                payload = publish_pack.manifest(c, project_id, pack[1], int(raw_revision),
                                                q.get('photo', [''])[0], q.get('check', [''])[0])
            return self.send(payload)
        creation_images=re.fullmatch(r'/api/creations/([a-f0-9]{32})/images',path)
        single_image=re.fullmatch(r'/api/images/([a-f0-9]{32})',path)
        if method=='GET' and (creation_images or single_image):
            projection="id,project_id,creation_id,json_set(data,'$.url',CASE WHEN substr(json_extract(data,'$.url'),1,8)='https://' THEN json_extract(data,'$.url') ELSE '' END) AS data,task_id,created_at"
            with db() as c:
                if creation_images:
                    ident=creation_images[1]
                    if not c.execute('SELECT 1 FROM creation_outputs WHERE id=? AND project_id=? AND deleted_at IS NULL',(ident,project_id)).fetchone():
                        raise Error('稿件不存在',404)
                    rows=c.execute('SELECT '+projection+' FROM generated_images WHERE creation_id=? AND project_id=? ORDER BY created_at DESC,id DESC LIMIT 50',(ident,project_id)).fetchall()
                    result=[workspace.image_view(r,project_id) for r in rows]
                else:
                    row=c.execute('SELECT '+projection+' FROM generated_images WHERE id=? AND project_id=?',(single_image[1],project_id)).fetchone()
                    if not row:raise Error('图片不存在',404)
                    result=workspace.image_view(row,project_id)
            return self.send(result)
        detail_match=re.fullmatch(r'/api/(sources|creations|assets)/([a-f0-9]{32})',path)
        if detail_match and method=='GET':
            kind,ident=detail_match.groups()
            table={'sources':'source_contents','creations':'creation_outputs','assets':'assets'}[kind]
            with db() as c:
                c.execute('BEGIN')
                row=c.execute(f'SELECT * FROM {table} WHERE id=? AND project_id=?'+(' AND deleted_at IS NULL' if kind=='creations' else ''),(ident,project_id)).fetchone()
                if not row:raise Error('内容不存在',404)
                result=workspace.source_view(c,row) if kind=='sources' else workspace.creation_view(c,row,review_facts=True) if kind=='creations' else dict(row)
            return self.send(result)
        if path == "/api/analyze" and method == "POST":
            entry = data.get("entry", "single")
            text = str(data.get("text", "")).strip()
            if entry not in ("single", "batch", "creator", "keyword") or not text:
                raise Error("请输入要拆解的内容")
            texts = (
                [x.strip() for x in text.splitlines() if x.strip()]
                if entry == "batch"
                else [text]
            )
            if len(texts) > setting("limits")["batch"]:
                raise Error("超出批量上限")
            transcript = data.get("transcript", "")
            if not isinstance(transcript, str) or len(transcript) > 20000:
                raise Error("口播文字最多 20000 字")
            ps = [
                adapters.platform(x)
                if entry != "keyword"
                else data.get("platform", "xhs")
                for x in texts
            ]
            if any(p not in ("xhs", "douyin") for p in ps):
                raise Error("不支持的平台")
            with db() as c:
                balance = c.execute(
                    "SELECT balance FROM credit_accounts WHERE user_id=?", (u["id"],)
                ).fetchone()[0]
            if balance < sum(
                jobs.task_cost("analyze", {"entry": entry})[1] for _ in texts
            ):
                raise Error("积分不足以执行此批任务")
            ids = jobs.submit_many(
                u["id"],
                project_id,
                "analyze",
                [
                    {
                        "text": text,
                        "entry": entry,
                        "platform": p,
                        "transcript": transcript.strip() if entry == "single" else "",
                    }
                    for text, p in zip(texts, ps)
                ],
            )
            return self.send({"task_ids": ids}, 202)
        if path == "/api/questions" and method == "GET":
            try:
                offset = int(q.get("offset", ["0"])[0])
                if not 0 <= offset <= 500:
                    raise ValueError()
            except ValueError:
                raise Error("问题分页无效")
            with db() as c:
                items = questions.saved(c, project_id, 21, offset)
                feedback = questions.feedback(c, project_id) if offset == 0 else []
            return self.send({"items": items[:20], "more": len(items) > 20, "feedback": feedback})
        if path == "/api/questions" and method == "POST":
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                ident = questions.save(c, project_id, data.get("observation"))
                resource_limits.check_storage(c, u["id"])
            return self.send({"id": ident})
        question_match = re.fullmatch(r"/api/questions/([a-f0-9]+)", path)
        if question_match and method in ("POST", "DELETE"):
            ident = question_match.group(1)
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                if not c.execute("SELECT 1 FROM question_observations WHERE id=? AND project_id=?", (ident, project_id)).fetchone():
                    raise Error("问题记录不存在", 404)
                if method == "DELETE":
                    c.execute("DELETE FROM question_observations WHERE id=? AND project_id=?", (ident, project_id))
                else:
                    questions.save(c, project_id, data.get("observation"), ident)
                    resource_limits.check_storage(c, u["id"])
            return self.send({"ok": True})
        if path == "/api/create" and method == "POST":
            with db() as c:
                source = c.execute(
                    "SELECT * FROM source_contents WHERE id=? AND project_id=?",
                    (data.get("source_id"), project_id),
                ).fetchone()
            if not source:
                raise Error("请先选择参考内容", 404)
            if json.loads(source["data"]).get("kind") == "brief":
                raise Error("请从自主创作主题点击再来一批")
            for field in ("requirements", "temporary"):
                if (
                    not isinstance(data.get(field, ""), str)
                    or len(data.get(field, "")) > 100000
                ):
                    raise Error("创作要求与临时资料必须是最多 100000 字的文本")
            selected = data.get("assets", [])
            if not isinstance(selected, list) or any(
                not isinstance(x, str) for x in selected
            ):
                raise Error("资料选择格式不正确")
            with db() as c:
                available = {
                    r["id"]
                    for r in c.execute(
                        "SELECT id FROM assets WHERE project_id=?", (project_id,)
                    )
                }
            if data.get("again") and "assets" not in data:
                # 只继承成功任务，临时资料仅在尚未过期时复用。
                given = data
                with db() as c:
                    last = next(
                        (
                            {**json.loads(r["payload"]), "temporary": content_quality.reusable_temporary(json.loads(r["payload"]), r["updated_at"], setting("limits").get("temporary_ttl_hours", 24))}
                            for r in c.execute(
                                "SELECT payload,updated_at FROM tasks WHERE project_id=? AND kind='create' AND state='SUCCEEDED' ORDER BY created_at DESC,rowid DESC",
                                (project_id,),
                            )
                            if json.loads(r["payload"]).get("source_id") == source["id"]
                        ),
                        {},
                    )
                selected = [a for a in last.get("assets", []) if a in available]
                data = {
                    "source_id": source["id"],
                    "assets": selected,
                    "requirements": data.get("requirements", last.get("requirements", "")),
                    "creative_mode": data.get("creative_mode", last.get("creative_mode", "auto")),
                    "temporary": data.get("temporary", last.get("temporary", "")),
                    "goal": data.get("goal", last.get("goal", "leads")),
                    "observation": data.get("observation"),
                    "observation_id": last.get("observation_id"),
                    "feedback_account_id": data.get("feedback_account_id", last.get("feedback_account_id")),
                    "feedback_window": data.get("feedback_window",last.get("feedback_window")),
                }
                # 追加生成时沿用客户端对追问的显式选择
                for flag in ("skip_question", "answer"):
                    if flag in given:
                        data[flag] = given[flag]
            if any(x not in available for x in selected):
                raise Error("所选资料不存在或不属于当前项目")
            payload = {
                k: data.get(k, default)
                for k, default in [
                    ("source_id", ""),
                    ("assets", []),
                    ("requirements", ""),
                    ("temporary", ""),
                    ("goal", "leads"),
                ]
            }
            payload["creative_mode"] = ad_ideas.mode(data.get("creative_mode", "auto"))
            if data.get("feedback_window") is not None:
                if data["feedback_window"] not in ("off","24h","7d","30d"):
                    raise Error("请选择有效的观察期")
                payload["feedback_window"]=data["feedback_window"]
            if data.get("feedback_account_id"):
                with db() as c:
                    payload['feedback_account_id'] = result_imports.account(c, project_id, data['feedback_account_id'])
            payload["observation"] = questions.clean(data.get("observation"))
            if isinstance(data.get("observation_id"), str):
                with db() as c:
                    if c.execute("SELECT 1 FROM question_observations WHERE id=? AND project_id=?", (data["observation_id"], project_id)).fetchone():
                        payload["observation_id"] = data["observation_id"]
            payload["goal"] = content_quality.goal(payload["goal"])
            if setting("mode") != "demo" and not selected and not payload["temporary"].strip():
                raise Error("请提供自己的产品或服务资料，参考内容不能代替你的业务事实")
            question = None
            if not data.get("skip_question"):
                with db() as c:
                    rows = jobs.selected_assets(c, project_id, selected, text_only=True)
                question = intake.blocking_question(payload["goal"], rows, payload["temporary"], payload["observation"])
            if question:
                if data.get("answer") is None:
                    return self.send({"ask": question})
                intake.apply_answer(payload, question["id"], data["answer"])
            return self.send(
                {"task_ids": [jobs.submit(u["id"], project_id, "create", payload)]}, 202
            )
        if path == "/api/original" and method == "POST":
            for field in ("requirements", "temporary"):
                if (
                    not isinstance(data.get(field, ""), str)
                    or len(data.get(field, "")) > 100000
                ):
                    raise Error("创作要求与临时资料必须是最多 100000 字的文本")
            brief_id = data.get("brief_id")
            if brief_id is not None and not isinstance(brief_id, str):
                raise Error("自主创作主题格式不正确")
            selected = data.get("assets", [])
            if not isinstance(selected, list) or any(
                not isinstance(x, str) for x in selected
            ):
                raise Error("资料选择格式不正确")
            with db() as c:
                available = {
                    r["id"]
                    for r in c.execute(
                        "SELECT id FROM assets WHERE project_id=?", (project_id,)
                    )
                }
                old_brief = None
                if brief_id:
                    row = c.execute(
                        "SELECT data FROM source_contents WHERE id=? AND project_id=?",
                        (brief_id, project_id),
                    ).fetchone()
                    old_brief = json.loads(row["data"]) if row else None
                    if not old_brief or old_brief.get("kind") != "brief":
                        raise Error("自主创作主题不存在", 404)
            if old_brief:
                brief = {
                    k: old_brief.get(k, "") for k in ("platform", "topic", "keyword")
                }
                brief["goal"] = data.get("goal", old_brief.get("goal", "leads"))
                if brief['platform'] in overseas.PLATFORMS:
                    brief.update({k:old_brief[k] for k in ('language','market','duration','reference_snapshot') if k in old_brief})
                if not selected and "assets" not in data:
                    # 再来一批：沿用上次仍然存在的资料选择
                    selected = [a for a in old_brief.get("assets", []) if a in available]
                requirements = data.get("requirements", old_brief.get("requirements", ""))
                if "temporary" not in data:
                    with db() as c:
                        last = next(({**json.loads(r["payload"]), "temporary": content_quality.reusable_temporary(json.loads(r["payload"]), r["updated_at"], setting("limits").get("temporary_ttl_hours", 24))} for r in c.execute(
                            "SELECT payload,updated_at FROM tasks WHERE project_id=? AND kind='original' AND state='SUCCEEDED' ORDER BY created_at DESC,rowid DESC",
                            (project_id,),
                        ) if json.loads(r["payload"]).get("source_id") == brief_id), {})
                    data["temporary"] = last.get("temporary", "")
            else:
                if any(not isinstance(data.get(k, ""), str) for k in ("topic", "keyword")):
                    raise Error("创作主题与搜索词必须是文本")
                brief = {
                    "platform": data.get("platform"),
                    "topic": str(data.get("topic", "")).strip(),
                    "keyword": str(data.get("keyword", "")).strip()[:60],
                    "goal": data.get("goal", "leads"),
                }
                if brief["platform"] not in ("xhs", "douyin", *overseas.PLATFORMS):
                    raise Error("请选择支持的创作平台")
                if not 2 <= len(brief["topic"]) <= 200:
                    raise Error("请填写 2 到 200 字的创作主题")
                requirements = data.get("requirements", "")
            brief["creative_mode"] = ad_ideas.mode(data.get("creative_mode", (old_brief or {}).get("creative_mode", "auto")))
            feedback_account = data.get('feedback_account_id', (old_brief or {}).get('feedback_account_id'))
            period = data.get('feedback_window',(old_brief or {}).get('feedback_window'))
            if period is not None:
                if period not in ("off","24h","7d","30d"):
                    raise Error("请选择有效的观察期")
                brief["feedback_window"]=period
            if feedback_account:
                with db() as c:
                    brief['feedback_account_id'] = result_imports.account(c, project_id, feedback_account)
            if requested_overseas and brief['platform'] not in overseas.PLATFORMS:
                raise Error('这个主题属于国内创作，请从对应入口继续')
            if brief['platform'] in overseas.PLATFORMS:
                brief['language']=data.get('language',brief.get('language','en-zh'))
                brief['market']=overseas_library.text(data.get('market',brief.get('market','United States')),'目标市场',60,True)
                brief['duration']=data.get('duration',brief.get('duration',12))
                if brief['language'] not in overseas.LANGUAGES: raise Error('请选择支持的台词语言')
                if type(brief['duration']) is not int or not 5<=brief['duration']<=60: raise Error('目标时长须为5–60秒的整数')
                if data.get('reference_id') is not None:
                    ident=overseas_library.text(data['reference_id'],'参考创意ID',80)
                    brief['reference_snapshot']=overseas_library.reference(project_id,ident) if ident else None
                    if ident and not brief['reference_snapshot']: raise Error('参考创意不存在或不属于当前项目',404)
            brief["goal"] = content_quality.goal(brief["goal"])
            if any(x not in available for x in selected):
                raise Error("所选资料不存在或不属于当前项目")
            temporary = data.get("temporary", "")
            if not selected and not temporary.strip() and brief['platform'] not in overseas.PLATFORMS:
                raise Error("自主创作需要依据：请至少选择一份项目资料或填写临时资料")
            payload = {
                "source_id": brief_id or uid(),
                "brief": brief,
                "observation": questions.clean(data.get("observation")),
                "observation_id": old_brief.get("observation_id") if old_brief else None,
                "assets": selected,
                "requirements": requirements,
                "temporary": temporary,
            }
            question = None
            if brief["platform"] in ("xhs", "douyin") and not data.get("skip_question"):
                with db() as c:
                    rows = jobs.selected_assets(c, project_id, selected, text_only=True)
                question = intake.blocking_question(brief["goal"], rows, temporary, payload["observation"])
            if question:
                if data.get("answer") is None:
                    return self.send({"ask": question})
                intake.apply_answer(payload, question["id"], data["answer"])
            return self.send(
                {
                    "task_ids": [jobs.submit(u["id"], project_id, "original", payload)],
                    "brief_id": payload["source_id"],
                },
                202,
            )
        if (
            path in ("/api/cover", "/api/cover/plan", "/api/cover/preview")
            and method == "POST"
        ):
            with db() as c:
                output = c.execute(
                    "SELECT * FROM creation_outputs WHERE id=? AND project_id=? AND deleted_at IS NULL",
                    (data.get("creation_id"), project_id),
                ).fetchone()
            if not output:
                raise Error("稿件不存在", 404)
            output_data = json.loads(output["data"])
            if path == "/api/cover/plan":
                with db() as c:
                    plan = covers.plan(output_data, draft_sources.for_creation(c, output["id"], project_id))
                    plan["photos"], removed = pack_library.cover_choices(c, project_id)
                available = {photo["id"] for photo in plan["photos"]}
                plan["brief"]["asset_id"] = next(
                    (
                        i
                        for i in output_data.get("image_asset_ids", [])
                        if i in available
                    ),
                    "",
                )
                plan["needs_photo_choice"] = bool(removed.intersection(output_data.get("image_asset_ids", [])))
                return self.send(plan)
            brief = data.get("brief")
            if brief is None:
                if data.get("direction") not in covers.LEGACY:
                    raise Error("请选择封面方向")
                brief = {"style": covers.LEGACY[data["direction"]]}
            photo_id = brief.get("asset_id") if isinstance(brief, dict) else None
            with db() as c:
                assets = c.execute("SELECT * FROM assets WHERE project_id=? AND id=? AND kind='图片'",
                                   (project_id, photo_id)).fetchall() if isinstance(photo_id, str) and photo_id else []
                prepared = covers.prepare(output_data, brief, assets)
                pack_library.check_cover(c, project_id, prepared)
                if (not photo_id and output_data.get("image_asset_ids") and data.get("text_only") is not True
                        and pack_library.cover_choices(c, project_id)[1].intersection(output_data["image_asset_ids"])):
                    raise editing.EditError("原照片不可用于交付，请重新选择照片或选择不使用图片", 409)
                warnings = publish_pack.cover_issues(c, project_id, output["id"], prepared["brief"])
                if warnings and path == "/api/cover":
                    raise editing.EditError(warnings[0], 409)
            preview = covers.render(prepared, final=path == "/api/cover")
            if path == "/api/cover/preview":
                if warnings:
                    preview["validation"]["ready"] = False
                    preview["validation"]["warnings"] = warnings + preview["validation"]["warnings"]
                return self.send(preview)
            return self.send(
                {
                    "task_ids": [
                        jobs.submit(
                            u["id"],
                            project_id,
                            "cover",
                            {
                                "creation_id": output["id"],
                                "source_id": output["source_id"],
                                "prepared": prepared,
                            },
                        )
                    ]
                },
                202,
            )
        if path == "/api/assets" and method == "POST":
            if not isinstance(data.get('name'),str) or not isinstance(data.get('content'),str):
                raise Error('资料名称和内容必须为文字')
            if data.get('kind','品牌资料') not in ('品牌资料','产品信息','受众画像','禁用词','账号','图片','其他'):
                raise Error('资料类型无效')
            name = data['name'].strip()
            content = data['content']
            if not name or not content:
                raise Error("请填写资料名称与内容")
            if data.get('kind')!='图片' and len(content)>resource_limits.MAX_TEXT_CHARS:
                raise Error('文本资料最多 100000 字')
            if data.get("kind") == "图片":
                covers.prepare(
                    {"title": "图片校验"},
                    {"asset_id": "upload"},
                    [
                        {
                            "id": "upload",
                            "kind": "图片",
                            "name": name,
                            "content": content,
                        }
                    ],
                )
            ident = uid()
            with db() as c:
                c.execute('BEGIN IMMEDIATE')
                resource_limits.check_storage(c,u['id'],len(content.encode()))
                resource_limits.check_asset_capacity(c, u['id'])
                c.execute(
                    "INSERT INTO assets VALUES (?,?,?,?,?,?)",
                    (
                        ident,
                        project_id,
                        name[:120],
                        data.get("kind", "品牌资料"),
                        content,
                        now(),
                    ),
                )
            if data.get("kind", "品牌资料") in FACT_KINDS and content.strip():
                queue_facts(u["id"], project_id, ident)
            return self.send({"id": ident})
        match = re.fullmatch(r"/api/assets/([a-f0-9]+)/facts", path)
        if match and method == "POST":
            ident = match.group(1)
            with db() as c:
                asset = c.execute(
                    "SELECT kind, length(content) AS chars FROM assets WHERE id=? AND project_id=?",
                    (ident, project_id),
                ).fetchone()
            if not asset:
                raise Error("资料不存在", 404)
            if asset["kind"] not in FACT_KINDS or not asset["chars"]:
                raise Error("这份资料没有可整理的文字内容")
            return self.send(
                {"task_ids": [jobs.submit(u["id"], project_id, "facts", {"asset_id": ident})]},
                202,
            )
        match = re.fullmatch(r"/api/creations/([a-f0-9]+)/apply-rewrite", path)
        if match and method == "POST":
            return self.send(jobs.apply_rewrite(u["id"], project_id, match.group(1),
                                                data.get("task_id"), data.get("revision")))
        match = re.fullmatch(r"/api/creations/([a-f0-9]+)/rewrite", path)
        if match and method == "POST":
            ident = match.group(1)
            mode = data.get("mode") or "targeted"
            if mode not in ("targeted", "redteam"):
                raise Error("不支持的重写模式")
            field = data.get("field")
            if "field" in data and (mode != "targeted" or not isinstance(field, str) or field not in adapters.REWRITE_LABELS):
                raise Error("请选择一个支持定向重写的字段")
            if type(data.get("preview", False)) is not bool:
                raise Error("请确认是否先预览改动")
            instruction = data.get("instruction")
            if mode == "targeted":
                if not isinstance(instruction, str) or not 2 <= len(instruction.strip()) <= 500:
                    raise Error("请用 2 到 500 字写清这次要改什么")
                clean_instruction = instruction.strip()
            else:
                if instruction is not None and (not isinstance(instruction, str) or len(instruction.strip()) > 500):
                    raise Error("补充侧重最多 500 字")
                clean_instruction = (instruction or "").strip()
            if type(data.get("revision")) is not int or data["revision"] < 0:
                raise Error("缺少有效版本号，请重新打开稿件")
            with db() as c:
                row = editing.creation(c, ident, project_id)
                if row["platform"] not in ("xhs", "douyin"):
                    raise Error("定向重写目前支持小红书与抖音稿件")
                if field in ("comments", "script") and not json.loads(row["data"]).get(
                    "comment_layout" if field == "comments" else field
                ):
                    raise Error("当前稿件没有这个字段")
                if production.locked(c, ident):
                    raise Error("已发布或已记录效果的稿件保留原文，请另行创作新稿", 409)
                if editing.revision(c, ident) != data["revision"]:
                    raise Error("稿件已在其他页面更新，请重新打开最新版本", 409)
                digest = draft_sources.signature(c, ident, project_id, row["task_id"])
                if data.get("source_digest", digest) != digest:
                    raise Error("业务资料已变化，请重新核对后改写", 409)
            rewrite_payload = {
                "creation_id": ident,
                "revision": data["revision"],
                "instruction": clean_instruction,
                "platform": row["platform"],
            }
            if data.get("preview") or "source_digest" in data:
                rewrite_payload["source_digest"] = digest
            if field:
                rewrite_payload["field"] = field
            if data.get("preview"):
                rewrite_payload["preview"] = True
            if mode == "redteam":
                rewrite_payload["mode"] = "redteam"
            return self.send(
                {
                    "task_ids": [
                        jobs.submit(
                            u["id"],
                            project_id,
                            "rewrite",
                            rewrite_payload,
                        )
                    ]
                },
                202,
            )
        match = re.fullmatch(r"/api/creations/([a-f0-9]+)/ready", path)
        if match and method == "POST":
            return self.send(editing.confirm_ready(match.group(1), project_id, data.get("revision"), data.get("source_digest")))
        match = re.fullmatch(r"/api/creations/([a-f0-9]+)/(revisions|edit|restore)", path)
        if match:
            ident, operation = match.groups()
            if operation == "revisions" and method == "GET":
                return self.send(editing.history(ident, project_id))
            if operation in ("edit", "restore") and method == "POST":
                if operation == "restore" and type(data.get("restore_revision")) is not int:
                    raise Error("请选择要恢复的版本")
                return self.send(editing.save(ident, project_id, data.get("revision"),
                                             changes=data.get("changes"),
                                             edit_minutes=data.get("edit_minutes"),
                                             restore=data.get("restore_revision") if operation == "restore" else None))
            raise Error("不支持的操作", 405)
        match = re.fullmatch(r"/api/(sources|creations|assets)/([a-f0-9]+)", path)
        if match and method in ("PATCH", "DELETE"):
            kind, ident = match.groups()
            table = {
                "sources": "source_contents",
                "creations": "creation_outputs",
                "assets": "assets",
            }[kind]
            refine_asset = False
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                if not c.execute(
                    f"SELECT 1 FROM {table} WHERE id=? AND project_id=?",
                    (ident, project_id),
                ).fetchone():
                    raise Error("内容不存在", 404)
                if method == "DELETE":
                    if kind == "creations":
                        c.execute(
                            "UPDATE creation_outputs SET deleted_at=? WHERE id=?",
                            (now(), ident),
                        )
                        c.execute(
                            "UPDATE tasks SET result=json_remove(result,'$.preview','$.redteam_review') "
                            "WHERE project_id=? AND kind='rewrite' AND state='SUCCEEDED' "
                            "AND json_extract(payload,'$.creation_id')=? AND json_type(result,'$.preview') IS NOT NULL",
                            (project_id, ident),
                        )
                    elif kind == "assets":
                        asset = dict(c.execute('SELECT * FROM assets WHERE id=?', (ident,)).fetchone())
                        facts = [dict(r) for r in c.execute('SELECT * FROM asset_facts WHERE asset_id=?', (ident,))]
                        c.execute('INSERT INTO asset_trash VALUES (?,?,?,?)', (ident, project_id, dumps({'asset': asset, 'facts': facts}), now()))
                        c.execute("DELETE FROM asset_facts WHERE asset_id=?", (ident,))
                        c.execute("DELETE FROM assets WHERE id=?", (ident,))
                    else:
                        c.execute(
                            "UPDATE source_contents SET saved=0 WHERE id=?", (ident,)
                        )
                elif kind == "assets":
                    if not isinstance(data.get('name'),str) or not isinstance(data.get('content'),str) or data.get('kind','品牌资料') not in ('品牌资料','产品信息','受众画像','禁用词','账号','图片','其他'):
                        raise Error('资料名称、类型或内容格式无效')
                    if not data.get("name") or not data.get("content"):
                        raise Error("资料名称和内容不能为空")
                    if data.get("kind") == "图片":
                        covers.prepare(
                            {"title": "图片校验"},
                            {"asset_id": "upload"},
                            [
                                {
                                    "id": "upload",
                                    "kind": "图片",
                                    "name": data["name"],
                                    "content": data["content"],
                                }
                            ],
                        )
                    if not isinstance(data['content'],str) or not isinstance(data['name'],str) or len(data['name'])>120:
                        raise Error('资料名称或内容格式无效')
                    if data.get('kind')!='图片' and len(data['content'])>resource_limits.MAX_TEXT_CHARS:
                        raise Error('文本资料最多 100000 字')
                    old_size, same_source = c.execute(
                        'SELECT length(CAST(content AS BLOB)),name=? AND kind=? AND content=? FROM assets WHERE id=?',
                        (data['name'],data.get('kind','品牌资料'),data['content'],ident)).fetchone()
                    resource_limits.check_storage(c,u['id'],len(data['content'].encode())-old_size)
                    if not same_source:
                        c.execute('DELETE FROM asset_facts WHERE asset_id=?',(ident,))
                    c.execute(
                        "UPDATE assets SET name=?,kind=?,content=? WHERE id=?",
                        (
                            data["name"],
                            data.get("kind", "品牌资料"),
                            data["content"],
                            ident,
                        ),
                    )
                    if data.get("kind", "品牌资料") in FACT_KINDS and data["content"].strip():
                        refine_asset = True
                else:
                    c.execute(
                        f"UPDATE {table} SET saved=? WHERE id=?",
                        (int(bool(data.get("saved"))), ident),
                    )
            # 事务外排队，避免嵌套写锁
            if refine_asset:
                queue_facts(u["id"], project_id, ident)
            return self.send({"ok": True})
        if path == '/api/results/template' and method == 'GET':
            with db() as c:
                content = result_imports.template(c, project_id, q.get('account_id', [''])[0], q.get('platform', [''])[0])
            return self.send(content, content_type='text/csv; charset=utf-8', headers={'Content-Disposition': 'attachment; filename="daolook-results.csv"'})
        if path in ('/api/results/preview', '/api/results/import') and method == 'POST':
            apply = path.endswith('/import')
            with db() as c:
                c.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
                result, pending, stamp = result_imports.plan(c, project_id, data.get('account_id'), data.get('platform'), data.get('csv'))
                if apply:
                    if not result['valid']:
                        raise Error('文件中有未解决的记录，请重新预览', 409)
                    token = data.get('token')
                    same_scope = isinstance(token,str) and re.fullmatch(r'[a-f0-9]{64}\.[a-f0-9]{64}',token) and token[:64] == result['token'][:64]
                    if not same_scope or (pending and token != result['token']):
                        raise Error('记录或文件已变化，请重新预览', 409)
                    for cid, values in pending.items():
                        c.execute('INSERT OR REPLACE INTO creation_results VALUES (?,?,?,?)', (cid, project_id, dumps(values), stamp))
                        pack_studio.feedback(c,project_id,cid)
                    resource_limits.check_storage(c, u['id'])
            return self.send(result)
        match = re.fullmatch(r"/api/results/([a-f0-9]+)", path)
        if match and method == "POST":
            ident = match.group(1)
            results = content_quality.clean_results(data.get("results"))
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                row = c.execute("SELECT f.data,f.updated_at,k.status,k.published_at,b.traffic_type FROM creation_outputs o "
                                "LEFT JOIN creation_results f ON f.creation_id=o.id LEFT JOIN creation_tracking k ON k.creation_id=o.id "
                                "LEFT JOIN publication_bindings b ON b.creation_id=o.id AND b.account_id=k.account_id "
                                "WHERE o.id=? AND o.project_id=? AND o.deleted_at IS NULL", (ident, project_id)).fetchone()
                if not row:
                    raise Error("稿件不存在", 404)
                previous = json.loads(row['data'] or '{}')
                if not production.has_results(previous):
                    previous = {}
                if 'expected_updated_at' in data and data['expected_updated_at'] != (row['updated_at'] if previous else None):
                    raise Error("效果记录已更新，请重新打开后填写", 409)
                if 'expected_published_at' in data and data['expected_published_at'] != row['published_at']:
                    raise Error("发布时间已变化，请重新打开后填写", 409)
                stamp = now()
                if row['status']=='published':
                    production.publication_time(row['published_at'])
                    result_imports.validate_spend(row['traffic_type'], results)
                merged = production.merge_result(previous, results, data.get('window','lifetime'),
                                                 row['published_at'] if row['status']=='published' else None, stamp)
                clear_note = data.get('clear_note') is True and not results['note'] and bool(previous.get('note'))
                if clear_note:
                    merged['note'] = ''
                saved = (clear_note or production.has_results(results)) and merged != previous
                if saved:
                    if production.has_results(merged):
                        c.execute("INSERT OR REPLACE INTO creation_results VALUES (?,?,?,?)", (ident, project_id, dumps(merged), stamp))
                        pack_studio.feedback(c,project_id,ident)
                    else:
                        c.execute("DELETE FROM creation_results WHERE creation_id=?", (ident,))
                    resource_limits.check_storage(c,u["id"])
            return self.send({"ok": True, "saved": saved})
        exports = re.fullmatch(r"/api/tracking/([a-f0-9]+)/exports", path)
        if exports and method == "GET":
            with db() as c:
                c.execute("BEGIN")
                if 'version' in q:
                    content = pack_studio.export_thumbnail(c, project_id, exports[1], q['version'][0], q.get('role',['cover'])[0])
                else:
                    content = pack_studio.exported_packs(c, project_id, exports[1])
            if 'version' in q:
                return self.send(content.encode(), content_type='image/svg+xml',
                                 headers={'Content-Security-Policy':"default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox"})
            return self.send(content)
        match = re.fullmatch(r"/api/tracking/([a-f0-9]+)", path)
        if match and method == "POST":
            ident = match.group(1)
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                draft = editing.creation(c, ident, project_id)
                revision = editing.revision(c, ident)
                if 'expected_revision' in data or ('expected_tracking' in data and data.get('status') == 'published'):
                    if type(data.get('expected_revision')) is not int or data['expected_revision'] != revision:
                        raise Error("稿件版本已变化，请重新核对发布稿", 409)
                if 'expected_source_digest' in data and data['expected_source_digest'] != draft_sources.signature(
                        c, ident, project_id, draft['task_id']):
                    raise Error("稿件依据已变化，请重新核对发布稿", 409)
                row = c.execute(
                    "SELECT * FROM creation_tracking WHERE creation_id=?", (ident,)
                ).fetchone()
                if 'expected_tracking' in data and data['expected_tracking'] != (row['updated_at'] if row else None):
                    raise Error('发布信息已更新，请重新打开',409)
                cur = {
                    "status": row["status"] if row else "draft",
                    "account_id": row["account_id"] if row else None,
                    "published_at": row["published_at"] if row else None,
                    "checklist": json.loads(row["checklist"] or "{}") if row else {},
                }
                if "status" in data:
                    if data["status"] not in production.STATUSES:
                        raise Error("工序状态无效")
                    cur["status"] = data["status"]
                    if data["status"] == "draft":
                        cur["published_at"] = None
                        cur["checklist"] = {}
                    elif not cur["published_at"]:
                        cur["published_at"] = now()
                if cur["status"] == "published":
                    cur["published_at"] = production.publication_time(data.get("published_at", cur["published_at"]))
                prior_pack = row['pack_version'] if row and row['published_revision'] == revision else 'unknown'
                pack_version = data.get('pack_version', prior_pack)
                if pack_version != prior_pack:
                    if cur["status"] != "published" or not isinstance(pack_version, str):
                        raise Error("请核对实际发布的图组")
                    if pack_version not in ('unknown', 'none'):
                        for role in pack_studio.ROLES:
                            pack_studio.export_thumbnail(c, project_id, ident, pack_version, role)
                    if prior_pack != 'unknown' and c.execute(
                            "SELECT 1 FROM pack_events WHERE creation_id=? AND kind='feedback'", (ident,)).fetchone():
                        raise Error("已有反馈关联到原图组，不能将反馈转给其他图组", 409)
                if "account_id" in data:
                    account = data["account_id"] or None
                    if account and not c.execute(
                        "SELECT 1 FROM assets WHERE id=? AND project_id=? AND kind='账号'",
                        (account, project_id),
                    ).fetchone():
                        raise Error("账号不存在，请先在项目资料里添加「账号」")
                    cur["account_id"] = account
                result_imports.bind(c, ident, project_id, cur, data, row)
                if "checklist" in data:
                    cur["checklist"] = production.clean_checklist(data["checklist"])
                c.execute(
                    "INSERT OR REPLACE INTO creation_tracking(creation_id,project_id,status,account_id,published_at,checklist,updated_at,published_revision,pack_version) VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        ident,
                        project_id,
                        cur["status"],
                        cur["account_id"],
                        cur["published_at"],
                        dumps(cur["checklist"]),
                        now(),
                        revision if cur['status']=='published' else (row['published_revision'] if row else None),
                        pack_version,
                    ),
                )
                if pack_version not in ('unknown','none'):
                    pack_studio.feedback(c, project_id, ident)
                row = c.execute(
                    "SELECT * FROM creation_tracking WHERE creation_id=?", (ident,)
                ).fetchone()
                resource_limits.check_storage(c,u["id"])
                view = production.row_view(row, result_imports.binding(c, ident))
            return self.send(view)
        if path == "/api/export":
            return self.export(project_id, q.get("format", ["csv"])[0])
        raise Error("接口不存在", 404)

    def remake_api(self, method, path, q, data, project, user):
        if path == '/api/remakes' and method == 'GET':
            return self.send(remakes.list_works(project))
        if path == '/api/remakes' and method == 'POST':
            return self.send({'id': remakes.create(user, project, data)}, 201)
        if path == '/api/remakes/upload' and method == 'POST':
            if not VIDEO_UPLOADS.acquire(blocking=False):
                raise Error('其他视频正在上传，请稍后重试', 429)
            try:
                size = int(self.headers.get('Content-Length', 0))
                with db() as c:
                    resource_limits.check_storage(c, user, size)
                self.read_deadline.cancel()
                self.read_deadline = threading.Timer(120, self.expire_read)
                self.read_deadline.daemon = True
                self.read_deadline.start()
                raw = self.rfile.read(size)
                self.read_deadline.cancel()
                if len(raw) != size:
                    raise Error('视频上传未完成')
                return self.send({'id': remakes.create(user, project, {'title': q.get('title', ['本地原片'])[0]}, raw)}, 201)
            finally:
                VIDEO_UPLOADS.release()
        if path == '/api/remake-actors' and method == 'POST':
            return self.send({'id': remakes.create_actor(user, project, data)}, 201)
        actor = re.fullmatch(r'/api/remake-actors/([a-f0-9]{32}|example)(/photo)?', path)
        if actor and actor[2] and method in ('GET', 'HEAD'):
            with db() as c:
                person = remakes.actor_for(c, project, actor[1], setting('mode') == 'demo')
            return self.send(person['photo'], content_type='image/jpeg')
        if actor and not actor[2] and method == 'DELETE':
            remakes.delete_actor(project, actor[1])
            return self.send({'ok': True})
        match = re.fullmatch(r'/api/remakes/([a-f0-9]{32})(?:/(analyze|board|render|variant|prompt-pack|media/[^/]+))?', path)
        if not match:
            raise Error('复刻入口不存在', 404)
        ident, action = match.groups()
        if not action and method == 'GET':
            return self.send(remakes.detail(project, ident))
        if not action and method == 'PATCH':
            remakes.update_board(project, ident, data)
            return self.send(remakes.detail(project, ident))
        if not action and method == 'DELETE':
            remakes.delete(project, ident, data.get('revision'))
            return self.send({'ok': True})
        if action == 'variant' and method == 'POST':
            return self.send({'id': remakes.variant(user,project,ident,data)}, 201)
        if action in ('analyze', 'board', 'render') and method == 'POST':
            payload = {'remake_id': ident, 'revision': data.get('revision')}
            if action == 'analyze':
                payload['transcript'] = str(data.get('transcript') or '').strip()[:12000]
            if action == 'board':
                payload['actor_id'] = data.get('actor_id')
                payload['garment_asset_id'] = data.get('garment_asset_id')
            if action == 'render':
                payload['sound'] = data.get('sound')
                payload['motion'] = data.get('motion', False)
            task = jobs.submit(user, project, 'remake_'+action, payload)
            return self.send({'task_id': task}, 202)
        if action == 'prompt-pack' and method == 'GET':
            return self.send(remakes.prompt_pack(project, ident), content_type='application/zip',
                             headers={'Content-Disposition': 'attachment; filename="daolook-storyboard.zip"'})
        if action and action.startswith('media/') and method in ('GET', 'HEAD'):
            return self.remake_media(project, ident, action[6:], q.get('download') == ['1'])
        raise Error('不支持的复刻操作', 405)

    def remake_media(self, project, ident, slot, download, review=None):
        if not remakes.PUBLIC_SLOTS.fullmatch(slot):
            raise Error('素材不存在', 404)
        with db() as c:
            c.execute('BEGIN')
            if review:
                assignment, _ = workbench.assigned(c, *review)
                if not assignment["movie"] or slot != "final":
                    raise Error("没有可审阅的成片", 404)
                project, ident = assignment["project_id"], assignment["movie"]
            row = c.execute('SELECT m.rowid,length(m.bytes) FROM remake_media m JOIN video_remakes w '
                            'ON w.id=m.remake_id WHERE w.project_id=? AND w.id=? AND m.slot=?',
                            (project, ident, slot)).fetchone()
            if not row:
                raise Error('素材不存在', 404)
            remakes.row_for(c,project,ident)
            rowid, size = row
            mime = 'video/mp4' if slot in ('original','final') or slot.startswith('motion-') else 'image/jpeg'
            headers = {'Accept-Ranges': 'bytes'}
            if download:
                headers['Content-Disposition'] = 'attachment; filename="daolook-'+slot+('.mp4"' if mime=='video/mp4' else '.jpg"')
            start, end, status = 0, size-1, 200
            requested = self.headers.get('Range')
            if requested:
                span = re.fullmatch(r'bytes=(\d{0,16})-(\d{0,16})', requested)
                if span and any(span.groups()):
                    start = int(span[1]) if span[1] else max(0, size-int(span[2]))
                    end = min(size-1,int(span[2])) if span[1] and span[2] else size-1
                if not span or not any(span.groups()) or not 0 <= start <= end < size:
                    return self.send(b'', 416, {'Content-Range': 'bytes */'+str(size)}, mime)
                headers['Content-Range'] = f'bytes {start}-{end}/{size}'
                status = 206
            length = end-start+1
            body = b'' if self.command == 'HEAD' else c.execute('SELECT substr(bytes,?,?) FROM remake_media WHERE rowid=?',
                                                                  (start+1,length,rowid)).fetchone()[0]
        return self.send(body, status, headers, mime, body_length=length)

    def export(self, project, fmt):
        rows = [
            [
                "稿件ID",
                "平台",
                "参考链接",
                "内容方向",
                "岗位",
                "切角",
                "标题",
                "标题候选",
                "封面文案",
                "正文/脚本",
                "标签",
                "前三秒钩子",
                "分镜",
                "拍摄清单",
                "配图建议",
                "素材缺口",
                "评论布局",
                "投放说明",
                "生成批次",
                "模型",
                "Skill版本",
                "创建时间",
                "工序状态",
                "发布账号",
                "发布时间",
                "创作目标",
                "交付检查",
                "发布前待补充",
                "浏览次数",
                "有效咨询",
                "订单数",
                "推广花费",
                "效果备注",
                "效果记录时间",
                "海外目标市场", "台词语言", "目标时长（秒）", "完整口播", "口播中文翻译", "创新算子", "原创变化", "Hook备选", "循环结尾", "平台适配", "讨论问题",
                "第一秒画面", "观众误判", "公平伏笔", "结尾反转", "产品角色", "收尾方式", "出镜方式", "产品揭晓镜号", "产品揭晓", "制作路径", "成本依据",
                "创意", "AI镜头提示词", "视频屏幕文案", "屏幕文案中文翻译",
                "选题状态", "选题依据", "问题出处", "回答依据",
                "当前稿确认可发布时间",
                *(period + metric for period in ("24小时", "7天", "30天")
                  for metric in ("浏览次数", "有效咨询", "订单数", "推广花费")),
                "拍摄人数", "拍摄地点", "所需道具", "简化拍法",
                "品牌主张", "共用视觉记忆", "拍摄方式",
            ]
        ]
        with db() as c:
            c.execute("BEGIN")
            source_versions = {}
            for r in c.execute(
                "SELECT o.*,s.platform,s.url,s.data AS source_data,t.model,v.name AS skill_name,v.version AS skill_number,"
                "k.status AS track_status,k.published_at,a.name AS account_name,f.data AS result_data,f.updated_at AS result_time,cr.confirmed_at,cr.source_digest "
                "FROM creation_outputs o JOIN source_contents s ON s.id=o.source_id LEFT JOIN tasks t ON t.id=o.task_id "
                "LEFT JOIN skill_versions v ON v.id=o.skill_version LEFT JOIN creation_tracking k ON k.creation_id=o.id "
                "LEFT JOIN assets a ON a.id=k.account_id LEFT JOIN creation_results f ON f.creation_id=o.id "
                "LEFT JOIN creation_readiness cr ON cr.creation_id=o.id AND cr.revision=(SELECT COALESCE(MAX(revision),0) "
                "FROM creation_revisions WHERE creation_id=o.id) WHERE o.project_id=? AND o.deleted_at IS NULL ORDER BY o.created_at",
                (project,),
            ):
                d = json.loads(r["data"])
                confirmed = r["confirmed_at"]
                if r["track_status"] != "published" and (confirmed or editing.checks_expired(d)):
                    d = editing.with_current_facts(c, r["id"], project, d, r["platform"], editing.revision(c, r["id"]))
                    if (d.get("quality") or {}).get("blockers"):
                        confirmed = None
                src = json.loads(r["source_data"] or "{}")
                effect = json.loads(r["result_data"] or "{}")
                windows = production.current_windows(effect, r["published_at"])
                shoot = d.get("shoot_setup", {})
                bm = d.get("brand_memory") if isinstance(d.get("brand_memory"), dict) else {}
                rows.append(
                    [
                        r["id"],
                        d.get("target_platform") or r["platform"],
                        "自主创作：" + src.get("topic", "")
                        if src.get("kind") == "brief"
                        else r["url"],
                        d.get("direction", ""),
                        d.get("role", ""),
                        d.get("angle", ""),
                        d.get("title", ""),
                        " / ".join(d.get("titles", [])),
                        d.get("cover_text", ""),
                        d.get("body", ""),
                        " ".join(d.get("tags", [])),
                        d.get("hook", ""),
                        "\n".join(d.get("storyboard", [])),
                        "\n".join(d.get("shooting_list", [])),
                        "\n".join(d.get("image_suggestions", [])),
                        "\n".join(d.get("missing", [])),
                        comment_layout_text(d.get("comment_layout")),
                        adapters.PROMOTION_NOTE if d.get("direction") else "",
                        r["task_id"],
                        r["model"] or "",
                        f"{r['skill_name']} v{r['skill_number']}"
                        if r["skill_name"]
                        else r["skill_version"] or "",
                        r["created_at"],
                    ]
                    + tracking_columns(r)
                    + [content_quality.GOALS.get(d.get("goal"), ("",))[0],
                       {"checked": "基础检查通过，事实仍需核对", "needs_input": "发布前需补充", "review": "已编辑，事实仍需核对"}.get(d.get("quality", {}).get("status"), "历史稿件未检查"),
                       "\n".join(d.get("quality", {}).get("issues", [])),
                       *(effect.get(k, "") for k in ("views", "leads", "orders", "spend", "note")),
                        r["result_time"] or "",
                        d.get('overseas',{}).get('market',''),d.get('overseas',{}).get('language',''),d.get('overseas',{}).get('duration',''),
                        d.get('script',''),d.get('translation_zh',''),d.get('operator',''),d.get('innovation',''),
                        '\n'.join(f"{h.get('visual','')} | {h.get('line','')} | {h.get('translation_zh','')} | {h.get('sfx','')}" for h in d.get('hooks',[])),
                        d.get('loop',''),d.get('adaptation',''),'\n'.join(d.get('comments',[])),
                        *(d.get(k,'') for k in ('first_second','misread','clue','reveal','product_role','ending_type','casting','reveal_shot','product_reveal','production_method','cost_basis')),
                        d.get('concept',''), '\n\n'.join(f"镜头 {i+1}\n{s.get('ai_prompt','')}" for i,s in enumerate(d.get('shots',[]))),
                        *('\n'.join(f"{s.get('start','')}–{s.get('end','')}s | {s.get(k,'')}" for s in d.get('shots',[]) if s.get(k)) for k in ('screen_text','screen_text_zh')),
                        ("已修改，请复核原始依据" if d.get("topic_basis",{}).get("review_required") else
                         {"demo":"演示", "hypothesis":"待验证", "clue":"资料/市场线索，待验证", "sourced":"有来源记录，适用性待核对"}.get(d.get("topic_basis",{}).get("status"), "")),
                        dumps(d["topic_plan"]) if d.get("topic_plan") else "",
                        dumps(d["topic_basis"].get("sources",[])) if d.get("topic_basis") else "",
                        dumps(d["topic_basis"].get("answer_sources",[])) if d.get("topic_basis") else "",
                        confirmed if confirmed and r["source_digest"] == draft_sources.signature(c,r["id"],project,r["task_id"],source_versions) else "",
                        *(windows.get(period, {}).get(metric, "") for period in production.WINDOWS for metric in production.METRICS),
                        shoot.get("people",""), "、".join(shoot.get("locations",[])), "、".join(shoot.get("props",[])), shoot.get("simpler_take",""),
                        bm.get("claim",""), bm.get("visual_anchor",""), bm.get("shoot_mode","")]
                )
        if fmt == "xlsx":
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr(
                    "[Content_Types].xml",
                    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
                )
                z.writestr(
                    "_rels/.rels",
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
                )
                z.writestr(
                    "xl/workbook.xml",
                    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="DAOLOOK" sheetId="1" r:id="rId1"/></sheets></workbook>',
                )
                z.writestr(
                    "xl/_rels/workbook.xml.rels",
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
                )
                sheet = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                for n, row in enumerate(rows, 1):
                    sheet += (
                        f'<row r="{n}">'
                        + "".join(
                            '<c t="inlineStr"><is><t xml:space="preserve">'
                            + html.escape(
                                re.sub(
                                    r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v if v is not None else "")
                                )
                            )
                            + "</t></is></c>"
                            for v in row
                        )
                        + "</row>"
                    )
                z.writestr(
                    "xl/worksheets/sheet1.xml", sheet + "</sheetData></worksheet>"
                )
            return self.send(
                out.getvalue(),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={"Content-Disposition": 'attachment; filename="DAOLOOK.xlsx"'},
            )
        out = io.StringIO()
        writer = csv.writer(out)
        for row in rows:
            writer.writerow(
                [
                    "'" + str(v)
                    if str(v).startswith(("=", "+", "-", "@", "\t", "\r"))
                    else v
                    for v in row
                ]
            )
        return self.send(
            ("\ufeff" + out.getvalue()).encode(),
            content_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="DAOLOOK.csv"'},
        )

    def platform_api(self,method,path,data,u,global_config):
        owner=None if global_config else u['id']
        base='/api/admin/platforms' if global_config else '/api/account/platforms'
        if path==base and method=='GET':
            return self.send({'platforms':model_platforms.listing(owner)})
        action=path.removeprefix(base+'/')
        if method=='POST' and action in ('save','sync','test','prefer','toggle','remove'):
            if action in ('save','test','sync'):
                RATE.check(('model-discovery',u['id']),30)
                RATE.check(('model-discovery-ip',self.remote_ip),120)
            return self.send(model_platforms.operate(owner,u['id'],action,data))
        raise Error('模型平台操作不存在',404)

    def admin(self, method, path, data, u, q):
        if u["role"] != "admin":
            raise Error("需要超级管理员权限", 403)
        if path == "/api/admin/session" and method == "GET":
            return self.send({"user": u})
        if path == '/api/admin/finance/template' and method == 'GET':
            return self.send(('\ufeff'+','.join(finance.HEADERS)+'\r\n').encode(), content_type='text/csv; charset=utf-8',
                             headers={'Content-Disposition':'attachment; filename="daolook-finance.csv"'})
        if path == '/api/admin/finance/import' and method == 'POST':
            preview = data.get('preview')
            if type(preview) is not bool:
                raise Error('请选择校验或入账')
            with db() as c:
                c.execute('BEGIN IMMEDIATE')
                result = finance.import_statement(c, data.get('csv'), preview, u['id'], self.request_id)
            return self.send(result)
        if path == '/api/admin/finance' and method == 'GET':
            today = datetime.datetime.now(datetime.timezone.utc).date()
            end = datetime.date.fromisoformat(q.get('end', [today.isoformat()])[0])
            start = datetime.date.fromisoformat(q['start'][0]) if 'start' in q else datetime.date.fromordinal(max(1,end.toordinal()-29))
            if end > today or not 0 <= (end-start).days < 366:
                raise Error('请选择截至今天、最长 366 天的日期范围')
            bounds = (start.isoformat(), (end+datetime.timedelta(days=1)).isoformat())
            with db() as c:
                c.execute('BEGIN')
                issues = q.get('issues') == ['1']
                if 'customer' in q or q.get('unassigned') == ['1'] or issues:
                    kind = q.get('kind', [''])[0]
                    page = q.get('page', ['1'])[0]
                    if kind not in ('', *finance.KINDS.values()) or not re.fullmatch(r'[1-9][0-9]{0,7}', page):
                        raise Error('流水类型或页码无效')
                    customer = q.get('customer',[''])[0]
                    result = finance.entry_page(c, bounds, customer, kind, int(page), issues)
                    if not issues:
                        result['projects'] = finance.project_comparison(c, bounds, customer)
                elif q.get('by_plan') == ['1']:
                    result = {'customers': finance.report(c,bounds,q.get('plan',[''])[0])['customers']}
                else:
                    result = finance.report(c, bounds)
            return self.send(dict(result,start=start.isoformat(),end=end.isoformat()))
        if path=='/api/admin/platforms' or path.startswith('/api/admin/platforms/'):
            return self.platform_api(method,path,data,u,True)
        if path == '/api/admin/user/delete' and method == 'POST':
            account_deletion.delete_user(data.get('user_id'), u['id'], self.request_id)
            return self.send({'ok': True})
        if path == '/api/admin/access' and method == 'POST':
            preserve=data.get('preserve_balance',False)
            if type(preserve) is not bool:raise Error('保留积分选项无效')
            with db() as c:
                c.execute('BEGIN IMMEDIATE')
                access.approve(c,data.get('user_id'),u['id'],'admin_approval',preserve_balance=preserve,request_id=self.request_id)
            return self.send({'ok':True})
        if path == '/api/admin/overview' and method == 'GET':
            days = q.get('days', ['30'])[0]
            if days not in ('7', '30', '90'):
                raise Error('请选择 7、30 或 90 天')
            with db() as c:
                c.execute('BEGIN')
                report = admin_overview.overview(c, int(days))
            return self.send(report)
        if path in ('/api/admin/model-costs', '/api/admin/customer-followups') and method == 'GET':
            followups = path.endswith('/customer-followups')
            days = q.get('days', ['30'])[0]
            page = q.get('page', ['1'])[0]
            if days not in ('7', '30', '90') or not re.fullmatch(r'[1-9][0-9]{0,7}', page):
                raise Error('分析周期或页码无效')
            today = datetime.datetime.now(datetime.timezone.utc).date()
            try:
                end = datetime.date.fromisoformat(q.get('end', [today.isoformat()])[0])
            except ValueError:
                raise Error('统计截止日期无效')
            if end > today or end.toordinal() < int(days) * (2 if followups else 1):
                raise Error('统计截止日期超出范围')
            if followups:
                segment = q.get('segment', ['onboarding'])[0]
                if segment not in admin_overview.FOLLOWUPS:
                    raise Error('跟进人群无效')
                with db() as c:
                    periods = admin_overview.customer_periods(int(days), end)
                    result = admin_overview.customer_list(c, periods, segment, int(page))
                return self.send(result)
            dimension = q.get('dimension', ['user'])[0]
            search = q.get('search', [''])[0]
            try:
                scope = json.loads(q.get('scope', ['{}'])[0])
                before = json.loads(q.get('cursor', ['null'])[0])
            except ValueError:
                raise Error('成本明细筛选条件无效')
            if not admin_overview.valid_scope(dimension, scope):
                raise Error('成本分析维度无效')
            if before is not None and (dimension != 'calls' or not isinstance(before, list)
                    or len(before) != 2 or not all(isinstance(x, str) and 0 < len(x) <= 250 for x in before)):
                raise Error('调用分页位置无效')
            if len(search) > 250:
                raise Error('搜索条件无效')
            with db() as c:
                bounds = admin_overview.period_bounds(int(days), end)
                c.execute('BEGIN')
                if dimension == 'calls':
                    result = admin_overview.call_page(c, bounds, scope, before)
                else:
                    result = admin_overview.cost_groups(c, bounds, dimension, int(page), search, scope)
            return self.send(result)
        if path == '/api/admin/audit'  and method == 'GET':
            before=q.get('before',['9999'])[0]
            before_id=q.get('before_id',['~'])[0]
            with db() as c:
                rows=[dict(r) for r in c.execute('SELECT * FROM audit_events WHERE (created_at,id)<(?,?) ORDER BY created_at DESC,id DESC LIMIT 100',(before,before_id))]
            return self.send(rows)
        if path == '/api/admin/usage' and method == 'GET':
            with db() as c:
                rows=[dict(r) for r in c.execute('SELECT day,user_id,COUNT(*) AS calls,SUM(reserved) AS reserved_microusd FROM external_calls GROUP BY day,user_id ORDER BY day DESC LIMIT 100')]
            return self.send({'reservations':rows,'basis':'按配置的价格上界预留；不是供应商实际账单'})
        if path == "/api/admin" and method == "GET":
            cfg = {
                k: setting(k)
                for k in (
                    "mode",
                    "studio_prices",
                    "rules",
                    "limits",
                    "provider",
                    "tikhub",
                    "ranking",
                    "mail",
                    "signup",
                )
            }
            for k in ("provider", "tikhub"):
                cfg[k]["api_key"] = "••••••••" if cfg[k].get("api_key") else ""
            cfg["mail"]["password"] = "••••••••" if cfg["mail"].get("password") else ""
            with db() as c:
                users = [
                    dict(r)
                    for r in c.execute(
                        "SELECT u.id,u.email,u.role,a.balance,a.frozen,(u.role='admin' OR u.id IN (SELECT user_id FROM live_accounts)) AS live_access,u.id IN (SELECT user_id FROM demo_accounts) AS demo_account FROM users u JOIN credit_accounts a ON a.user_id=u.id"
                    )
                ]
                tasks = [
                    dict(r)
                    for r in c.execute(
                        "SELECT id,user_id,project_id,kind,state,CASE WHEN kind='rewrite' AND json_valid(result) "
                        "THEN json_remove(result,'$.preview','$.redteam_review') ELSE result END AS result,"
                        "error,cost,model,skill_version,created_at,updated_at FROM tasks ORDER BY created_at DESC,id DESC LIMIT 100"
                    )
                ]
                skills = [
                    dict(r)
                    for r in c.execute(
                        "SELECT * FROM skill_versions ORDER BY name,version DESC"
                    )
                ]
                providers = [
                    {**dict(r), "api_key": "••••••••" if r["api_key"] else ""}
                    for r in c.execute("SELECT * FROM model_providers")
                ]
                audit_rows=[dict(r) for r in c.execute("SELECT * FROM audit_events ORDER BY created_at DESC,id DESC LIMIT 100")]
                usage_rows=[dict(r) for r in c.execute("SELECT day,user_id,COUNT(*) AS calls,SUM(reserved) AS reserved_microusd FROM external_calls GROUP BY day,user_id ORDER BY day DESC LIMIT 100")]
                routes = {
                    r["kind"]: json.loads(r["config"])
                    for r in c.execute("SELECT * FROM model_routes")
                }
            return self.send(
                {
                    "config": cfg,
                    "users": users,
                    "tasks": tasks,
                    "skills": skills,
                    "providers": providers,
                    "platforms": model_platforms.listing(None),
                    "routes": routes,
                    "audit": audit_rows,
                    "usage": usage_rows,
                }
            )
        if path == "/api/admin/provider" and method == "POST":
            if data.get('sync') or 'name' not in data:
                return self.send(model_platforms.operate(None,u['id'],'save',data))
            ident = data.get("id") or uid()
            if ident == "default" or not re.fullmatch("[a-zA-Z0-9_-]{1,80}", ident) or ident.startswith('personal-'):
                raise Error("供应商 ID 无效")
            if not data.get("name"):
                raise Error("请输入供应商名称")
            adapters.public_https_url(data.get("base_url"))
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                old = c.execute(
                    "SELECT api_key,base_url FROM model_providers WHERE id=?", (ident,)
                ).fetchone()
                if str(data.get('api_key','')).startswith(secret_store.PREFIX):
                    raise Error('API Key 格式无效')
                if data.get('api_key')==model_platforms.MASK and (not old or old['base_url'].rstrip('/')!=data['base_url'].rstrip('/')):
                    raise Error('更换服务地址时需要重新填写 API Key')
                key = (
                    old["api_key"]
                    if old and data.get("api_key") == "••••••••"
                    else data.get("api_key", "")
                )
                c.execute(
                    "INSERT OR REPLACE INTO model_providers VALUES (?,?,?,?,?)",
                    (
                        ident,
                        data["name"],
                        data["base_url"],
                        secret_store.write(key),
                        int(bool(data.get("enabled", True))),
                    ),
                )
                self.audit(c,u["id"],"provider.save",ident,{"enabled":bool(data.get("enabled",True))})
            return self.send({"id": ident})
        if path == "/api/admin/routes" and method == "POST":
            if not {"analyze", "create", "cover"} <= set(data) <= {"analyze", "create", "cover", *REMAKE_ROUTES}:
                raise Error("模型路由类型无效")
            with db() as c:
                providers = {"default"} | {
                    r[0] for r in c.execute("SELECT id FROM model_providers")
                }
                for kind, route in data.items():
                    if not isinstance(route, dict) or set(route) != {
                        "primary",
                        "backup",
                    }:
                        raise Error("每条路由需要主模型和备用模型")
                    for target in route.values():
                        if (
                            not isinstance(target, dict)
                            or target.get("provider") not in providers
                            or not isinstance(target.get("model"), str)
                        ):
                            raise Error("路由供应商或模型无效")
                    c.execute(
                        "UPDATE model_routes SET config=? WHERE kind=?",
                        (dumps(route), kind),
                    )
                self.audit(c,u["id"],"routes.update",details={"kinds":list(data)})
            return self.send({"ok": True})
        if path == "/api/admin/ledger":
            with db() as c:
                self.audit(c, u['id'], 'credits.ledger_view', q.get('user_id', [''])[0])
                rows = [
                    dict(r)
                    for r in c.execute(
                        "SELECT * FROM credit_ledger WHERE user_id=? ORDER BY created_at DESC LIMIT 200",
                        (q.get("user_id", [""])[0],),
                    )
                ]
            return self.send(rows)
        if path == "/api/admin/config" and method == "POST":
            changes = {}
            for key, value in data.items():
                if key not in (
                    "mode",
                    "studio_prices",
                    "rules",
                    "limits",
                    "provider",
                    "tikhub",
                    "ranking",
                    "mail",
                    "signup",
                ):
                    raise Error("不支持的配置项")
                if key == "studio_prices":
                    value = spending.studio_prices(value)
                if key == "signup":
                    if not isinstance(value, dict) or not isinstance(
                        value.get("emails", []), list
                    ):
                        raise Error("注册设置格式不正确")
                    emails = []
                    for e in value.get("emails", []):
                        e = str(e).strip().lower()
                        if not e:
                            continue
                        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e):
                            raise Error("白名单里有无效邮箱：" + e[:60])
                        if e not in emails:
                            emails.append(e)
                    welcome = value.get("welcome_credits", 100)
                    if type(welcome) is not int or not 0 <= welcome <= 100000:
                        raise Error("新用户赠送积分需在 0–100000 之间")
                    if len(emails) > 5000:
                        raise Error("白名单最多 5000 个邮箱")
                    value = {
                        "whitelist": bool(value.get("whitelist")),
                        "emails": emails,
                        "welcome_credits": welcome,
                    }
                if key == "mail":
                    value = {
                        "enabled": bool(value.get("enabled")),
                        "host": str(value.get("host", "")).strip(),
                        "port": value.get("port", 465),
                        "security": value.get("security", "ssl"),
                        "username": str(value.get("username", "")).strip(),
                        "password": value.get("password", ""),
                        "sender": str(value.get("sender", "")).strip(),
                    }
                    if (
                        type(value["port"]) is not int
                        or not 1 <= value["port"] <= 65535
                        or value["security"] not in ("ssl", "starttls")
                    ):
                        raise Error("邮件服务端口或加密方式无效")
                    if value["enabled"] and (not value["host"] or not value["sender"]):
                        raise Error("启用邮件服务需要填写 SMTP 地址和发件人")
                if key != "mode" and not isinstance(value, dict):
                    raise Error("配置项必须为 JSON 对象")
                if key == "mode" and value not in ("demo", "live"):
                    raise Error("模式无效")
                if key == 'mode' and value == 'live':
                    mfa.validate_live_security()
                    token = SimpleCookie(self.headers.get('Cookie', '')).get('daolook_session')
                    with db() as c:
                        verified = c.execute('SELECT mfa_verified FROM sessions WHERE token=? AND user_id=?', (hashlib.sha256(token.value.encode()).hexdigest() if token else '', u['id'])).fetchone()
                    if not verified or not verified['mfa_verified']:
                        raise Error('请先使用管理员动态验证码重新登录', 403)
                if key == "rules" and (
                    not {"analyze", "create", "cover"} <= set(value)
                    or not set(value) <= {"analyze", "create", "cover", "original", "search", "rewrite", "facts", *REMAKE_PRICES}
                    or any(
                        type(v) is not int or v < 0 or v > 10000 for v in value.values()
                    )
                ):
                    raise Error("积分规则无效")
                if key == "rules":
                    previous = setting('rules')
                    value = {**{k: previous.get(k, v) for k, v in REMAKE_PRICES.items()}, **value}
                if key == "limits" and (
                    any(
                        type(value.get(k, default)) is not int
                        for k, default in (
                            ("batch", 0),
                            ("timeout", 0),
                            ("retries", 1),
                            ("temporary_ttl_hours", 24),
                            ("discover_pick", 3),
                        )
                    )
                    or not 1 <= value.get("discover_pick", 3) <= 10
                    or not 1 <= value.get("batch", 0) <= 50
                    or not 1 <= value.get("timeout", 0) <= 180
                    or not 0 <= value.get("retries", 1) <= 2
                    or not 1 <= value.get("temporary_ttl_hours", 24) <= 168
                ):
                    raise Error("系统限制无效")
                if key == "ranking" and (
                    not isinstance(value, dict)
                    or any(
                        not isinstance(v, (int, float)) or not 0 <= v <= 1
                        for v in value.values()
                    )
                    or sum(value.values()) <= 0
                ):
                    raise Error("排序权重需在 0–1 之间且总和大于 0")
                if key in ("provider", "tikhub"):
                    adapters.public_https_url(value.get("base_url", ""))
                if key == "tikhub":
                    if 'endpoints' not in value:
                        value['endpoints']=setting('tikhub').get('endpoints',ENDPOINTS)
                    if not isinstance(value.get("endpoints"), dict):
                        raise Error("数据源端点映射必须为 JSON 对象")
                    for endpoint in value["endpoints"].values():
                        if isinstance(endpoint, str):
                            adapters.tikhub_url(value["base_url"], endpoint)
                            continue
                        if (
                            not isinstance(endpoint, dict)
                            or not isinstance(endpoint.get("path"), str)
                            or not endpoint["path"].startswith("/api/")
                            or endpoint.get("method", "GET") not in ("GET", "POST")
                            or not isinstance(endpoint.get("params", {}), dict)
                        ):
                            raise Error("端点需要有效的 path、method 与 params")
                        adapters.tikhub_url(value["base_url"], endpoint["path"])
                changes[key] = value
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                for key in changes.keys() & {"provider", "tikhub", "mail"}:
                    value = changes[key]
                    field = "password" if key == "mail" else "api_key"
                    credential = value.get(field, "")
                    if not isinstance(credential, str) or credential.startswith(secret_store.PREFIX):
                        raise Error("服务凭证格式无效")
                    if credential != model_platforms.MASK:
                        continue
                    previous = json.loads(c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()[0])
                    if key == "mail":
                        if previous.get(field) and (
                            previous.get("host", "").lower() != value["host"].lower()
                            or any(previous.get(k) != value[k] for k in ("port", "security", "username"))
                        ):
                            raise Error("更换 SMTP 地址、端口、加密方式或用户名时需要重新填写邮件密码")
                    elif previous["base_url"].rstrip("/") != value["base_url"].rstrip("/"):
                        raise Error("更换服务地址时需要重新填写 API Key")
                    value[field] = previous.get(field, "")
                for key, value in changes.items():
                    if key in ("provider", "tikhub", "mail"):
                        value = secret_store.pack(key, value)
                    c.execute(
                        "UPDATE settings SET value=? WHERE key=?", (dumps(value), key)
                    )
                self.audit(c,u["id"],"config.update",details={"keys":list(changes)})
            return self.send({"ok": True})
        if path == "/api/admin/mail-test" and method == "POST":
            if not mailer.enabled():
                raise Error("请先保存并启用邮件服务")
            try:
                mailer.send_mail(
                    u["email"], "【DAOLOOK】邮件服务测试", "邮件服务配置可用。"
                )
            except Exception as e:
                raise Error("测试邮件发送失败：" + type(e).__name__)
            return self.send({"ok": True})
        if path == "/api/admin/password" and method == "POST":
            password = str(data.get("password", ""))
            if not 8 <= len(password) <= 1024:
                raise Error("新密码需要 8 到 1024 位")
            with db() as c:
                if not c.execute(
                    "UPDATE users SET password=? WHERE id=?",
                    (password_hash(password), data.get("user_id")),
                ).rowcount:
                    raise Error("用户不存在")
                c.execute("DELETE FROM sessions WHERE user_id=?", (data.get("user_id"),))
                c.execute("DELETE FROM email_codes WHERE purpose='reset' AND email=(SELECT email FROM users WHERE id=?)",
                          (data.get("user_id"),))
                self.audit(c,u["id"],"user.password_reset",data.get("user_id"))
            return self.send({"ok": True})
        if path == "/api/admin/grant" and method == "POST":
            amount = data.get("amount")
            if type(amount) is not int or amount == 0 or abs(amount) > 100000:
                raise Error("调整积分需为 -100000 到 100000 之间的非零整数")
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                account = c.execute(
                    "SELECT balance FROM credit_accounts WHERE user_id=?",
                    (data.get("user_id"),),
                ).fetchone()
                if not account:
                    raise Error("用户不存在")
                # 扣减只动可用积分，不动任务冻结中的积分。
                if account["balance"] + amount < 0:
                    raise Error(f"可用积分只有 {account['balance']}，不足以扣减")
                c.execute(
                    "UPDATE credit_accounts SET balance=balance+? WHERE user_id=?",
                    (amount, data["user_id"]),
                )
                note = str(data.get("note", "")).strip()[:60]
                ledger(
                    c,
                    data["user_id"],
                    None,
                    "GRANT" if amount > 0 else "DEDUCT",
                    amount,
                    ("管理员发放" if amount > 0 else "管理员扣减") + ("：" + note if note else ""),
                )
                self.audit(c,u["id"],"credits.adjust",data["user_id"],{"amount":amount})
            return self.send({"ok": True})
        if path == "/api/admin/test" and method == "POST":
            return self.send(model_platforms.operate(None,u['id'],'test',{'id':data.get('provider_id') or 'default'}))
        if path == "/api/admin/tikhub-test" and method == "POST":
            text = data.get("url", "")
            if not text:
                cfg=setting('tikhub')
                base=str(data.get('base_url',cfg['base_url'])).strip().rstrip('/')
                key=data.get('api_key') or model_platforms.MASK
                if key==model_platforms.MASK:
                    if base!=cfg['base_url'].rstrip('/'):raise Error('更换服务地址时需要重新填写 API Key')
                    key=cfg.get('api_key')
                if not isinstance(key,str) or not key or key.startswith(secret_store.PREFIX):raise Error('请填写 TikHub API Key')
                try:
                    url = adapters.tikhub_url(base, '/api/v1/tikhub/user/get_user_info')
                    result=adapters.request_json(url,key,timeout=15)
                except urllib.error.HTTPError as ex:
                    raise Error(f'TikHub 凭据测试返回 HTTP {ex.code}') from None
                if not isinstance(result,dict) or result.get('code')!=200:raise Error('TikHub 未确认账号凭据')
                return self.send({'ok':True})
            p = adapters.platform(text)
            adapters.TikHubAdapter().getContentDetail(text, p)
            return self.send({"ok": True})
        if path == "/api/admin/retry" and method == "POST":
            task_id = jobs.retry(data.get("id"), u["id"], self.request_id)
            return self.send({"task_ids": [task_id]})
        if path == "/api/admin/skills" and method == "POST":
            name = data.get("name")
            prompt = data.get("prompt")
            if name not in SKILL_NAMES or not isinstance(prompt, str) or not prompt.strip():
                raise Error("Skill 名称或内容无效")
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                n = c.execute(
                    "SELECT COALESCE(MAX(version),0)+1 FROM skill_versions WHERE name=?",
                    (name,),
                ).fetchone()[0]
                c.execute(
                    "INSERT INTO skill_versions VALUES (?,?,?,?,?,?)",
                    (uid(), name, n, prompt.strip(), "Draft", now()),
                )
                self.audit(c,u["id"],"skill.draft",name,{"version":n})
            return self.send({"ok": True})
        if path == "/api/admin/skills/state" and method == "POST":
            target = data.get("status")
            if target not in ("Test", "Published"):
                raise Error("状态无效")
            with db() as c:
                skill = c.execute(
                    "SELECT * FROM skill_versions WHERE id=?", (data["id"],)
                ).fetchone()
                if not skill:
                    raise Error("Skill 不存在")
                if target == "Test" and skill["status"] != "Draft":
                    raise Error("只有草稿版本可以提交测试", 409)
                if target == "Published" and skill["status"] not in (
                    "Test",
                    "Archived",
                ):
                    raise Error("请先测试草稿")
            if target == "Test":
                demo = setting("mode") == "demo"
                skill_platform, operation = skill["name"].split("_", 1)
                sample = data.get("sample", "这是一份用于测试输出结构的资料样本。")
                if not isinstance(sample, str):
                    raise Error("测试样本必须是文本")
                asset = {"name": "测试资料", "kind": "产品信息", "content": sample}
                if skill["name"] == "asset_facts":
                    facts, _ = adapters.extract_facts(asset, skill["prompt"], demo=demo)
                    if not facts:
                        raise Error("这份资料没有整理出可用要点")
                elif operation == "original":
                    producer=overseas.create if skill_platform in overseas.PLATFORMS else adapters.create_original
                    producer(
                        {"platform": skill_platform, "topic": "验证结构", 'duration':24,'market':'United States','language':'en-zh','goal':'leads'},
                        {"examples": [], "note": "结构测试，无赛道参考"},
                        [asset],
                        "验证结构",
                        skill["prompt"],
                        1,
                        demo=demo,
                    )
                elif operation == "redteam":
                    sample_draft = adapters.demo_outputs(skill_platform, "验证结构", 1)[0]
                    adapters.redteam_rewrite(
                        sample_draft, "", skill["prompt"], skill_platform, demo=demo
                    )
                elif operation == "rewrite":
                    sample_draft = adapters.demo_outputs(skill_platform, "验证结构", 1)[0]
                    adapters.rewrite(
                        sample_draft, "精简开头", skill["prompt"], skill_platform, demo=demo
                    )
                else:
                    content = adapters.demo_content(p=skill_platform) if demo else {
                        "platform": skill_platform, "body": sample, "demo": False,
                    }
                    if operation == "analysis":
                        adapters.analyze(content, skill["prompt"])
                    else:
                        adapters.create(content, [], "验证结构", skill["prompt"], 1)
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                if target == "Published":
                    c.execute(
                        "UPDATE skill_versions SET status='Archived' WHERE name=? AND status='Published' AND id<>?",
                        (skill["name"], skill["id"]),
                    )
                if not c.execute(
                    "UPDATE skill_versions SET status=? WHERE id=? AND status=?",
                    (target, skill["id"], skill["status"]),
                ).rowcount:
                    raise Error("Skill 状态已更新，请刷新后重试", 409)
                self.audit(c,u["id"],"skill.state",data["id"],{"status":target})
            return self.send({"ok": True})
        raise Error("管理接口不存在", 404)


def bootstrap_admin():
    email=os.environ.get('DAOLOOK_ADMIN_EMAIL','').strip().lower()
    password=os.environ.get('DAOLOOK_ADMIN_PASSWORD','')
    if not email or not password:return
    with db() as c:
        existing=c.execute('SELECT id,role FROM users WHERE email=?',(email,)).fetchone()
    if existing:
        if existing['role']!='admin':
            raise RuntimeError('引导邮箱已有普通账号，请使用现有管理员明确授权；启动不会提升权限')
        return
    if len(password)<12:raise RuntimeError('管理员初始密码至少 12 位')
    new_user(email,password,'admin',bootstrap=True)


def main():
    os.umask(0o077)
    load_env()
    from . import db as database
    database.DB_PATH = str(database_path())
    from .config import instance_lock
    with instance_lock(database.DB_PATH):
        init()
        if setting("mode") == "live":
            mfa.validate_live_security()
        from . import overseas_release
        with db() as connection:
            overseas_release.install(connection)
        bootstrap_admin()
        jobs.start()
        maintenance.start()
        from . import overseas_translation
        overseas_translation.start()
        overseas_feed.start()
        host = os.environ.get("HOST", "127.0.0.1")
        port = int(os.environ.get("PORT", "8000"))
        with BoundedHTTPServer((host, port), Handler) as server:
            scheme = "https" if server.tls_context else "http"
            print(f"DAOLOOK ready: {scheme}://{host}:{port}", flush=True)
            server.serve_forever()


if __name__ == "__main__":
    main()
