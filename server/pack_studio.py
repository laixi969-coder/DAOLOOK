"""Three independent layouts bound to an approved Xiaohongshu manuscript."""

import json
import re

from . import (
    covers,
    draft_sources,
    editing,
    pack_jobs,
    production,
    publish_pack,
    resource_limits,
)
from . import pack_library as lib
from .db import db, dumps, now, setting
from .editing import EditError
from .pack_library import NAMES, ROLES, digest

FACT = re.compile(r"成分|证书|认证|实测|疗效|功效|见证|前后对比|效果对比|售价|价格|[¥￥]|\d+\s*(?:元|折)")


def signature(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False).encode())


def manuscript(c, project, ident, revision, preview=False):
    row = editing.creation(c, ident, project)
    if row["platform"] != "xhs":
        raise EditError("图文发布包适用于小红书稿件")
    if type(revision) != int or revision != editing.revision(c, ident):
        raise EditError("稿件已变化，请刷新后打开当前版本", 409)
    data = json.loads(row["data"])
    title = (data.get("cover_text") or "").strip() or data["title"].strip()
    texts = [title, *publish_pack.info_pages(data)]
    source = draft_sources.signature(c, ident, project, row["task_id"])
    ready = c.execute(
        "SELECT source_digest FROM creation_readiness WHERE creation_id=? AND revision=?", (ident, revision)
    ).fetchone()
    if not preview and (not ready or source != ready[0]):
        pages = "、".join(n for n, t in zip(NAMES, texts) if FACT.search(t)) or "三页"
        raise EditError(f"{pages}关联资料或适用条件待核对，请打开稿件确认当前版本", 409)
    return data, texts, source


def cover_defaults(c, project, ident):
    row = c.execute(
        "SELECT json_extract(data,'$.brief') FROM generated_images WHERE project_id=? AND creation_id=? "
        "ORDER BY created_at DESC,id DESC LIMIT 1",
        (project, ident),
    ).fetchone()
    brief = json.loads(row[0]) if row and row[0] else {}
    return {
        "style": brief.get("style", "brand"),
        "crop": brief.get("crop", "center"),
        "palette": covers.checked_colors(brief.get("reference_colors", [])),
    }


def initial(data, library):
    linked = [aid for aid in dict.fromkeys(data.get("image_asset_ids") or []) if aid in library]
    detail = next((aid for aid in linked if re.search("细节|包装|特写", library[aid]["name"])), None)
    if detail and len(linked) > 1:
        linked.remove(detail)
        linked.insert(1, detail)
    return [
        {
            "photo": linked[i % len(linked)] if linked else "",
            "version": "",
            "text_only": False,
            "locked": bool(linked) and i == 1,
            "crop": "",
            "style": "",
            "palette": None,
        }
        for i in range(3)
    ]


def save_plan(c, ctx):
    c.execute(
        "INSERT OR REPLACE INTO pack_plans VALUES (?,?,?,?,?,?)",
        (*ctx["key"], dumps({"pages": ctx["plans"], "texts": ctx["texts"]}), now()),
    )


def context(c, project, ident, revision):
    data, texts, source = manuscript(c, project, ident, revision)
    items = lib.library(c, project)
    key = (project, ident, revision, source)
    previous = c.execute(
        "SELECT * FROM pack_plans WHERE project_id=? AND creation_id=? "
        "ORDER BY (revision=? AND source=?) DESC,updated_at DESC LIMIT 1",
        key,
    ).fetchone()
    plans = initial(data, items)
    if previous:
        saved = json.loads(previous["data"])
        plans = saved["pages"]
        for i, t in enumerate(texts):
            if saved["texts"][i] != t or (source != previous["source"] and FACT.search(t)):
                plans[i]["review"] = True
    defaults = cover_defaults(c, project, ident)
    ctx = {"key": key, "plans": plans, "texts": texts, "data": data, "items": items, "defaults": defaults}
    ctx["marked"] = lib.illustrations(c, project)
    ctx["state"] = signature([key, plans, data, defaults, covers.VERSION, setting("mode"), sorted(ctx["marked"])])
    return ctx


def check_claims(c, ctx, roles=ROLES):
    return publish_pack.claim_issues(c, *ctx["key"][:2], ctx["texts"], ctx["data"], roles)


def layout(ctx, i, plan, image_key=""):
    defaults = ctx["defaults"]
    colors = plan["palette"]
    if i and colors is None:
        colors = ctx["plans"][0]["palette"]
    if colors is None:
        colors = defaults["palette"]
    crop = plan["crop"] or (defaults["crop"] if not i else "center")
    style = plan["style"] or defaults["style"]
    text = ctx["texts"][i]
    if plan["text_only"]:
        svg = publish_pack.text_svg(text, i, style, covers.reference_palette(colors))
    elif i:
        svg = publish_pack.inner_svg(text, i - 1, covers.reference_palette(colors)).replace(
            "xMidYMid slice", covers.CROP_ALIGN[crop] + " slice"
        )
    else:
        svg = publish_pack.layouts(ctx["data"], ctx["texts"][1:], colors, style=style, crop=crop)[0]
    if plan["version"] or image_key in ctx["marked"]:
        label = "演示样图" if plan["version"] and setting("mode") == "demo" else "AI 生成示意"
        _, badge, _ = covers.reference_palette(colors) or ("", "#22352c", "")
        ink = covers.readable_ink(badge, ["#ffffff"])
        svg = svg[:-6] + (
            f'<rect x="874" y="1396" width="206" height="44" fill="{badge}"/>'
            f'<text x="977" y="1428" text-anchor="middle" fill="{ink}" font-size="27">{label}</text></svg>'
        )
    return {"svg": svg, "palette": colors, "crop": crop, "style": style}


def resolve(c, ctx, i, purpose="preview"):
    plan = ctx["plans"][i]
    if plan["text_only"]:
        return "", "", ""
    if plan["version"]:
        v = pack_jobs.version(c, *ctx["key"][:2], plan["version"], purpose)
        if v["review"] != "approved" or v["kind"] != "pack_image" or v["config"]["role"] != ROLES[i]:
            raise EditError("底图未通过本页质检", 409)
        if FACT.search(ctx["texts"][i]):
            raise EditError("请用实拍或文字页说明事实", 409)
        return lib.inline(v["bytes"]), v["digest"], "approved"
    if not plan["photo"]:
        raise EditError("请选择照片或文字页", 409)
    result = lib.source(c, ctx["key"][0], plan["photo"], purpose)
    if result[1] in ctx["marked"] and FACT.search(ctx["texts"][i]):
        raise EditError("请用实拍或文字页说明事实", 409)
    return result


def view(c, ctx, user):
    project, ident, _, source = ctx["key"]
    if len(ctx["texts"]) != 3:
        return {"needs_edit": True}
    images, pages = {}, []
    for item in ctx["items"].values():
        item["illustration"] = not item.get("linked") and item.get("digest") in ctx["marked"]
    for i, plan in enumerate(ctx["plans"]):
        page = {
            **plan,
            "role": ROLES[i],
            "text": ctx["texts"][i],
            "fact": bool(FACT.search(ctx["texts"][i])),
        }
        try:
            content, key, scope = resolve(c, ctx, i)
            if content:
                images[key] = content
                page.update(digest=key, scope=scope)
                if plan["photo"] in ctx["items"]:
                    ctx["items"][plan["photo"]]["illustration"] = key in ctx["marked"]
                if plan.get("original") and plan["original"] != key:
                    page["warning"] = "原图已变化，请核对"
        except EditError as error:
            page["warning"] = str(error)
        page["resolved"] = layout(ctx, i, plan, page.get("digest", ""))
        pages.append(page)
    # Prefer the actual detail shot when deciding which repeated slots are missing.
    used = set()
    for i in sorted((1, 0, 2), key=lambda j: not pages[j]["locked"]):
        page = pages[i]
        key = page.get("digest")
        page["missing"] = not (page["locked"] or page["text_only"] or page["fact"]) and (not key or key in used)
        used.add(key)
    return {
        "choices": list(ctx["items"].values()),
        "state": ctx["state"],
        "source": source,
        "images": images,
        "pages": pages,
        "copy": {k: ctx["data"].get(k) for k in ("title", "body", "tags")},
        "demo": setting("mode") == "demo",
        "issues": check_claims(c, ctx),
        "capabilities": pack_jobs.capabilities(user),
        "history": pack_jobs.history(c, project, ident),
    }


def update(c, ctx, args):
    i = ROLES.index(args.get("role"))
    plan = ctx["plans"][i]
    patch = args["patch"]
    if not isinstance(patch, dict) or not patch:
        raise ValueError("缺少页面设置")
    if "locked" in patch:
        if len(patch) != 1 or type(patch["locked"]) != bool:
            raise ValueError("请单独调整锁定状态")
        plan["locked"] = patch["locked"]
    if "photo" in patch or "version" in patch:
        if plan["locked"]:
            raise EditError("请先解锁本页", 409)
        photo = patch.get("photo", "")
        vid = patch.get("version", "")
        if photo == "text":
            plan.update(photo="", version="", text_only=True)
        elif vid:
            plan.update(photo="", version=vid, text_only=False)
        elif photo in ctx["items"]:
            plan.update(photo=photo, version="", text_only=False, locked=i == 1)
        else:
            raise ValueError("请从当前项目选图")
        _, key, _ = resolve(c, ctx, i, "deliver" if vid else "preview")
        plan.update(original=key, review=False)
        pack_jobs.event(c, *ctx["key"][:2], "adopt", signature([ctx["key"], i, plan]), {"role": ROLES[i], **plan})
    for field, allowed in [
        ("crop", ["", *covers.CROP_ALIGN]),
        ("style", ["", "brand", "method", "portrait", "overlay"]),
    ]:
        if field in patch:
            if patch[field] not in allowed or (field == "style" and i):
                raise ValueError("版式参数无效")
            plan[field] = patch[field]
    if "palette" in patch:
        plan["palette"] = None if patch["palette"] is None else covers.checked_colors(patch["palette"])
    if patch.get("reviewed") is True:
        plan["original"] = resolve(c, ctx, i)[1]
        plan["review"] = False
    save_plan(c, ctx)


def export(c, ctx, args):
    if args.get("confirmed") is not True:
        raise ValueError("请先核对三页与商品信息")
    editing.ensure_publishable(c, ctx["key"][1], ctx["key"][0])
    files = args.get("files")
    if (
        not isinstance(files, list)
        or not 1 <= len(files) <= 3
        or any(not re.fullmatch("[0-9a-f]{64}", v) for v in files)
    ):
        raise ValueError("导出文件摘要无效")
    roles = args.get("roles", list(ROLES))
    if (
        not isinstance(roles, list)
        or len(roles) != len(files)
        or any(role not in ROLES for role in roles)
        or len(set(roles)) != len(roles)
    ):
        raise ValueError("请核对交付页码")
    issues = check_claims(c, ctx, roles)
    if issues:
        raise EditError(issues[0], 409)
    if not isinstance(args.get("digests"), list) or len(args["digests"]) != 3:
        raise ValueError("缺少预览页摘要")
    hashes = []
    for role in roles:
        i = ROLES.index(role)
        plan = ctx["plans"][i]
        try:
            key = resolve(c, ctx, i, "deliver")[1]
        except EditError as error:
            raise EditError(f"{NAMES[i]} · {error}", 409) from error
        if plan.get("review") or key != args["digests"][i] or plan.get("original", key) != key:
            raise EditError(f"{NAMES[i]} · 文字或照片已变更，请重新核对", 409)
        hashes.append(key)
    save_plan(c, ctx)
    pack_jobs.event(
        c,
        *ctx["key"][:2],
        "export",
        signature([ctx["state"], roles, files]),
        {
            "revision": ctx["key"][2],
            "source": ctx["key"][3],
            "pages": [ctx["plans"][ROLES.index(role)] for role in roles],
            "originals": hashes,
            "files": files,
            "roles": roles,
            "style": ctx["defaults"],
        },
    )
    return {"ok": True}


def handle(user, project, ident, args):
    action, revision = args.get("action", "view"), args.get("revision")
    with db() as c:
        c.execute(
            "BEGIN"
            if action in ("view", "history", "check", "lookup", "photo", "candidate", "still")
            or (action == "media" and not args.get("download"))
            else "BEGIN IMMEDIATE"
        )
        editing.creation(c, ident, project)
        if action == "check":
            data, texts, _ = manuscript(c, project, ident, revision, True)
            plans = initial(data, lib.library(c, project))
            return {"photos": len({p["photo"] for p in plans if p["photo"]}), "needs_edit": len(texts) != 3}
        if action == "history":
            return pack_jobs.history(c, project, ident)
        if action == "photo":
            photo, key, scope = lib.source(c, project, args["id"])
            return {"photo": photo, "digest": key, "scope": scope}
        if action == "candidate":
            return {"photo": lib.note_images(c, project, ident, args["id"], [args["index"]])}
        if action == "lookup":
            return pack_jobs.lookup(c, project, ident, args["digest"])
        if action == "still":
            version = pack_jobs.version(c, project, ident, args["id"], "deliver")
            pack_jobs.check_attachment(c, project, ident, version)
            config = version["config"]
            if version["kind"] != "pack_motion":
                raise ValueError("请选择微动附件")
            if config["parent"]:
                photo = lib.inline(pack_jobs.version(c, project, ident, config["parent"], "deliver")["bytes"])
            else:
                photo = lib.source(c, project, config["photo"], "deliver")[0]
            return {"photo": photo, "svg": config.get("still_svg", "")}
        if action == "media":
            return pack_jobs.media_file(c, project, ident, args)
        if action == "scope":
            lib.change_scope(c, project, args["id"], args["scope"], args["digest"])
            resource_limits.check_storage(c, user)
            return {"ok": True}
        if action == "submit":
            return pack_jobs.submit(c, user, project, ident, args["token"], args.get("layers"))
        if action == "review":
            return pack_jobs.review(c, project, ident, args)
        ctx = context(c, project, ident, revision)
        if action == "view":
            return view(c, ctx, user)
        if action == "upload":
            name = str(args["name"]).strip()[:120] or "本地上传"
            if args["role"] not in ROLES or args.get("scope") not in lib.SCOPES[:3]:
                raise ValueError("请确认用途与授权")
            if type(args.get("illustration", False)) is not bool:
                raise ValueError("请确认图片来源")
            origin = {"name": name, "role": args["role"], "time": now()}
            if args.get("illustration"):
                origin["illustration"] = True
            asset, reused = lib.register(c, project, args["photo"], name, args["scope"], origin)
            result = {"ids": [asset], "reused": int(reused)}
        elif action == "import":
            result = lib.note_images(c, project, ident, args["id"], args["indices"], args["scope"], args["role"])
        elif args.get("state") != ctx["state"] or len(ctx["texts"]) != 3:
            raise EditError("稿件、资料或排版已变更，请重新预览", 409)
        elif action == "update":
            update(c, ctx, args)
            result = view(c, context(c, project, ident, revision), user)
        elif action == "export":
            result = export(c, ctx, args)
        elif action == "quote":
            result = pack_jobs.quote(c, user, ctx, args)
        elif action == "transfer":
            result = pack_jobs.transfer(c, user, ctx, args)
        else:
            raise ValueError("无效操作")
        resource_limits.check_storage(c, user)
        return result


def exported_packs(c, project, ident):
    editing.creation(c, ident, project)
    revision = editing.revision(c, ident)
    rows = c.execute(
        "SELECT version,created_at FROM pack_events WHERE project_id=? AND creation_id=? AND kind='export' "
        "AND json_array_length(data,'$.files')=3 AND json_extract(data,'$.revision')=? "
        "ORDER BY created_at DESC,version DESC", (project, ident, revision))
    return {"revision": revision, "versions": [dict(r) for r in rows]}


def export_thumbnail(c, project, ident, version, role):
    """Rebuild this export's composition, checking the original image and its current grant."""
    if role not in ROLES:
        raise ValueError("请选择发布图页码")
    record = c.execute(
        "SELECT data FROM pack_events WHERE project_id=? AND creation_id=? AND kind='export' "
        "AND version=? AND json_array_length(data,'$.files')=3", (project, ident, version),
    ).fetchone()
    if not record:
        raise EditError("该图组不存在", 404)
    exported = json.loads(record["data"])
    revision = exported["revision"]
    data, texts, source = manuscript(c, project, ident, revision, preview=True)
    if len(texts) != 3 or source != exported["source"]:
        raise EditError("资料已变更，无法还原此图组", 409)
    plans = [exported["pages"][exported["roles"].index(r)] for r in ROLES]
    ctx = {"key": (project, ident, revision, source), "plans": plans, "marked": lib.illustrations(c, project),
           "data": data, "texts": texts, "defaults": exported["style"]}
    i = ROLES.index(role)
    photo, key, _ = resolve(c, ctx, i, "deliver")
    if key != exported["originals"][exported["roles"].index(role)]:
        raise EditError("照片已变更，无法还原此图组", 409)
    return layout(ctx, i, plans[i], key)["svg"].replace('xlink:href="daolook-pack-photo"', f'xlink:href="{photo}"')


def feedback(c, project, ident):
    row = c.execute(
        "SELECT e.version,r.data,k.published_at FROM creation_tracking k "
        "JOIN creation_results r ON r.creation_id=k.creation_id "
        "JOIN pack_events e ON e.project_id=k.project_id "
        "AND e.creation_id=k.creation_id AND e.version=k.pack_version AND e.kind='export' "
        "AND json_extract(e.data,'$.revision')=k.published_revision "
        "WHERE k.project_id=? AND k.creation_id=? AND k.status='published'",
        (project, ident),
    ).fetchone()
    if row:
        results = json.loads(row['data'])
        results['windows'] = production.current_windows(results, row['published_at'])
        if production.has_results({**results, 'note': ''}):
            pack_jobs.event(c, project, ident, "feedback", row['version'])
