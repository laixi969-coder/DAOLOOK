import os, sqlite3, json, uuid, datetime
from contextlib import contextmanager
from .defaults import ENDPOINTS, REMAKE_PRICES, REMAKE_ROUTES
from .skills import RELEASES
from .config import protect_database
from . import secret_store

DB_PATH = os.environ.get("DAOLOOK_DB", "data/daolook.db")


def uid():
    return uuid.uuid4().hex


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def dumps(value):
    return json.dumps(value, ensure_ascii=False)


@contextmanager
def db():
    protect_database(DB_PATH)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA secure_delete=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
        protect_database(DB_PATH)


def init():
    with db() as c:
        if c.execute('PRAGMA user_version').fetchone()[0] > 1:
            raise RuntimeError('数据库版本高于当前程序，拒绝启动旧版本')
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE NOT NULL,password TEXT,role TEXT NOT NULL DEFAULT 'user',created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS admin_totp_counters(user_id TEXT PRIMARY KEY REFERENCES users(id),last_counter INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),name TEXT NOT NULL,description TEXT,created_at TEXT);
        CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),name TEXT,kind TEXT,content TEXT,created_at TEXT);
        CREATE TABLE IF NOT EXISTS asset_trash(id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id),data TEXT NOT NULL,deleted_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS source_contents(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),platform TEXT,url TEXT,data TEXT,saved INTEGER DEFAULT 0,created_at TEXT);
        CREATE TABLE IF NOT EXISTS analysis_outputs(id TEXT PRIMARY KEY,source_id TEXT REFERENCES source_contents(id),data TEXT,skill_version TEXT,task_id TEXT,created_at TEXT);
        CREATE TABLE IF NOT EXISTS creation_outputs(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),source_id TEXT REFERENCES source_contents(id),task_id TEXT,data TEXT,skill_version TEXT,saved INTEGER DEFAULT 0,deleted_at TEXT,created_at TEXT);
        CREATE TABLE IF NOT EXISTS generated_images(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),creation_id TEXT REFERENCES creation_outputs(id),data TEXT,task_id TEXT,created_at TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),project_id TEXT REFERENCES projects(id),kind TEXT,state TEXT,payload TEXT,result TEXT,error TEXT,cost INTEGER,model TEXT,skill_version TEXT,created_at TEXT,updated_at TEXT);
        CREATE TABLE IF NOT EXISTS pack_sources(
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            digest TEXT NOT NULL, name TEXT NOT NULL, content TEXT, scope TEXT NOT NULL, origins TEXT NOT NULL,
            updated_at TEXT NOT NULL, UNIQUE(project_id,digest));
        CREATE TABLE IF NOT EXISTS pack_plans(
            project_id TEXT REFERENCES projects(id) ON DELETE CASCADE, creation_id TEXT NOT NULL,
            revision INTEGER NOT NULL, source TEXT NOT NULL, data TEXT NOT NULL, updated_at TEXT NOT NULL,
            PRIMARY KEY(project_id,creation_id,revision,source));
        CREATE TABLE IF NOT EXISTS pack_orders(
            token TEXT PRIMARY KEY, project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
            creation_id TEXT NOT NULL, data TEXT NOT NULL, ids TEXT, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS pack_versions(
            id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
            project_id TEXT REFERENCES projects(id) ON DELETE CASCADE, creation_id TEXT NOT NULL,
            review TEXT NOT NULL DEFAULT 'pending', bytes BLOB, digest TEXT, extra TEXT NOT NULL DEFAULT '{}');
        CREATE INDEX IF NOT EXISTS idx_pack_work ON pack_versions(project_id,creation_id);
        CREATE TABLE IF NOT EXISTS pack_events(
            project_id TEXT REFERENCES projects(id) ON DELETE CASCADE, creation_id TEXT NOT NULL,
            kind TEXT NOT NULL, version TEXT NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL,
            PRIMARY KEY(project_id,creation_id,kind,version));
        CREATE TABLE IF NOT EXISTS video_remakes(id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id),title TEXT NOT NULL,
            mode TEXT NOT NULL,stage TEXT NOT NULL,revision INTEGER NOT NULL,data TEXT NOT NULL,task_id TEXT,updated_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_remakes_project ON video_remakes(project_id,updated_at,id);
        CREATE TABLE IF NOT EXISTS remake_media(remake_id TEXT NOT NULL REFERENCES video_remakes(id) ON DELETE CASCADE,
            slot TEXT NOT NULL,bytes BLOB NOT NULL,PRIMARY KEY(remake_id,slot));
        CREATE TABLE IF NOT EXISTS remake_segments(remake_id TEXT NOT NULL REFERENCES video_remakes(id) ON DELETE CASCADE,
            shot INTEGER NOT NULL,signature TEXT NOT NULL,handle TEXT,clip BLOB,PRIMARY KEY(remake_id,shot));
        CREATE TABLE IF NOT EXISTS remake_actors(id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id),
            name TEXT NOT NULL,photo BLOB NOT NULL,voice BLOB,portrait_uri TEXT NOT NULL,voice_uri TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_remake_actors_project ON remake_actors(project_id);
        CREATE TABLE IF NOT EXISTS credit_accounts(user_id TEXT PRIMARY KEY REFERENCES users(id),balance INTEGER NOT NULL CHECK(balance>=0),frozen INTEGER NOT NULL DEFAULT 0 CHECK(frozen>=0));
        CREATE TABLE IF NOT EXISTS credit_ledger(id TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),task_id TEXT,kind TEXT,amount INTEGER,description TEXT,created_at TEXT);
        CREATE TABLE IF NOT EXISTS model_providers(id TEXT PRIMARY KEY,name TEXT,base_url TEXT,api_key TEXT,enabled INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS model_routes(kind TEXT PRIMARY KEY,config TEXT);
        CREATE TABLE IF NOT EXISTS personal_model_platforms(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,name TEXT NOT NULL,base_url TEXT NOT NULL,api_key TEXT NOT NULL,enabled INTEGER NOT NULL DEFAULT 1);
        CREATE INDEX IF NOT EXISTS personal_platform_owner ON personal_model_platforms(user_id);
        CREATE TABLE IF NOT EXISTS platform_catalogs(provider_id TEXT PRIMARY KEY,signature TEXT NOT NULL,models TEXT NOT NULL,synced_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS platform_sync_attempts(provider_id TEXT PRIMARY KEY,at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS preferred_model_platforms(owner TEXT PRIMARY KEY,provider_id TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS clear_personal_catalog AFTER DELETE ON personal_model_platforms BEGIN
          DELETE FROM platform_catalogs WHERE provider_id=OLD.id;
          DELETE FROM platform_sync_attempts WHERE provider_id=OLD.id;
          DELETE FROM preferred_model_platforms WHERE provider_id=OLD.id;
        END;
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS skill_versions(id TEXT PRIMARY KEY,name TEXT,version INTEGER,prompt TEXT,status TEXT,created_at TEXT);
        CREATE TABLE IF NOT EXISTS publication_bindings(creation_id TEXT PRIMARY KEY REFERENCES creation_outputs(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id), platform TEXT NOT NULL, account_id TEXT NOT NULL,
            post_id TEXT NOT NULL, revision INTEGER NOT NULL, traffic_type TEXT NOT NULL,
            UNIQUE(project_id, platform, account_id, post_id));
        CREATE TABLE IF NOT EXISTS creation_tracking(creation_id TEXT PRIMARY KEY REFERENCES creation_outputs(id),project_id TEXT REFERENCES projects(id),status TEXT NOT NULL DEFAULT 'draft',account_id TEXT,published_at TEXT,checklist TEXT,updated_at TEXT);
        CREATE TABLE IF NOT EXISTS creation_results(creation_id TEXT PRIMARY KEY REFERENCES creation_outputs(id),project_id TEXT REFERENCES projects(id),data TEXT NOT NULL,updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS creation_readiness(creation_id TEXT PRIMARY KEY REFERENCES creation_outputs(id) ON DELETE CASCADE,revision INTEGER NOT NULL,first_confirmed_at TEXT NOT NULL,confirmed_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS creation_revisions(creation_id TEXT NOT NULL REFERENCES creation_outputs(id),revision INTEGER NOT NULL,data TEXT NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(creation_id,revision));
        CREATE TABLE IF NOT EXISTS question_observations(id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id),data TEXT NOT NULL,fingerprint TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(project_id,fingerprint));
        CREATE INDEX IF NOT EXISTS idx_questions_project ON question_observations(project_id,updated_at);
        CREATE TABLE IF NOT EXISTS asset_facts(id TEXT PRIMARY KEY,asset_id TEXT NOT NULL REFERENCES assets(id),project_id TEXT NOT NULL REFERENCES projects(id),category TEXT NOT NULL,fact TEXT NOT NULL,quote TEXT NOT NULL,demo INTEGER NOT NULL DEFAULT 0,updated_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_asset_facts_asset ON asset_facts(asset_id);
        CREATE TABLE IF NOT EXISTS overseas_ideas(id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id),source_key TEXT NOT NULL,data TEXT NOT NULL,saved INTEGER NOT NULL DEFAULT 0,deleted_at TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(project_id,source_key));
        CREATE TABLE IF NOT EXISTS overseas_searches(project_id TEXT NOT NULL REFERENCES projects(id),platform TEXT NOT NULL,query TEXT NOT NULL,ids TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(project_id,platform,query));
        CREATE TABLE IF NOT EXISTS overseas_feed_videos(id TEXT PRIMARY KEY,url TEXT NOT NULL UNIQUE,data TEXT NOT NULL,published_at TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS overseas_translations(key TEXT PRIMARY KEY,translated TEXT NOT NULL,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS overseas_feed_state(id INTEGER PRIMARY KEY CHECK(id=1),data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS overseas_daily_picks(day TEXT NOT NULL,position INTEGER NOT NULL,url TEXT NOT NULL,new_match INTEGER NOT NULL,PRIMARY KEY(day,position),UNIQUE(day,url));
        CREATE TABLE IF NOT EXISTS overseas_sync_days(day TEXT PRIMARY KEY,coverage INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS overseas_match_events(url TEXT PRIMARY KEY,matched_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS overseas_shot_reviews(url TEXT PRIMARY KEY,decision TEXT NOT NULL,details TEXT NOT NULL,reviewed_at TEXT NOT NULL,first_eligible_at TEXT);
        CREATE TABLE IF NOT EXISTS overseas_editions(day TEXT NOT NULL,issue INTEGER NOT NULL,items TEXT NOT NULL,PRIMARY KEY(day,issue));
        CREATE TABLE IF NOT EXISTS email_codes(email TEXT NOT NULL,purpose TEXT NOT NULL,code_hash TEXT NOT NULL,expires REAL NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,created REAL NOT NULL,PRIMARY KEY(email,purpose));
        CREATE TABLE IF NOT EXISTS audit_events(id TEXT PRIMARY KEY,actor_id TEXT,action TEXT NOT NULL,target TEXT,details TEXT NOT NULL,request_id TEXT,created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_events(created_at,id);
        CREATE TABLE IF NOT EXISTS external_calls(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,task_id TEXT,operation TEXT NOT NULL,day TEXT NOT NULL,reserved INTEGER NOT NULL CHECK(reserved>0),state TEXT NOT NULL,input_tokens INTEGER,output_tokens INTEGER,created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_external_day_user ON external_calls(day,user_id);
        CREATE INDEX IF NOT EXISTS idx_external_user_day ON external_calls(user_id,day);
        CREATE TABLE IF NOT EXISTS signup_grants(user_id TEXT PRIMARY KEY,amount INTEGER NOT NULL,created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_sources_project ON source_contents(project_id,created_at,id);
        CREATE INDEX IF NOT EXISTS idx_analysis_source ON analysis_outputs(source_id,created_at);
        CREATE INDEX IF NOT EXISTS idx_assets_project ON assets(project_id,created_at,id);
        CREATE INDEX IF NOT EXISTS idx_images_project ON generated_images(project_id,created_at,id);
        CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id);
        CREATE INDEX IF NOT EXISTS idx_creation_source ON creation_outputs(source_id,project_id);
        CREATE INDEX IF NOT EXISTS idx_tasks_overview ON tasks(created_at,state,kind,user_id);
        CREATE INDEX IF NOT EXISTS idx_tasks_settled_time ON tasks(updated_at,cost) WHERE state IN ('SUCCEEDED','PARTIAL');
        CREATE INDEX IF NOT EXISTS idx_refund_time ON credit_ledger(created_at,amount) WHERE kind='REFUND';
        CREATE INDEX IF NOT EXISTS idx_users_created ON users(created_at);
        CREATE INDEX IF NOT EXISTS idx_analysis_output_time ON analysis_outputs(created_at) WHERE task_id IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_creation_output_time ON creation_outputs(created_at) WHERE task_id IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_image_output_time ON generated_images(created_at) WHERE task_id IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_tasks_active ON tasks(state,user_id);
        CREATE INDEX IF NOT EXISTS idx_tasks_user ON tasks(user_id,created_at);
        CREATE INDEX IF NOT EXISTS idx_remake_charges ON tasks(project_id,kind) WHERE kind IN ('remake_analyze','remake_board','remake_render');
        CREATE INDEX IF NOT EXISTS idx_ledger_task ON credit_ledger(task_id);
        CREATE INDEX IF NOT EXISTS idx_creation_project ON creation_outputs(project_id,deleted_at);
        CREATE INDEX IF NOT EXISTS idx_creation_project_created ON creation_outputs(project_id,deleted_at,created_at,id);
        """)
        from . import finance, workbench, experience
        finance.initialize(c)
        workbench.initialize(c)
        experience.initialize(c)
        if "mfa_verified" not in {row[1] for row in c.execute("PRAGMA table_info(sessions)")}:
            c.execute("ALTER TABLE sessions ADD COLUMN mfa_verified INTEGER NOT NULL DEFAULT 0")
        if "mfa_fingerprint" not in {row[1] for row in c.execute("PRAGMA table_info(sessions)")}:
            c.execute("ALTER TABLE sessions ADD COLUMN mfa_fingerprint TEXT NOT NULL DEFAULT ''")
        if "source_digest" not in {row[1] for row in c.execute("PRAGMA table_info(creation_readiness)")}:
            c.execute("ALTER TABLE creation_readiness ADD COLUMN source_digest TEXT")
        tracking_cols = {row[1] for row in c.execute("PRAGMA table_info(creation_tracking)")}
        if "published_revision" not in tracking_cols:
            c.execute("ALTER TABLE creation_tracking ADD COLUMN published_revision INTEGER")
            c.execute("""UPDATE creation_tracking SET published_revision=COALESCE(
                (SELECT revision FROM publication_bindings WHERE creation_id=creation_tracking.creation_id),
                (SELECT MAX(revision) FROM creation_revisions WHERE creation_id=creation_tracking.creation_id),0)
                WHERE status='published'""")
        if "pack_version" not in tracking_cols:
            c.execute("ALTER TABLE creation_tracking ADD COLUMN pack_version TEXT NOT NULL DEFAULT 'unknown'")
        c.execute("INSERT OR IGNORE INTO overseas_feed_state VALUES (1,?)",(dumps({'state':'idle','added_count':0,'changed_count':0}),))
        defaults = {
            "mode": os.environ.get("DAOLOOK_MODE", "demo"),
            "studio_prices": {},
            "rules": {"analyze": 5, "create": 15, "cover": 8, "original": 15, "rewrite": 3, "facts": 0},
            "limits": {
                "batch": 10,
                "timeout": 60,
                "retries": 1,
                "temporary_ttl_hours": 24,
                "discover_pick": 3,
            },
            "provider": {
                "base_url": "https://api.openai.com/v1",
                "api_key": "",
                "model": "",
                "backup_model": "",
                "image_model": "",
                "transcribe_model": "",
                "enabled": True,
            },
            "tikhub": {
                "base_url": "https://api.tikhub.io",
                "api_key": "",
                "endpoints": ENDPOINTS,
            },
            "mail": {
                "enabled": False,
                "host": "",
                "port": 465,
                "security": "ssl",
                "username": "",
                "password": "",
                "sender": "",
            },
            # 注册：白名单开启时只有名单里的邮箱能注册；新用户赠送积分可在后台调整。
        "signup": {"whitelist": False, "emails": [], "welcome_credits": 100},
        "ranking": {
                "engagement": 0.3,
                "efficiency": 0.25,
                "account_lift": 0.2,
                "category_lift": 0.15,
                "freshness": 0.05,
                "reusability": 0.05,
            },
        }
        from . import access, delivery_metrics
        delivery_metrics.initialize(c)
        access.initialize(c)
        for k, v in defaults.items():
            c.execute("INSERT OR IGNORE INTO settings VALUES (?,?)", (k, dumps(v)))
        for key in ('provider','tikhub','mail'):
            value=json.loads(c.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()[0])
            packed=secret_store.pack(key,value)
            if packed != value:
                c.execute('UPDATE settings SET value=? WHERE key=?',(dumps(packed),key))
        for provider in c.execute('SELECT id,api_key FROM model_providers').fetchall():
            if provider['api_key'] and not provider['api_key'].startswith(secret_store.PREFIX):
                c.execute('UPDATE model_providers SET api_key=? WHERE id=?',(secret_store.write(provider['api_key']),provider['id']))
        if not c.execute("SELECT 1 FROM settings WHERE key='overseas_endpoints_v1'").fetchone():
            cfg = json.loads(c.execute("SELECT value FROM settings WHERE key='tikhub'").fetchone()[0])
            for key, endpoint in ENDPOINTS.items():
                if key.startswith(('tiktok_', 'instagram_', 'youtube_')):
                    cfg.setdefault('endpoints', {}).setdefault(key, endpoint)
            c.execute("UPDATE settings SET value=? WHERE key='tikhub'", (dumps(cfg),))
            c.execute("INSERT INTO settings VALUES ('overseas_endpoints_v1','1')")
        # One-time configuration migration for early V1.1 local databases.
        if not c.execute("SELECT 1 FROM settings WHERE key='schema_version'"
        ).fetchone():
            current = json.loads(
                c.execute("SELECT value FROM settings WHERE key='tikhub'").fetchone()[0]
            )
            for key, endpoint in ENDPOINTS.items():
                old = current.setdefault("endpoints", {}).get(key)
                if not old or old == endpoint["path"]:
                    current["endpoints"][key] = endpoint
            c.execute(
                "UPDATE settings SET value=? WHERE key='tikhub'", (dumps(current),)
            )
            c.execute("INSERT INTO settings VALUES ('schema_version','1')")
        # 第一优先升级：旧库补齐「定向重写」与「资料整理」积分规则。
        if not c.execute("SELECT 1 FROM settings WHERE key='first_priority_rules_v1'").fetchone():
            rules = json.loads(c.execute("SELECT value FROM settings WHERE key='rules'").fetchone()[0])
            rules.setdefault("rewrite", 3)
            rules.setdefault("facts", 0)
            c.execute("UPDATE settings SET value=? WHERE key='rules'", (dumps(rules),))
            c.execute("INSERT INTO settings VALUES ('first_priority_rules_v1','1')")
        rules = json.loads(c.execute("SELECT value FROM settings WHERE key='rules'").fetchone()[0])
        if not REMAKE_PRICES.keys() <= rules.keys():
            c.execute("UPDATE settings SET value=? WHERE key='rules'", (dumps({**REMAKE_PRICES, **rules}),))
        for kind in ("analyze", "create", "cover", *REMAKE_ROUTES):
            c.execute(
                "INSERT OR IGNORE INTO model_routes VALUES (?,?)",
                (
                    kind,
                    dumps(
                        {
                            "primary": {"provider": "default", "model": ""},
                            "backup": {"provider": "default", "model": ""},
                        }
                    ),
                ),
            )
        for name in [
            "xhs_analysis",
            "douyin_analysis",
            "xhs_creation",
            "douyin_creation",
        ]:
            if not c.execute(
                "SELECT 1 FROM skill_versions WHERE name=?", (name,)
            ).fetchone():
                c.execute(
                    "INSERT INTO skill_versions VALUES (?,?,?,?,?,?)",
                    (
                        uid(),
                        name,
                        1,
                        "你是专业内容策划。只依据提供的参考与资料，事实缺失时明确标注待补充。分析平台特有结构；一次创作 6 到 8 条独立稿件，小红书标明测评或钓鱼帖，抖音标明建立信任或截流，同一批两种都要有。禁止编造数据、经历、产品功效。返回指定 JSON。",
                        "Published",
                        now(),
                    ),
                )
        # 一次性发布当前内置 Skill（见 server/skills.py）；旧生效版本归档，可在后台回滚。
        for release_key, release in RELEASES:
            if c.execute(
                "SELECT 1 FROM settings WHERE key=?", (release_key,)
            ).fetchone():
                continue
            for name, prompt in release.items():
                row = c.execute(
                    "SELECT id,status FROM skill_versions WHERE name=? AND prompt=? ORDER BY version DESC LIMIT 1",
                    (name, prompt),
                ).fetchone()
                if row and row["status"] == "Published":
                    continue
                c.execute(
                    "UPDATE skill_versions SET status='Archived' WHERE name=? AND status='Published'",
                    (name,),
                )
                if row:
                    c.execute(
                        "UPDATE skill_versions SET status='Published' WHERE id=?",
                        (row["id"],),
                    )
                    continue
                version = c.execute(
                    "SELECT COALESCE(MAX(version),0)+1 FROM skill_versions WHERE name=?",
                    (name,),
                ).fetchone()[0]
                c.execute(
                    "INSERT INTO skill_versions VALUES (?,?,?,?,?,?)",
                    (uid(), name, version, prompt, "Published", now()),
                )
            c.execute("INSERT INTO settings VALUES (?,'1')", (release_key,))
        from . import overseas_editions
        overseas_editions.install(c)
        c.execute('PRAGMA user_version=1')


def setting(key):
    with db() as c:
        return secret_store.unpack(key, json.loads(
            c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()[0]
        ))


def ledger(c, user, task, kind, amount, description):
    c.execute(
        "INSERT INTO credit_ledger VALUES (?,?,?,?,?,?,?)",
        (uid(), user, task, kind, amount, description, now()),
    )
