"""DAOLOOK original, deterministic cover planning and typography. No third-party prompts."""

import base64
import hashlib
import html
import re
import unicodedata

VERSION = "daolook-cover-1.6"
STYLES = [
    {
        "id": "brand",
        "name": "品牌杂志",
        "reason": "用留白和真实场景突出品牌气质，适合叙事与生活方式。",
    },
    {
        "id": "method",
        "name": "方法清单",
        "reason": "让核心方法和可核实的信息一眼可读，适合教程与测评。",
    },
    {
        "id": "portrait",
        "name": "真人冲击",
        "reason": "让真实照片成为视觉中心，适合人物表达与体验分享。",
    },
    {
        "id": "overlay",
        "name": "图上落字",
        "reason": "满幅画面直接落字，借助暗面渐变保护可读性，适合氛围感大片与强主图。",
    },
]
LEGACY = {"极简文字": "method", "生活杂志": "brand", "大胆撞色": "portrait"}
CROP_ALIGN = {"top": "xMidYMin", "center": "xMidYMid", "bottom": "xMidYMax"}
NO_LINE_START = set("，。、；：！？）》】」』”’·….,!?;:)]}")
NO_LINE_END = set("（《【「『“‘([")
BREAK_AFTER = set("，。、；：！？）》】」』”’·…｜|/ ,!?;:")
TOKEN_RE = re.compile(
    r"[0-9]+(?:\.[0-9]+)?(?:[%‰℃]|[元块折件份次个天年周月秒分米克升毫]|小时|分钟)?"
    r"|[A-Za-z0-9]+(?:[:./_-][A-Za-z0-9]+)*"
    r"|."
)


def plan(output, assets=None):
    from .content_quality import cover_choices
    title = str(
        output.get("cover_text") or output.get("title") or "写下你的封面标题"
    ).strip()
    text = title + str(output.get("body", ""))
    recommended = (
        "method" if re.search(r"教程|步骤|方法|清单|测评|技巧", text) else "brand"
    )
    hook = (
        "数字"
        if re.search(r"\d", title)
        else "问题"
        if re.search(r"[？?]|如何|为什么", title)
        else "主题"
    )
    return {
        "styles": STYLES,
        "choices": cover_choices(output, assets) if assets else [],
        "recommended": recommended,
        "hook": hook,
        "reason": "根据稿件中的方法类关键词推荐。"
        if recommended == "method"
        else "优先突出稿件主题与叙事气质。",
        "brief": {
            "style": recommended,
            "title": title,
            "subtitle": "",
            "points": [],
            "brand": "",
            "asset_id": "",
            "crop": "center",
            "reference_colors": [],
        },
        "version": VERSION,
        "notice": "标题沿用稿件；请核实数字和效果承诺。方向建议不代表流量预测。",
    }


def units(text):
    return sum(1 if unicodedata.east_asian_width(c) in "WF" else 0.6 for c in text)


def wrap(text, capacity, measure=units):
    capacity = max(1.0, capacity)
    lines, line = [], ""
    for c in text:
        if c == "\n" or (line and measure(line + c) > capacity):
            lines.append(line)
            line = "" if c == "\n" else c
        else:
            line += c
    if line:
        lines.append(line)
    return lines


def _tokenize_semantic(paragraph):
    raw = TOKEN_RE.findall(paragraph)
    tokens = []
    for tok in raw:
        if tokens and len(tok) == 1 and tok in NO_LINE_START:
            tokens[-1] += tok
        elif tokens and len(tokens[-1]) == 1 and tokens[-1] in NO_LINE_END:
            tokens[-1] += tok
        else:
            tokens.append(tok)
    return tokens


def semantic_wrap(text, capacity, measure=units):
    """Wrap text along semantic/punctuation boundaries without dropping or altering characters."""
    capacity = max(1.0, capacity)
    result = []
    for para in text.split("\n"):
        if not para:
            continue
        tokens = _tokenize_semantic(para)
        lines = []
        cur = []
        cur_w = 0.0
        # Break an oversized Latin model name before filling the current line.
        # Previously a long token after a short prefix bypassed splitting.
        parts = []
        for token in tokens:
            if measure(token) <= capacity:
                parts.append(token)
                continue
            for word in re.split(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", token):
                pieces = wrap(word, capacity, measure)
                if len(pieces) > 1 and pieces[-1][0] in NO_LINE_START and len(pieces[-2]) > 1:
                    tail = pieces[-2][-1] + pieces[-1]
                    if measure(tail) <= capacity:
                        pieces[-2], pieces[-1] = pieces[-2][:-1], tail
                parts.extend(pieces)
        for tok in parts:
            tok_w = measure(tok)
            if cur and cur_w + tok_w > capacity:
                # If breaking right after an opening quote/bracket, carry it down.
                if len(cur) > 1 and cur[-1][-1] in NO_LINE_END and measure(cur[-1] + tok) <= capacity:
                    moved = cur.pop()
                    lines.append(cur)
                    cur = [moved, tok]
                    cur_w = measure("".join(cur))
                else:
                    lines.append(cur)
                    cur = [tok]
                    cur_w = tok_w
            else:
                cur.append(tok)
                cur_w += tok_w
        if cur:
            lines.append(cur)
        # Anti-orphan pass: avoid leaving a lone 1-char widow on the last line when rebalancing fits.
        if len(lines) >= 2:
            last_str = "".join(lines[-1])
            # A closing quote or full stop does not make a single glyph a full line.
            if measure(last_str.rstrip("".join(NO_LINE_START))) <= 1.25 and len(lines[-2]) >= 3:
                # Prefer moving from the last punctuation break if it still balances, else move 1 token.
                prev = lines[-2]
                cut = len(prev) - 1
                for idx in range(len(prev) - 1, 0, -1):
                    if prev[idx - 1][-1] in BREAK_AFTER:
                        cand_last = "".join(prev[idx:] + lines[-1])
                        cand_prev = "".join(prev[:idx])
                        if measure(cand_last) <= capacity and measure(cand_prev) >= 2.0:
                            cut = idx
                            break
                moved = prev[cut:]
                new_prev = prev[:cut]
                new_last = moved + lines[-1]
                if (
                    new_prev
                    and new_prev[-1][-1] not in NO_LINE_END
                    and new_last[0][0] not in NO_LINE_START
                    and measure("".join(new_prev)) >= 2.0
                    and measure("".join(new_last)) <= capacity
                ):
                    lines[-2] = new_prev
                    lines[-1] = new_last
        result.extend("".join(group) for group in lines)
    return result


def cover_units(text):
    # Leave room for wide Latin capitals and mixed scripts in local CJK fonts.
    return sum(0.72 if c.isascii() and c not in "mw" and (c.islower() or c.isdigit() or c == " ")
               else 1 for c in text)


def fit_title(value, width, preferred_size, max_height):
    # A short question may overflow by just its final particle and punctuation.
    # Fit it on one line if that only takes a small reduction in type size.
    if value and "\n" not in value:
        size = min(preferred_size, int(width / cover_units(value)))
        if size >= preferred_size * .85 and round(size * 1.17) <= max_height:
            return [value], size, round(size * 1.17)
    # Confirmed publication copy can be longer than a studio headline.
    for wrapper in (semantic_wrap, wrap):
        for size in (preferred_size, 64, 48, 36, 29):
            leading = round(size * 1.17)
            lines = wrapper(value, width / size, cover_units)
            if len(lines) * leading <= max_height and all(cover_units(line) * size <= width for line in lines):
                if (len(lines) == 2 and "\n" not in value and cover_units(lines[-1]) <= 3):
                    # Preserve punctuation and number-unit pairs when balancing the two lines.
                    for capacity in range(round(cover_units(value) / 2), int(width / size)):
                        pair = semantic_wrap(value, capacity, cover_units)
                        if len(pair) == 2 and all(3 <= cover_units(s) <= width / size for s in pair):
                            return pair, size, leading
                return lines, size, leading
    if "\n" in value:
        return fit_title(" ".join(value.split()), width, preferred_size, max_height)
    raise ValueError("封面文案超过图片容量，请调整封面文字并确认新版")


def checked_colors(colors):
    if not isinstance(colors, list) or len(colors) > 6 or any(
        not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in colors
    ):
        raise ValueError("参考配色最多支持 6 个六位色值")
    return list(dict.fromkeys(color.lower() for color in colors))


def rgb(color):
    return tuple(int(color[i:i+2], 16) for i in (1, 3, 5))


def luminance(color):
    channels = [value / 255 for value in rgb(color)]
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
    return sum(v * weight for v, weight in zip(linear, (0.2126, 0.7152, 0.0722)))


def readable_ink(background, candidates):
    base = luminance(background)
    for color in candidates:
        light, dark = sorted((base, luminance(color)), reverse=True)
        if (light + 0.05) / (dark + 0.05) >= 4.5:
            return color
    black_contrast = (base + 0.05) / 0.05
    white_contrast = 1.05 / (base + 0.05)
    return "#000000" if black_contrast >= white_contrast else "#ffffff"


def reference_palette(colors):
    if not colors:
        return None
    background = colors[0]
    ink = readable_ink(background, colors[1:])
    accent = max(colors[1:], key=lambda color: max(rgb(color)) - min(rgb(color)), default=ink)
    return background, ink, accent


def raw_image(photo):
    if not isinstance(photo, str) or not photo:
        raise ValueError("请选择有效照片")
    match = re.fullmatch(
        r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)", photo
    )
    if not match or len(photo) > 3000000:
        raise ValueError("请使用不超过 2 MB 的 PNG、JPEG 或 WebP 图片")
    try:
        raw = base64.b64decode(match[2], validate=True)
    except ValueError:
        raise ValueError("图片编码无效")
    if len(raw)>2*1024*1024:
        raise ValueError("图片最大支持 2 MB")
    valid = (
        (match[1] == "png" and raw.startswith(b"\x89PNG\r\n\x1a\n"))
        or (match[1] == "jpeg" and raw.startswith(b"\xff\xd8\xff"))
        or (match[1] == "webp" and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")
    )
    if not valid:
        raise ValueError("图片格式与内容不一致")
    return raw


def prepare(output, requested, assets):
    if not isinstance(requested, dict):
        raise ValueError("封面参数格式不正确")
    brief = plan(output)["brief"]
    brief.update({k: requested[k] for k in brief if k in requested})
    brief["reference_colors"] = checked_colors(brief["reference_colors"])
    if not isinstance(brief["style"], str) or brief["style"] not in {
        s["id"] for s in STYLES
    }:
        raise ValueError("请选择有效的封面方向")
    for key, maximum in [("title", 36), ("subtitle", 48), ("brand", 20)]:
        if not isinstance(brief[key], str):
            raise ValueError("封面文案必须是文字")
        brief[key] = brief[key].strip()
        if len(brief[key]) > maximum or any(
            ord(c) < 32 and c != "\n" for c in brief[key]
        ):
            raise ValueError(
                f"{ {'title': '标题', 'subtitle': '副标题', 'brand': '品牌署名'}[key] }最多 {maximum} 字，请精简后预览"
            )
    if not brief["title"]:
        raise ValueError("请填写封面标题")
    if not isinstance(brief["crop"], str) or brief["crop"] not in CROP_ALIGN:
        raise ValueError("图片裁切位置不正确")
    points = brief["points"]
    if (
        not isinstance(points, list)
        or len(points) > 3
        or any(not isinstance(p, str) or len(p) > 22 or "\n" in p for p in points)
    ):
        raise ValueError("清单最多 3 项，每项最多 22 字且不能换行")
    brief["points"] = [p.strip() for p in points if p.strip()]
    if len(wrap(brief["title"], 10)) > 4 or len(wrap(brief["subtitle"], 24)) > 2:
        raise ValueError("文案换行过多，请减少手动换行")
    asset = next(
        (a for a in assets if a["id"] == brief["asset_id"] and a["kind"] == "图片"),
        None,
    )
    if brief["asset_id"] and not asset:
        raise ValueError("所选图片不存在，请重新选择项目图片")
    photo = asset["content"] if asset else ""
    raw = raw_image(photo) if photo else b""
    return {
        "brief": brief,
        "photo": photo,
        "photo_digest": hashlib.sha256(raw).hexdigest() if photo else "",
        "asset_name": asset["name"] if asset else "",
        "demo": bool(output.get("demo")),
    }


def cover_svg(brief, photo):
    style = brief["style"]
    palette = reference_palette(brief.get("reference_colors"))
    bg, fg, accent = palette or {
        "brand": ("#f3eee5", "#302d28", "#aa543d"),
        "method": ("#eff2df", "#20281d", "#d4fa47"),
        "portrait": ("#fdffa7", "#22251d", "#f5a6bf"),
        "overlay": ("#f5f1e6", "#161a17", "#d4fa47"),
    }[style]
    esc = html.escape
    is_overlay = style == "overlay"
    if is_overlay:
        dark_tone, light_tone = sorted((bg, fg), key=luminance)
        scrim = dark_tone if luminance(dark_tone) < 0.28 else "#141714"
        text_ink = readable_ink(scrim, [light_tone, "#ffffff"])
    else:
        scrim = ""
        text_ink = fg

    body = []

    def rect(x, y, w, h, fill):
        body.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>'
        )

    def block(lines, x, top, size, leading, weight=400, family=None):
        font = f' font-family="{family}"' if family else ""
        for line in lines:
            body.append(f'<text x="{x}" y="{top + size}" font-size="{size}" '
                        f'font-weight="{weight}"{font}>{esc(line)}</text>')
            top += leading
        return top

    def image(x, y, w, h):
        align = CROP_ALIGN[brief["crop"]]
        body.append(
            f'<svg x="{x}" y="{y}" width="{w}" height="{h}" viewBox="0 0 {w} {h}" overflow="hidden">'
            f'<image width="{w}" height="{h}" xlink:href="{esc(photo, quote=True)}" preserveAspectRatio="{align} slice"/></svg>'
        )

    brand = [brief["brand"]] if brief["brand"] else []
    subtitle = semantic_wrap(brief["subtitle"], 24, cover_units)
    text_box = (76, 120, 928, 200)
    if style == "brand":
        serif = "Songti SC,Noto Serif CJK SC,Source Han Serif SC,SimSun,serif"
        rule_y = block(brand, 76, 65, 30, 52, 600)
        rect(76, rule_y, 928, 3, accent)
        bottom = 1364 - (24 + len(subtitle) * 48 if subtitle else 0)
        available = bottom - rule_y - (480 if photo else 100)
        title, size, leading = fit_title(brief["title"], 924, 90 if photo else 112, available)
        top = rule_y + 32 if photo else (1440 - len(title) * leading - len(subtitle) * 48) // 2
        end = block(title, 76, top, size, leading, 600, serif)
        text_box = (76, top, 924, max(leading, end - top))
        if photo:
            image(76, end + 34, 928, bottom - end - 34)
            end = bottom
        block(subtitle, 76, end + 24, 36, 48)
    elif style == "method":
        width, size = (504, 72) if photo else (928, 104)
        subtitle = semantic_wrap(brief["subtitle"], width / 32, cover_units)
        points = [semantic_wrap(point, (width - 70) / 34, cover_units) for point in brief["points"]]
        details_height = (20 + len(subtitle) * 43 if subtitle else 0)
        details_height += sum(36 + len(lines) * 44 for lines in points)
        title, size, leading = fit_title(brief["title"], width, size, 1150 - details_height)
        top = (1440 - len(title) * leading - details_height) // 2
        block(brand, 76, 62, 29, 42, 600)
        rect(76, top - 34, 120, 12, accent)
        if photo:
            image(620, 242, 460, 956)
        end = block(title, 76, top, size, leading, 800)
        text_box = (76, top, width, max(leading, end - top))
        if subtitle:
            end = block(subtitle, 76, end + 20, 32, 43)
        for number, lines in enumerate(points, 1):
            rect(76, end + 20, width, 2, fg)
            block([f"{number:02}"], 76, end + 36, 30, 44, 600, "ui-monospace,Menlo,monospace")
            end = block(lines, 146, end + 36, 34, 44, 600)
    elif style == "overlay":
        top_zone = brief["crop"] == "bottom"
        if photo:
            image(0, 0, 1080, 1440)
        else:
            body.append(f'<rect x="0" y="0" width="1080" height="1440" fill="{scrim}"/>')
            block(["选择项目照片"], 76, 660, 48, 60)
        if top_zone:
            body.append(
                f'<defs><linearGradient id="ov-scrim" x1="0" y1="0" x2="0" y2="1">'
                f'<stop offset="0%" stop-color="{scrim}" stop-opacity="0.86"/>'
                f'<stop offset="68%" stop-color="{scrim}" stop-opacity="0.62"/>'
                f'<stop offset="100%" stop-color="{scrim}" stop-opacity="0"/>'
                f'</linearGradient></defs>'
                f'<rect x="0" y="0" width="1080" height="720" fill="url(#ov-scrim)"/>'
            )
            sub_h = 20 + len(subtitle) * 48 if subtitle else 0
            brand_h = len(brand) * 48
            title, size, leading = fit_title(brief["title"], 928, 90, 520 - brand_h - sub_h)
            cursor = 76
            if brand:
                cursor = block(brand, 76, cursor, 30, 48, 600)
            rect(76, cursor + 4, 88, 6, accent)
            top = cursor + 26
            end = block(title, 76, top, size, leading, 800)
            text_box = (76, top, 928, max(leading, end - top))
            if subtitle:
                block(subtitle, 76, end + 20, 36, 48)
        else:
            body.append(
                f'<defs><linearGradient id="ov-scrim" x1="0" y1="0" x2="0" y2="1">'
                f'<stop offset="0%" stop-color="{scrim}" stop-opacity="0"/>'
                f'<stop offset="34%" stop-color="{scrim}" stop-opacity="0.64"/>'
                f'<stop offset="100%" stop-color="{scrim}" stop-opacity="0.88"/>'
                f'</linearGradient></defs>'
                f'<rect x="0" y="680" width="1080" height="760" fill="url(#ov-scrim)"/>'
            )
            sub_h = 20 + len(subtitle) * 48 if subtitle else 0
            brand_h = len(brand) * 48
            title, size, leading = fit_title(brief["title"], 928, 90, 540 - brand_h - sub_h)
            total_h = brand_h + 26 + len(title) * leading + sub_h
            cursor = max(740, 1364 - total_h)
            if brand:
                cursor = block(brand, 76, cursor, 30, 48, 600)
            rect(76, cursor + 4, 88, 6, accent)
            top = cursor + 26
            end = block(title, 76, top, size, leading, 800)
            text_box = (76, top, 928, max(leading, end - top))
            if subtitle:
                block(subtitle, 76, end + 20, 36, 48)
    else:
        caption_space = 46 + len(brand) * 48 + (16 + len(subtitle) * 48 if subtitle else 0) + 72
        title, size, leading = fit_title(brief["title"], 928, 92, 850 - caption_space)
        photo_height = 1440 - caption_space - len(title) * leading
        if photo:
            image(0, 0, 1080, photo_height)
        else:
            block(["选择项目照片"], 76, photo_height // 2 - 24, 48, 60)
        rect(0, photo_height, 1080, 10, accent)
        top = block(brand, 76, photo_height + 46, 30, 48, 600)
        end = block(title, 76, top, size, leading, 800)
        text_box = (76, top, 928, max(leading, end - top))
        block(subtitle, 76, end + 16, 36, 48)
    box_attr = ",".join(str(max(0, int(v))) for v in text_box)
    overlay_attr = ' data-overlay="1"' if is_overlay else ""
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="1080" height="1440" viewBox="0 0 1080 1440"{overlay_attr} '
        f'data-text-box="{box_attr}" data-text-ink="{text_ink}">'
        f'<rect data-bg="1" width="1080" height="1440" fill="{bg}"/>',
        f'<g fill="{text_ink}" font-family="PingFang SC,Microsoft YaHei,Noto Sans CJK SC,sans-serif">',
        *body,
        "</g></svg>",
    ]
    return "".join(parts)


def render(prepared, final=False):
    b = prepared["brief"]
    photo = prepared["photo"]
    style = b["style"]
    warnings = ["发布前请人工核对文字、事实与图片授权。"]
    if b["points"] and style != "method":
        warnings.append("清单内容仅在方法清单方向显示。")
    needs_photo = style in ("portrait", "overlay")
    if needs_photo and not photo:
        label = "图上落字" if style == "overlay" else "真人方向"
        if final:
            raise ValueError(f"{label}需要选择一张真实照片，请先在项目资料上传图片")
        warnings.append(f"{label}尚未选图，生成前请补充真实照片。")
    svg = cover_svg(b, photo)
    return {
        "url": "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode(),
        "mime": "image/svg+xml",
        "width": 1080,
        "height": 1440,
        "demo": prepared["demo"],
        "renderer": VERSION,
        "model": "deterministic-layout",
        "brief": b,
        "asset_name": prepared["asset_name"],
        "photo_digest": prepared.get("photo_digest", ""),
        "style_origin": "DAOLOOK 原创排版",
        "validation": {
            "warnings": warnings,
            "ready": not needs_photo or bool(photo),
            "checks": [
                "1080 × 1440 · 3:4",
                "按语义断行",
            ],
        },
    }
