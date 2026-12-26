"""Version-bound, local Xiaohongshu publication artwork; all copy comes from the approved draft."""
import hashlib
import html
import json
import re

from . import claim_checks, content_quality, covers, draft_sources, editing, pack_library


PHOTO_MARKER = "daolook-pack-photo"


def display_phrases(part, capacity):
    """Prefer punctuation, then a balanced clause break over splitting a word."""
    phrases = []
    for phrase in re.split(r"(?<=[，。！？；])|\n", part):
        if not phrase:
            continue
        if covers.cover_units(phrase) > capacity:
            cuts = [m.start() for m in re.finditer(r"由|从|再|就能|不必|(?<!第)一[个只杯套场份]|需要|应该|可以", phrase)]
            options = [(phrase[:i], phrase[i:]) for i in cuts if 3 <= i <= len(phrase) - 3]
            if options:
                phrases.extend(min(options, key=lambda pair: max(map(covers.cover_units, pair))))
                continue
        phrases.append(phrase)
    return phrases


def aligned_rows(text, fg):
    """Typeset a short two-column comparison without reordering or inventing copy."""
    rows = [line.split("→") for line in text.splitlines() if line.strip()]
    if not 3 <= len(rows) <= 6 or any(len(row) != 2 or not all(s.strip() for s in row) for row in rows):
        return ""
    # Reserve the middle 170 px for the arrow, including its side bearings.
    def size_for(lines, limit):
        return min(limit, int(372 / max(covers.cover_units(s.strip()) for row in lines for s in row)))

    heading = size_for(rows[:1], 54)
    size = size_for(rows[1:], 86)
    if heading < 42 or size < 56:
        return ""
    step = min(212, 1100 // len(rows))
    y = (1440 - len(rows) * step) // 2
    nodes = []
    for i, (left, right) in enumerate(rows):
        font = size if i else heading
        baseline = y + (step + font) // 2 - 5
        nodes.append(f'<g font-size="{font}" font-weight="{600 if i else 500}">'
                     f'<text x="82" y="{baseline}">{html.escape(left)}</text>'
                     f'<text x="540" y="{baseline}" text-anchor="middle">→</text>'
                     f'<text x="998" y="{baseline}" text-anchor="end">{html.escape(right)}</text></g>')
        y += step
        if i < len(rows) - 1:
            nodes.append(f'<rect x="82" y="{y}" width="916" height="{2 if i else 4}" '
                         f'fill="{fg}" opacity="{.28 if i else 1}"/>')
    return "".join(nodes)


def text_svg(text, index, style, palette):
    """Typeset only approved words, at a display and a reading size."""
    bg, fg, accent = palette or ("#f6f1e4", "#173c34", "#c95337")
    cover = index == 0
    if index == 2 or (cover and style == "overlay"):
        bg, fg = fg, bg
    width = 708 if cover and style == "method" else 914
    # Keep the opening sentence and the detail in visual reading order. A
    # punctuation break is preferable to a dangling particle or a number unit.
    sentences = [s for s in re.split(r"(?<=[。！？])|\n", text) if s.strip()]
    split = 1
    if index == 2:
        # The closing page keeps price and capacity on the main type level.
        split = next((i for i, s in enumerate(sentences) if i and ACTION.search(s)), 1)
    heading, _, body = text.strip().partition("\n")
    if not cover and body.strip() and covers.cover_units(heading) <= 18:
        parts = [heading, body]
    else:
        parts = [text] if cover or len(sentences) < 2 else ["\n".join(sentences[:split]), "\n".join(sentences[split:])]
    primary = min(680, max(340, round(1100 * covers.cover_units(parts[0]) / max(1, covers.cover_units(text)))))
    blocks = []
    for i, part in enumerate(parts):
        size = 144 if cover else (68 if i else 104)
        phrases = display_phrases(part, width / size)
        longest = max(map(covers.cover_units, phrases), default=0)
        if (cover and longest and covers.cover_units(part) * size > width
                and longest * size <= width * (1.5 if cover else 1.16)):
            size = min(size, int(width / longest))
            part = "\n".join(phrases)
        used = len(blocks[0][0]) * blocks[0][2] if blocks else 0
        budget = 1060 if len(parts) == 1 else (primary if not i else 1040 - used)
        if len(phrases) > 1 and len(phrases) * size * 1.3 > budget:
            size = max(64, min(size, int(budget / len(phrases) / 1.32)))
        leading = 1.48 if i else 1.3
        lines, size, _ = covers.fit_title(part, width, size, budget * 1.15 / leading)
        blocks.append((lines, size, round(size * leading)))
    gap = 122 if len(blocks) == 2 else 0
    height = sum(len(lines) * leading for lines, _, leading in blocks) + gap
    top = (1440 - height) // 2
    if cover and style == "brand":
        top = 160
    elif cover and style == "portrait":
        top = 1280 - height

    # A cropped series of offset rings occupies the free edge. Its radius
    # follows the actual type block so it never runs behind long copy.
    if cover and style == "method":
        x, y, radius = 1310, 720, 450
    elif cover and style == "portrait":
        x, y, radius = 968, -40, min(674, top - 55)
    else:
        x, y, radius = 750, 1480, min(760 if cover else 248, 1380 - top - height)
    rings = "".join(
        f'<circle cx="{x}" cy="{y}" r="{round(radius * scale)}" fill="{color}"/>'
        for scale, color in ((1, fg), (.94, bg), (.9, fg), (.84, bg), (.8, fg), (.54, bg), (.46, accent))
    ) if cover and radius > 100 else ""
    serif = "Songti SC,Noto Serif CJK SC,serif"
    sans = "PingFang SC,Microsoft YaHei,sans-serif"
    words = []
    cursor = top
    for n, (lines, size, leading) in enumerate(blocks):
        if n:
            words.append(f'<rect x="82" y="{cursor + 48}" width="914" height="4" fill="{fg}"/>')
            cursor += gap
        family = serif if cover and style == "brand" else sans
        placement = 'x="540" text-anchor="middle"' if cover and style == "overlay" else 'x="82"'
        words.append(f'<g font-family="{family}" font-weight="{500 if n else 700}" font-size="{size}">')
        for line in lines:
            words.append(f'<text {placement} y="{cursor + size}">{html.escape(line)}</text>')
            cursor += leading
        words.append('</g>')
    marker = "".join(
        f'<rect x="{82+i*64}" y="78" width="46" height="12" fill="{accent if index == i else fg}"/>'
        for i in range(3)
    )
    table = aligned_rows(text, fg) if not cover else ""
    if table:
        top, height = 160, 1120
        words = [f'<g font-family="{sans}">{table}</g>']
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1440" viewBox="0 0 1080 1440" '
        f'data-text-box="82,{top},{width},{height}" data-text-ink="{fg}">'
        f'<rect data-bg="1" width="1080" height="1440" fill="{bg}"/>'
        f'{rings}{marker}<g fill="{fg}">{"".join(words)}</g></svg>'
    )


def inner_svg(text, index, palette=None):
    backgrounds = ("#f4efdf", "#253e37")
    foregrounds = ("#282b24", "#fff8e8")
    if palette:
        backgrounds, foregrounds = palette[:2], (palette[1], palette[0])
    bg, fg = backgrounds[index % 2], foregrounds[index % 2]
    accent_color = palette[2] if palette else fg
    accent = f'<rect x="66" y="46" width="72" height="5" fill="{palette[2]}"/>' if palette else ""

    raw_items = [ln.strip() for ln in text.splitlines() if ln.strip()]
    card_rows = None
    paired = len(raw_items) > 1 and any(RESTRICTION.match(line) for line in raw_items[1:])
    if not paired and 2 <= len(raw_items) <= 5:
        for size in (66, 54, 44, 34, 28):
            lh = int(size * 1.48)
            wrapped = [covers.semantic_wrap(item, 872 / size, covers.cover_units) for item in raw_items]
            row_heights = [28 + len(lines) * lh for lines in wrapped]
            total_h = sum(row_heights) + 16 * (len(wrapped) - 1) + 40
            if 1308 - total_h >= 540:
                card_rows = (size, lh, wrapped, row_heights, total_h)
                break

    if card_rows:
        font_size, line_height, wrapped, row_heights, block_height = card_rows
        photo_top = 66 if index % 2 == 0 else 66 + block_height
        photo_height = 1308 - block_height
        start_y = photo_top + photo_height + 36 if index % 2 == 0 else 76
        nodes = []
        cursor = start_y
        for lines, rh in zip(wrapped, row_heights):
            nodes.append(
                f'<rect x="66" y="{cursor}" width="948" height="{rh}" rx="10" fill="{fg}" fill-opacity="0.06"/>'
                f'<rect x="66" y="{cursor + 12}" width="6" height="{rh - 24}" rx="3" fill="{accent_color}"/>'
            )
            ty = cursor + 16 + font_size
            for j, line in enumerate(lines):
                nodes.append(f'<text x="94" y="{ty + j * line_height}">{html.escape(line)}</text>')
            cursor += rh + 16
        text_box = f"66,{start_y},948,{max(line_height, cursor - start_y - 16)}"
        content_markup = "".join(nodes)
    else:
        # Keep the qualifier in the same typographic block as its offer.
        # Short captions remain legible when the full page is seen on a phone.
        width = max((covers.cover_units(line) for line in raw_items), default=1)
        display = max(60, min(84, int(928 / width)))
        for font_size in (display, 48, 40, 29):
            lines = covers.semantic_wrap(text, 928 / font_size, covers.cover_units)
            if len(lines) * int(font_size * 1.55) <= 724:
                break
        else:
            lines = covers.wrap(" ".join(text.split()), 32, covers.cover_units)
            if len(lines) > 16:
                raise editing.EditError("内页文案超过图片容量，请精简后确认新版")
        line_height = int(font_size * 1.55)
        block_height = 60 + line_height * len(lines) if lines else 0
        photo_top = 66 if index % 2 == 0 else 66 + block_height
        photo_height = 1308 - block_height
        text_y = (photo_top + photo_height + 30 if index % 2 == 0 else 80) + font_size
        content_markup = "".join(
            f'<text x="76" y="{text_y + i * line_height}">{html.escape(line)}</text>'
            for i, line in enumerate(lines)
        )
        text_box = f"76,{max(0, text_y - font_size)},928,{max(line_height, line_height * len(lines))}"

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="1080" height="1440" viewBox="0 0 1080 1440" '
        f'data-text-box="{text_box}" data-text-ink="{fg}">'
        f'<rect data-bg="1" width="1080" height="1440" fill="{bg}"/>'
        f'{accent}<image x="66" y="{photo_top}" width="948" height="{photo_height}" preserveAspectRatio="xMidYMid slice" '
        f'xlink:href="{PHOTO_MARKER}"/><g fill="{fg}" font-family="PingFang SC,Microsoft YaHei,sans-serif" '
        f'font-size="{font_size}" font-weight="600">{content_markup}</g></svg>'
    )


# A restriction may follow the price in its own sentence or on the next line.
RESTRICTION = re.compile(rf"^(?:{claim_checks.EXCEPTION}|[（(]|[但且仅限]|适用|不适用|不含|不叠加|不可|不支持|除外|有效|截至|截止|到期|"
                         r"须|需凭|需满|限购|每人限|每单限|售完|数量有限|活动期间|(?:会员|新客|首单|到店|线下|线上)(?:专享|有效|限定)|"
                         r"(?:该|本次|此)(?:价格|活动|优惠))")
OFFER = re.compile(r"[¥￥]|[0-9零一二三四五六七八九十]\s*(?:元|折|件|份|减)|售价|优惠|活动|购买|下单|试饮|开放")
ACTION = re.compile(r"私信|预约|订位|预订|报名|下单|咨询|留言|到店购买|联系|扫码|问余位")


def info_pages(data):
    def group(parts, separator):
        blocks = []
        prefix = []
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if RESTRICTION.match(part):
                prefix.append(part)
                continue
            if prefix and blocks:
                # When the next sentence also looks like an offer, keep both
                # neighbours with the condition instead of guessing its owner.
                join_next = not OFFER.search(blocks[-1]) and OFFER.search(part)
                blocks[-1] += separator + separator.join(prefix)
                prefix = []
                if join_next:
                    blocks[-1] += separator + part
                    continue
            blocks.append(separator.join([*prefix, part]))
            prefix = []
        if prefix:
            if blocks:
                blocks[-1] += separator + separator.join(prefix)
            else:
                blocks.append(separator.join(prefix))
        return blocks

    def fits(part):
        return 0 < len(part) <= 1000 and len(covers.wrap(part, 32, covers.cover_units)) <= 16

    def different(part, picked):
        # A sentence already printed as part of another page is not a second point.
        return all(part not in old and old not in part for old in picked)

    def select(blocks):
        picked = []
        for part in blocks:
            if fits(part) and different(part, picked):
                picked.append(part)
        if len(picked) > 2:
            # A rhetorical opener already has the cover. Keep the answer and
            # the complete offer, including adjacent conditions and booking.
            headings = (data.get("title"), data.get("cover_text"), data.get("hook"))
            first = picked[0]
            if (first in headings or re.fullmatch(r"[^。！？!?\n]+[？?]", first)) and not OFFER.search(first):
                picked.pop(0)
            decisions = [i for i, p in enumerate(picked) if OFFER.search(p) or ACTION.search(p)]
            if decisions and decisions[0] > 0:
                start, end = decisions[0], decisions[-1] + 1
                if start > 1 and re.search(r"周[一二三四五六日天]|门店|地址|地点|时间", picked[start - 1]):
                    start -= 1
                closing = "\n".join(picked[start:end])
                if fits(closing):
                    return [picked[0], closing]
        return picked[:2]

    # A blank line separates sections. Single newlines inside a section
    # often separate the title from its checklist or steps.
    body = data.get("body", "").replace("\r\n", "\n")
    sections = re.split(r"\n[ \t]*\n+", body.strip())
    if len(sections) >= 2 and any("\n" in section for section in sections):
        blocks = group(sections, "\n")
        if len(blocks) >= 2 and all(fits(block) for block in blocks):
            picked = select(blocks)
            if len(picked) == 2:
                return picked
    paragraphs = group(body.splitlines(), "\n")
    picked = select(paragraphs)
    if len(picked) == 2:
        return picked
    # One-paragraph drafts are common. Only cut at sentence boundaries. Keep
    # adjoining qualifier sentences together, along with their punctuation.
    sentences = []
    for p in paragraphs:
        sentences.extend(group(re.split(r"(?<=[。！？!?])\s*|(?<=\.)\s+(?=[A-Z])", p), ""))
    if len(sentences) > len(paragraphs):
        split = select(sentences)
        if len(split) == 2:
            return split
        if not picked:
            picked = split
    layout = data.get("comment_layout") or {}
    alternatives = [data.get("cta"), data.get("hook"), (layout.get("pinned") or {}).get("text"),
                    *(layout.get("knowledge") or [])]
    for part in alternatives:
        if isinstance(part, str) and fits(part.strip()) and different(part.strip(), picked):
            picked.append(part.strip())
            if len(picked) == 2:
                return picked
    return []


def layouts(data, pages, reference_colors=None, *, style="brand", crop="center"):
    colors = reference_colors or []
    palette = covers.reference_palette(colors)
    title = (data.get("cover_text") or "").strip() or (data.get("title") or "").strip()
    if not title:
        raise editing.EditError("请补充封面文字或标题并确认新版")
    title = title.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    if any(ord(c) < 32 and c != "\n" for c in title):
        raise editing.EditError("封面文字含有无效字符，请调整后确认新版")
    brief = {**covers.plan(data)["brief"], "style": style, "crop": crop, "title": title, "reference_colors": colors}
    try:
        cover = covers.cover_svg(brief, PHOTO_MARKER)
    except ValueError as error:
        raise editing.EditError(str(error)) from error
    return [cover, inner_svg(pages[0], 0, palette), inner_svg(pages[1], 1, palette)]


def cover_issues(c, project, ident, brief):
    """Check all copy actually printed on an independent cover, as a single page."""
    parts = [brief["brand"], brief["title"], brief["subtitle"]]
    if brief["style"] == "method":
        parts.extend(brief["points"])
    text = "\n".join(part for part in parts if part)
    assets = draft_sources.for_creation(c, ident, project)
    quality = content_quality.assess({"body": text}, assets, "xhs", gaps=[])
    warnings = list(quality["blockers"])
    warnings.extend(f"封面 · 「{check['value']}」{check['reason']}"
                    for check in quality["claim_checks"] if check["status"] != "matched" and not check.get("blocking"))
    return warnings


def claim_issues(c, project, ident, texts, data, roles=pack_library.ROLES):
    """Validate the exact pages being exported, plus the TXT for complete sets."""
    sources = claim_checks.index_sources(draft_sources.for_creation(c, ident, project))
    parts = [(pack_library.NAMES[i], text) for i, text in enumerate(texts) if pack_library.ROLES[i] in roles]
    if len(roles) == 3:
        parts.extend([("标题", data["title"]), ("正文", data["body"]), ("话题", "\n".join(data.get("tags") or []))])
    issues = []
    for name, text in parts:
        if not text:
            continue
        checks, warnings = claim_checks.check_indexed(text, sources)
        for check in checks:
            if check["status"] != "matched":
                issues.append(f"{name} · {claim_checks.LABELS[check['kind']]}「{check['value']}」{check['reason']}")
        if len(checks) >= 60 and any("具体业务陈述较多" in warning for warning in warnings):
            issues.append(f"{name} · 具体业务陈述较多，请分段核对")
    return issues


def manifest(c, project, ident, revision, photo, expected):
    row = editing.creation(c, ident, project)
    if row["platform"] != "xhs":
        raise editing.EditError("图文发布包适用于小红书稿件")
    ready = c.execute("SELECT source_digest FROM creation_readiness WHERE creation_id=? AND revision=?", (ident, revision)).fetchone()
    if revision != editing.revision(c, ident) or not ready:
        raise editing.EditError("请打开并确认当前版本后再使用图文发布包", 409)
    digest = draft_sources.signature(c, ident, project, row["task_id"])
    if ready["source_digest"] != digest:
        raise editing.EditError("所选事实资料已变化，请刷新稿件、核对并重新确认", 409)
    data = json.loads(row["data"])
    choices = [dict(a) for a in c.execute(
        "SELECT id,name FROM assets WHERE project_id=? AND kind='图片' ORDER BY created_at DESC,id", (project,))]
    available = {a["id"] for a in choices}
    if photo and photo not in available:
        raise editing.EditError("项目照片已变更，请重新选择", 409)
    selected = [photo] if photo else list(dict.fromkeys(i for i in (data.get("image_asset_ids") or []) if i in available))[:3]
    if not selected:
        if expected:
            raise editing.EditError("所选照片已失效，请重新预览", 409)
        return {"choices": choices, "pages": []}
    paragraphs = info_pages(data)
    if not paragraphs:
        if expected:
            raise editing.EditError("稿件已变更，请重新预览", 409)
        return {"choices": choices, "pages": [], "needs_edit": True,
                "notice": "当前稿件提取不到两段独立的内页文字。可补写两段完整信息，保存并确认新版后再生成。"}
    purpose = "deliver" if expected else "preview"
    marked = pack_library.illustrations(c, project)
    images = {}
    for aid in selected:
        content, key, _ = pack_library.source(c, project, aid, purpose)
        if key in marked:
            raise editing.EditError("请在图文发布包中使用带标注的 AI 示意图", 409)
        images[aid] = content
    latest = c.execute("SELECT json_extract(data,'$.brief.style') AS style, json_extract(data,'$.brief.crop') AS crop, "
                       "json_extract(data,'$.brief.reference_colors') AS colors FROM generated_images "
                       "WHERE project_id=? AND creation_id=? ORDER BY created_at DESC,id DESC LIMIT 1",
                       (project, ident)).fetchone()
    style = latest["style"] if latest and latest["style"] in {s["id"] for s in covers.STYLES} else "brand"
    crop = latest["crop"] if latest and latest["crop"] in covers.CROP_ALIGN else "center"
    colors = covers.checked_colors(json.loads(latest["colors"])) if latest and latest["colors"] else []
    state = hashlib.sha256(json.dumps([project, ident, revision, digest, row["data"], list(images.items()),
                                       covers.VERSION, style, crop, colors],
                                      ensure_ascii=False).encode()).hexdigest()
    if expected:
        if expected != state:
            raise editing.EditError("稿件、照片或封面样式已变更，请重新预览", 409)
        editing.ensure_publishable(c, ident, project)
        texts = [data.get("cover_text") or data["title"], *paragraphs]
        issues = claim_issues(c, project, ident, texts, data)
        if issues:
            raise editing.EditError(issues[0], 409)
        return {"ok": True}
    return {"choices": choices, "state": state, "images": images, "demo": bool(data.get("demo")),
            "copy": {k: data.get(k) for k in ("title", "body", "tags")},
            "pages": [{"svg": svg, "photo": selected[index % len(selected)]}
                      for index, svg in enumerate(layouts(data, paragraphs, colors, style=style, crop=crop))]}
