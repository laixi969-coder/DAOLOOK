"""Project-local photo permissions, content identity and authorized note imports."""

import base64
import hashlib
import io
import json
import re
import zipfile

from . import adapters, editing
from .covers import raw_image
from .db import dumps, now, uid

ROLES = ("cover", "detail", "scene")
NAMES = ("封面", "内页一", "内页二")
SCOPES = ("reference", "generate", "deliver", "revoked")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def inline(raw):
    mime = "jpeg" if raw[:3] == b"\xff\xd8\xff" else "png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "webp"
    return "data:image/" + mime + ";base64," + base64.b64encode(raw).decode()


def illustrations(c, project):
    # De-duplication merges origins. A later upload cannot erase a disclosure.
    return {row[0] for row in c.execute(
        "SELECT digest FROM pack_sources WHERE project_id=? AND "
        "EXISTS (SELECT 1 FROM json_each(origins) WHERE json_extract(value,'$.illustration')=1)",
        (project,),
    )}


def library(c, project):
    items = {}
    for row in c.execute(
        "SELECT id,name,created_at FROM assets WHERE project_id=? AND kind='图片' ORDER BY created_at DESC,id",
        (project,),
    ):
        items[row["id"]] = dict(row, scope="unknown", origins=[{"name": row["name"], "time": row["created_at"]}])
    for row in c.execute(
        "SELECT id,name,scope,digest,origins,content IS NULL AS linked FROM pack_sources "
        "WHERE project_id=? ORDER BY updated_at DESC",
        (project,),
    ):
        if not row["linked"] or row["id"] in items:
            items[row["id"]] = {**dict(row), "origins": json.loads(row["origins"])}
    return items


def cover_choices(c, project):
    """Filter every copy of a restricted photo, even if it has another asset ID."""
    restricted = {row[0] for row in c.execute(
        "SELECT digest FROM pack_sources WHERE project_id=? AND scope!='deliver'", (project,)
    )}
    restricted.update(illustrations(c, project))
    photos, removed = [], set()
    for row in c.execute(
        "SELECT id,name,CASE WHEN ? THEN content END AS photo FROM assets "
        "WHERE project_id=? AND kind='图片' ORDER BY created_at DESC,id DESC", (bool(restricted), project)
    ):
        try:
            unavailable = restricted and digest(raw_image(row["photo"])) in restricted
        except ValueError:
            unavailable = True
        if unavailable:
            removed.add(row["id"])
        else:
            photos.append({"id": row["id"], "name": row["name"]})
    return photos, removed


def check_scope(c, project, key, purpose):
    permission = c.execute(
        "SELECT scope FROM pack_sources WHERE project_id=? AND digest=?", (project, key)
    ).fetchone()
    scope = permission[0] if permission else "unknown"
    if scope == "revoked":
        raise editing.EditError("授权已撤销，请更换照片", 409)
    if purpose == "cover" and permission and key in illustrations(c, project):
        raise editing.EditError("请在图文发布包中使用带标注的 AI 示意图", 409)
    if purpose == "generate" and scope not in ("generate", "deliver"):
        raise editing.EditError("请在资产库确认商品、人物及参考图可用于生成", 409)
    # Standalone project uploads predate pack grants. An explicit grant always
    # applies to every identical photo, including saved and queued artwork.
    if (purpose == "deliver" or (purpose == "cover" and permission)) and scope != "deliver":
        raise editing.EditError("请在资产库确认照片可对外交付", 409)
    return scope


def check_cover(c, project, artwork):
    key = artwork.get("photo_digest")
    if not key and artwork.get("brief", {}).get("asset_id"):
        # Pre-upgrade covers are snapshots. Check the original embedded pixels
        # even after the source was replaced, deleted or uploaded under a new ID.
        photo = artwork.get("photo")
        url = artwork.get("url", "")
        if not photo and url.startswith("data:image/svg+xml;base64,"):
            svg = base64.b64decode(url.split(",", 1)[1]).decode()
            embedded = re.search(r'href="(data:image/(?:png|jpeg|webp);base64,[^"]+)"', svg)
            photo = embedded and embedded[1]
        if photo:
            key = digest(raw_image(photo))
    if key:
        check_scope(c, project, key, "cover")


def source(c, project, ident, purpose="preview"):
    row = c.execute(
        "SELECT content,scope,digest FROM pack_sources WHERE project_id=? AND id=?", (project, ident)
    ).fetchone()
    content = row and row["content"]
    if not content:
        asset = c.execute(
            "SELECT content FROM assets WHERE project_id=? AND id=? AND kind='图片'", (project, ident)
        ).fetchone()
        content = asset and asset[0]
    if not content:
        raise editing.EditError("照片已移除，请重新选图", 409)
    try:
        key = digest(raw_image(content))
    except ValueError as error:
        raise editing.EditError("照片已损坏，请更换图片", 409) from error
    return content, key, check_scope(c, project, key, purpose)


def register(c, project, content, name, scope, origin, linked=None):
    if scope not in SCOPES:
        raise ValueError("请选择使用范围")
    key = digest(raw_image(content))
    existing = c.execute("SELECT * FROM pack_sources WHERE project_id=? AND digest=?", (project, key)).fetchone()
    if existing:
        if (
            existing["content"] is None
            and not c.execute(
                "SELECT 1 FROM assets WHERE project_id=? AND id=? AND kind='图片'", (project, existing["id"])
            ).fetchone()
        ):
            c.execute("UPDATE pack_sources SET content=? WHERE id=?", (content, existing["id"]))
        origins = json.loads(existing["origins"])
        if origin not in origins:
            origins.append(origin)
        # A second upload cannot silently broaden or restore a previous grant.
        c.execute(
            "UPDATE pack_sources SET origins=?,updated_at=? WHERE id=?", (dumps(origins), now(), existing["id"])
        )
        return existing["id"], True
    if c.execute("SELECT count(*) FROM pack_sources WHERE project_id=?", (project,)).fetchone()[0] >= 500:
        raise ValueError("项目配图资产已达 500 张")
    ident = linked or uid()
    c.execute(
        "INSERT INTO pack_sources VALUES (?,?,?,?,?,?,?,?)",
        (ident, project, key, name[:120], None if linked else content, scope, dumps([origin]), now()),
    )
    return ident, False


def change_scope(c, project, ident, scope, expected):
    if scope not in SCOPES:
        raise ValueError("请选择使用范围")
    row = c.execute("SELECT digest FROM pack_sources WHERE id=? AND project_id=?", (ident, project)).fetchone()
    asset = c.execute(
        "SELECT * FROM assets WHERE id=? AND project_id=? AND kind='图片'", (ident, project)
    ).fetchone()
    key = digest(raw_image(asset["content"])) if asset else row and row[0]
    if not key or key != expected:
        raise editing.EditError("请查看当前原图后再确认授权", 409)
    if row and row[0] != key:
        # Detach the superseded identity without carrying its grant onto the replacement.
        c.execute("UPDATE pack_sources SET id=? WHERE id=? AND project_id=?", (uid(), ident, project))
        row = None
    if not row:
        register(
            c,
            project,
            asset["content"],
            asset["name"],
            scope,
            {"name": asset["name"], "time": asset["created_at"]},
            ident,
        )
    c.execute(
        "UPDATE pack_sources SET scope=?,updated_at=? WHERE project_id=? AND digest=?",
        (scope, now(), project, key),
    )


def read_note(link):
    raw = adapters.TikHubAdapter().call("xhs", "detail", link)
    photos = next(
        (
            node[key]
            for node in adapters.walk(raw)
            if isinstance(node, dict)
            for key in ("image_list", "imageList", "images_list", "images")
            if isinstance(node.get(key), list) and node[key]
        ),
        [],
    )
    if not photos:
        raise ValueError("笔记未返回可读取的图片，请手动上传或从资产库选图")
    results, stream, total = [], io.BytesIO(), 0
    with zipfile.ZipFile(stream, "w") as archive:
        for index, item in enumerate(photos[:18], 1):
            adapters.ensure_task_active()
            try:
                if isinstance(item, str):
                    url = item
                else:
                    url = next(
                        v
                        for n in adapters.walk(item)
                        if isinstance(n, dict)
                        for k in ("url_default", "urlDefault", "url_size_large", "url", "url_list", "url_pre")
                        for v in (n[k] if isinstance(n.get(k), list) else [n.get(k)])
                        if isinstance(v, str) and v.startswith("https://")
                    )
                image = adapters.download_media(url, 12, limit=2 * 1024 * 1024)
                raw_image(inline(image))
                if total + len(image) > 20 * 1024 * 1024:
                    raise ValueError()
                total += len(image)
                archive.writestr(str(index), image)
                results.append({"index": index, "digest": digest(image)})
            except adapters.TaskCancelled:
                raise
            except (ValueError, OSError, StopIteration, TypeError):
                results.append({"index": index, "error": "链接失效、无权限或超出图片限制"})
    return stream.getvalue(), {"items": results, "omitted": max(0, len(photos) - 18)}


def note_images(c, project, creation, task, indices, scope=None, role=None):
    row = c.execute(
        "SELECT v.bytes,t.payload FROM pack_versions v JOIN tasks t ON t.id=v.id "
        "WHERE v.project_id=? AND v.creation_id=? AND v.id=? AND t.kind='pack_note'",
        (project, creation, task),
    ).fetchone()
    if not row or not row[0]:
        raise editing.EditError("提图缓存已失效，请重新解析", 409)
    if not isinstance(indices, list) or not 1 <= len(indices) <= 18 or any(type(i) != int for i in indices):
        raise ValueError("请选择图片")
    if scope is not None and (role not in ROLES or scope not in SCOPES[:3]):
        raise ValueError("请确认来源、用途与授权")
    link = json.loads(row[1])["link"]
    ids, reused = [], 0
    with zipfile.ZipFile(io.BytesIO(row[0])) as archive:
        for index in dict.fromkeys(indices):
            if str(index) not in archive.namelist():
                raise ValueError(f"第 {index} 张图片不可读取")
            content = inline(archive.read(str(index)))
            if scope is None:
                return content
            ident, duplicate = register(
                c,
                project,
                content,
                f"笔记图 {index}",
                scope,
                {"link": link, "index": index, "role": role, "task": task},
            )
            reused += int(duplicate)
            ids.append(ident)
    return {"ids": ids, "reused": reused}
