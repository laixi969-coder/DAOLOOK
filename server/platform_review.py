"""Local, per-draft editorial checks. Compare what is shown with what was promised."""
import re

from . import ad_ideas

VERSION = 2
QUESTION = r"[?？]|怎么|为什么|哪[种个里]|多少|能不能|要不要|\b(why|how|where|which|what)\b"
MOTION = r"撤|抽离|推|按|抽|转|折|指向|滑|移|拦|挡|碰|抬|拿|捏|拉|敲|收|停|夹|落|提|开|切|盖|拨|弹|倒|放|贴|扫|靠|掀|翻|挪|分|合|换|露|变|slide|press|move|lift|turn|open|close|reveal"
CHANGE = r"取代|替代|代替|占.{0,8}位置|换到|变成|变为|拼成|重合|转成|倒转|对齐|对准|移到|合成|替换|换成|接替|翻转|展开|转向|折返|翻开|露出|显出|弹出|打勾|✓|transform|align|match cut"
TURN = r"揭晓|推翻|折返|截住|拦住|横挡|却|竟|接住|回到|原来|转成|代替|instead|turns out"
FEINT = r"拦|挡|停|抬起|拉住|推开|推走|分开|捏|夹住|卡住|悬|收住|空位|绕|空白|半合|伸向|要把|以为|像[是要]|wait|stop|pause"
PLAY = r"暂停[在到]|按停|猜一|找出|数一|选一|试着|^\W*(?:(?:please|try to|now)\s+)?(?:pause|freeze|guess|pick|choose|spot|count|find|match|catch|tap|can you)\b"
CONTRAST = r"前后|对照|对比|比较|区别|一边.{1,15}一边|原来.{1,24}现在|先.{1,24}再|换成|一个.{1,14}另一个|不是.{1,20}是|→|\b(before|after|instead|both|different|versus|vs)\b"
STAMP = re.compile(r"(\d+(?:\.\d+)?)\s*[–—~至-]\s*\d+(?:\.\d+)?\s*(?:秒|s\b)", re.I)


def _has(pattern, text):
    return bool(re.search(pattern, text, re.I))


def _copy(text):
    # Generic engagement instructions must not earn points via matching or repetition.
    return re.sub(r"收藏|留好|转发|分享|点赞|\b(?:save|share|send|repost)(?:\s+this)?(?:\s+with|\s+to)?\b", "", text, flags=re.I).strip()


def _echo(first, last):
    def terms(text):
        return set(re.findall(r"(?=([\u4e00-\u9fff]{2}|\b[a-z]{3,}\b))", text.lower())) - {
            "特写", "近景", "远景", "中景", "字幕", "画面", "镜头", "旁白", "口播", "左手", "右手",
            "手指", "食指", "指尖", "停在", "画外", "同一", "同时", "保持", "桌面", "出现", "下方",
            "上方", "with", "this", "that", "the", "and", "for", "you", "are", "your", "one", "can"}
    return bool(terms(first) & terms(last))


# A comparison needs both endpoints. Pairing them also handles a continuous take.
OPPOSITES = (
    (r"宽|wide[r]?\b", r"窄|narrow(er)?\b"),
    (r"前后|左右|横向|horizontal", r"上下|纵向|vertical"),
    (r"低于|降到|落到|往下|下移|下滑", r"升到|升起|高于|上移|往上"),
    (r"越过|超出|露在外|两侧|外侧", r"以内|收进|内侧|之间"),
    (r"合拢|收紧|折起|收拢|合上", r"展开|放开|摊开|摊平|松开|打开"),
    (r"空框|空白|空位|空心|空着|○|☐", r"填满|实心|打勾|✓|☑|占满"),
)


def _contrast(text):
    return any(_has(a, text) and _has(b, text) for a,b in OPPOSITES)


def _shot_action(scene):
    """A trailing shot length is optional and must not displace the action column."""
    parts = [part.strip() for part in re.split("[｜|]", scene)]
    if len(parts) >= 4 and STAMP.search(" ".join(parts[:3])):
        return parts[3]
    return scene


def _timeline(output, target):
    """A continuous take can contain several beats. Don't count production notes as dialogue."""
    if target == "xhs":
        return output.get("image_suggestions", []), []
    if target == "douyin":
        return output.get("storyboard", []), []
    actions, captions = [], []
    for shot in output["shots"]:
        action = shot["action"]
        times = list(STAMP.finditer(action))
        if len(times) > 1:
            marks = [0, *(m.start() for m in times[1:]), len(action)]
            actions.extend(action[a:b] for a, b in zip(marks, marks[1:]))
        else:
            actions.append(action)
        captions.extend(line.strip() for line in (shot["screen_text"] + "\n" + shot["line"]).splitlines() if line.strip())
    if len(actions) == 1:
        actions = [s for s in re.split(r"[。；;]\s*", actions[0]) if s]
    return actions, captions


def _assess(output, target, goal):
    plan = output.get("ad_idea") or {}
    default, _ = ad_ideas.platform_rule(target)
    focus = plan.get("focus") or default
    cover = _copy(output.get("cover_text") or output["title"])
    body = _copy(output["body"])
    intro = re.split(r"[。！？!?\n]", body, 1)[0]
    scenes, words = _timeline(output, target)
    words = [text for line in words if (text := _copy(line))]
    first = scenes[0] if scenes else ""
    last = scenes[-1] if len(scenes) > 1 else ""
    rest = "\n".join(scenes[1:])
    visual = "\n".join(scenes)
    overlay = "\n".join(words)
    public = "\n".join((output["title"], cover, body, overlay, output.get("cta", "")))
    anchor = plan.get("anchor")
    moving = _has(MOTION, first)
    callback = _echo(first, last)
    change = _has(CHANGE, visual)
    clue = bool(anchor and anchor in first)
    lead = words[0] if words else ""
    question = _has(QUESTION, cover if target == "xhs" else lead or first or cover)
    task = _has(PLAY, lead) and moving and bool(rest or change)
    echo = bool(lead and _echo(lead, "\n".join(words[1:])))
    turn = plan.get("turn_shot") or next((i for i,s in enumerate(scenes[1:4],2) if _has(TURN, s)), None)
    reveal = scenes[turn-1] if turn and 1 < turn <= min(4, len(scenes)) else ""
    # Pair checks are stronger than isolated words. Cap each channel to keep mixed batches comparable.
    groups = {"platform": [], "focus": [], "goal": []}

    def add(channel, condition, points, reason):
        if condition:
            groups[channel].append((points, reason))

    example = first
    opposed = _contrast(visual + "\n" + overlay)
    if target == "xhs":
        example = output["body"].strip().split("。", 1)[0]
        reply = question and intro != cover.rstrip("?？") and not _has(QUESTION, body[:len(intro)+1])
        direct = reply and _has(r"^(?:不用|不必|没必要|不需要|别急|先别|可以|不能|不会|能[，。]|只要|要看|不一定|不[，。])", intro)
        explanation = reply and _has(r"因为|取决于|只要|就能|关键在", intro)
        add("platform", explanation and (_contrast(body) or _has(r"[＞<>＜≤≥≠=]|比.{1,10}更",body)), 3, "回答有条件，正文给出可核对的比较")
        add("platform", direct, 3, "第一句直接回答封面疑问")
        add("platform", reply and _echo(cover, intro), 2, "首句接住封面里的具体问题")
        add("platform", reply and _has(r"还要|非得|得.{1,8}吗|能不能|来得及|怕|又要|担心|总是|一半|要不要",cover), 2, "从读者顾虑切入")
        add("platform", first and last and _has(r"对照|对比|两[步行种]|前后|检查|示范|步骤|一图|口诀|①|第一次",body), 2, "给出可参照的做法和配图")
        add("platform", _has(r"[「“].{2,24}[」”].{0,24}[「“]",body.replace("\n","")) and _has(CONTRAST,body), 2, "两句原话呈现前后差别")
    elif target == "douyin":
        example = reveal or first
        timed = STAMP.search(reveal)
        early = float(timed[1]) <= 8 if timed else turn == 2
        action = _shot_action(reveal)
        physical = bool(action and _has(MOTION, action))
        add("platform", moving and _has(r"声|响|碰|敲|擦|弹|啪|咔", first), 1, "首镜有动作与声音")
        add("platform", physical, 2, f"第{turn}镜用动作揭晓")
        add("platform", physical and early, 1, "转折靠近开场")
        repeated = _echo(_shot_action(first), action) and _echo(action, _shot_action(last))
        add("platform", physical and repeated and _has(CHANGE,action), 2, "开场对象在转折处发生变化，结尾再次出现")
        add("platform", physical and _has(CHANGE, action) and _has(r"露|藏|叠|挡|停|悬|留|旁|收|压|夹|像", first), 3, "先留线索，再用可见变化改写画面")
        add("platform", physical and (_echo(first, action) or callback), 1, "揭晓或结尾重现开场细节")
        add("platform", physical and anchor and anchor in action, 2, "揭晓动作直接用到产品细节")
    elif target == "tiktok":
        moment = first[:90]
        timing = STAMP.search(moment)
        instant = (timing and float(timing[1]) == 0) or _has(r"首秒|第一秒|first second", moment)
        add("platform", instant and (moving or _has(r"盯住|看准|watch|look",moment)), 2, "开场立即有实物动作")
        add("platform", task and (echo or _has(r"对准|停在|划过|经过|选中|折返|回到|猜中|对齐|正好|抓住", visual)), 4, "观众能参与并核对结果")
        add("platform", instant and moving and opposed and _has(r"越过|高于|低于|超出|呈.{0,3}形|凸出|遮住|挡住|对比", moment), 2, "首秒有形状或位置差异，后续有对照")
        add("platform", clue or _has(r"对齐|间距|贴齐|比划|并排|伸向|对准|量出",moment), 2, "首镜有可观察的产品细节或对照")
        add("platform", question and echo, 2, "后续画面字回应开场设问")
        add("platform", lead and len(lead.split()) <= 6 and moving, 1, "开场短句配动作")
    elif target == "instagram":
        example = last or first
        guides = _has(r"参照|对照线|标尺|辅助线|延伸|边界|基准|刻线|标线|框线|分割线|轮廓线", first)
        add("platform", guides and opposed and _has(MOTION, rest), 3, "固定视觉参照，动作前后有可比差异")
        add("platform", opposed and _has(CONTRAST,overlay+"\n"+body) and _has(MOTION, rest), 2, "文字对照能在画面变化中核实")
        add("platform", task and _has(r"停|静|留|对准|定格|保持|落在|hold|freeze", visual), 3, "画面留出观众参与的停点")
        add("platform", _has(r"[○□☐◯]|空框|空圈|空圆", visual+overlay) and _has(r"勾|填满|实心|✓|☑",visual+overlay), 3, "图形随动作由空变实")
        add("platform", _has(r"同步|同时|瞬间|贴齐|并排|对齐|重叠|同框|对准|切换|对称",visual) and change, 2, "构图关系随动作变化")
        add("platform", _has(r"静止|静置|定格|停在|留.{0,6}秒|最后.{0,6}秒|freeze|hold", last), 1, "结尾有停留")
        add("platform", echo and _has(CONTRAST, overlay), 2, "同一元素跨画面呈现差别")
    else:  # YouTube Shorts
        example = last or first
        ask = _has(QUESTION, "\n".join(words[:2]))
        # A recurring gesture can carry the answer even if the words have changed.
        gesture = any(_has(pat,first) and _has(pat,rest) for pat in
                      (r"捏", r"按", r"敲", r"转动", r"拍打", r"下压", r"划过", r"抬起"))
        add("platform", ask and gesture and _has(r"掠过|改为|换成|转向|另一|略过|替|原来|绕过|却|instead",visual), 3, "同一动作出现两次，中间有转向或替换")
        add("platform", ask and (echo or _echo("\n".join(words[:2]), "\n".join(words[2:]))), 3, "开头设问，后面再次提到关键对象")
        add("platform", callback and _has(MOTION, last), 2, "同一细节在结尾再次动作")
        add("platform", ask and _has(r"same|different|only|just|instead|actually|both|→|原来|只有|其实|同一", "\n".join(words[1:])), 2, "后面的回答改变开头预期")
        add("platform", clue or _has(FEINT,first), 1, "开头提供物件或误判线索")
        add("platform", _has(QUESTION, output["title"]) and moving, 1, "标题保留悬念，首镜有动作")

    if focus == "follow":
        series = _has(r"下次|每周|持续|下一期|系列|next time|next episode|weekly|series", public)
        value = _has(r"步骤|方法|要点|先.{1,24}再|①|how to|steps?", public)
        add("focus", series, 2, "交代后续主题")
        add("focus", value, 2, "本篇给出具体方法")
        add("focus", value and series, 2, "当篇有收获，后续有看点")
    elif focus == "idea":
        add("focus", change, 2, "出现可拍的视觉变化")
        add("focus", change and (callback or clue or task), 2, "开头细节或观众动作参与变化")
    elif focus == "twist":
        add("focus", question or _has(FEINT,first), 1, "开场设疑")
        add("focus", bool(reveal) or (callback and bool(output.get("clue"))), 2, "后续镜头有转折或伏笔呼应")
    else:
        add("focus", question or task, 2, "开场给出疑问或观察任务")
        add("focus", _has(r"猜|看准|盯住|watch|look",lead or first) and moving, 1, "有可跟随的观察提示")

    if goal == "reach":
        # No credit for asking readers to save, share or follow the post.
        add("goal", _has(CONTRAST, body + "\n" + overlay), 1, "提供可复述的对照")
        add("goal", task or (change and callback) or _has(r"①|步骤|口诀",body), 1, "有参与、回看或复用的线索")
    elif goal == "leads":
        add("goal", _has(r"咨询|留言|评论|告诉|询问|说说|问我|私信|\b(ask|tell us|comment|dm)\b",public), 2, "邀请读者回应")
        add("goal", _has(r"你.{0,24}(?:哪|多少|什么|怎么|[?？])|\b(you|your)\b.{0,40}\?",public), 3, "询问读者实际选择")
    elif goal == "sales":
        add("goal", _has(r"预约|到店|下单|购买|选购|试用|\b(book|order|visit|buy|shop|reserve)\b",public), 3, "给出购买或体验路径")
        add("goal", _has(r"适合|不建议|条件|价格|\d+\s*元|预算|\b(price|budget|fits?|ideal for)\b",public), 2, "有适用条件或价格")

    marks = {group: sum(points for points,_ in checks) for group,checks in groups.items()}
    marks["platform"] = min(9,marks["platform"])
    if focus != default:
        marks["platform"] = min(3,marks["platform"])
        marks["focus"] *= 2
    reasons = [label for _, label in sorted(sum(groups.values(), []), key=lambda pair:-pair[0])[:3]]
    reason = "，".join(reasons) or "按待核对项数和出稿顺序排列"
    if example:
        reason += "。例「" + " ".join(example.split())[:48] + ("…" if len(example) > 48 else "") + "」"
    return sum(marks.values()), {"platform":target, "goal":goal, "focus":focus, "source":"rules",
                               "version":VERSION, "marks":marks, "reason":reason}


def rank(outputs, platform, goal, *, demo=False):
    """Skip blocked drafts. Keep each batch and its recommendation in the same write."""
    for output in outputs:
        output.pop("platform_review", None)
    if demo or any(o.get("demo") for o in outputs):
        return outputs
    candidates, blocked = [], []
    for output in outputs:
        quality = output.get("quality") or {}
        if quality.get("blockers"):
            blocked.append(output)
            continue
        target = output["target_platform"] if platform == "overseas" else platform
        score, review = _assess(output, target, goal)
        output["platform_review"] = review
        candidates.append(((-score, len(quality.get("issues", []))), output))
    candidates.sort(key=lambda pair: pair[0])
    for position, (_, output) in enumerate(candidates, 1):
        output["platform_review"]["rank"] = position
    if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
        candidates[0][1]["platform_review"]["reason"] += "。同分且待核对项一样多，按出稿顺序优先"
    return [output for _, output in candidates] + blocked
