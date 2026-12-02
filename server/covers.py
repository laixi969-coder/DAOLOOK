"""DAOLOOK original, deterministic cover planning and typography. No third-party prompts."""

import base64
import html
import re
import unicodedata

VERSION = "daolook-cover-1.3"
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
]
LEGACY = {"极简文字": "method", "生活杂志": "brand", "大胆撞色": "portrait"}
CROP_ALIGN = {"top": "xMidYMin", "center": "xMidYMid", "bottom": "xMidYMax"}


def plan(output):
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


def cover_units(text):
    # Leave room for wide Latin capitals and mixed scripts in local CJK fonts.
    return sum(0.72 if c.isascii() and c not in "mw" and (c.islower() or c.isdigit() or c == " ")
               else 1 for c in text)


def fit_title(value, width, preferred_size, max_height):
    # Confirmed publication copy can be longer than a studio headline.
    for size in (preferred_size, 64, 48, 36, 29):
        leading = round(size * 1.17)
        lines = wrap(value, width / size, cover_units)
        if len(lines) * leading <= max_height:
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
    if photo:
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
    return {
        "brief": brief,
        "photo": photo,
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
    }[style]
    esc = html.escape
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1080" height="1440" viewBox="0 0 1080 1440"><rect width="1080" height="1440" fill="{bg}"/>',
        f'<g fill="{fg}" font-family="PingFang SC,Microsoft YaHei,Noto Sans CJK SC,sans-serif">',
    ]

    def rect(x, y, w, h, fill):
        parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>'
        )

    def block(lines, x, top, size, leading, weight=400, family=None):
        font = f' font-family="{family}"' if family else ""
        for line in lines:
            parts.append(f'<text x="{x}" y="{top + size}" font-size="{size}" '
                         f'font-weight="{weight}"{font}>{esc(line)}</text>')
            top += leading
        return top

    def image(x, y, w, h):
        align = CROP_ALIGN[brief["crop"]]
        parts.append(
            f'<svg x="{x}" y="{y}" width="{w}" height="{h}" viewBox="0 0 {w} {h}" overflow="hidden">'
            f'<image width="{w}" height="{h}" xlink:href="{esc(photo, quote=True)}" preserveAspectRatio="{align} slice"/></svg>'
        )

    brand = [brief["brand"]] if brief["brand"] else []
    subtitle = wrap(brief["subtitle"], 24, cover_units)
    if style == "brand":
        serif = "Songti SC,Noto Serif CJK SC,Source Han Serif SC,SimSun,serif"
        rule_y = block(brand, 76, 65, 30, 52, 600)
        rect(76, rule_y, 928, 3, accent)
        bottom = 1364 - (24 + len(subtitle) * 48 if subtitle else 0)
        available = bottom - rule_y - (480 if photo else 100)
        title, size, leading = fit_title(brief["title"], 924, 90 if photo else 112, available)
        top = rule_y + 32 if photo else (1440 - len(title) * leading - len(subtitle) * 48) // 2
        end = block(title, 76, top, size, leading, 600, serif)
        if photo:
            image(76, end + 34, 928, bottom - end - 34)
            end = bottom
        block(subtitle, 76, end + 24, 36, 48)
    elif style == "method":
        width, size = (504, 72) if photo else (928, 104)
        subtitle = wrap(brief["subtitle"], width / 32, cover_units)
        points = [wrap(point, (width - 70) / 34, cover_units) for point in brief["points"]]
        details_height = (20 + len(subtitle) * 43 if subtitle else 0)
        details_height += sum(36 + len(lines) * 44 for lines in points)
        title, size, leading = fit_title(brief["title"], width, size, 1150 - details_height)
        top = (1440 - len(title) * leading - details_height) // 2
        block(brand, 76, 62, 29, 42, 600)
        rect(76, top - 34, 120, 12, accent)
        if photo:
            image(620, 242, 460, 956)
        end = block(title, 76, top, size, leading, 800)
        if subtitle:
            end = block(subtitle, 76, end + 20, 32, 43)
        for number, lines in enumerate(points, 1):
            rect(76, end + 20, width, 2, fg)
            block([f"{number:02}"], 76, end + 36, 30, 44, 600, "ui-monospace,Menlo,monospace")
            end = block(lines, 146, end + 36, 34, 44, 600)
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
        block(subtitle, 76, end + 16, 36, 48)
    parts.append("</g></svg>")
    return "".join(parts)


def render(prepared, final=False):
    b = prepared["brief"]
    photo = prepared["photo"]
    style = b["style"]
    warnings = ["发布前请人工核对文字、事实与图片授权。"]
    if b["points"] and style != "method":
        warnings.append("清单内容仅在方法清单方向显示。")
    if style == "portrait" and not photo:
        if final:
            raise ValueError("真人方向需要选择一张真实照片，请先在项目资料上传图片")
        warnings.append("真人方向尚未选图，生成前请补充真实照片。")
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
        "style_origin": "DAOLOOK 原创排版",
        "validation": {
            "warnings": warnings,
            "ready": style != "portrait" or bool(photo),
            "checks": [
                "1080 × 1440 · 3:4",
                "标题安全区与自动换行已检查",
                "中文使用字体排版",
            ],
        },
    }
