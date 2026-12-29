import hashlib, json, os, queue, threading
from contextlib import nullcontext
from .db import db, uid, now, dumps, setting, ledger
from .result_imports import HAS_GOAL_METRIC, window_samples
from . import adapters, covers, discovery, overseas, overseas_library, spending, resource_limits, audit, access, questions, production
from . import content_quality, experience, delivery_metrics, draft_sources, editing, remakes, pack_jobs, pack_library, publish_pack

MAX_USER_ACTIVE = 20
MAX_GLOBAL_ACTIVE = 200
Q = queue.Queue(maxsize=MAX_GLOBAL_ACTIVE)
TERMINAL = ("SUCCEEDED", "PARTIAL", "FAILED", "CANCELLED")
DISCOVERY = ("creator", "keyword")
WORKERS = []
WORKER_ERRORS = {}
WORKER_LOCK = threading.Lock()


class TaskAdmissionError(ValueError):
    def __init__(self, message, status=429, retry_after=30):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


def history_results(project, platform, goal, account_id=None, period=None):
    """Only this project's same-platform, same-objective published results."""
    if period == "off" or (period and not account_id):
        return []
    with db() as c:
        c.execute('BEGIN')
        ids = None
        if period:
            selected, _ = window_samples(c, project, account_id, platform, goal, period)
            ids = selected.get((account_id, platform, goal, period))
            if not ids:
                return []
        rows = c.execute(
            "SELECT o.data,r.data AS results,r.updated_at,k.published_at,k.account_id,COALESCE(b.traffic_type,'unknown') AS traffic_type,COALESCE(json_extract(o.data,'$.target_platform'),s.platform) AS platform FROM creation_results r "
            "JOIN creation_outputs o ON o.id=r.creation_id JOIN source_contents s ON s.id=o.source_id "
            "JOIN creation_tracking k ON k.creation_id=o.id LEFT JOIN publication_bindings b ON b.creation_id=o.id AND b.account_id=k.account_id "
            "WHERE (? IS NULL OR k.account_id=?) AND o.project_id=? AND k.status='published' AND o.deleted_at IS NULL "
            "AND julianday(k.published_at)<=julianday('now') "
            "AND COALESCE(json_extract(o.data,'$.demo'),0)=0 AND json_extract(o.data,'$.goal')=? "
            "AND (COALESCE(json_extract(o.data,'$.target_platform'),s.platform)=? "
            "OR (?='overseas' AND COALESCE(json_extract(o.data,'$.target_platform'),s.platform) IN ('tiktok','instagram','youtube'))) "
            f"AND (? IS NULL OR {HAS_GOAL_METRIC}) AND (? IS NULL OR o.id IN (SELECT value FROM json_each(?))) "
            "ORDER BY r.updated_at DESC,o.id DESC LIMIT 12",
            (account_id, account_id, project, goal, platform, platform, account_id, period, dumps(ids)),
        ).fetchall()
    result = []
    for row in rows:
        output = json.loads(row["data"])
        if output.get("goal") != goal or output.get("demo"):
            continue
        metrics = json.loads(row["results"])
        if "windows" in metrics:
            metrics["windows"] = production.current_windows(metrics, row["published_at"])
        if period:
            entry = metrics.get("windows", {}).get(period, {})
            if entry.get({"sales":"orders","leads":"leads","reach":"views"}.get(goal)) is None:
                continue
            metrics = {"windows":{period:entry}}
        entry = {
            "title": output.get("title"), "angle": output.get("angle"), "platform": row["platform"],
            "results": metrics, "source": "用户填写或导入，未经平台验证",
            "account_id": row["account_id"], "traffic_type": row["traffic_type"],
            "published_at": row["published_at"], "recorded_at": row["updated_at"],
        }
        if not output.get("overseas"):
            if output.get("direction"):
                entry["direction"] = output["direction"]
            if output.get("cover_text"):
                entry["cover_text"] = output["cover_text"]
            if isinstance(output.get("brand_memory"), dict) and output["brand_memory"]:
                entry["brand_memory"] = {k: v for k, v in output["brand_memory"].items()
                                         if k in ("claim", "visual_anchor", "shoot_mode") and isinstance(v, str) and v.strip()}
        result.append(entry)
    return result


def discover_pick():
    value = setting("limits").get("discover_pick", 3)
    return value if type(value) is int and 1 <= value <= 10 else 3


FACT_KINDS = ("品牌资料", "产品信息", "受众画像", "账号", "其他")


def selected_assets(c, project, ids, *, text_only=False):
    if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids):
        raise ValueError("资料选择格式不正确")
    if len(ids) > resource_limits.MAX_ASSETS_PER_TASK:
        raise ValueError("一次最多选择 12 份资料")
    if not ids:
        return []
    text_filter = " AND kind!='图片'" if text_only else ""
    rows = c.execute(
        "SELECT id,name,kind,content FROM assets WHERE project_id=? AND id IN (SELECT value FROM json_each(?))"
        + text_filter + " ORDER BY created_at,id", (project, dumps(ids)),
    )
    return [dict(r) for r in rows]


def previous_outputs(c, project, source_id):
    """Pass prior creative directions, never the scores or rejected ideas."""
    previous = []
    for row in c.execute(
        "SELECT data FROM creation_outputs WHERE source_id=? AND project_id=? AND deleted_at IS NULL "
        "ORDER BY created_at DESC LIMIT 40", (source_id, project),
    ):
        data = json.loads(row["data"])
        item = {k: data.get(k, "") for k in ("direction", "angle", "title")}
        if not data.get("overseas"):
            item.update({k: data[k] for k in ("cover_text", "hook") if isinstance(data.get(k), str) and data[k].strip()})
            if isinstance(data.get("brand_memory"), dict) and data["brand_memory"]:
                item["brand_memory"] = data["brand_memory"]
        ad = data.get("ad_idea")
        if isinstance(ad, dict) and isinstance(ad.get("idea"), str):
            item["ad_idea"] = ad["idea"][:15]
        previous.append(item)
    return previous


def facts_source(c, project, asset_id):
    row = c.execute("SELECT id,name,kind,content FROM assets WHERE project_id=? AND id=?", (project, asset_id)).fetchone()
    if not row or row["kind"] not in FACT_KINDS or not row["content"].strip():
        raise ValueError("资料已删除或不再适合整理要点")
    asset = dict(row)
    return asset, hashlib.sha256(dumps(asset).encode()).hexdigest()


def selected_facts(c, assets):
    """Only use facts belonging to the same version as the submitted text."""
    texts = [a for a in assets if a.get("kind") in FACT_KINDS]
    if not texts:
        return []
    rows = c.execute(
        "SELECT f.asset_id,f.category,f.fact,f.quote,f.demo FROM json_each(?) s "
        "JOIN assets a ON a.id=json_extract(s.value,'$.id') AND a.name=json_extract(s.value,'$.name') "
        "AND a.kind=json_extract(s.value,'$.kind') AND a.content=json_extract(s.value,'$.content') "
        "JOIN asset_facts f ON f.asset_id=a.id AND instr(a.content,f.quote)>0",
        (dumps(texts),),
    ).fetchall()
    # Older summaries may broaden a quote (e.g. consultation to purchase).
    return [{**dict(r), "fact": r["quote"]} if r["category"] in ("购买路径", "可信证据") else dict(r)
            for r in rows]


def rewrite_target(c, ident, project, revision):
    row = editing.creation(c, ident, project)
    if editing.revision(c, ident) != revision:
        raise ValueError("稿件已被修改，请打开最新版本后重新发起重写")
    if production.locked(c, ident):
        raise ValueError("稿件已发布或已记录效果，保留原文；重写已取消并退回积分")
    return row


def rewrite_original(c, row):
    """Recover missing server-owned context on drafts saved by older rewrites."""
    original = json.loads(row["data"])
    initial = c.execute("SELECT data FROM creation_revisions WHERE creation_id=? AND revision=0", (row["id"],)).fetchone()
    if initial:
        first = json.loads(initial["data"])
        for key in ("goal", "image_asset_ids", "image_suggestions", "origin", "batch", "demo",
                    "audience", "value", "evidence", "topic_plan", "topic_basis", "brand_memory"):
            if key not in original and key in first:
                original[key] = first[key]
    if "goal" in original and "image_asset_ids" in original:
        return original
    task = c.execute(
        """SELECT COALESCE(json_extract(payload,'$.goal'), json_extract(payload,'$.brief.goal')) AS goal,
                  CASE WHEN json_type(payload,'$.asset_snapshot')='array' THEN
                       (SELECT json_group_array(json_extract(a.value,'$.id'))
                        FROM json_each(payload,'$.asset_snapshot') a WHERE json_extract(a.value,'$.kind')='图片')
                       WHEN json_extract(payload,'$.assets')='[]' THEN '[]' END AS images
           FROM tasks WHERE id=? AND project_id=? AND kind IN ('create','original')""",
        (row["task_id"], row["project_id"]),
    ).fetchone()
    if not task:
        return original
    if task["goal"] in content_quality.GOALS:
        original.setdefault("goal", task["goal"])
    # A saved asset's kind may have changed. If the original kinds have expired,
    # an untyped selection cannot establish which items were originally images.
    if task["images"] is not None:
        original.setdefault("image_asset_ids", json.loads(task["images"]))
    return original


def save_rewrite(c, row, payload, output):
    ident = row["id"]
    revision = payload["revision"] + 1
    reason = "红队爆款精修 · 2.0 终稿" if payload.get("mode") == "redteam" else "AI 定向重写"
    c.execute("INSERT OR IGNORE INTO creation_revisions VALUES (?,?,?,?,?)",
              (ident, 0, row["data"], "初始稿", row["created_at"]))
    c.execute("INSERT INTO creation_revisions VALUES (?,?,?,?,?)", (ident, revision, dumps(output), reason, now()))
    c.execute("UPDATE creation_outputs SET data=? WHERE id=?", (dumps(output), ident))
    return revision


def apply_rewrite(user, project, ident, task_id, expected):
    """Apply the server-generated change once. Never trust a copy supplied by the browser."""
    if not isinstance(task_id, str) or type(expected) is not int or expected < 0:
        raise editing.EditError("请提供重写任务和原稿版本")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        task = c.execute("SELECT payload,result FROM tasks WHERE id=? AND user_id=? AND project_id=? "
                         "AND kind='rewrite' AND state='SUCCEEDED'", (task_id, user, project)).fetchone()
        if not task:
            raise editing.EditError("重写预览不存在", 404)
        payload, result = json.loads(task["payload"]), json.loads(task["result"])
        if not payload.get("preview") or payload["creation_id"] != ident or payload["revision"] != expected:
            raise editing.EditError("预览与当前稿件或版本不符", 409)
        row = editing.creation(c, ident, project)
        revision = editing.revision(c, ident)
        if result.get("applied") and revision == expected + 1:
            return {"revision": revision, "data": json.loads(row["data"])}
        if revision != expected or production.locked(c, ident):
            raise editing.EditError("稿件已被修改、发布或记录效果，无法应用旧预览", 409)
        if draft_sources.signature(c, ident, project, row["task_id"]) != payload["source_digest"]:
            raise editing.EditError("业务资料已变化，请重新核对后改写", 409)
        draft = rewrite_original(c, row)
        output = questions.mark_edited({**draft, **result["preview"]}, draft)
        if result.get("redteam_review"):
            output["redteam_review"] = result["redteam_review"]
        if payload.get("execution_mode") == "demo":
            output["demo"] = True
        output = editing.recheck(output, row["platform"], draft_sources.for_creation(c, ident, project))
        revision = save_rewrite(c, row, payload, output)
        result.pop("preview")
        result.pop("redteam_review", None)
        result.update(applied=True, revision=revision)
        c.execute("UPDATE tasks SET result=? WHERE id=?", (dumps(result), task_id))
        resource_limits.check_storage(c, user)
        return {"revision": revision, "data": output}


def task_cost(kind, payload, rules=None):
    """博主/关键词入口按精选条数逐条计费：先冻结上限，成功几条结算几条，其余退回。"""
    rules = rules or setting("rules")
    if kind in pack_jobs.KINDS:
        unit = pack_jobs.price(kind, rules)
    elif kind == "search":
        unit = rules.get("search", 1)
    elif kind == "original":
        # 旧数据库没有「自主创作」规则时，沿用再创作的价格。
        unit = rules.get(kind, rules.get("create"))
    elif kind == "facts":
        # 资料结构化整理不向用户收费；真实调用的费用由供应商预算保护。
        unit = rules.get("facts", 0)
    else:
        unit = rules.get(kind)
    if type(unit) is not int or unit < 0:
        raise ValueError("任务计费配置无效")
    if kind == "analyze" and payload.get("entry") in DISCOVERY:
        return unit, unit * discover_pick()
    return unit, unit


def submit(user, project, kind, payload, actor=None, request_id=""):
    return submit_many(user, project, kind, [payload], actor, request_id)[0]


def retry(ident, actor, request_id=""):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        task = c.execute("SELECT * FROM tasks WHERE id=?", (ident,)).fetchone()
        if not task or task["state"] != "FAILED":
            raise ValueError("只能重试失败任务")
        if task["kind"] in pack_jobs.KINDS:
            raise ValueError("请在图文发布包重新核对授权与报价")
        payload = json.loads(task["payload"])
        if payload.get("temporary_expired") or (payload.get("temporary") and not content_quality.reusable_temporary(
            payload, task["updated_at"], setting("limits").get("temporary_ttl_hours", 24)
        )):
            raise ValueError("本次临时资料已过期，请用户补充资料后重新创作")
        # Historical tasks without a recorded mode can only be replayed locally.
        if payload.get("execution_mode", "demo") != setting("mode"):
            raise ValueError("原任务与当前运行模式不符，请从工作台重新提交")
        return submit_many(task["user_id"], task["project_id"], task["kind"], [payload],
                           actor, request_id, connection=c)[0]


def submission_fingerprint(kind, payload):
    # Generated metadata must not make a double click look like a new request.
    omitted = {"execution_mode", "unit_cost", "pick", "asset_snapshot", "question_context", "observation_id"}
    if kind == "original":
        omitted.add("source_id")
    value = {k: v for k, v in payload.items() if k not in omitted}
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def submit_many(user, project, kind, payloads, actor=None, request_id="", *, connection=None):
    if not payloads or len(payloads) > MAX_USER_ACTIVE:
        raise ValueError("一次提交的任务过多，请分批提交")
    ids = [uid() for _ in payloads]
    with (db() if connection is None else nullcontext(connection)) as c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        rules = setting("rules")
        costs = [task_cost(kind, payload, rules) for payload in payloads]
        total = sum(cost for _, cost in costs)
        if not c.execute(
            "SELECT 1 FROM projects WHERE id=? AND user_id=?", (project, user)
        ).fetchone():
            raise ValueError("项目不存在或无访问权限")
        mode=setting("mode")
        if mode == "live":access.require_live(c,user)
        resource_limits.check_storage(c, user, sum(len(dumps(p).encode()) for p in payloads))
        active = c.execute(
            "SELECT project_id,kind,payload FROM tasks WHERE user_id=? AND state NOT IN ('SUCCEEDED','PARTIAL','FAILED','CANCELLED')",
            (user,),
        ).fetchall()
        if len(active) + len(payloads) > MAX_USER_ACTIVE:
            raise TaskAdmissionError("进行中的任务较多，请等待完成后再提交")
        total_active = c.execute(
            "SELECT count(*) FROM tasks WHERE state NOT IN ('SUCCEEDED','PARTIAL','FAILED','CANCELLED')"
        ).fetchone()[0]
        if total_active + len(payloads) > MAX_GLOBAL_ACTIVE:
            raise TaskAdmissionError("当前排队人数较多，请稍后重试", 503)
        if kind == "facts":
            # Same asset, different source text: allow the replacement task to queue.
            payloads = [{**p, "source_digest": facts_source(c, project, p.get("asset_id"))[1]} for p in payloads]
        existing = {
            submission_fingerprint(kind, json.loads(row["payload"]))
            for row in active if row["project_id"] == project and row["kind"] == kind
        }
        for payload in payloads:
            if kind == "cover" and payload.get("prepared"):
                editing.ensure_publishable(c, payload["creation_id"], project)
                pack_library.check_cover(c, project, payload["prepared"])
            fingerprint = submission_fingerprint(kind, payload)
            if fingerprint in existing:
                raise TaskAdmissionError("相同任务正在处理中，请在任务进度中查看，无需重复提交", 409, None)
            existing.add(fingerprint)
        if not c.execute(
            "UPDATE credit_accounts SET balance=balance-?,frozen=frozen+? WHERE user_id=? AND balance>=?",
            (total, total, user, total),
        ).rowcount:
            raise ValueError("积分不足，请联系管理员补充积分")
        for ident, payload, (unit, cost) in zip(ids, payloads, costs):
            payload = dict(payload)
            payload["execution_mode"] = mode
            payload["unit_cost"] = unit
            if kind in remakes.STAGES:
                remakes.admit(c, user, project, kind, payload, mode, ident)
            if kind == "analyze" and payload.get("entry") in DISCOVERY:
                payload["pick"] = cost // unit if unit else discover_pick()
            if kind in ("create", "original"):
                wanted = payload.get("assets", [])
                rows = selected_assets(c, project, wanted)
                if set(wanted) != {r["id"] for r in rows}:
                    raise ValueError("所选资料已删除或不属于当前项目")
                payload["asset_snapshot"] = rows
                platform = payload.get("brief", {}).get("platform")
                topic = payload.get("brief", {}).get("topic", "")
                if kind == "create":
                    source_row = c.execute("SELECT platform,data FROM source_contents WHERE id=? AND project_id=?", (payload.get("source_id"), project)).fetchone()
                    if source_row:
                        platform, topic = source_row["platform"], json.loads(source_row["data"]).get("title", "")
                if platform in ("xhs", "douyin", *overseas.PLATFORMS):
                    observation = questions.clean(payload.get("observation"))
                    if observation:
                        payload["observation_id"] = questions.save(c, project, observation)
                    # Validate the user input independently, then fit optional
                    # retrieved evidence into the remaining input allowance.
                    payload["question_context"] = []
                    resource_limits.validate_inputs(payload)
                    payload["question_context"] = questions.context(
                        c, project, platform, topic + " " + payload.get("temporary", "")[:500] + " " + payload.get("requirements", ""),
                        payload.get("observation_id"), selected_facts(c, rows), rows,
                        account_id=payload.get("feedback_account_id") or payload.get("brief", {}).get("feedback_account_id"))
                    while payload["question_context"]:
                        try:
                            resource_limits.validate_inputs(payload)
                            break
                        except ValueError:
                            payload["question_context"].pop()
                resource_limits.validate_inputs(payload)
            resource_limits.check_storage(c, user, len(dumps(payload).encode()))
            c.execute(
                "INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    ident,
                    user,
                    project,
                    kind,
                    "PENDING",
                    dumps(payload),
                    None,
                    None,
                    cost,
                    None,
                    None,
                    now(),
                    now(),
                ),
            )
            delivery_metrics.record_task(c, ident, kind, mode)
            if mode == "live" and not actor:
                experience.admitted(c,user,kind,payload)
            if cost:
                ledger(c, user, ident, "FREEZE", -cost, "冻结：" + kind)
        if actor:
            audit.record(c, actor, "task.retry", project, {"task_ids": ids, "kind": kind}, request_id)
        # Nonblocking bounded handoff while holding the DB write transaction.
        # Workers can only claim after commit; a full queue rolls back all credits.
        try:
            for ident in ids:
                Q.put(ident, block=False)
        except queue.Full:
            raise TaskAdmissionError("当前排队人数较多，请稍后重试", 503)
    return ids


def cancel(ident, user):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        task = c.execute(
            "SELECT * FROM tasks WHERE id=? AND user_id=?", (ident, user)
        ).fetchone()
        if not task or task["state"] in TERMINAL:
            raise ValueError("任务已结束，无法取消")
        if json.loads(task['payload']).get('execution_mode', setting('mode')) == 'live' and task['state'] != 'PENDING':
            raise TaskAdmissionError('任务已开始，可能已产生外部服务费用，无法取消；失败仍自动退还积分', 409, None)
        c.execute(
            "UPDATE credit_accounts SET balance=balance+?,frozen=frozen-? WHERE user_id=?",
            (task["cost"], task["cost"], user),
        )
        if task["kind"] in pack_jobs.KINDS:
            pack_jobs.event(c, task["project_id"], json.loads(task["payload"])["creation"], "cancelled", ident)
        ledger(c, user, ident, "REFUND", task["cost"], "用户取消，释放冻结积分")
        c.execute(
            "UPDATE tasks SET state='CANCELLED',updated_at=? WHERE id=?", (now(), ident)
        )


def state(ident, s):
    with db() as c:
        return bool(c.execute(
            "UPDATE tasks SET state=?,updated_at=? WHERE id=? AND state NOT IN ('SUCCEEDED','PARTIAL','FAILED','CANCELLED')",
            (s, now(), ident),
        ).rowcount)


def active(ident):
    with db() as c:
        row = c.execute("SELECT state FROM tasks WHERE id=?", (ident,)).fetchone()
    return bool(row and row["state"] not in TERMINAL)


def fail(ident, error):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        task = c.execute("SELECT * FROM tasks WHERE id=?", (ident,)).fetchone()
        if not task or task["state"] in TERMINAL:
            return
        c.execute(
            "UPDATE credit_accounts SET balance=balance+?,frozen=frozen-? WHERE user_id=?",
            (task["cost"], task["cost"], task["user_id"]),
        )
        if task["kind"] in pack_jobs.KINDS:
            pack_jobs.event(c, task["project_id"], json.loads(task["payload"])["creation"], "failed", ident)
        ledger(c, task["user_id"], ident, "REFUND", task["cost"], "任务失败，自动退还")
        c.execute(
            "UPDATE tasks SET state='FAILED',error=?,updated_at=? WHERE id=?",
            (error[:300], now(), ident),
        )


def run(ident):
    with db() as c:
        # Queue publication occurs inside admission's write transaction. Wait for
        # that commit before reading the execution identity, just like the claim.
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT user_id,payload FROM tasks WHERE id=?',(ident,)).fetchone()
    if not row:return
    with spending.scope(row['user_id'], ident, paid=json.loads(row['payload']).get('execution_mode',setting('mode'))=='live'), adapters.task_scope(lambda: active(ident)):
        try:
            return _run(ident)
        except adapters.TaskCancelled:
            return


def _run(ident):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute(
            "UPDATE tasks SET state='PROCESSING',updated_at=? WHERE id=? AND state='PENDING'",
            (now(), ident),
        ).rowcount:
            return
        t = dict(c.execute("SELECT * FROM tasks WHERE id=?", (ident,)).fetchone())
    payload = json.loads(t["payload"])
    kind = t["kind"]
    if kind in pack_jobs.KINDS:
        return pack_jobs.run(t, payload)
    if kind in remakes.STAGES:
        return remakes.run(t, payload)
    if kind == "search":
        return run_search(t, payload)
    demo = payload.get("execution_mode", setting("mode")) == "demo"
    p = payload.get("platform", "xhs")
    version = None
    model = "demo"
    new_sources = []
    pending_references = []
    outputs = []
    image = None
    failures = []
    if kind in ("create", "cover"):
        with db() as c:
            source = c.execute(
                "SELECT * FROM source_contents WHERE id=? AND project_id=?",
                (payload["source_id"], t["project_id"]),
            ).fetchone()
            if not source:
                raise ValueError("参考内容不存在")
            content = json.loads(source["data"])
            p = source["platform"]
    if kind != "cover":
        if kind == "original":
            p = payload["brief"]["platform"]
        name = (
            "asset_facts"
            if kind == "facts"
            else (
                p + "_redteam"
                if kind == "rewrite" and payload.get("mode") == "redteam"
                else p + "_" + {"analyze": "analysis", "create": "creation", "original": "original", "rewrite": "rewrite"}[kind]
            )
        )
        with db() as c:
            version = c.execute(
                "SELECT * FROM skill_versions WHERE name=? AND status='Published' ORDER BY version DESC LIMIT 1",
                (name,),
            ).fetchone()
        # 演示模式只用预置模板，不读 Skill。
        if not version and not demo:
            raise ValueError("未找到已发布的拆解/创作 Skill")
    prompt = version["prompt"] if version else ""
    if kind == "analyze":
        if not state(ident, "FETCHING"):
            return
        entry = payload.get("entry", "single")
        if demo:
            indexes = (
                range(payload.get("pick") or discover_pick())
                if entry in DISCOVERY
                else [sum(map(ord, payload["text"])) % 6]
            )
            contents = [
                adapters.demo_content(
                    i, p, payload["text"] if entry != "keyword" else ""
                )
                for i in indexes
            ]
        else:
            adapter = adapters.TikHubAdapter()
            if entry in ("single", "batch"):
                contents = [adapter.getContentDetail(payload["text"], p)]
            else:
                raw = (
                    adapter.listCreatorContents(payload["text"], p)
                    if entry == "creator"
                    else adapter.searchContents(payload["text"], p)
                )
                items = discovery.list_items(raw, p)
                if not items:
                    raise ValueError("数据源未返回可识别的内容 ID，请检查接口返回结构")
                field = "account_median" if entry == "creator" else "category_median"
                base = discovery.baseline(items)
                contents = []
                for item in discovery.pick(
                    items, payload.get("pick") or discover_pick(), field, base
                ):
                    if item["selection"]["evidence_status"] == "needs_metrics":
                        pending_references.append({"title":item["title"], "url":item["url"]})
                        continue
                    if not active(ident):
                        return
                    try:
                        content = adapter.getContentDetail(item["url"], p)
                    except Exception as e:
                        failures.append({"url": item["url"], "error": reason(e)})
                        continue
                    if base:
                        content[field] = base
                    # Detail responses sometimes omit counters shown by the source list.
                    # Preserve the observed evidence and prefer the newer detail's zero.
                    for key in ("likes", "saves", "comments", "age_days", "followers"):
                        if content.get(key) is None and item.get(key) is not None:
                            content[key] = item[key]
                    content["selection"] = item["selection"]
                    contents.append(content)
        if not state(ident, "ANALYZING"):
            return
        for content in contents:
            if not active(ident):
                return
            provided = payload.get("transcript", "") if entry == "single" else ""
            if not content.get("demo") and (
                provided or content.get("media_url") or content["platform"] == "douyin"
            ):
                adapters.attach_transcript(content, provided)
            if not active(ident):
                return
            try:
                analysis, model = adapters.analyze(content, prompt)
            except Exception as e:
                if entry not in DISCOVERY:
                    raise
                failures.append({"url": content.get("url", ""), "error": reason(e)})
                continue
            # Model prose must never overwrite platform metrics, identity or demo provenance.
            analysis.pop("source", None)
            content["origin"] = {
                "entry": entry,
                "query": payload["text"] if entry == "keyword" else "",
                "provider": "demo" if demo else "TikHub",
                "fetched_at": now(),
            }
            new_sources.append((uid(), content, analysis))
        if not new_sources and not pending_references:
            raise ValueError(
                "精选内容均未能完成拆解："
                + (failures[0]["error"] if failures else "没有可用内容")
            )
    elif kind == "create":
        if not state(ident, "GENERATING"):
            return
        with db() as c:
            assets = (list(payload["asset_snapshot"]) if "asset_snapshot" in payload
                      else selected_assets(c, t["project_id"], payload.get("assets", [])))
            prior = c.execute(
                "SELECT count(*) FROM tasks WHERE project_id=? AND kind='create' AND state='SUCCEEDED' "
                "AND json_extract(payload,'$.source_id')=?", (t["project_id"], payload["source_id"]),
            ).fetchone()[0]
            batch = prior + 1
            row = c.execute(
                "SELECT data FROM analysis_outputs WHERE source_id=? ORDER BY created_at DESC LIMIT 1",
                (payload["source_id"],),
            ).fetchone()
            analysis = json.loads(row["data"]).get("sections", []) if row else []
            # 同一参考再次生成时，把已有稿件的方向、切角与品牌记忆告诉模型：换切角、续识别。
            previous = previous_outputs(c, t["project_id"], payload["source_id"])
            facts = selected_facts(c, assets)
        if payload.get("temporary"):
            assets.append({"id": "temporary", "name": "临时资料", "content": payload["temporary"]})
        selected_image_ids = [a["id"] for a in assets if a.get("kind") == "图片"]
        if not active(ident):
            return
        outputs, model = adapters.create(
            content,
            assets,
            payload.get("requirements", ""),
            prompt,
            batch,
            analysis=analysis,
            creative_mode=payload.get("creative_mode", "auto"),
            previous=previous,
            demo=demo,
            goal=payload.get("goal", "leads"),
            history_results=history_results(t["project_id"], content["platform"], payload.get("goal", "leads"), payload.get("feedback_account_id"),payload.get("feedback_window")),
            facts=facts,
            observations=payload.get("question_context", []),
        )
        for output in outputs:
            output["image_asset_ids"] = selected_image_ids
    elif kind == "original":
        brief = payload["brief"]
        if not state(ident, "FETCHING"):
            return
        benchmark = (overseas.benchmark(t["project_id"], brief) if brief["platform"] in overseas.PLATFORMS
                     else adapters.fetch_benchmark(brief.get("keyword") or brief["topic"], brief["platform"], demo))
        if not state(ident, "GENERATING"):
            return
        with db() as c:
            batch = 1 + c.execute(
                "SELECT count(DISTINCT task_id) FROM creation_outputs WHERE source_id=?",
                (payload["source_id"],),
            ).fetchone()[0]
            previous = previous_outputs(c, t["project_id"], payload["source_id"])
            assets = list(payload.get("asset_snapshot", []))
            facts = selected_facts(c, assets)
        if payload.get("temporary"):
            assets.append({"id": "temporary", "name": "临时资料", "content": payload["temporary"]})
        selected_image_ids = [a["id"] for a in assets if a.get("kind") == "图片"]
        if not active(ident):
            return
        if brief["platform"] in overseas.PLATFORMS:
            outputs, model = overseas.create(
                brief,
                benchmark,
                assets,
                payload.get("requirements", ""),
                prompt,
                batch,
                previous=previous,
                demo=demo,
                history_results=history_results(t["project_id"], brief["platform"], brief.get("goal", "leads"), brief.get("feedback_account_id"),brief.get("feedback_window")),
                observations=payload.get("question_context", []),
            )
        else:
            outputs, model = adapters.create_original(
                brief,
                benchmark,
                assets,
                payload.get("requirements", ""),
                prompt,
                batch,
                previous=previous,
                demo=demo,
                history_results=history_results(t["project_id"], brief["platform"], brief.get("goal", "leads"), brief.get("feedback_account_id"),brief.get("feedback_window")),
                facts=facts,
                observations=payload.get("question_context", []),
            )
        for output in outputs:
            output["image_asset_ids"] = selected_image_ids
            output["origin"] = "original"
            if demo:
                output["demo"] = True
    elif kind == "facts":
        if not state(ident, "GENERATING"):
            return
        with db() as c:
            asset, source_digest = facts_source(c, t["project_id"], payload["asset_id"])
        if payload.get("source_digest", source_digest) != source_digest:
            raise ValueError("资料版本已变化，旧版要点整理已终止")
        facts, model = adapters.extract_facts(asset, prompt, demo)
        if not facts:
            raise ValueError("这份资料没有整理出可用要点")
    elif kind == "rewrite":
        if not state(ident, "GENERATING"):
            return
        with db() as c:
            c.execute("BEGIN")
            row = rewrite_target(c, payload["creation_id"], t["project_id"], payload["revision"])
            if payload.get("source_digest") and draft_sources.signature(c, row["id"], t["project_id"], row["task_id"]) != payload["source_digest"]:
                raise ValueError("所选资料已变化，请重新发起重写")
            draft = rewrite_original(c, row)
            assets = draft_sources.for_creation(c, row["id"], t["project_id"])
        if payload.get("mode") == "redteam":
            output, model = adapters.redteam_rewrite(
                draft, payload.get("instruction", ""), prompt, p, demo, assets
            )
        else:
            options = {"field": payload["field"]} if payload.get("field") else {}
            output, model = adapters.rewrite(
                draft, payload["instruction"], prompt, p, demo, assets, **options
            )
    else:
        if not state(ident, "GENERATING"):
            return
        with db() as c:
            output = c.execute(
                "SELECT data FROM creation_outputs WHERE id=? AND project_id=? AND deleted_at IS NULL",
                (payload["creation_id"], t["project_id"]),
            ).fetchone()
        if not output:
            raise ValueError("稿件已删除或不存在")
        if payload.get("prepared"):
            with db() as c:
                pack_library.check_cover(c, t["project_id"], payload["prepared"])
            image = covers.render(payload["prepared"], final=True)
        else:
            image = adapters.cover(json.loads(output["data"]), payload["direction"], demo=demo)
        model = "demo-svg" if image["demo"] else image.get("model", "image")
    if outputs:
        from . import platform_review
        if not active(ident):
            return
        goal = (payload["brief"] if kind == "original" else payload).get("goal", "leads")
        outputs = platform_review.rank(outputs, p, goal, demo=demo)
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT state FROM tasks WHERE id=?", (ident,)).fetchone()[0] in (
            TERMINAL
        ):
            return
        if (
            image
            and not c.execute(
                "SELECT 1 FROM creation_outputs WHERE id=? AND project_id=? AND deleted_at IS NULL",
                (payload["creation_id"], t["project_id"]),
            ).fetchone()
        ):
            raise ValueError("稿件已删除，封面任务已终止")
        result = {}
        version_id = (
            version["id"] if version else (image.get("renderer") if image else None)
        )
        if new_sources:
            for sid, content, analysis in new_sources:
                c.execute(
                    "INSERT INTO source_contents VALUES (?,?,?,?,?,?,?)",
                    (
                        sid,
                        t["project_id"],
                        p,
                        content.get("url", ""),
                        dumps(content),
                        0,
                        now(),
                    ),
                )
                c.execute(
                    "INSERT INTO analysis_outputs VALUES (?,?,?,?,?,?)",
                    (uid(), sid, dumps(analysis), version_id, ident, now()),
                )
            result["source_ids"] = [s[0] for s in new_sources]
        if kind == "original":
            brief_data = {
                **payload["brief"],
                "kind": "brief",
                "title": payload["brief"]["topic"],
                "demo": demo,
                "benchmark": benchmark,
                "assets": payload.get("assets", []),
                "requirements": payload.get("requirements", ""),
                "observation_id": payload.get("observation_id"),
            }
            if c.execute(
                "SELECT 1 FROM source_contents WHERE id=? AND project_id=?",
                (payload["source_id"], t["project_id"]),
            ).fetchone():
                c.execute(
                    "UPDATE source_contents SET data=? WHERE id=?",
                    (dumps(brief_data), payload["source_id"]),
                )
            else:
                c.execute(
                    "INSERT INTO source_contents VALUES (?,?,?,?,?,?,?)",
                    (
                        payload["source_id"],
                        t["project_id"],
                        brief_data["platform"],
                        "",
                        dumps(brief_data),
                        0,
                        now(),
                    ),
                )
            result["brief_id"] = payload["source_id"]
        if kind == "facts":
            if facts_source(c, t["project_id"], payload["asset_id"])[1] != source_digest:
                raise ValueError("资料版本已变化，旧版要点整理已终止")
            # 重新整理整组替换该资料的旧要点
            c.execute("DELETE FROM asset_facts WHERE asset_id=?", (payload["asset_id"],))
            for fact in facts:
                c.execute(
                    "INSERT INTO asset_facts VALUES (?,?,?,?,?,?,?,?)",
                    (
                        uid(),
                        payload["asset_id"],
                        t["project_id"],
                        fact["category"],
                        fact["fact"].strip(),
                        fact["quote"],
                        1 if demo else 0,
                        now(),
                    ),
                )
            result["facts"] = len(facts)
        if kind == "rewrite":
            target = payload["creation_id"]
            row = rewrite_target(c, target, t["project_id"], payload["revision"])
            if payload.get("source_digest") and draft_sources.signature(c, target, t["project_id"], row["task_id"]) != payload["source_digest"]:
                raise ValueError("所选资料已变化，请重新发起重写")
            output = editing.recheck(output, p, draft_sources.for_creation(c, target, t["project_id"]))
            if payload.get("preview"):
                # Store only the changed public copy, not images, citations or source documents.
                fields = {*editing.FIELDS, *editing.REWRITE_LISTS, "tags", "script", "comment_layout"}
                changes = {k: v for k, v in output.items() if k in fields and draft.get(k) != v}
                if not changes:
                    raise ValueError("改写未改变原文，请换一个要求")
                result.update(preview=changes, revision=payload["revision"], creation_ids=[target])
                if output.get("redteam_review"):
                    result["redteam_review"] = output["redteam_review"]
            else:
                result["revision"] = save_rewrite(c, row, payload, output)
        if outputs:
            ids = []
            # Workspace pages read newest first. Keep the winner on the first page of a split batch.
            reviewed = bool(outputs[0].get("platform_review"))
            for output in reversed(outputs) if reviewed else outputs:
                oid = uid()
                ids.append(oid)
                c.execute(
                    "INSERT INTO creation_outputs VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        oid,
                        t["project_id"],
                        payload["source_id"],
                        ident,
                        dumps(output),
                        version_id,
                        0,
                        None,
                        now(),
                    ),
                )
            if reviewed:
                ids.reverse()
                result["recommended_id"] = ids[0]
                result["review_source"] = outputs[0]["platform_review"]["source"]
            result["creation_ids"] = ids
        if image:
            if payload.get("prepared"):
                editing.ensure_publishable(c, payload["creation_id"], t["project_id"])
                pack_library.check_cover(c, t["project_id"], payload["prepared"])
                issues = publish_pack.cover_issues(c, t["project_id"], payload["creation_id"], payload["prepared"]["brief"])
                if issues:
                    raise editing.EditError(issues[0], 409)
            iid = uid()
            c.execute(
                "INSERT INTO generated_images VALUES (?,?,?,?,?,?)",
                (
                    iid,
                    t["project_id"],
                    payload["creation_id"],
                    dumps(image),
                    ident,
                    now(),
                ),
            )
            result["image_id"] = iid
        charged = t["cost"]
        if kind == "analyze" and payload.get("entry") in DISCOVERY:
            unit = payload.get("unit_cost", t["cost"])
            charged = min(t["cost"], unit * len(new_sources))
        refund = t["cost"] - charged
        c.execute(
            "UPDATE credit_accounts SET frozen=frozen-?,balance=balance+? WHERE user_id=?",
            (t["cost"], refund, t["user_id"]),
        )
        if refund:
            ledger(
                c,
                t["user_id"],
                ident,
                "REFUND",
                refund,
                "逐条结算：未完成或未找到的条目退回",
            )
        ledger(c, t["user_id"], ident, "SETTLE", 0, "结算：" + kind)
        notices = []
        if pending_references:
            result["pending_references"] = pending_references
            notices.append(f"{len(pending_references)} 条缺少互动，待核实且未扣积分")
            if not new_sources:
                model = None
        if failures:
            notices.append(f"{len(failures)} 条未完成，已退回对应积分")
            result["failures"] = failures
        result["charged"] = charged
        c.execute(
            "UPDATE tasks SET state=?,result=?,cost=?,model=?,skill_version=?,updated_at=?,error=? WHERE id=?",
            (
                "PARTIAL" if notices else "SUCCEEDED",
                dumps(result),
                charged,
                model,
                version_id,
                now(),
                "；".join(notices) or None,
                ident,
            ),
        )

        resource_limits.check_storage(c,t["user_id"])


def reason(e):
    return str(e)[:120] if isinstance(e, ValueError) else "外部服务或任务处理失败"


def run_search(task, payload):
    result = overseas_library.fetch_search(task['project_id'], payload['platform'], payload['query'])
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT state FROM tasks WHERE id=?',(task['id'],)).fetchone()
        if row['state'] in TERMINAL:return
        result=overseas_library.persist_search(c,task['project_id'],payload['platform'],payload['query'],result)
        refund=task['cost'] if result.get('cached') else 0
        c.execute('UPDATE credit_accounts SET frozen=frozen-?,balance=balance+? WHERE user_id=?',
                  (task['cost'],refund,task['user_id']))
        if refund:ledger(c,task['user_id'],task['id'],'REFUND',refund,'搜索缓存命中，退回预留积分')
        ledger(c,task['user_id'],task['id'],'SETTLE',0,'结算：海外搜索')
        stored={'item_ids':[i['id'] for i in result['items']],'cached':result.get('cached',False),'charged':task['cost']-refund}
        c.execute("UPDATE tasks SET state='SUCCEEDED',result=?,cost=?,updated_at=? WHERE id=?",
                  (dumps(stored),task['cost']-refund,now(),task['id']))
        resource_limits.check_storage(c,task['user_id'])


def worker_health():
    with WORKER_LOCK:
        return {'workers':len(WORKERS),'alive':sum(t.is_alive() for t in WORKERS),
                'settlement_errors':len(WORKER_ERRORS),'queue_depth':Q.qsize()}


def settle_failure(ident, error):
    delay=0.1
    while True:
        try:
            fail(ident,error)
            with WORKER_LOCK:WORKER_ERRORS.pop(threading.get_ident(),None)
            return
        except Exception as exc:
            with WORKER_LOCK:WORKER_ERRORS[threading.get_ident()]=ident
            audit.event('task.settlement_retry',task_id=ident,error_type=type(exc).__name__)
            # Keep this worker alive and retry the idempotent refund; never reissue a paid call.
            threading.Event().wait(delay)
            delay=min(5,delay*2)


def worker():
    while True:
        ident=Q.get()
        try:
            try:
                run(ident)
            except Exception as exc:
                audit.event('task.failed',task_id=ident,error_type=type(exc).__name__)
                settle_failure(ident, str(exc)[:300] if isinstance(exc,ValueError) else '外部服务或任务处理失败，请重试')
        finally:
            Q.task_done()


def start():
    # Check before restart recovery: a duplicate start must never refund live work.
    workers = int(os.environ.get('DAOLOOK_WORKERS', '2'))
    if not 1 <= workers <= MAX_USER_ACTIVE:
        raise ValueError('任务线程数量超出范围')
    with WORKER_LOCK:
        if any(t.is_alive() for t in WORKERS):
            raise RuntimeError('任务线程已经启动；不支持同进程重复启动')
        with db() as c:
            stale=[r['id'] for r in c.execute("SELECT id FROM tasks WHERE state NOT IN ('SUCCEEDED','PARTIAL','FAILED','CANCELLED')")]
        for ident in stale:
            fail(ident,'服务重启，未完成任务已退回积分，可重新提交')
        WORKERS.clear()
        WORKER_ERRORS.clear()
        for index in range(workers):
            thread=threading.Thread(target=worker,daemon=True,name='daolook-worker-'+str(index))
            WORKERS.append(thread)
            thread.start()
