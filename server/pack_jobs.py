"""Quoted page jobs. Inputs are immutable references; model output never selects itself."""

import datetime
import json
import os
import re
import shutil
from xml.etree import ElementTree

from . import adapters, model_catalog, resource_limits
from . import pack_library as lib
from .db import db, dumps, ledger, now, setting, uid
from .editing import EditError
from .pack_library import NAMES, ROLES, digest

KINDS = {
    "pack_note": "analyze",
    "pack_vision": "remake_analyze",
    "pack_image": "remake_board",
    "pack_motion": "remake_render",
}
FIELDS = ("构图", "光线", "机位", "动作", "场景", "商品关系", "留字区")
LEVELS = ("保持", "低", "中", "高")

# Transfer only photographic terms. Suggestions can contain private copy or model instructions.
PHOTO_CUES = {
    "构图": r"对角线|引导线|框中框|中心构图|对称构图|放射状|扇形|错位|虚实对比|明暗对比|冷暖对比",
    "机位": r"垂直俯拍|桌面俯拍|俯拍|俯视|平拍|平视|侧拍|仰拍|斜俯",
    "景别": r"局部特写|微距|特写|近景|中景|全景|浅景深|背景虚化",
    "光线": r"侧逆光|逆光|侧光|顶光|自然光|窗光|柔光|硬光|漫射光",
}


def photo_cues(data, page):
    idea, shots = data.get("ad_idea"), data.get("image_suggestions")
    if not isinstance(idea, dict) or not all(isinstance(idea.get(k), str) and idea[k].strip() for k in ("idea", "anchor")):
        return {}
    if not isinstance(shots, list) or page >= len(shots) or not isinstance(shots[page], str):
        return {}
    # Use the same 200-character input limit as each of the studio's photography fields.
    fragments = re.split(r"[，,。；;！？\n]", shots[page][:200])
    cues = "。".join(s for s in fragments if not re.search("不|避免|禁止|别用|勿", s))
    return {field: match[0] for field, pattern in PHOTO_CUES.items() if (match := re.search(pattern, cues))}


def price(kind, rules):
    return 0 if setting("mode") == "demo" else rules.get(KINDS[kind])


def event(c, project, creation, kind, version, data=None):
    c.execute(
        "INSERT OR IGNORE INTO pack_events VALUES (?,?,?,?,?,?)",
        (project, creation, kind, version, dumps(data or {}), now()),
    )


def enabled(user):
    flag = os.environ.get("DAOLOOK_PACK_PILOT", "demo")
    return flag == "1" or (flag == "demo" and setting("mode") == "demo") or user in flag.split(",")


def routes(kind):
    if setting("mode") == "demo":
        return {"demo": None} if kind != "pack_note" else {}
    if kind == "pack_note":
        cfg = setting("tikhub")
        return {"TikHub": None} if cfg.get("api_key") and cfg.get("endpoints", {}).get("xhs_detail") else {}
    route = {"pack_image": "remake_image", "pack_motion": "remake_video", "pack_vision": "remake_vision"}[kind]
    result = {}
    for pid, cfg, model in adapters.candidates(route):
        role = model_catalog.ROLES[route]
        if role in model_catalog.capabilities({}, model.lower()):
            result[pid + "/" + model] = (pid, cfg, model)
    return result


def capabilities(user):
    rules = setting("rules")
    pilot = enabled(user)
    options = {k: list(routes(k)) if pilot else [] for k in KINDS}
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        options["pack_image"] = options["pack_motion"] = options["pack_vision"] = []
    resolutions = (
        ["480p", "720p", "1080p"]
        if setting("mode") == "demo"
        else os.getenv("DAOLOOK_PACK_VIDEO_SIZES", "720p").split(",")
    )
    return {
        "enabled": pilot,
        "models": options,
        "prices": {k: price(k, rules) for k in KINDS},
        "sizes": [v for v in ("480p", "720p", "1080p") if v in resolutions and options["pack_motion"]],
    }


def version(c, project, creation, vid, purpose="preview", include=True, cache=None):
    row = c.execute(
        "SELECT v.id,v.review,v.digest,v.extra,t.kind,t.state,t.payload,t.cost,t.created_at,t.model,t.error,"
        + ("v.bytes" if include else "v.bytes IS NOT NULL AS available")
        + " FROM pack_versions v JOIN tasks t ON v.id=t.id WHERE v.id=? AND v.project_id=? AND v.creation_id=?",
        (vid, project, creation),
    ).fetchone()
    if not row:
        raise EditError("版本不存在", 404)
    result = dict(row)
    config = result["config"] = json.loads(result.pop("payload"))
    result["extra"] = json.loads(result["extra"])
    if config["execution_mode"] != setting("mode"):
        raise EditError("演示与真实版本不能混用", 409)
    if purpose == "deliver" and (row["review"] != "approved" or row["state"] != "SUCCEEDED"):
        raise EditError("请先完成质检", 409)
    for asset, key in config.get("refs", {}).items():
        if cache is not None and asset in cache:
            current = cache[asset]
        else:
            current = lib.source(c, project, asset, purpose)[1]
            if cache is not None:
                cache[asset] = current
        if current != key:
            raise EditError("来源图片已变化", 409)
    return result


def history(c, project, creation):
    results = []
    cache = {}
    for row in c.execute(
        "SELECT id FROM pack_versions WHERE project_id=? AND creation_id=? ORDER BY rowid DESC",
        (project, creation),
    ):
        try:
            v = version(c, project, creation, row[0], include=False, cache=cache)
        except EditError as exc:
            results.append({"id": row[0], "state": "INVALID", "error": str(exc)})
            continue
        v["resumable"] = bool(v["extra"].pop("handle", None)) and v["state"] in ("FAILED", "CANCELLED")
        v["extra"].pop("layer", None)
        v["config"].pop("still_svg", None)
        bill = c.execute(
            "SELECT SUM(f.usd) FROM finance_entries f JOIN external_calls e ON f.call_id=e.id "
            "WHERE f.kind='model_bill' AND e.task_id=?",
            (v["id"],),
        ).fetchone()[0]
        v["supplier_usd"] = None if bill is None else bill / 1000000
        if v["kind"] == "pack_note" and not v["available"]:
            v["extra"].pop("items", None)
        results.append(v)
    return results


def lookup(c, project, creation, key):
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("文件摘要无效")
    matches = []
    for item in lib.library(c, project).values():
        if item.get("digest") == key:
            matches.append(item)
        elif not item.get("digest"):
            try:
                if lib.source(c, project, item["id"])[1] == key:
                    matches.append(item)
            except ValueError:
                continue
    for row in c.execute(
        "SELECT creation_id,id,review FROM pack_versions WHERE project_id=? AND digest=?", (project, key)
    ):
        matches.append(dict(row))
    for row in c.execute(
        "SELECT creation_id,created_at,data FROM pack_events WHERE project_id=? AND kind='export' "
        "AND instr(data,?)>0",
        (project, key),
    ):
        matches.append({"creation": row["creation_id"], "exported": row["created_at"], **json.loads(row["data"])})
    return {"matches": matches}


def media_file(c, project, creation, args):
    download = args.get("download") is True
    v = version(c, project, creation, args["id"], "deliver" if download else "preview")
    if v["kind"] not in ("pack_image", "pack_motion") or not v["bytes"]:
        raise ValueError("没有可用的媒体文件")
    if download:
        check_attachment(c, project, creation, v)
        event(c, project, creation, "download", v["id"], {"digest": v["digest"], "role": v["config"]["role"]})
    if v["kind"] == "pack_image":
        return {"photo": lib.inline(v["bytes"])}
    return v["bytes"]


def review(c, project, creation, args):
    v = version(c, project, creation, args["id"])
    verdict = args["review"]
    if v["kind"] not in ("pack_image", "pack_motion") or not v["bytes"] or v["review"] != "pending":
        raise EditError("只能审核待质检版本", 409)
    if verdict not in ("approved", "rejected") or (verdict == "approved" and args.get("checked") is not True):
        raise ValueError("请核对颜色、数量、纹理、标识、比例与人物授权")
    if v["kind"] == "pack_motion" and verdict == "approved":
        if args.get("watched") is not True:
            raise ValueError("请完整播放后检查首、中、尾帧")
        version(c, project, creation, v["id"], "generate", False)
    c.execute("UPDATE pack_versions SET review=? WHERE id=?", (verdict, v["id"]))
    event(c, project, creation, "quality", v["id"], {"review": verdict})
    return {"ok": True}


def text(value, limit=200):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"请填写 {limit} 字以内的文字")
    return value.strip()


def transform(raw):
    if not isinstance(raw, dict):
        raise TypeError("无效裁切")
    rotation = raw.get("rotate", 0)
    crop = raw.get("crop", 100)
    if rotation not in (0, 90, 180, 270) or crop not in (100, 90, 75):
        raise ValueError("无效裁切")
    return {"rotate": int(rotation), "crop": int(crop), "focus": text(raw.get("focus", ""), 80)}


def photo_geometry(layout, role):
    """Read the same photo window that the customer sees in the quoted SVG."""
    root = ElementTree.fromstring(layout["svg"])
    frame = root.find(".//{*}svg" if role == "cover" else ".//{*}image")
    window = [int(frame.get(k)) for k in ("x", "y", "width", "height")]
    geometry = {"window": window, "align": layout["crop"], "overlay": root.get("data-overlay") == "1"}
    if geometry["overlay"]:
        scrim = root.find(".//{*}rect[@fill='url(#ov-scrim)']")
        y = int(scrim.get("y")) - window[1]
        # Generated covers carry a provenance badge at the foot of the page.
        # Its strip can hide a product edge even when the title is at the top.
        bottom = min((int(node.get("y")) - window[1] for node in root.findall("./{*}rect[@y]")
                      if int(node.get("y")) > window[1]), default=window[3])
        geometry["clear_y"] = [0, y] if y else [int(scrim.get("height")), bottom]
    return geometry


def prepare(c, user, ctx, args):
    from . import pack_studio as studio

    project, creation, revision, source = ctx["key"]
    kind = args["kind"]
    caps = capabilities(user)
    if not caps["enabled"] or kind not in KINDS:
        raise ValueError("配图试点未开启")
    models = caps["models"][kind]
    if not models:
        raise ValueError("未配置可用服务，请手选授权照片或使用文字页")
    model = args.get("model") or models[0]
    if model not in models:
        raise ValueError("模型已变更，请重新选择")
    base = {
        "creation": creation,
        "revision": revision,
        "source": source,
        "route": model,
        "name": text(args.get("name", ""), 80) or "灵感创作 · " + ctx["texts"][0][:30],
        "refs": {},
    }
    if kind == "pack_note":
        link = adapters.TikHubAdapter().resolveShareLink(text(args["link"], 3000))
        if link["platform"] != "xhs" or args.get("authorized") is not True:
            raise ValueError("请确认有权读取这篇小红书笔记")
        return [{**base, "link": link["share_text"]}]

    def bind(asset, purpose="generate"):
        key = lib.source(c, project, asset, purpose)[1]
        base["refs"][asset] = key
        return key

    if kind == "pack_vision":
        bind(args["reference"])
        return [{**base, "reference": args["reference"], "framing": transform(args.get("framing", {}))}]
    roles = args.get("roles")
    if (
        not isinstance(roles, list)
        or not roles
        or any(r not in ROLES for r in roles)
        or len(set(roles)) != len(roles)
    ):
        raise ValueError("请选择要处理的页面")
    if kind == "pack_motion":
        if args.get("resume"):
            previous = version(c, project, creation, args["resume"], "generate", False)
            if (
                previous["kind"] != "pack_motion"
                or previous["state"] not in ("FAILED", "CANCELLED")
                or not previous["extra"].get("handle")
            ):
                raise EditError("原视频没有可恢复的远端任务", 409)
            cfg = previous["config"]
            if cfg["revision"] != revision or cfg["source"] != source or cfg["route"] != model:
                raise EditError("原任务的稿件、资料或模型已改变", 409)
            return [
                {
                    **{k: v for k, v in cfg.items() if k not in ("execution_mode", "unit_cost")},
                    "resume": args["resume"],
                }
            ]
        size = args["size"]
        prompt = text(args["prompt"])
        if size not in caps["sizes"] or not prompt or args.get("confirmed") is not True:
            raise ValueError("请选择可用档位，确认静图并填写动作")
        items = []
        for role in roles:
            i = ROLES.index(role)
            plan = ctx["plans"][i]
            if plan["text_only"] or plan.get("review"):
                raise ValueError("请先核对并选择静图")
            _, key, _ = studio.resolve(c, ctx, i, "deliver")
            if plan["version"]:
                refs = version(c, project, creation, plan["version"], "generate", False)["config"]["refs"]
            else:
                refs = {plan["photo"]: key}
            layout = studio.layout(ctx, i, plan, key)
            if args.get("with_text") is True:
                issues = studio.check_claims(c, ctx)
                if issues:
                    raise EditError(issues[0], 409)
            items.append(
                {
                    **base,
                    "refs": refs,
                    "role": role,
                    "size": size,
                    "prompt": prompt,
                    "parent": plan["version"],
                    "photo": plan["photo"],
                    "still": key,
                    "layout": studio.signature(layout),
                    **photo_geometry(layout, role),
                    "still_svg": layout["svg"] if args.get("with_text") is True else "",
                    "with_text": args.get("with_text") is True,
                }
            )
        return items
    if args.get("local"):
        raise ValueError("当前模型不支持局部重做，请改为整图重做并重新确认费用")
    strategy = args.get("strategy", "missing")
    if strategy not in ("missing", "redo", "free", "original"):
        raise ValueError("请选择补图策略")
    if strategy == "original":
        return []
    mode = args.get("product_mode", "keep")
    if mode not in ("keep", "replace", "scene"):
        raise ValueError("请选择商品策略")
    product = args.get("product") if mode != "scene" else ""
    reference = args.get("reference", "")
    if mode != "scene" and not product:
        raise ValueError("请另选决定商品外观的实物图")
    if mode == "replace" and (not reference or product == reference):
        raise ValueError("换品需要不同的拍法参考与商品实拍")
    if args.get("category", "通用") not in ("通用", "服饰"):
        raise ValueError("请选择品类")
    base.update(
        product=product,
        reference=reference,
        product_mode=mode,
        category=args.get("category", "通用"),
        locks=text(args.get("locks", "")),
        framing=transform(args.get("framing", {})),
        product_frame=transform(args.get("product_frame", {}) if product else {}),
        strategy=strategy,
    )
    variants = args.get("variants", 1)
    if type(variants) != int or not 1 <= variants <= 3 or (variants > 1 and len(roles) != 1):
        raise ValueError("多种拍法每次仅限一页，最多 3 版")
    missing = (
        {p["role"] for p in studio.view(c, ctx, user)["pages"] if p["missing"]} if strategy == "missing" else set()
    )
    items = []
    for role in roles:
        i = ROLES.index(role)
        plan = ctx["plans"][i]
        if plan["locked"] or (strategy == "missing" and role not in missing):
            raise ValueError(NAMES[i] + "已锁定或无需补图")
        if studio.FACT.search(ctx["texts"][i]):
            raise ValueError(NAMES[i] + "涉及事实，请使用实拍或文字页")
        params = args.get("settings", {}).get(role, {})
        background, display = params.get("background", "中"), params.get("display", "保持")
        if background not in LEVELS or display not in LEVELS:
            raise ValueError("请选择有效的变化强度")
        brief = {k: text(params.get(k, "")) for k in FIELDS}
        if background == display == "保持" and not any(brief.values()) and mode != "replace":
            continue
        if re.search("换色|改变商品|更换商品|增加商品|替换商标|复制人物|更换包装", dumps(brief)):
            raise ValueError(NAMES[i] + "的拍摄要求与商品或人物锁定冲突")
        if product and bind(product) in ctx["marked"]:
            raise ValueError("AI 示意图只可作为拍法参考，请另选商品实拍")
        if reference and bind(reference) == base["refs"].get(product) and mode == "replace":
            raise ValueError("换品不能使用同一张图")
        directed = any(brief.values()) or base["framing"]["focus"] or base["product_frame"]["focus"]
        cues = {} if directed else photo_cues(ctx["data"], i)
        for number in range(variants):
            items.append(
                {
                    **base,
                    "role": role,
                    "sentence": ctx["texts"][i],
                    "parent": plan["version"],
                    "background": background,
                    "display": display,
                    "brief": brief,
                    **({"photo_cues": cues} if cues else {}),
                    "variant": number,
                }
            )
    return items


def quote(c, user, ctx, args):
    from .pack_studio import layout, save_plan

    items = prepare(c, user, ctx, args)
    if not items:
        return {"total": 0, "items": []}
    kind = args["kind"]
    proofs = {}
    if kind == "pack_image":
        # Price the proposed photo layout, even when replacing a text-only page.
        framing = {}
        for item in items:
            role = item["role"]
            if role not in framing:
                i = ROLES.index(role)
                plan = {**ctx["plans"][i], "text_only": False, "version": "preview"}
                preview = layout(ctx, i, plan)
                proofs[role] = preview["svg"]
                framing[role] = dict(photo_geometry(preview, role), palette=preview["palette"])
            item.update(framing[role])
    unit = price(kind, setting("rules"))
    if type(unit) != int or unit < 0:
        raise ValueError("积分配置无效")
    order = {
        "items": items,
        "unit": unit,
        "total": unit * len(items),
        "kind": kind,
        "mode": setting("mode"),
        "state": ctx["state"],
    }
    token = uid()
    c.execute("INSERT INTO pack_orders VALUES (?,?,?,?,NULL,?)", (token, *ctx["key"][:2], dumps(order), now()))
    save_plan(c, ctx)
    return {
        **order,
        "token": token,
        "proofs": proofs,
        "items": [{k: v for k, v in item.items() if k != "still_svg"} for item in items],
    }


def submit(c, user, project, creation, token, layers=None):
    from . import jobs
    from . import pack_studio as studio

    row = c.execute(
        "SELECT * FROM pack_orders WHERE token=? AND project_id=? AND creation_id=?", (token, project, creation)
    ).fetchone()
    if not row:
        raise EditError("报价已失效，请重新报价", 409)
    if row["ids"]:
        return {"task_ids": json.loads(row["ids"])}
    order = json.loads(row["data"])
    kind = order["kind"]
    ctx = studio.context(c, project, creation, order["items"][0]["revision"])
    elapsed = datetime.datetime.fromisoformat(now()) - datetime.datetime.fromisoformat(row["created_at"])
    if (
        elapsed.total_seconds() > 900
        or ctx["state"] != order["state"]
        or not enabled(user)
        or order["mode"] != setting("mode")
        or order["unit"] != price(kind, setting("rules"))
    ):
        raise EditError("报价、稿件或选图已变更，请重新预览费用", 409)
    caps = capabilities(user)
    purpose = "deliver" if kind == "pack_motion" else "generate"
    for item in order["items"]:
        if item["route"] not in caps["models"][kind] or (
            kind == "pack_motion" and item["size"] not in caps["sizes"]
        ):
            raise EditError("模型已变化，请重新报价", 409)
        for aid, key in item["refs"].items():
            if lib.source(c, project, aid, purpose)[1] != key:
                raise EditError("参考图已变化，请重新选图", 409)
    extras = []
    for item in order["items"]:
        extra = {}
        if item.get("resume"):
            old = version(c, project, creation, item["resume"], "generate", False)
            if old["state"] not in ("FAILED", "CANCELLED") or not old["extra"].get("handle"):
                raise EditError("原任务已恢复或已失效", 409)
            extra = old["extra"]
            c.execute("UPDATE pack_versions SET extra='{}' WHERE id=?", (item["resume"],))
        elif item.get("with_text"):
            layer = (layers or {}).get(item["role"], "")
            raw = lib.raw_image(layer)
            if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[16:24] != bytes.fromhex("00000438000005a0"):
                raise ValueError("静止文字层必须为 1080 × 1440 PNG")
            extra["layer"] = layer
        extras.append(extra)
    ids = jobs.submit_many(user, project, kind, order["items"], connection=c)
    for extra, vid in zip(extras, ids):
        c.execute(
            "INSERT INTO pack_versions(id,project_id,creation_id,extra) VALUES (?,?,?,?)",
            (vid, project, creation, dumps(extra)),
        )
        event(c, project, creation, "create", vid, {"kind": kind, "unit": order["unit"]})
    resource_limits.check_storage(c, user)
    c.execute("UPDATE pack_orders SET ids=? WHERE token=?", (dumps(ids), token))
    return {"task_ids": ids}


def inputs(c, t, p):
    from .pack_studio import manuscript

    project, creation = t["project_id"], p["creation"]
    if setting("mode") != p["execution_mode"] or manuscript(c, project, creation, p["revision"])[2] != p["source"]:
        raise ValueError("资料或运行模式已变化，请重新核对")
    refs = {}
    for aid, key in p["refs"].items():
        photo, current, _ = lib.source(c, project, aid, "generate")
        if aid == p.get("product") and current in lib.illustrations(c, project):
            raise ValueError("请另选商品实拍")
        if current != key:
            raise ValueError("来源照片已变化")
        refs[aid] = photo
    if t["kind"] == "pack_motion":
        for aid in p["refs"]:
            lib.source(c, project, aid, "deliver")
    if t["kind"] == "pack_motion" and p["parent"]:
        v = version(c, project, creation, p["parent"], "deliver")
        if v["digest"] != p["still"]:
            raise ValueError("静图版本已变化")
        refs[p["parent"]] = lib.inline(v["bytes"])
    return refs


def run(t, p):
    from . import pack_render

    with db() as c:
        c.execute("BEGIN")
        refs = inputs(c, t, p)
        if t["kind"] == "pack_motion":
            extra = json.loads(c.execute("SELECT extra FROM pack_versions WHERE id=?", (t["id"],)).fetchone()[0])
            p = {**p, "layer": extra.get("layer"), "resume_handle": extra.get("handle")}
    kind = t["kind"]
    models = routes(kind)
    if p["route"] not in models:
        raise ValueError("原模型已不可用")
    if kind == "pack_note":
        raw, extra = lib.read_note(p["link"])
    else:
        raw, extra = pack_render.render(t, p, refs, models[p["route"]])
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM tasks WHERE id=? AND state='PROCESSING'", (t["id"],)).fetchone():
            return
        inputs(c, t, p)
        resource_limits.check_storage(c, t["user_id"], len(raw or b"") + len(dumps(extra).encode()))
        c.execute(
            "UPDATE pack_versions SET bytes=?,digest=?,extra=? WHERE id=?",
            (raw, digest(raw) if raw else None, dumps(extra), t["id"]),
        )
        c.execute("UPDATE credit_accounts SET frozen=frozen-? WHERE user_id=?", (t["cost"], t["user_id"]))
        ledger(c, t["user_id"], t["id"], "SETTLE", 0, "结算：图文配图")
        c.execute(
            "UPDATE tasks SET state='SUCCEEDED',result=?,model=?,updated_at=? WHERE id=?",
            (
                dumps({"creation_id": p["creation"], "revision": p["revision"], "charged": t["cost"]}),
                p["route"],
                now(),
                t["id"],
            ),
        )
        event(c, t["project_id"], p["creation"], "success", t["id"])


def transfer(c, user, ctx, args):
    from . import remakes

    target = args["target"]
    if (
        args.get("confirmed") is not True
        or not c.execute("SELECT 1 FROM projects WHERE user_id=? AND id=?", (user, target)).fetchone()
    ):
        raise EditError("请确认有权访问的目标项目", 403)
    v = version(c, *ctx["key"][:2], args["id"], "deliver")
    if v["kind"] != "pack_motion":
        raise ValueError("请选择审核通过的微动视频")
    check_attachment(c, ctx["key"][0], ctx["key"][1], v)
    remakes.check_capacity(c, target)
    rid = uid()
    meta = {
        "origin": "upload",
        "transcript": "",
        "pack_version": v["id"],
        "pack_project": ctx["key"][0],
        "pack_creation": ctx["key"][1],
    }
    c.execute(
        "INSERT INTO video_remakes VALUES (?,?,?,?,?,?,?,?,?)",
        (rid, target, "备选镜头 · " + v["config"]["name"], setting("mode"), "source", 0, dumps(meta), None, now()),
    )
    remakes.save_blob(c, rid, "upload", v["bytes"])
    event(c, *ctx["key"][:2], "transfer", rid, {"target": target, "version": v["id"]})
    return {"id": rid}


def check_attachment(c, project, creation, v):
    from . import pack_studio as studio

    cfg = v["config"]
    ctx = studio.context(c, project, creation, cfg["revision"])
    if cfg["source"] != ctx["key"][3]:
        raise EditError("关联资料已变化，请核对后重新制作附件", 409)
    if v["kind"] == "pack_motion" and cfg["with_text"]:
        issues = studio.check_claims(c, ctx)
        if issues:
            raise EditError(issues[0], 409)
