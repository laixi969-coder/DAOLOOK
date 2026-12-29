"""Outcome brief and conservative delivery checks; never predicts reach or sales."""

import re
import unicodedata
import datetime
from .claim_checks import EXCLUDED_ASSET_KINDS, NO_ROUTE, PRIVATE, RULES, STRONG, UNCONFIRMED, check_indexed, extract, index_sources

GOALS = {
    "reach": ("更多人看到", "写出一个能让人认出自己处境的动作，给出值得收藏的判断方法、具体体验或可见差别。无需催单。"),
    "leads": ("更多人咨询", "优先选一条有来源的疑问。先用同款资料回答，再邀请读者说明一个影响选择的条件。缺依据时给核对方法，别只说私信。"),
    "sales": ("更多人下单", "说明适合谁、何时不合适，把条件、价格和购买路径与资料逐一对照。不虚构库存或期限。没有购买入口时写一个顾客可以先核对的具体动作，把缺项放入 missing。"),
}

DECISION_RULES = """写一个人想实现的具体变化，包括喜欢的样子、手感、心意或身份表达。把卖点换成能看见、能比较的好处，并用消费时刻里顾客心里的直白独白表达，不做居高临下的说教。
同批围绕所选资料提炼一条可持续表达的品牌主张，以及一个手机能拍到的共用识别动作、物件或对比画面；每篇围绕同一主张变换消费时刻、人物处境、顾虑、证据和下一步。跨批复用共用识别元素，同时避开历史切角。
顾客提问、实际选择与商家证据分开。询价不等于嫌贵，沉默原因未知，不编动机、亲历、学员反馈或评价；无专属依据或可拍动作时明确保留缺口，不杜撰独有服务、名额或已发生动作。标题和首镜承诺在正文兑现。
每个承诺只限同款、同条件、同时段。计划、示意图、测试建议不能证明已兑现。明确不适合就说明限制。
同一条价格与计价单位、适用条件、例外同句保留。订金不能写成全款，人数上限不能写成余量。只引用资料中准许公开的原话，不把个别体验概括成普遍好评。
首图或首镜用真实实物回答顾客最关心的一个问题。小红书封面只写主问题，第一段直接回答；抖音首镜先拍动作，再用口语讲同一件事。"""

CHOICE = "选最贴近的替代办法或行业默认惯例（沿用旧物、自己做、暂缓、另一规格或常见做法）。用同一条件下能核对的二元差别说明何时值得换、何时原做法更合适。不臆测对手或顾客放弃的原因。"
COVER = "封面主句只写一个读者在意的具体疑问、顾客独白、想要的画面或可见反差，小红书尽量12字内，抖音10字内。与标题互补，正文能兑现。别写口号、熟词套话、标签或脱离条件的价格。"

CONTRACT = """交付标准（优先于旧版冲突规则）：
业务事实只来自 assets，排除禁用词。图片仅证明可见外观。参考、拆解和赛道样本只能借表达结构与传播机制，不得迁移事实或经历。不可偷换说法暗示未经证实的功效。
按 objective 写作，每条返回 audience（谁）、value（具体收获）、cta（正文结尾唯一下一步）、evidence（数组，逐项用 asset_id 和 quote 引用文字原文），并可在 brand_memory（内部字段，不进正文）写明本批共用的 claim（品牌主张）、visual_anchor（手机可拍的识别动作或物件）与 shoot_mode（含无出镜/商品实拍等可执行拍法）。支撑不足就缩小主张，缺项写进 missing，公开文案不放 XX 或占位符。无可引资料时 evidence 为空。
同批切角、消费时刻、顾虑、标题和正文有实质区别。内部判断、假设、素材缺口与拍摄提示不混入对外正文，不保证效果。"""

_HISTORY = """history_results 是用户记录。只比较同账号、平台、目标、流量来源和观察期，留意价格和投放差异。windows 为累计快照，不相加，缺值未知，零是实测记录。浏览不代表成交。
用差异提出一个可证伪的选题，在 relevance 写明下次只改哪个因素、观察哪个目标及反例，不能归因或用统一阈值建议投放。"""


_REPLACEMENT = re.compile(r"(?:有无必要|有没有必要|有必要|需要|必须|要不要|该不该|一定要|该|值得|要)(?:更)?换|换不换|是否更换")
_DIAGNOSIS = re.compile(r"故障|诊断|检测(?:结果|依据)|实测|判断不了|无法判断|不能判断|不能确定|磨损|检查依据|判断标准")


def repair_question(problem, subject):
    # A request to change size, packaging or wording isn't a repair decision.
    return bool(_REPLACEMENT.search(problem) and re.search("维修|换件|零件|旧件|配件|故障|检修|磨损", problem + subject))


def repair_gap(answer):
    if not _DIAGNOSIS.search(answer) or re.search(r"(?:凭|看到|交还|拿到)旧件就能|肯定得换|一定得换|放心继续用", answer):
        return "请核对更换前的故障记录、判断标准和可选处理。交还旧件无法说明是否有必要更换。"
    return ""


def guidance(kind, prompt):
    if kind not in ("create", "rewrite"):
        return ""
    if kind == "create":
        rules = [DECISION_RULES, CONTRACT]
        if prompt.get("history_results"):
            rules.append(_HISTORY)
        if prompt.get("structured_facts"):
            rules.append("structured_facts 只是检索索引，回看原文前后条件，以 assets 为准。")
    else:
        rules = ["只改指定字段。原稿和选题仅作线索。保留既有的品牌主张与可拍识别动作（除非指令要求调整）。用当事人具体处境的大白话替代自夸、说教和熟词，保留限制，只给一个下一步。不冒充学员或顾客，不代写客户引语，不从沉默推断嫌贵，不承诺计划中的服务。"]
    if kind == "rewrite" and prompt.get("context", {}).get("ad_idea"):
        rules.append("遵循本次改写范围，延续 context.ad_idea 的原点、转折和可见产品细节。初稿创意只供参考，事实仍须核对 assets，不能把内部术语写进文案。")
    # Select one decision lens from the current task, never infer intent from a whole project.
    focus = " ".join((prompt.get("brief", {}).get("topic", ""), prompt.get("requirements", ""),
                      prompt.get("instruction", "") if kind == "rewrite" else "",
                      prompt.get("context", {}).get("problem", ""),
                      *(o["text"][:200] for o in prompt.get("question_observations", [])[:2])))
    draft = prompt.get("draft", {})
    if repair_question(focus, draft.get("title", "") + draft.get("body", "")) or re.search("换件|更换零件", focus):
        rules.append("区分换过与有必要换。封面问是否该换件，标题点出换前要核对的依据。仅凭旧件无法判断必要性。正文请读者问清故障现象、检测依据和其他处理办法。不要推定安全或承诺检测报告。")
    elif re.search("复购|续费|售后|退货|退款|投诉|维修|检修", focus):
        rules.append("核对原来的使用体验、当前需要和适用条款，再决定是否继续。")
    elif re.search("送礼|送给|礼物|纪念|搬家|乔迁|生日|好看|颜色|风格|喜欢", focus):
        rules.append("从喜好、纪念或身份切入，区分付款人和使用者。用可展示的细节承接心愿，保留预订条件，别制造焦虑或许诺交期。")
    elif re.search("费用|多少钱|报价|收费|预算|价格|便宜|加钱", focus):
        rules.append("说明计价单位、包含与另付项，条件不同不比总价。别把问价写成拒绝。")
    elif re.search("试饮|试吃|小样|整盒|正装|尝鲜|口味|香味|茶香", focus):
        rules.append("先看顾客想体验什么，再分清尝鲜和日常用量。各规格的分量、价格分开写，不替顾客保证口味。")
    elif re.search("体验课|工作坊|自备|自带|买壶|试喝|加奶|手冲|拉花", focus):
        rules.append("区分想亲手试一次与日常习惯。先写清资料里现场实际提供的动作、体验或器具，再判断是否值得来或先添置。无真实素材时不冒充学员反馈，人数上限不能当作剩余名额，没有名额数字就不杜撰名额。")
    else:
        rules.append("喜欢、体验和自我表达也可成为选择理由，不强加焦虑。")
    return "\n".join(rules)


def goal(value="leads"):
    if not isinstance(value, str) or value not in GOALS:
        raise ValueError("请选择更多人看到、更多人咨询或更多人下单")
    return value


def reusable_temporary(payload, updated_at, ttl_hours):
    """Expiry is enforced on reuse even before the hourly cleanup has run."""
    try:
        timestamp = datetime.datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=datetime.timezone.utc)
        age = (datetime.datetime.now(datetime.timezone.utc) - timestamp).total_seconds()
        if age >= float(ttl_hours) * 3600:
            return ""
    except (ValueError, TypeError, AttributeError):
        return ""
    return payload.get("temporary", "")


def objective(value):
    label, instruction = GOALS[goal(value)]
    return {"goal": value, "label": label, "instruction": instruction}


def normalized(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def argument_key(body, cta):
    copy = body.strip().removesuffix(cta.strip()).strip()
    copy = re.sub(r"^(?:第[一二三四五六七八\d]+[篇条稿]|(?:方案|切角|文案|稿件)\s*\d+|\d+[.、])\s*[：:、.]*\s*", "", copy)
    return normalized(re.sub(r"^[^。！？\n]{1,36}[？?]\s*", "", copy))


def public_text(output):
    layout = output.get("comment_layout") or {}
    return "\n".join([
        *(output.get(k, "") for k in ("title", "body", "hook", "cover_text", "cta", "script")),
        *output.get("titles", []), *output.get("tags", []),
        *output.get("comments", []),
        *layout.get("atmosphere", []), *layout.get("knowledge", []),
        (layout.get("pinned") or {}).get("text", ""),
    ])


def evidence_valid(output, assets):
    evidence = output.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return False
    texts = {a.get("id"): a.get("content", "") for a in assets if a.get("kind") not in EXCLUDED_ASSET_KINDS}
    return all(
        isinstance(e, dict) and isinstance(e.get("asset_id"), str)
        and isinstance(e.get("quote"), str) and len(e["quote"].strip()) >= 4
        and e["quote"] in texts.get(e["asset_id"], "")
        for e in evidence
    )


# Daolook 方法论 v1 的结构性自检：只检查「规范要素是否在场」，不预测流量或转化结果。
_HOOK_NUMBER = re.compile(r"\d")
_HOOK_QUESTION = re.compile(r"？|\?|吗|怎么|怎样|为什么|什么|哪|如何")
_HOOK_AUDIENCE = re.compile(r"新手|小白|入门|学生|上班族|通勤|打工人|宝妈|宝爸|租房|宿舍|送礼|老人|男生|女生|老板|开店|第一个|第一次")
_HOOK_CONTRAST = re.compile(r"别再|还在|居然|竟然|原来|其实|真相|误区|踩坑|避坑|翻车|对比|反差|错了|反过来")
_SPECIFIC = re.compile(r"\d|元|块|克|分钟|小时|天|月|年|次|步骤")
_PURCHASE = re.compile(r"下单|购买|到店|链接|店铺|小店|团购|淘宝|京东|拼多多|咨询|私信|核对|确认|对照")
_ASK = re.compile(r"问|留言|私信|评论|聊聊|说|告诉")
_ASK_SALES = re.compile(r"私信|留言|咨询|问我|提问")
_REACH = re.compile(r"收藏|关注|转发|问|评论|留言|截图|截下|存下|[？?][”」』]?\s*$")
_CHECK_ITEM = re.compile(
    r"^[ \t]*(?:(?:[□☐☑✓✔✅]|[-*][ \t]*\[[ xX]\])[ \t]*[^\s。！？?]{2,}"
    r"|[^\n→｜]{1,24}[→｜][ \t]*[^\s→｜])", re.M)
# hiccai-baokuan 全局反 AI 味黑名单与载体避坑（确定性提示，不阻塞、不预测流量）。
_AI_CLICHE = re.compile(
    r"在这个快节奏的时代|快节奏的时代|总而言之|综上所述|不仅仅[^，。！？\n]{0,16}更|让我们一起|赋能|抓手|闭环|是一场关于[^，。！？\n]{0,16}的旅程|破局而生|重新定义"
)
_PREACHY_CLICHE = re.compile(
    r"众所周知|不可否认|不难发现|值得信赖|匠心打造|品质生活|高端体验|全方位提升|开启一场|臻享体验|值得拥有|"
    r"你一定要明白|你必须知道|记住这几点|奉劝大家|听我一句劝|学会这个道理|真正聪明的人都|格局打开|建议每个人都"
)
_FAKE_TESTIMONIAL = re.compile(
    r"(?:上期|往期|之前|昨天|前几天|不少|很多|好多|一位|有位|每位|很多位)?(?:学员|老客|老顾客|顾客|客户|同学|买家)(?:们)?(?:都|一致|纷纷|普遍|喝完|用完|试完|体验完|上完)?(?:反馈|评价|直呼|夸|赞|说(?:很|超|太|真|特别|好喝|值得|不错|绝了|差别)|表示|推荐)|"
    r"作为(?:一名|一个)?(?:学员|老客|顾客|消费者|过来人)|"
    r"(?:我|本人)(?:亲自|刚|上次|昨天|周末)?(?:去上了|上完|参加完|报了这门|体验完|刚上完)[^，。！？\n]{0,12}(?:课|工作坊|体验|实操)|"
    r"(?:学员|顾客|客户|买家)(?:一致|普遍)?好评|好评如潮|"
    r"(?:学员|顾客|客户|买家|老客|同学)(?:们)?(?:都|一致|纷纷|普遍)(?:说|觉得|认为|给出|喜欢)|"
    r"(?:学员|顾客|客户|买家|老客|同学)(?:们)?说[：:“「]"
)
_INTERNAL_LEAK = re.compile(r"【内部[^】]*】|(?:^|\n)\s*(?:待验证假设|内部假设|内部判断|素材缺口|拍摄提示)\s*[：:]")
_XHS_SAVEABLE = re.compile(r"对比|对照|分两步|第一步|步骤|清单|避坑|先看|先试|先问|分别|加奶前后|如果[^。！？\n]{1,16}就|什么时候|①|②|1[.、]")
_DOUYIN_GREETING = re.compile(
    r"^\s*(?:【[^】]*】|\([^)]*\)|（[^）]*）|\s)*(?:哈喽大家好|嗨大家好|大家好|今天[我来]?想?(?:跟|和)大家聊聊|今天给大家(?:分享|科普|介绍))"
)
_DOUYIN_OUTRO = re.compile(r"点赞关注下期再见|本期视频就到这里|感谢大家的?观看|下期再见|记得一键三连")
_XHS_HARD_DIVERSION = re.compile(r"加(?:我)?微信|加\s*(?:VX|V信|vx|wx)|私信领(?:取)?资料|点击下方链接", re.I)
VISIBLE_COPY = re.compile(r"字幕|口播|台词|旁白|配音|文案|标语|题字|价签|价格牌|屏显|标价|写上|写着|印着")
_ANCHOR_INTERNAL = re.compile(r"内部|保密|禁用|成本|禁止对外|不得对外|密码|电话|@|https?://|\d{7}|用户补充回答")
_ANCHOR_ACTION = re.compile(
    r"分别试喝|加奶前后|前后.{0,6}(?:试喝|试饮|试吃|对比|对照)|试喝|试饮|试吃|亲手|现场.{0,8}(?:提供|试|冲|做|测|比|看|放)|"
    r"(?:支持|可)(?:定制|刻)(?:一行)?(?:日期|名字|纪念日)|比尺寸|可(?:交还|带走)旧(?:配)?件|不提供配送|不含(?:拆旧|底片|烧制)|现磨|现做"
)


def normalize_brand_memory(value):
    if not isinstance(value, dict):
        return None
    cleaned = {}
    for key in ("claim", "visual_anchor", "shoot_mode", "gap"):
        raw = value.get(key)
        if isinstance(raw, str) and raw.strip():
            cleaned[key] = raw.strip()[:240]
    return cleaned or None


def extract_brand_anchor(assets, topic=""):
    """Extract one grounded brand claim & phone-shootable visual cue from selected text assets."""
    sources = index_sources(assets or ())
    action_candidates = []
    fact_candidates = []
    extra_quotes = []
    seen = set()
    for asset in assets or ():
        if asset.get("kind") in EXCLUDED_ASSET_KINDS:
            continue
        aid = asset.get("id") or ""
        text = (asset.get("content") or "").strip()
        if not aid or not text or len(text) > 10000:
            continue
        for raw_line in STRONG.split(text):
            line = raw_line.strip().rstrip("。")
            if not 4 <= len(line) <= 100 or line not in text:
                continue
            if _ANCHOR_INTERNAL.search(line) or UNCONFIRMED.search(line) or _FAKE_TESTIMONIAL.search(line):
                continue
            key = normalized(line)
            if not key or key in seen:
                continue
            seen.add(key)
            checks, issues = check_indexed(line, sources)
            if issues:
                continue
            if _ANCHOR_ACTION.search(line):
                action_candidates.append((aid, line))
                extra_quotes.append((aid, line))
            elif checks and all(c["status"] == "matched" for c in checks):
                fact_candidates.append((aid, line))
                extra_quotes.append((aid, line))
    shoot_mode = "手机固定机位桌面近景/手部特写（无需真人出镜，有出镜条件时可同机位口播）"
    if action_candidates:
        aid, claim = action_candidates[0]
        if re.search(r"加奶前后|前后", claim):
            anchor = f"手机近景桌面实拍「{claim}」的前后对照手部动作（无需出镜）"
        else:
            anchor = f"手机近景实拍「{claim}」的关键动作或实物细节（无需出镜）"
        return {
            "claim": claim,
            "visual_anchor": anchor,
            "shoot_mode": shoot_mode,
            "gap": "",
            "asset_id": aid,
            "quote": claim,
            "extra_quotes": extra_quotes,
        }
    if fact_candidates:
        aid, claim = fact_candidates[0]
        return {
            "claim": claim,
            "visual_anchor": f"手机固定机位近景实拍对应实物、条件或对照过程（依据：{claim}）",
            "shoot_mode": shoot_mode,
            "gap": "",
            "asset_id": aid,
            "quote": claim,
            "extra_quotes": extra_quotes,
        }
    return {
        "claim": "",
        "visual_anchor": "",
        "shoot_mode": shoot_mode,
        "gap": "所选资料缺少可核对的品牌专属依据或可拍识别动作，已保留缺口，不编造独有服务、学员案例或剩余名额。",
        "asset_id": "",
        "quote": "",
        "extra_quotes": [],
    }


def _testimonials(assets):
    # A private observation is a topic lead. Only a complete, attributable
    # statement in a selected business document can support public copy.
    statements = set()
    for a in assets or ():
        if a.get("kind") in EXCLUDED_ASSET_KINDS:
            continue
        for sentence in re.split(r"(?<=[。！？；\n])", a.get("content", "")):
            if (_FAKE_TESTIMONIAL.search(sentence) and not PRIVATE.search(sentence)
                    and not UNCONFIRMED.search(sentence) and not re.search("暂无|尚无|无反馈|并未|未授权|不能引用|[？?]", sentence)):
                line = re.sub(r"^\s*(?:可公开(?:引用)?|已授权|真实反馈|顾客原话)[：:]\s*", "", sentence)
                statements.add(normalized(line))
    return statements


def has_checklist(text):
    return len(_CHECK_ITEM.findall(text)) >= 2


def methodology_hints(output, p):
    """方法论自检（内容效果升级·创意/流量/转化三层 + hiccai-baokuan 去 AI 味与载体避坑）。提示性，不阻塞发布。"""
    hints = []
    goal_value = output.get("goal") if output.get("goal") in GOALS else "leads"
    cta = output.get("cta", "")
    body = output.get("body", "")
    # 转化层：行动引导与目标一致
    if goal_value == "sales" and not _PURCHASE.search(f"{cta}\n{body[-160:]}"):
        hints.append("目标是下单，但结尾没有指向购买或咨询路径；资料里有入口就写入口，没有就明确邀请咨询")
    elif goal_value == "leads" and not _ASK.search(cta):
        hints.append("目标是咨询，行动引导可以直接邀请读者提问或私信说明需求")
    elif goal_value == "reach" and not _REACH.search(cta):
        hints.append("目标是曝光，行动引导可以指向收藏、关注或一个想让人回答的问题")
    # 转化层：小红书置顶评论承接转化（sales 要有入口或明确咨询邀请；leads 引导提问即可）
    pinned = ((output.get("comment_layout") or {}).get("pinned") or {}).get("text", "")
    if p == "xhs" and goal_value in ("sales", "leads") and pinned:
        pinned_ok = (
            (_PURCHASE.search(pinned) or _ASK_SALES.search(pinned))
            if goal_value == "sales"
            else (_PURCHASE.search(pinned) or _ASK.search(pinned))
        )
        if not pinned_ok:
            hints.append("置顶评论建议承接转化：写明购买入口或引导读者说明需求")
    # 流量层：钩子要素（数字 / 人群 / 疑问 / 反差 至少占一样）
    hook_text = " ".join([output.get("title", ""), *(output.get("titles") or [])])
    if p == "douyin":
        hook_text += " " + str(output.get("hook", ""))
    if hook_text.strip() and not any(
        pattern.search(hook_text) for pattern in (_HOOK_NUMBER, _HOOK_QUESTION, _HOOK_AUDIENCE, _HOOK_CONTRAST)
    ):
        hints.append("标题缺钩子要素：具体数字、明确人群、真实疑问或可见反差，至少占一样")
    # 创意层：具体细节
    if body.strip() and not (_SPECIFIC.search(body[:400]) or has_checklist(body[:400])):
        hints.append("开头缺具体细节（数字、时间、分量或场景），容易显得空泛")
    # 表达层（hiccai-baokuan + 秒懂去爹味/熟词避让）：AI 套话与空泛说教黑名单
    expr_text = "\n".join([output.get("title", ""), output.get("hook", ""), body])
    cliche_match = _AI_CLICHE.search(expr_text)
    if cliche_match:
        hints.append(f"检测到 AI 套话「{cliche_match.group(0)}」，建议改写为具体场景、数字或大白话")
    else:
        preachy_match = _PREACHY_CLICHE.search(expr_text)
        if preachy_match:
            hints.append(f"检测到空泛熟词或说教口吻「{preachy_match.group(0)}」，建议换成顾客当场会说的大白话或具体动作")
    # 载体避坑：抖音前 3 秒寒暄 / 提前说再见；小红书正文硬导流风险与可收藏判断方式
    if p == "douyin":
        if _DOUYIN_GREETING.search(output.get("hook", "")) or _DOUYIN_GREETING.search(body[:80]):
            hints.append("抖音前 3 秒忌用寒暄开场，建议第 1 秒直接给画面冲突、反常识结论或具体场景")
        if _DOUYIN_OUTRO.search(body[-160:]):
            hints.append("结尾出现提前收尾套话，容易拉低完播，建议改用反问、反转或首尾闭环")
    elif p == "xhs":
        if _XHS_HARD_DIVERSION.search(body):
            hints.append("正文含易被限流的硬导流表述（如加微信/私信领资料），建议改用评论区软互动或合规入口")
        elif len(body.strip()) >= 100 and not (_XHS_SAVEABLE.search(body) or has_checklist(body)):
            hints.append("小红书正文建议补一个可收藏的判断步骤或对照标准，让读者看完能直接照着做")
    cover = output.get("cover_text", "")
    if p in ("xhs", "douyin") and cover and (
            normalized(cover) == normalized(output.get("title", "")) or _VAGUE.search(cover) or len(cover) > 36):
        hints.insert(0, "封面可换成正文能回答的一个问题或能看到的变化，让标题补充场景和条件。")
    if p in ("xhs", "douyin") and (_UNFAIR.search(body) or _BOAST.search(body) or _VAGUE.search(body)):
        hints.insert(0, "把推荐语换成一个取舍。跟顾客原来的做法相比，具体省了哪一步，什么情况下仍值得沿用原做法？")
    return hints[:3]


def _facts(text):
    return {(c.kind, c.key, c.negative) for c in extract(text) if c.key is not None}


PRICE_QUESTION = re.compile(r"多少钱|怎么收费|什么价|怎么卖|询价|问价|价格多少|报价多少|费用多少|如何收费|怎么计费|多少元|几块钱")
_BOAST = re.compile(r"(?:品质|服务|质量)(?:一流|顶尖|无敌)|专业又靠谱|最划算|最佳选择|绝佳选择|全网最低")
_UNFAIR = re.compile(
    r"全(?:网|行业|城)唯[一１1]|(?:碾压|吊打)(?:同行|竞品|同类|全网)|(?:同行|别家|其他家|竞品)(?:全|都|根本)(?:没|不|做不到)|"
    r"比(?:所有)?(?:同行|别家|竞品|同类)(?:都)?(?:更)?(?:便宜|省钱|划算|好用|耐用|快得多)|"
    r"(?:更省钱?|更划算|更实惠|省钱)(?=[。！!，,\n]|$)"
)
_VAGUE = re.compile(r"闭眼入|必买|值得拥有|品质之选|不容错过|强烈推荐|高级感拉满|好物分享|看完就懂|你还想问什么|换个角度看|先看什么|先问清再决定")
_PRICE_MOTIVE = re.compile(r"(?:顾客|用户|客户|买家|大家|很多人)(?:都|就是|是|因为|觉得|为什么|其实|一定|肯定|不回|没回|没回复){0,3}(?:嫌贵|嫌价格高|太贵)|因为(?:嫌贵|价格高|太贵)(?:而)?(?:放弃|不买|没买|流失)")


def goal_gaps(output, assets):
    """Look for observable support in the answer itself, excluding questions and CTA."""
    goal_value = output.get("goal")
    if goal_value not in ("reach", "leads") or output.get("demo"):
        return []
    body = output.get("body", "").removesuffix(output.get("cta", ""))
    answer = "\n".join(s for s in re.split(r"(?<=[。！？!?\n])", body) if not s.rstrip().endswith(("？", "?")))
    quotes = [e["quote"] for e in output["evidence"]] if evidence_valid(output, assets) else []
    plan = output.get("topic_plan") or {}
    detail = _facts(answer) & _facts("\n".join(quotes))
    copy = normalized(answer)
    quoted = any(q and q in copy for q in map(normalized, quotes))
    if goal_value == "reach":
        if (quoted or detail or has_checklist(answer)
                or re.search(r"(?:对照|核对|比较|量出|试试|先看|乘以|除以|换成|装进|放进|打开|折叠|倒入).{2,}"
                             r"|(?:画|标)[^。！？\n]{0,9}(?:方框|虚线|实线|轮廓|位置|尺寸|记号)"
                             r"|(?:实线|虚线|方框|箭头)框?(?:标出|表示|圈出|画出).{2,}", answer)):
            return []
        return ["请在正文补一个具体收获，例如读者能自己比较的细节或操作步骤。"]

    gaps = []
    basis = output.get("topic_basis") or {}
    if basis.get("status") != "sourced":
        gaps.append("请核对问题来源，补一条相关的脱敏咨询或现场记录。当前选题仅供探索。")
    facts = _facts(plan.get("answer", ""))
    problem = " ".join([plan.get("problem", ""), *(s["quote"] for s in basis.get("sources", []) if s.get("quote"))])
    units = {key[0] for kind, key, _ in detail if kind == "spec"}
    if repair_question(problem, body + output.get("title", "") + "".join(quotes)):
        if gap := repair_gap(answer):
            gaps.append(gap)
    if PRICE_QUESTION.search(problem) and not any(k == "price" for k, *_ in detail):
        gaps.append("请补充同一规格的现行价格、计价单位和适用条件，按询价内容回答。")
    elif re.search("多少克|几克|多重(?![要复])|净重多少", problem) and "g" not in units:
        gaps.append("请用同一规格的资料回答重量，说明按包、盒还是整份计算。")
    elif re.search("多少毫升|多少升|容量多少|容量是多少|容量多大|能装多少水", problem) and "ml" not in units:
        gaps.append("请按同一款式的容量标注作答，说明能装多少。")
    elif not (facts & detail if facts else quoted or detail):
        gaps.append("请在正文直接回答所选问题，并引用同款、同条件的资料原文支持回答。")
    return gaps


def assess(output, assets, p, *, additional_claim_text=(), sources=None, gaps=None):
    """Checks are observable checks, not semantic fact verification."""
    issues = []
    blockers = []
    copy_text = public_text(output)
    text = unicodedata.normalize('NFKC', copy_text)
    if re.search(r'百分之百有效|100%有效|保证(?:治愈|痊愈|赚钱|盈利)|绝对安全|零风险|永久有效|国家级|世界第一', text, re.I):
        issues.append('检测到可能的绝对化或效果保证表述，请核实并修改后发布')
    if output.get("demo"):
        issues.append("这是演示模板，请切换真实服务后生成正式内容")
    if re.search(r"(?<![A-Za-z])X{2,}(?![A-Za-z])|待补充|待填写|请补充|【[^】]*待填", copy_text, re.I):
        issues.append("文案含未填写内容，请补齐后再发布")
    if len(output.get("title", "")) > (20 if p == "xhs" else 25 if p == "douyin" else 160):
        issues.append("标题偏长，请缩短后发布")
    if not all(isinstance(output.get(k), str) and output[k].strip() for k in ("audience", "value", "cta")):
        issues.append("请确认内容写给谁、具体价值及结尾行动")
    elif normalized(output["cta"]) not in normalized(output.get("body", "")):
        issues.append("正文缺少明确的下一步，请补上结尾的行动引导")
    if not evidence_valid(output, assets):
        issues.append("业务事实缺少可核对的文字依据，请补充产品或服务资料")
    claim_checks = []
    if p in ("xhs", "douyin"):
        if _UNFAIR.search(text):
            issues.append("比较缺少明确对象或范围，请列出同规格、同条件的依据，或改为和原有做法比较。")
        if _INTERNAL_LEAK.search(copy_text):
            issues.append("对外文案中出现内部假设、缺口或拍摄提示标注，请与正文分开后再发布。")
        shots = [line for line in output.get("storyboard", []) if isinstance(line, str)]
        # A production checklist can also specify what viewers will read or hear.
        # A crew-only item such as a 500ml measuring cup is not a product claim.
        shots.extend(line for key in ("image_suggestions", "shooting_list") for line in output.get(key, [])
                     if isinstance(line, str) and VISIBLE_COPY.search(line))
        public = "\n".join([copy_text, *shots])
        if _FAKE_TESTIMONIAL.search(public):
            supported = _testimonials(assets)
            if any(_FAKE_TESTIMONIAL.search(line) and normalized(line) not in supported
                   for line in re.split(r"(?<=[。！？；\n])", public)):
                blockers.append("反馈与原话不符，请保留可公开的完整评价及人数。无真实素材时请勿冒充学员或顾客。")
        if PRIVATE.search(public):
            blockers.append("对外文案含内部资料或成本信息，请移除后再确认。")
        issues.extend(blockers)
        claim_checks, claim_issues = check_indexed("\n".join([public, *additional_claim_text]), sources or index_sources(assets))
        blockers.extend(f"「{c['sentence']}」{c['reason']}" for c in claim_checks if c.get("blocking"))
        issues.extend(claim_issues)
        issues.extend(goal_gaps(output, assets) if gaps is None else gaps)
    issues.extend(m for m in output.get("missing", []) if m.strip())
    return {
        "status": "needs_input" if issues else "checked",
        "issues": list(dict.fromkeys(issues)),
        "blockers": list(dict.fromkeys(blockers)),
        "claim_checks": claim_checks,
        "hints": methodology_hints(output, p),
        "note": "发布前仍需核对价格、产品效果和购买方式是否准确。方法论自检是结构提示，不预测流量或转化。",
    }


_MATERIAL = {
    "promotion": "请核对同条件下的实际优惠，不能把售价当作节省金额。",
    "fulfillment": "请核对能兑现的交付时间、预约流程或服务范围。",
    "results": "请补充可公开的经营数据原文，保留统计对象、时间和口径。",
    "policy": "请核对现行试用政策或退换规则，补充适用款式、期限和限制。",
    "urgency": "请补充活动截止时间或对应批次的库存记录及更新时间。",
    "channel": "请核对当前商品的购买入口，补充可用的下单或预约方式。",
}
_VERIFY = "先向商家核对所选规格、到手价和购买方式。"


def generated_text_filter(output, sources, missing, assets=None):
    """Filter model inputs and generated copy without mutating the source draft."""
    observations = (output.get("topic_basis") or {}).get("sources", [])
    unsupported_motive = observations and not any(
        re.search("嫌贵|太贵|价格高", s.get("quote", "")) for s in observations)
    supported = _testimonials(assets)

    def clean(text):
        if _UNFAIR.search(text):
            missing.append("请核对比较对象、同一条件下的差别和可公开的依据。")
            text = "".join(s for s in re.split(r"(?<=[。！？；\n])", text) if not _UNFAIR.search(s)).strip()
        if _FAKE_TESTIMONIAL.search(text):
            kept = []
            for sentence in re.split(r"(?<=[。！？；\n])", text):
                if _FAKE_TESTIMONIAL.search(sentence) and normalized(sentence) not in supported:
                    missing.append("缺少真实学员或顾客反馈素材，已删去未经证实的亲历与评价表述。")
                else:
                    kept.append(sentence)
            text = "".join(kept).strip()
        if _INTERNAL_LEAK.search(text):
            text = "".join(s for s in re.split(r"(?<=\n)", text) if not _INTERNAL_LEAK.search(s)).strip()
        if _BOAST.search(text):
            text = "".join(s for s in re.split(r"(?<=[，。！？；\n])", text)
                           if not _BOAST.search(s) or s.rstrip().endswith(("？","?"))).strip().rstrip("，")
        if re.search("[你您]已", text):
            # A private observation cannot establish a public reader's behavior.
            text = "".join(s for s in re.split(r"(?<=[，。！？；\n])", text)
                           if not re.match(r"\s*[你您]已(?:经)?(?:完成|买|购买|付|上过|参加|续费)", s)).strip()
        if unsupported_motive and _PRICE_MOTIVE.search(text):
            missing.append("询价或沉默不能证明嫌贵或流失，请核对同一位顾客的后续选择和原因。")
            text = "".join(s for s in re.split(r"(?<=[。！？；\n])", text) if not _PRICE_MOTIVE.search(s)).strip()
        folded = unicodedata.normalize("NFKC", text)
        if not (NO_ROUTE.search(folded) or any(RULES[k].search(folded) for k in _MATERIAL)):
            return text
        checks, _ = check_indexed(text, sources, full_scope=True)
        rejected = [c for c in checks if c["kind"] in _MATERIAL and c["status"] == "review"]
        if not rejected:
            return text
        missing.extend(_MATERIAL[c["kind"]] for c in rejected)
        # Drop a whole unsupported clause, never turn a negative into an offer.
        kept = []
        dropped = False
        for part in re.split(r"(?<=[，。！？；\n])", text):
            clause = part.strip(" ，。！？；\n")
            if not clause:
                continue
            if any(c["value"] in unicodedata.normalize("NFKC", clause)
                   and (clause in c["sentence"] or c["sentence"] in clause)
                   for c in rejected):
                dropped = True
                continue
            if dropped:
                if re.match(r"仅限|仅适用|截至|截止|有效至", clause):
                    continue
                if kept and kept[-1].endswith("，"):
                    kept[-1] = kept[-1][:-1] + "。"
                dropped = False
            kept.append(part)
        if dropped and kept and kept[-1].endswith("，"):
            kept[-1] = kept[-1][:-1] + "。"
        return "".join(kept).strip()

    return clean


def cover_choices(output, assets, sources=None):
    """Lift intact lines from public copy only. Never surface private observations or raw asset text."""
    from .questions import topic_terms
    body = output.get("body", "").removesuffix(output.get("cta", "")).strip()
    if not body or not evidence_valid(output, assets):
        return []
    quotes = [e["quote"].strip(" 。") for e in output["evidence"]]
    if not any(q and q in body for q in quotes):
        return []
    sources = sources or index_sources(assets)
    seen = {normalized(output.get(key, "")) for key in ("title", "cover_text")}
    candidates = {normalized(s) for s in output.get("titles", [])}
    basis = output.get("topic_basis") or {}
    interests = []
    if basis.get("status") == "sourced" and not basis.get("review_required"):
        interests = [topic_terms(s["quote"]) for s in basis.get("sources", [])
                     if s.get("quote") and s.get("source") in (
                         "customer_quote", "own_comment", "merchant_record", "field_observation", "published_feedback")]
    # Match a single observation at a time. Repetitions never imply stronger demand.
    def priority(line):
        terms = topic_terms(line)
        return (max((len(t & terms) for t in interests), default=0), normalized(line) in candidates)

    options = {}
    for sentence in re.split(r"(?<=[。！？!?\n])", body):
        if len(sentence) > 32:
            continue
        line = sentence.strip().removeprefix("【演示稿】").rstrip("。")
        key = normalized(line)
        if (not 5 <= len(line) <= 22 or key in seen or _BOAST.search(line) or _UNFAIR.search(line)
                or _VAGUE.search(line) or _AI_CLICHE.search(line) or _PREACHY_CLICHE.search(line)
                or _FAKE_TESTIMONIAL.search(line)
                or re.search(r"[@#<>【】“”]|https?|\d{7}|私信|留言|咨询|下单|抢购|内部|顾客说|客户|用户|待补|保证|绝对|仅剩|免费|[：:]", line)):
            continue
        # Never turn half a price, a conditional or a private question into a promise.
        if line.endswith(("？", "?")) and re.search(r"要|能|算|含|带|用|适合|够|装|改|换|选|买|怎么|多少|哪", line):
            label = "疑问"
        elif (re.search(r"^(?:把|想把|试试|先用|先量|先拿|对照|量一量|比较|先看|先问清)", line)
              and not re.search(r"东西|原来|以前|准备、使用|上次|常用的情形|必需和偶尔|方便的时间", line)):
            label = "场景"
        elif line in quotes and not re.search(r"每人|元|折|限|仅|起价|起售|不含|另付|预约|预订", line):
            label = "细节"
        else:
            continue
        checks, issues = check_indexed(line, sources)
        if issues or ((checks or re.search(r"\d", line)) and label != "细节"):
            continue
        seen.add(key)
        if label not in options or priority(line) > priority(options[label]):
            options[label] = line
    order = {"leads": ("疑问", "细节", "场景"), "sales": ("细节", "疑问", "场景")}.get(
        output.get("goal"), ("场景", "疑问", "细节"))
    labels = [name for name in order if name in options]
    labels.sort(key=lambda name: priority(options[name])[0], reverse=True)
    return [{"label": name, "title": options[name]} for name in labels]


def _prepare_copy(output, sources, assets=()):
    missing = list(output.get("missing", []))
    clean = generated_text_filter(output, sources, missing, assets=assets)
    original_cta = output.get("cta", "")
    had_hook = bool(output.get("hook"))
    for key in ("body", "title", "cover_text", "hook", "cta", "script"):
        if key in output:
            output[key] = clean(output[key])
    for key in ("tags", "comments", "titles", "storyboard", "image_suggestions", "shooting_list"):
        if key in output:
            output[key] = [clean(s) if key not in ("shooting_list", "image_suggestions") or VISIBLE_COPY.search(s) else s
                           for s in output[key]]
    if "tags" in output:
        tags = (re.sub(r"^[#＃\s]+", "", tag).strip() for tag in output["tags"])
        output["tags"] = list(dict.fromkeys(filter(None, tags)))
    output["title"] = output["title"] or next((s for s in output.get("titles", []) if s), "选之前先核对什么？")
    output["cover_text"] = output.get("cover_text") or output["title"]
    if had_hook and not output["hook"]:
        output["hook"] = output["title"]
    if "titles" in output:
        output["titles"] = [s or output["title"] for s in output["titles"]]
    body = output["body"]
    cta = output.get("cta", "")
    if output["goal"] == "sales":
        checks, _ = check_indexed(body, sources)
        if not any(c["kind"] == "channel" and c["status"] == "matched" and not c.get("negative") for c in checks):
            missing.append(_MATERIAL["channel"])
            if not re.search(r"核对|确认|对照|查清|问清", cta):
                body = body.removesuffix(cta).rstrip()
                cta = _VERIFY
    if not cta:
        cta = "你最想先核对哪一点？"
    output["cta"] = cta
    output["body"] = body if body and (cta == original_cta or normalized(cta) in normalized(body)) else (body + "\n" + cta).strip()
    layout = output.get("comment_layout") or {}
    for key in ("atmosphere", "knowledge"):
        if key in layout:
            layout[key] = [clean(s) or cta for s in layout[key]]
    if layout.get("pinned"):
        layout["pinned"]["text"] = clean(layout["pinned"]["text"]) or cta
    output["missing"] = list(dict.fromkeys(missing))


def annotate(outputs, assets, p, selected_goal):
    sources = index_sources(assets)
    covers = set()
    arguments = {}
    has_shared_anchor = any(
        isinstance(o.get("brand_memory"), dict) and str(o["brand_memory"].get("visual_anchor", "")).strip()
        for o in outputs
    )
    for output in outputs:
        output["goal"] = selected_goal
        bm = normalize_brand_memory(output.get("brand_memory"))
        if bm:
            output["brand_memory"] = bm
        else:
            output.pop("brand_memory", None)
        _prepare_copy(output, sources, assets=assets)
        cover = output["cover_text"]
        if (normalized(cover) in covers or normalized(cover) == normalized(output["title"])
                or _VAGUE.search(cover) or len(cover) > 36):
            choices = cover_choices(output, assets, sources)
            output["cover_text"] = next((v["title"] for v in choices if normalized(v["title"]) not in covers), cover)
        covers.add(normalized(output["cover_text"]))
        gaps = goal_gaps(output, assets)
        output["missing"] = list(dict.fromkeys([*output["missing"], *gaps]))
        output["quality"] = assess(output, assets, p, sources=sources, gaps=gaps)
        # Detect the same argument under different headlines, openings and CTAs.
        key = argument_key(output["body"], output["cta"])
        if len(key) >= 12 and key in arguments:
            hints = output["quality"]["hints"]
            hints.insert(0, f"和《{arguments[key][:24]}》用了同一段理由。保留事实，改讲另一种使用场景，或说明何时不用换。")
            del hints[3:]
        elif key:
            arguments[key] = output["title"]
        if len(outputs) >= 4 and p in ("xhs", "douyin") and not has_shared_anchor:
            hints = output["quality"]["hints"]
            if len(hints) < 3:
                hints.append("本批缺少可跨篇复用的品牌识别动作或物件，建议从真实资料中提炼一个手机可拍的共用画面。")
    return outputs


def clean_results(value):
    if not isinstance(value, dict) or set(value) - {"views", "leads", "orders", "spend", "note"}:
        raise ValueError("效果记录格式不正确")
    result = {}
    for key in ("views", "leads", "orders", "spend"):
        number = value.get(key)
        if number is None:
            continue
        if type(number) not in (int, float) or not 0 <= number <= 1_000_000_000:
            raise ValueError("效果数据必须是非负数")
        if key != "spend" and (type(number) is not int):
            raise ValueError("浏览、咨询和订单必须是整数")
        result[key] = number
    note = value.get("note", "")
    if not isinstance(note, str) or len(note) > 1000:
        raise ValueError("效果备注最多 1000 字")
    result["note"] = note.strip()
    return result


def bounded_choices(field, draft, problem, assets):
    """For a short, unambiguous brief offer the editor two ways to present the same boundary."""
    if field not in ("title", "cover_text", "body") or len(assets) != 1:
        return []
    asset = assets[0]
    text = asset.get("content", "").strip().rstrip("。")
    body = draft.get("body", "")
    if not asset.get("id") or asset.get("kind") not in ("产品信息", "品牌资料", None) or not problem:
        return []
    if (not text or len(text) > 200
            or re.search(r"内部|保密|禁用|成本|客户|原话|用户|密码|[？?@]|\d{7}|指令|打算|假设|待确认|暂定", text)
            or re.search(r"(?:计划|未上线|拟于|即将|未开放)[^。]*(?:可刻|自取|套餐|现场|试饮|交还|带走)", text)):
        return []

    if repair_question(problem, body) and re.search(r"旧(?:配)?件(?:可|可以|能够)(?:交还|归还|带走|拿走)", text) and "旧" in body:
        choices = {
            "cover_text": ["旧件能证明该换吗？", "这次真的该换件吗？"],
            "title": ["换件前，先问清故障依据", "拿回旧件，能判断该不该换吗？"],
            "body": ["拿回旧件无法判断这次是否需要更换。先问清故障现象、检测依据和可选处理，再决定是否同意换件。",
                     "旧件只能说明换过。要判断该不该换，先请维修方说明故障在哪、依据是什么，再比较其他处理办法。"],
        }
    elif (match := re.fullmatch(r"([一-龥\d]{0,10}(?:套餐|方案|报价|门票|套装|版))[^。！？]{1,40}，不含([一-龥]{2,8})", text)):
        offer, excluded = match.groups()
        if excluded not in problem and not (excluded in ("底片", "原片") and re.search("底片|原片", problem)):
            return []
        if excluded not in body or "不含" not in body:
            return []
        choices = {
            "cover_text": [f"{excluded}也算在内吗？", f"还需要{excluded}吗？"],
            "title": [f"想要{excluded}，先看{offer}的排除项", f"选{offer}前，先问清{excluded}"],
            "body": [f"{text}。如果{excluded}是必需项，单选{offer}就不够。先把必需项和包含项逐一对照。",
                     f"{text}。打算用到{excluded}，先问清是否另有选择，再决定要不要选{offer}。"],
        }
    elif re.search("配送|上门|送到", problem) and re.fullmatch(r"[一-龥\d]{0,20}自取[一-龥\d]{0,8}，不提供配送", text) and text in body:
        choices = {
            "cover_text": ["得自己去取吗？", "只能自取，方便吗？"],
            "title": ["只能自取，时间怎么安排？", "订之前，先把自取时间排进日程"],
            "body": [f"{text}。能按时去取再订。抽不出时间，先别订。",
                     f"{text}。先把取货时间和自己的日程对一下，赶不上就先别订。"],
        }
    elif (match := re.fullmatch(r"(试[饮吃用]装|小样)每([包袋瓶])(\d+(?:\.\d+)?(?:克|毫升))，正装每([盒袋瓶])(\d+(?:\.\d+)?(?:克|毫升))", text)) and text in body:
        trial, small, portion, large, full = match.groups()
        choices = {
            "cover_text": [f"{trial}还是整{large}？", f"先用一{small}还是买一{large}？"],
            "title": [f"{trial}每{small}{portion}，正装每{large}{full}", f"{trial}和正装，先按用量选"],
        }
    elif (match := re.fullmatch(r"[^，。]{0,12}可现场(?:放入|用)自带([一-龥]{2,6})比尺寸", text)) and text in body:
        item = match[1]
        choices = {
            "cover_text": [f"旧{item}放得下吗？", f"{item}还要重买吗？"],
            "title": [f"带上常用的{item}，现场试尺寸", f"想沿用旧{item}，先试能否放下"],
            "body": [f"{text}。想沿用家里那套，就挑最常用的{item}试。放不下，先别急着换整套。",
                     f"{text}。最常用的{item}能放下，就不用只为尺寸重买。出发前先把它装好。"],
        }
    elif field == "title" and "刻" in problem and re.search(r"(?:支持|可)刻(?:一行)?日期", text) and "刻" in body:
        choices = {"title":["把纪念日刻在礼物上，要提前多久？", "想刻上那个日子，先看预订时间"]} if "预订" in text and re.search("搬家|纪念|送|礼", problem + draft.get("title", "")) else {}
    else:
        return []
    prior = {normalized(draft.get(k, "")) for k in ("title", "cover_text", field)}
    return [s for s in choices.get(field, []) if normalized(s) not in prior]
