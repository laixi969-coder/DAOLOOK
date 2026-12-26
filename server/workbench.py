"""Per-batch decisions and review-only sharing. A reviewer never acquires project access."""
import json
from . import draft_sources, editing, remakes, resource_limits
from .db import db, now, uid

Error = editing.EditError


def initialize(c):
    c.executescript("""
        CREATE TABLE IF NOT EXISTS batch_choices(
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            batch TEXT NOT NULL, creation_id TEXT NOT NULL REFERENCES creation_outputs(id) ON DELETE CASCADE,
            picked_at TEXT NOT NULL, PRIMARY KEY(project_id,batch));
        CREATE TABLE IF NOT EXISTS shot_marks(
            work TEXT NOT NULL REFERENCES video_remakes(id) ON DELETE CASCADE,
            revision INTEGER NOT NULL, shot INTEGER NOT NULL, status TEXT NOT NULL,
            PRIMARY KEY(work,shot));
        CREATE TABLE IF NOT EXISTS project_reviewers(
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            reviewer TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL, PRIMARY KEY(project_id,reviewer));
        CREATE TABLE IF NOT EXISTS reviews(
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL, reviewer TEXT NOT NULL,
            creation TEXT REFERENCES creation_outputs(id) ON DELETE CASCADE,
            movie TEXT REFERENCES video_remakes(id) ON DELETE CASCADE,
            revision INTEGER NOT NULL, digest TEXT NOT NULL,
            decision TEXT NOT NULL DEFAULT 'pending', note TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL, CHECK((creation IS NULL) != (movie IS NULL)),
            FOREIGN KEY(project_id,reviewer) REFERENCES project_reviewers(project_id,reviewer) ON DELETE CASCADE);
        CREATE UNIQUE INDEX IF NOT EXISTS one_review ON reviews(
            project_id,reviewer,coalesce(creation,movie),revision,digest);
        CREATE INDEX IF NOT EXISTS review_queue ON reviews(reviewer,updated_at);
        CREATE INDEX IF NOT EXISTS review_project ON reviews(project_id,updated_at);
        CREATE INDEX IF NOT EXISTS review_creation ON reviews(creation);
        CREATE INDEX IF NOT EXISTS review_movie ON reviews(movie);
        CREATE INDEX IF NOT EXISTS choices_creation ON batch_choices(creation_id);
    """)


def marks(c, row):
    return {str(m[0]): m[1] for m in c.execute(
        "SELECT shot,status FROM shot_marks WHERE work=? AND revision=?", (row['id'], row['revision']))}


def recent(c, project):
    works = []
    by_work = {}
    for mark in c.execute("""SELECT m.* FROM shot_marks m JOIN video_remakes v ON v.id=m.work
                            WHERE v.project_id=? AND v.revision=m.revision""",(project,)):
        by_work.setdefault(mark["work"],{})[str(mark["shot"])] = mark["status"]
    for row in c.execute("""SELECT id, title, stage, mode, revision, updated_at,
                        json_extract(data,'$.pack_version') AS attachment FROM video_remakes
                        WHERE project_id=? ORDER BY updated_at DESC,id DESC LIMIT 150""", (project,)):
        if not row["attachment"]:
            works.append({**dict(row), "marks": by_work.get(row["id"],{})})
    return works


def target(c, project, creation, movie):
    if creation:
        row = editing.creation(c, creation, project)
        data = json.loads(row["data"])
        digest = draft_sources.signature(c, creation, project, row["task_id"])
        # Do not disclose the brief, source quotes, internal checks or provider data.
        copy = {k: data[k] for k in ("title", "body", "tags", "script", "translation_zh", "demo") if k in data}
        if data.get("overseas"):
            copy["shots"] = [{k: s[k] for k in ("action", "line", "translation_zh", "screen_text", "screen_text_zh") if k in s}
                             for s in data.get("shots", []) if isinstance(s, dict)]
        else:
            for k in ("direction", "role", "angle", "cover_text", "hook", "image_suggestions", "storyboard", "shooting_list"):
                if data.get(k):
                    copy[k] = data[k]
            layout = data.get("comment_layout")
            if isinstance(layout, dict):
                copy["comments"] = {
                    "atmosphere": [s for s in layout.get("atmosphere", []) if isinstance(s, str) and s.strip()],
                    "knowledge": [s for s in layout.get("knowledge", []) if isinstance(s, str) and s.strip()],
                    "pinned": ((layout.get("pinned") or {}).get("text") or "").strip(),
                }
            bm = data.get("brand_memory")
            if isinstance(bm, dict):
                safe_bm = {k: bm[k] for k in ("claim", "visual_anchor", "shoot_mode") if isinstance(bm.get(k), str) and bm[k].strip()}
                if safe_bm:
                    copy["brand_memory"] = safe_bm
        return editing.revision(c, creation), digest, copy
    row = remakes.row_for(c, project, movie)
    if row['stage'] != 'complete' or json.loads(row['data']).get('pack_version'):
        raise Error("只可提交已完成的独立复刻作品", 409)
    return row["revision"], "", {"title": row["title"], "demo": row["mode"] == "demo"}


def assigned(c, user, ident):
    row = c.execute("SELECT * FROM reviews WHERE id=? AND reviewer=?", (ident, user)).fetchone()
    if not row:
        raise Error("审阅已撤回或无权访问", 404)
    revision, digest, copy = target(c, row["project_id"], row["creation"], row["movie"])
    if revision != row["revision"] or digest != row["digest"]:
        raise Error("作品或所用资料已变化，请由负责人重新送审", 409)
    return row, copy


def inbox(user, ident=None, response=None):
    with db() as c:
        c.execute("BEGIN IMMEDIATE" if response is not None else "BEGIN")
        if not ident:
            rows = c.execute("""
                SELECT r.id,r.revision,r.decision,r.updated_at,p.name AS project_name,
                r.creation,r.digest,r.project_id,o.task_id,
                coalesce(json_extract(o.data,'$.title'),v.title) AS title
                FROM reviews r JOIN projects p ON r.project_id=p.id
                LEFT JOIN creation_outputs o ON r.creation=o.id AND o.deleted_at IS NULL
                LEFT JOIN video_remakes v ON r.movie=v.id
                WHERE r.reviewer=? AND ((o.id IS NOT NULL AND r.revision=coalesce(
                 (SELECT MAX(revision) FROM creation_revisions WHERE creation_id=o.id),0)) OR v.revision=r.revision)
                ORDER BY (r.decision='pending') DESC, r.updated_at DESC LIMIT 100""", (user,))
            cache = {}
            return [{k:r[k] for k in ("id","revision","decision","updated_at","project_name","title")} for r in rows
                    if not r["creation"] or draft_sources.signature(c,r["creation"],r["project_id"],r["task_id"],cache)==r["digest"]]
        row, copy = assigned(c, user, ident)
        if response is not None:
            note, decision = response.get("note", ""), response.get("decision")
            if decision not in ("approved", "changes") or not isinstance(note, str) or len(note) > 1000:
                raise Error("请选择审阅结论，意见最多 1000 字")
            if decision == "changes" and not note.strip():
                raise Error("请写明需要修改的地方")
            if row["decision"] != "pending":
                if (row["decision"], row["note"]) == (decision, note.strip()):
                    return {"ok": True}
                raise Error("这版已审阅，请刷新", 409)
            owner=c.execute("SELECT user_id FROM projects WHERE id=?",(row["project_id"],)).fetchone()[0]
            resource_limits.check_storage(c,owner,len(note.encode()))
            c.execute("UPDATE reviews SET decision=?,note=?,updated_at=? WHERE id=?",
                      (decision, note.strip(), now(), ident))
            return {"ok": True}
        return {"copy": copy, "video": bool(row["movie"]),
                **{k: row[k] for k in ("revision", "decision", "note")}}


def dashboard(c, project):
    members = [dict(r) for r in c.execute("SELECT reviewer,name FROM project_reviewers WHERE project_id=?", (project,))]
    reviews = [dict(r) for r in c.execute("""
        SELECT r.*,m.name FROM reviews r JOIN project_reviewers m USING(project_id,reviewer)
        WHERE r.project_id=? ORDER BY updated_at DESC LIMIT 100""", (project,))]
    deliveries = [dict(r) for r in c.execute("""SELECT target,revision,digest,delivered FROM handoffs
                    WHERE project_id=? ORDER BY delivered DESC LIMIT 300""",(project,))]
    return {"members": members, "reviews": reviews, "movies": recent(c, project), "deliveries":deliveries}


def change(project, user, data):
    action, ident = data.get("action"), data.get("id")
    if not isinstance(ident, str) or not ident or len(ident) > 64:
        raise Error("请选择有效记录")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM projects WHERE id=? AND user_id=?", (project, user)).fetchone():
            raise Error("无法访问此项目", 404)
        if action == "deliver":
            if data.get("kind") == "movie":
                row = remakes.editable(c, project, ident, data.get("revision"))
                if row["stage"] not in ("board","complete") or json.loads(row["data"]).get("pack_version"):
                    raise Error("请先完成分镜")
                lane, formal, digest = "remakes", row["mode"]=="live", ""
            elif data.get("kind") == "creation":
                row = editing.creation(c,ident,project)
                version, digest, _ = target(c,project,ident,None)
                if (type(data.get("revision")) is not int or version!=data["revision"] or digest!=data.get("digest")
                        or not c.execute("SELECT 1 FROM creation_readiness WHERE creation_id=? AND revision=? AND source_digest=?",
                                         (ident,version,digest)).fetchone()):
                    raise Error("请先确认当前版本可发布",409)
                editing.ensure_publishable(c,ident,project)
                output = json.loads(row["data"])
                lane = "overseas" if output.get("overseas") else "discover"
                formal = not output.get("demo") and c.execute(
                    "SELECT 1 FROM task_model_metrics WHERE task_id=? AND mode='live'",(row['task_id'],)).fetchone() is not None
            else:
                raise Error("请选择交付作品")
            c.execute("INSERT OR IGNORE INTO handoffs VALUES (?,?,?,?,?,?,?,?,?)",
                      (user,project,ident,data["revision"],digest,lane,row["task_id"],now(),int(formal)))
        elif action == "pick":
            row = editing.creation(c, ident, project)
            if type(data.get("revision")) is not int or editing.revision(c, ident) != data["revision"]:
                raise Error("稿件已变化，请刷新后选择", 409)
            c.execute("""INSERT INTO batch_choices VALUES(?,?,?,?) ON CONFLICT(project_id,batch)
                         DO UPDATE SET creation_id=excluded.creation_id,picked_at=excluded.picked_at
                         WHERE creation_id<>excluded.creation_id""", (project, row['task_id'] or ident, ident, now()))
        elif action == "mark":
            row = remakes.editable(c, project, ident, data.get("revision"))
            shot, status = data.get("shot"), data.get("status")
            if (type(shot) is not int or not 0 <= shot < len(json.loads(row['data']).get('shots', []))
                    or status not in ("approved", "changes", "pending") or row['stage'] not in ('board','complete')):
                raise Error("镜头或标记不正确")
            c.execute("INSERT OR REPLACE INTO shot_marks VALUES (?,?,?,?)", (ident, row["revision"], shot, status))
        elif action == "member":
            name = data.get("name")
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40 or ident == user:
                raise Error("请填写同事的审阅编号和称呼")
            if not c.execute("SELECT id FROM users WHERE id=?", (ident,)).fetchone():
                raise Error("审阅编号不存在")
            if c.execute("SELECT count(*) FROM project_reviewers WHERE project_id=? AND reviewer<>?", (project,ident)).fetchone()[0] >= 50:
                raise Error("每个项目最多 50 位审阅人")
            c.execute("""INSERT INTO project_reviewers VALUES (?,?,?) ON CONFLICT(project_id,reviewer)
                         DO UPDATE SET name=excluded.name""", (project, ident, name.strip()))
        elif action == "remove":
            c.execute("DELETE FROM project_reviewers WHERE project_id=? AND reviewer=?", (project, ident))
        elif action == "revoke":
            c.execute("DELETE FROM reviews WHERE project_id=? AND id=?", (project, ident))
        elif action == "assign":
            reviewer = data.get("reviewer")
            if not isinstance(reviewer, str) or not c.execute(
                "SELECT 1 FROM project_reviewers WHERE project_id=? AND reviewer=?", (project, reviewer)).fetchone():
                raise Error("请选择本项目的审阅人")
            if data.get("kind") not in ("creation", "movie"):
                raise Error("请选择送审作品")
            draft, video = (ident, None) if data["kind"] == "creation" else (None, ident)
            version, digest, _ = target(c, project, draft, video)
            if type(data.get("revision")) is not int or version != data["revision"] or digest != data.get("digest", ""):
                raise Error("送审内容已变化，请刷新后核对", 409)
            c.execute("""INSERT OR IGNORE INTO reviews(id,project_id,reviewer,creation,movie,revision,digest,updated_at)
                         VALUES (?,?,?,?,?,?,?,?)""", (uid(), project, reviewer, draft, video, version, digest, now()))
        else:
            raise Error("操作不存在")
        return {"ok": True}
