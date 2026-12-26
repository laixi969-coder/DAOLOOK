"""Conservative checks for concrete commercial claims in domestic public copy."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
import os
import re
import unicodedata
from zoneinfo import ZoneInfo

LABELS = {"capacity": "名额", "price": "价格", "spec": "规格", "reading": "操作读数", "promotion": "优惠", "validity": "有效期",
          "channel": "购买入口", "policy": "服务政策", "urgency": "限时或库存", "results": "经营数据", "fulfillment": "履约承诺"}
NUM = r"(?:\d{1,3}(?:,\d{3}){1,2}|\d{1,9})(?:\.\d{1,4})?"
DAYS = r"[一二两三四五六七八九十百零\d]{1,6}\s*[天日]"
SERVICE = r"(?:试用(?!装)(?:期)?|退换货|退货|换货)"
RULES = {
    "policy": re.compile(rf"(?:(?:免费|无理由)\s*)?{DAYS}\s*(?:内\s*)?(?:免费|无理由)?{SERVICE}|"
                         rf"(?:免费|无理由)?{SERVICE}\s*(?:[为:：]\s*)?{DAYS}|(?:免费|无理由){SERVICE}|试用(?!装)"),
    "urgency": re.compile(r"(?:库存|名额|席位)?(?:只剩|仅剩|还剩|剩余|最后|限量)\s*[一二两三四五六七八九十百零\d]+\s*(?:件|份|套|盒|单|席|位|个名额|个席位)|"
                          r"(?:还(?:有|可约)|尚有|余下|剩下?|可约|余位|剩余名额|剩余席位)\s*[:：]?\s*[一二两三四五六七八九十百零\d]+\s*(?:个?名额|个?席位|个?位置|个?空位|席|位)|"
                          r"(?:名额|席位)(?:只剩|仅剩|还剩)\s*[一二两三四五六七八九十百零\d]+\s*(?:个|位|人|席)?|库存(?:告急|紧张|有限)|数量有限|(?:名额|席位)(?:有限|不多|紧张)|仅限今[天日]|仅此一天|限时(?:抢购|秒杀|优惠)|今晚截止"),
    "fulfillment": re.compile(r"(?:预约|报名|下单|购买|续费)(?:即可|即|可|就能)(?:享|享受|获)[^，。！？；\n]{0,12}(?:优惠|折扣|赠品|福利)|"
                              r"(?:可(?:以)?|需(?:要)?|必须|请)(?:自备|自带|自行准备)[^，。！？；、?\n]{1,20}|"
                              r"(?:课程|服务|套餐)(?:内容|中)?(?:包括|包含|涵盖|会讲解|会教授)[^，。！？；\n]+|"
                              r"(?:就能|一定能|保证能)在.{1,12}(?:当天|那天)|"
                              r"(?:[一二两三四五六七八九十百零\d]+个?工作日)(?:内|后|即可|就能)?(?:送达|取件|交付|出片)|"
                              r"(?:店员|教练|老师|导师|专人)?(?:一对一|全程|专业)(?:陪同|教学|陪练|指导|答疑)|"
                              r"(?:器具|材料|设备|器材|工具|配送|安装)(?:全部|均)?免费|免费(?:提供|使用)(?:器具|材料|设备|器材|工具)|"
                              r"(?:提供|支持|可以|可|能)?(?:免费)?(?:送货上门|送上门|配送到家|送到家|送花上门|配送)|能送花|"
                              r"(?:原片|底片)(?:包含在|含在|全部交付|全送|可带走)|"
                              r"(?:包含|含|提供|带走|赠送|另购|额外购买|加购)(?:全部)?(?:底片|原片)|"
                              r"(?:适合|适用于|推荐给)(?:老人|老年人|长辈|体力较弱者|孕妇|婴幼儿|行动不便者)|"
                              r"(?:带)?(?:老人|长辈|孕妇|婴幼儿)(?:去|参加|使用)?(?:是可行的|也能放心|没问题)|"
                              r"提前[一二两三四五六七八九十\d]+个?(?:工作日|天|周)(?:预订|预约|下单)|"
                              r"(?:维修前|售前|免费)?(?:检测|检验|鉴定)报告(?:服务)?(?:现已|已经|已)(?:上线|开放|推出)|"
                              r"(?:现已|已经|已)(?:上线|开放|推出)(?:维修前|售前|免费)?(?:检测|检验|鉴定)报告(?:服务)?|"
                              r"(?:(?:保证|确保|承诺|一定)(?:及时|准时|如期|按时|免费)?|"
                              r"(?:当[天日]|[今次明后][天日]|(?:周|星期)[一二三四五六日天]|\d+小时内)(?:就|一定|保证)?(?:可|能|可以|可来|能来)?)"
                              r"(?:送达|发货|交付|到货|取件|取货|取走|出片|拿到?|取)|先到先得|"
                              r"(?:系统)?自动(?:分配名额|预约成功|退款|确认预约)|(?:我|我们)(?:会|将|可以)?(?:帮|为)(?:您|你)(?:计算|安排|预留|办理|判断)|(?:提供|出具)(?:免费|维修前|售前)?(?:检测|检验|鉴定)报告"),
    "results": re.compile(rf"(?:累计|已|本月|月|年|总)?(?:售出|售卖|售罄|卖出|销量|成交)[:为达超约 ]*{NUM}[万千亿]?[件份套单盒台杯人]?|"
                          rf"(?:好评|回购|复购|满意|转化|成交)率[:为达超约 ]*{NUM}%|(?:已有|累计){NUM}[万千亿]?人(?:报名|购买|选择|下单|使用)"),
    "capacity": re.compile(r"(?:每[场期班])?(?:只收|限收|限招|限额|名额(?:仅剩|只剩|为)?|招收|仅限|上限|最多|限)\s*[:：]?\s*(\d{1,6})\s*(?:人|名|位|席|个名额|个席位)(?!团|拼|成团)|(?<![\d.])(\d{1,6})\s*(?:人小班|席小班|个名额|个席位|人满班)"),
    "promotion": re.compile(rf"满\s*({NUM})\s*元?\s*(?:立|可)?减\s*({NUM})\s*元?|({NUM})\s*折|买\s*([一二三四五六七八九十\d]+)\s*送\s*([一二三四五六七八九十\d]+)|(?:立减|直降|优惠券|优惠)\s*({NUM})\s*元|(?:可省|省下|省)\s*({NUM})\s*元"),
    "price": re.compile(rf"(?:¥|RMB\s*)\s*({NUM})(?:\s*元)?|(?<![\d.])({NUM})\s*(?:元|块钱)|(?:售价|现价|到手价|原价|会员价|券后价|定价)\s*[:：]?\s*({NUM})(?![\d.])", re.I),
    "spec": re.compile(rf"(?<![\d.])({NUM})\s*(毫升|千克|公斤|毫克|克|升|ml|kg|mg|g|l|包|瓶|袋|片|粒|盒|支)(?![a-z])|(?:含有?|添加|无|零|0)\s*(酒精|蔗糖|糖|香精|色素|防腐剂|乳糖|咖啡因|麸质|牛奶|花生)", re.I),
    "validity": re.compile(r"(?:(\d{4})\s*[-/.年]\s*)?(\d{1,2})\s*[-/.月]\s*(\d{1,2})(?:日|号)?|(?:有效期|保质期)\s*[:：为]?\s*(\d+)\s*(天|日|个月|月|年)"),
    "channel": re.compile(r"https?://[^\s，。；！？、<>（）()「」【】]+|淘宝|天猫|京东|拼多多|微信小程序|小程序|官网|小黄车|购物车|抖音小店|小红书店铺|门店|到店|微信|私信|主页链接|商品链接|团购链接|小店|店铺|扫码|二维码|柜台|电话|微店|留言", re.I),
}
EXCLUDED_ASSET_KINDS = {"图片", "禁用词"}
UNCONFIRMED = re.compile(r"拟(?:于|在|推|上|提供|定|免费)|计划(?:在|于|推|上|提|试|价|中)|打算|建议(?:推出|提供|新增|上线)|未开放|示意|假设|推测|"
                         r"待(?:核实|确认|上线|审批)|尚未|未(?:上线|生效|实施)|竞品|参考笔记|是否|能否|[吗么][」”]?$|[客用]户询问|顾客问")
NO_ROUTE = re.compile(r"(?:立即|马上|赶紧|直接|现在就|点击|快来)(?:购买|下单|抢购)|(?:点击?|打开|通过|戳)(?:下方|上方|主页|下边|这个)?链接|链接(?:购买|下单)")
EXCEPTION = r"[^，,。！？、；;!?\n\r]{1,32}(?:除外|不适用|不参与(?:此优惠|活动)?)"
STRONG = re.compile(rf"[。！？；;\r\n]+(?![。！？；;\r\n]|[ \t]*(?:仅限|仅适用于|截止|截至|有效至|{EXCEPTION}|(?:该|本次|此)?(?:活动|优惠)(?:有效|截止|截至|仅限|仅适用于)))")
SOFT = re.compile(r"[，、]+|,(?!\d{3}(?!\d))|(?:和|与|而)(?=(?:[A-Za-z]款|[大中小][份杯号]|试[饮吃用]装|体验装|正装|非?会员|原价|现价|券后|到店价))")
CHANNEL_ACTION = re.compile(r"(?:下单|购买|付款)(?!前)|买到|订购|拍下|预约|预订|预定|订货|团购|选购|入口|销售渠道|仅限|仅售|发售|有售|有卖|上架|点击.{0,5}链接")
PERIOD = re.compile(r"有效|保质|到期|截止|截至|起至|限时|活动|促销|优惠|券|结束|至")
NEGATIVE = re.compile(r"(?:不支持|不接受|不提供|不能在?|不可在?|无需|无法|没有|不在|不含|不|不是|并非|不走|未|禁止|严禁|不得|请勿|不要)(?:宣称|宣传|标注|添加|写作|写成|写为|写)?\s*$")
EXPIRED = re.compile(r"已(?:过期|到期|结束|失效)|已下架")
PRIVATE = re.compile(r"内部(?:成本|价格?|资料|备忘|信息|核算|使用)|进货价|成本价|成本[：:为约 ]*[￥¥\d]|保密|不对外(?:公开|宣传|披露)|禁止对外|不得对外|仅供内部")
PRICE_TERMS = {
    "按人": re.compile(r"每(?:人|位)|人均|单人|/人|/位|元一(?:人|位)"),
    "订金": re.compile(r"订金|定金|预付款|预付金|订位费|押金"),
    "全款": re.compile(r"全款|全额(?:费用|支付)?|一次付清"),
    "尾款": re.compile(r"尾款|余款|补款"),
    "合计": re.compile(r"合计|总计|总共|合共|一共|总价|打包价"),
}
GROUP_PRICE = re.compile(r"(双|[一二两三四五六七八九十\d]+)人(?:同行|一起|套餐|合计|总计|总共|一共|共计|价|共|只要|仅需|(?=¥|\d+元))")
CONDITIONS = {
    "非会员": r"非会员|普通顾客", "会员": r"(?<!非)会员|VIP",
    "新客": r"新客|新用户|首单|新人", "老客": r"老客|老用户",
    "到店": r"到店|(?<![东南西北])门店|堂食", "线上": r"线上|网上|网购",
    "原价": r"原价|划线价|标价", "券后": r"券后|用券|领券|折后券",
    "周末": r"周末|双休日", "工作日": r"工作日", "首月": r"首月|第一个月",
    "起价": rf"{NUM}\s*(?:元|块)起|起售价|起步价",
    "估算": rf"(?:约|大概|大约){NUM}(?:元|块)|{NUM}(?:元|块)左右|参考价",
    "每包": r"每包|一包|/包", "每盒": r"每盒|一盒|/盒", "每瓶": r"每瓶|一瓶|/瓶",
}
CONDITIONS = {k: re.compile(v, re.I) for k, v in CONDITIONS.items()}
WAIVED_PREFIX = re.compile(r"(?:不限于?|不要求|不需要|不必|无需|无须|不用|无论是否|不)(?:先|是|为|成为|注册|开通|办理|使用|到)?$")
WAIVED_SUFFIX = re.compile(r"(?:资格|身份)?(?:均)?不限")
CALENDAR_DATE = re.compile(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})")
VARIANT = re.compile(r"[a-z0-9]{1,24}款|[款型]号[a-z0-9]{1,24}|(?:商品|产品|套餐|型号|款式)[a-z0-9]{1,24}|[大中小][份杯号]|标准版|升级版|基础版|豪华版|家庭装|体验装|正装|试[用吃饮]装|小样", re.I)
CHANNEL_NAMES = {"门店": "到店", "小黄车": "购物车", "微信小程序": "小程序"}
UNITS = {"毫升": ("ml", 1), "升": ("ml", 1000), "l": ("ml", 1000),
         "克": ("g", 1), "千克": ("g", 1000), "公斤": ("g", 1000), "kg": ("g", 1000),
         "毫克": ("g", Decimal(".001")), "mg": ("g", Decimal(".001"))}
GENERIC_LABELS = {"只收", "限额", "限收", "招收", "限招", "名额", "产品", "产品信息", "品牌资料", "临时资料", "说明", "价目表", "本品", "商品", "单品", "套餐", "活动价", "价格为", "本款", "今日", "仅售", "单价", "低至", "最低", "合计", "总计", "总价", "一共"}
BARE_PRICE = re.compile(rf"[\u4e00-\u9fffA-Za-z]{{2,12}}(?:¥{NUM}|{NUM}(?:元|块钱))(?:一[杯份盒包])?")
LIMIT = re.compile(r"(?:仅限于?|仅适用于|只适用于)([^，,。！？、；;!?\n]*)")
GROUP_SIZE = re.compile(r"([一二两三四五六七八九十\d]+)人(?:团购|拼团|成团|团)")
CN_DIGITS = str.maketrans("一二两三四五六七八九", "1223456789")


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).lower()


def normalize_groups(text):
    def group_name(match):
        number = match[1].translate(CN_DIGITS)
        if number.count("十") == 1:
            tens, ones = number.split("十")
            number = (tens or "1") + (ones or "0")
        return number + "人团购"
    return GROUP_SIZE.sub(group_name, text)


def explicit_limits(text):
    """Keep unfamiliar restrictions verbatim. Known synonyms are checked as conditions."""
    limits = {normalize_groups(m[0]) for m in re.finditer(EXCEPTION, text)}
    for match in LIMIT.finditer(text):
        term = re.split(rf"(?:优惠价|售价|价格|现价|可享|享受|享有)|(?=¥|{NUM}元)", match[1], maxsplit=1)[0]
        remainder = term
        for regex in CONDITIONS.values():
            remainder = regex.sub("", remainder)
        remainder = re.sub(r"用户|顾客|客户|购买|使用|下单|适用|参与|专享|享用|及|和|与|的", "", remainder)
        if remainder:
            limits.add(normalize_groups(term))
    return limits


def mentions_limit(text, term):
    # “13人团购” must not supply evidence for a “3人团购” restriction.
    if term[0].isdigit():
        return re.search(r"(?<!\d)" + re.escape(term), text) is not None
    return term in text


def condition_labels(text):
    labels = set()
    for name, pattern in CONDITIONS.items():
        for match in pattern.finditer(text):
            waived = WAIVED_PREFIX.search(text[max(0,match.start()-12):match.start()]) or WAIVED_SUFFIX.match(text[match.end():])
            labels.add("免除" + name if waived else name)
    return labels


def date_role(text, start, end):
    before = text[max(0,start-12):start]
    after = text[end:end+10]
    if re.search(r"(?:截至|截止(?:到|至|日期)?|有效至|到期日?|活动至|优惠至|[至到~～])[:：]?\s*$", before) or re.match(r"(?:日|号)?\s*(?:到期|截止|结束)", after):
        return "end"
    if re.search(r"(?:自|从|起始日期|开始日期|生效日)[:：]?\s*$", before) or re.match(r"(?:日|号)?\s*(?:开始|起|开售|生效|[至到~～])", after):
        return "start"
    return ""


@dataclass
class Claim:
    kind: str
    key: object
    literal: str
    sentence: str
    conditions: set
    subjects: set
    associated: set
    limits: set
    negative: bool
    asset_id: str = ""
    question: bool = False


def value_key(kind, match):
    groups = tuple(v.replace(",", "") if v else v for v in match.groups())
    if kind == "policy":
        days = re.search(DAYS, match[0])
        length = compact(days[0])[:-1].translate(CN_DIGITS) if days else ""
        return re.search(SERVICE, match[0])[0].removesuffix("期"), length, "免费" in match[0], "无理由" in match[0]
    if kind in ("urgency", "results", "fulfillment"):
        value = compact(match[0])
        if kind == "fulfillment":
            if re.search("配送|送花|送到家|送货上门|送上门", value):
                return "免费配送" if "免费" in value else "配送"
            if re.search("原片|底片", value):
                if "购" in value:
                    return "加购底片"
                return "交付底片"
            return re.sub("^可以(?=自带|自备|自行准备)", "可", value)
        return value
    if kind == "capacity":
        return int(groups[0] or groups[1])
    if kind == "price":
        return Decimal(next(value for value in groups if value))
    if kind == "spec":
        if groups[2]:
            return "ingredient", groups[2]
        unit = groups[1].lower()
        unit, scale = UNITS.get(unit, (unit, 1))
        return unit, Decimal(groups[0]) * scale
    if kind == "promotion":
        return tuple(Decimal(g) if g and g.replace(".", "").isdigit() else g for g in groups)
    if kind == "validity":
        year, month, day, length, unit = groups
        if length:
            return int(length), {"日": "天", "个月": "月"}.get(unit, unit)
        try:
            date(int(year or 2000), int(month), int(day))
        except ValueError:
            return None
        return (int(year) if year else None, int(month), int(day), date_role(match.string, *match.span()))
    channel = CHANNEL_NAMES.get(match[0], match[0])
    # An appointment/contact route does not prove this channel accepts orders.
    return channel, "预约" if "预约" in match.string else "预订" if re.search("预订|预定", match.string) else "购买"


STEP = re.compile(r"第([一二两三四五六七八九十\d]+)[次轮步段]")


def is_reading(prefix, suffix):
    """An instrument reading or cumulative target is neither a pack size nor an increment."""
    before, after = compact(prefix), compact(suffix)
    if (re.search(r"净含量|净重|规格|容量|每[包盒瓶袋]|售价|[+=减]|新增|再加|多加", before)
            or re.match(r"装|/|每[包盒瓶袋]", after)):
        return False
    if before.endswith("看到"):
        return bool(re.match(r"(?:就|再)?(?:停|收手|收壶)", after) or STEP.search(before) or "最后一" in before)
    return bool(re.search(r"(?:秤[上面]?(?:还|已|已经|正好)?(?:显示|停在|有|写着|到)|"
                          r"(?:累计|目标|刻度|读数)(?:重量|读数)?(?:为|是|到)?|(?:加|倒|注|灌)到)[:为]?$|"
                          rf"(?:秒|开始|{STEP.pattern})(?:→|->)$", before))


def reading_stage(scope):
    # Strip circled list markers before NFKC would turn “②40秒” into “240秒”.
    text = compact(re.sub("[①-⑳]", "", scope))
    stage = set()
    if step := STEP.search(text):
        stage.add(("step", step[1].translate(CN_DIGITS)))
    elif "最后一次" in text or "最后一轮" in text:
        stage.add(("step", "last"))
    elif "刚开始" in text:
        stage.add(("step", "1"))
    # Only bind an explicit start, never an elapsed duration or a glance at the timer.
    if start := re.search(r"(?:(\d+)分)?(\d+)秒(?:开始|→|->)", text):
        stage.add(("start", int(start[1] or 0) * 60 + int(start[2])))
    return stage


def recognized(part):
    """Ignore incidental platform mentions, ordinary dates, and recipe quantities."""
    text = unicodedata.normalize("NFKC", part)
    occupied = bytearray(len(text))
    has_route = bool(CHANNEL_ACTION.search(text)) and not re.search(r"(?:问|咨询|了解|核对|确认)(?:如何|怎么|在哪|一下)?(?:下单|购买|预约)", text)
    has_period = bool(PERIOD.search(text))
    found = []
    for kind, pattern in RULES.items():
        for match in pattern.finditer(text):
            if any(occupied[match.start():match.end()]):
                continue
            if kind == "channel" and not (match[0].lower().startswith(("http://", "https://")) or has_route):
                continue
            if kind == "validity" and not has_period:
                continue
            if (kind == "validity" and re.fullmatch(r"\d{1,2}\s*[-/.]\s*\d{1,2}", match[0])
                    and re.match(r"\s*(?:毫?秒(?!杀)|分钟|小时|ms\b|s\b)", text[match.end():], re.I)):
                continue
            prefix = text[max(0, match.start()-16):match.start()]
            if kind == "price" and re.search(r"预算|如果|假设|比如说|举例", prefix[-12:]):
                continue
            if kind == "spec" and re.search(r"(?:加入|取用|倒入|放入|准备|量取)\s*$", prefix):
                continue
            key = value_key(kind, match)
            if key is not None:
                occupied[match.start():match.end()] = b"\1" * len(match[0])
                negative = NEGATIVE.search(prefix) or (kind == "spec" and match[3] and match[0].startswith(("无", "零", "0"))) or re.match(r"(?:暂不|不)(?:支持|可|能)(?:下单|购买|预约)", text[match.end():])
                reading = kind == "spec" and key[0] in ("g", "ml") and is_reading(prefix, text[match.end():match.end()+8])
                found.append(("reading" if reading else kind, key, match[0], bool(negative)))
    if not any(kind == "channel" for kind, *_ in found):
        # A command alone cannot serve as its own proof of a purchase route.
        action = NO_ROUTE.search(text)
        if action:
            found.append(("channel", None, action[0], False))
    return found


def subject_label(text):
    """A named product heading or a short product immediately before its price/spec."""
    label = re.split(r"[:：]|(?:每[盒包瓶袋]|售价|价格|定价|原价|会员价|到手价|现价|券后|净含量|容量|规格)|(?=\d|¥)", text, maxsplit=1)[0]
    label = compact(label).strip("「」【】“”•*-")
    if not re.fullmatch(r"[\w\u4e00-\u9fff]{2,16}", label):
        return ""
    if label in GENERIC_LABELS or NEGATIVE.search(label) or re.search(r"这|本次|现在|活动|优惠|到店|到手|会员|只需|只要|一共|卖|只卖|每|建议|目前|可选", label):
        return ""
    return label


def extract(text, asset_id="", name=""):
    cursor = 0
    for sentence in STRONG.split(text):
        cursor = text.index(sentence, cursor) + len(sentence)
        question = text.startswith(("？", "?"), cursor) or sentence.rstrip().endswith("?")
        bounds = [0, *(pos for m in SOFT.finditer(sentence) for pos in m.span()), len(sentence)]
        offsets = [(a, b) for a, b in zip(bounds[::2], bounds[1::2]) if sentence[a:b].strip()]
        parts = [sentence[a:b].strip() for a, b in offsets]
        parsed = [recognized(part) for part in parts]
        counts = defaultdict(int)
        for items in parsed:
            for kind in {item[0] for item in items}:
                counts[kind] += 1
        for index, facts in enumerate(parsed):
            grouped = defaultdict(list)
            for kind, key, literal, negative in facts:
                grouped[kind].append((key, literal, negative))
            for kind, values in grouped.items():
                # Two neighboring prices must keep their own products and qualifiers.
                # A delivery lead time and a booking channel can share a line.
                # Do not apply “工作日” to the store, or “到店” to delivery.
                separate_terms = kind in ("fulfillment", "channel") and counts["fulfillment"] and counts["channel"]
                if counts[kind] == 1 and not separate_terms:
                    first, last = 0, len(parts) - 1
                    scope = sentence.strip()
                else:
                    first = index
                    last = index
                    while first > 0 and not parsed[first - 1]:
                        first -= 1
                    while last + 1 < len(parts) and not parsed[last + 1]:
                        last += 1
                    scope = sentence[offsets[first][0]:offsets[last][1]].strip()
                normalized = compact(scope)
                conditions = condition_labels(normalized)
                limits = explicit_limits(normalized)
                pack_units = ("每包", "每盒", "每瓶")
                conditions.difference_update(pack_units)
                if kind == "channel":
                    conditions.difference_update(("原价", "起价", "估算"))
                if kind in ("price", "spec"):
                    local = compact(parts[index])
                    conditions.update(unit for unit in pack_units if CONDITIONS[unit].search(local))
                if kind == "price":
                    conditions.update(label for label, regex in PRICE_TERMS.items() if regex.search(local))
                    for group in GROUP_PRICE.finditer(local):
                        size = group[1].replace("双", "2").translate(CN_DIGITS)
                        conditions.add("按人" if size == "1" else size + "人价")
                if kind in ("price", "promotion"):
                    conditions.update(re.findall(r"满\d+(?:\.\d+)?(?=元?(?:可享|可用|可打|享|打|起用))", normalized))
                subjects = set(VARIANT.findall(normalized))
                # Bind an advertised price to the size appearing with it. When
                # a brief lists 250ml/99 and 500ml/199, both pairs are valid.
                counterpart = {"price": "spec", "spec": "price"}.get(kind)
                associated = {f[1] for group in parsed[first:last + 1] for f in group if f[0] == counterpart and not f[3]}
                if kind == "reading":
                    associated = reading_stage(scope)
                if asset_id:
                    for label in (subject_label(parts[index]), subject_label(name)):
                        if label:
                            subjects.add(label)
                for key, literal, negative in values:
                    yield Claim(kind, key, literal, scope, conditions, subjects, associated, limits, negative, asset_id, question)


def excerpt(text, literal, limit=160):
    if len(text) <= limit:
        return text
    at = max(0, unicodedata.normalize("NFKC", text).find(literal))
    start = max(0, min(at - 40, len(text) - limit))
    return text[start:start + limit]


def dated_bounds(claim):
    text = compact(claim.sentence)
    for match in CALENDAR_DATE.finditer(text):
        try:
            yield date_role(text, *match.span()), date(*(int(v) for v in match.groups()))
        except ValueError:
            continue


def availability_issue(source, claim, today):
    if PRIVATE.search(source.sentence):
        return "该资料含内部信息，不能作为公开承诺的依据"
    if source.question or UNCONFIRMED.search(source.sentence):
        return "请补充已生效的自家资料，示意、提问或计划不能证明当前可用"
    bounds = set(dated_bounds(source))
    if source.kind == "fulfillment" and re.search("工作日", source.literal):
        if compact(source.sentence) not in compact(claim.sentence):
            return "请保留起算条件和交付周期的完整原文"
    if source.kind == "results" and (re.search("目标|预计|有望|争取|希望", source.sentence)
                                     or compact(source.sentence) != compact(claim.sentence)):
        return "请按可公开原文保留统计对象、时间和口径，目标不能当作业绩"
    if source.kind == "urgency" and not any(day == today for _, day in bounds):
        return "限时或余量会变化，请核对带当日日期的记录"
    if EXPIRED.search(source.sentence) or any(role == "end" and day < today for role,day in bounds):
        if not EXPIRED.search(claim.sentence):
            return "资料中的活动或购买条件已到期"
    future = {b for b in bounds if b[0] == "start" and b[1] > today}
    if future and not future.issubset(dated_bounds(claim)):
        return "资料中的活动尚未开始，请注明开始日期"
    return ""


def index_sources(assets):
    """Parse the selected business text once per batch or pack, never across revisions."""
    sources = defaultdict(list)
    names = set()
    for asset in assets:
        if asset.get("kind") in EXCLUDED_ASSET_KINDS or not asset.get("id") or not isinstance(asset.get("content"), str):
            continue
        for source in extract(asset["content"], asset["id"], asset.get("name", "")):
            sources[source.kind].append(source)
            names.update(source.subjects)
    return sources, names


def check_claims(text, assets, today=None):
    return check_indexed(text, index_sources(assets), today)


def business_today():
    return datetime.now(ZoneInfo(os.environ.get("DAOLOOK_DISPLAY_TIMEZONE", "Asia/Shanghai"))).date()


def check_indexed(text, index, today=None, *, full_scope=False):
    sources, names = index
    if today is None:
        today = business_today()
    checks = []
    issues = []
    seen = set()
    for claim in extract(text):
        sentence = claim.sentence if full_scope else excerpt(claim.sentence, claim.literal)
        ident = (claim.kind, claim.key, sentence, claim.negative)
        if ident in seen:
            continue
        seen.add(ident)
        if len(checks) >= 60:
            issues.append("具体业务陈述较多，请分段核对剩余内容")
            break
        folded = compact(claim.sentence)
        named = {n for n in names if n in folded} | claim.subjects
        pool = sources[claim.kind]
        named_form = re.search(r"售价|每[包盒瓶]|净含量", folded) or (claim.kind == "price" and BARE_PRICE.fullmatch(folded))
        if not named and named_form and any(s.subjects for s in pool):
            explicit = subject_label(claim.sentence)
            if explicit:
                named.add(explicit)
        scoped = [s for s in pool if not named or named <= s.subjects or
                  all(n in compact(s.sentence) for n in named)]
        if claim.associated and (claim.kind == "reading" or any(s.associated for s in scoped)):
            scoped = [s for s in scoped if claim.associated <= s.associated]
        normalized_copy = normalize_groups(folded)
        def has_limits(source):
            if claim.kind in ("policy", "channel", "urgency", "results", "fulfillment", "reading"):
                if source.key is None or not set(VARIANT.findall(compact(source.sentence))) <= claim.subjects:
                    return False
                if not set(dated_bounds(source)).issubset(dated_bounds(claim)):
                    return False
            # An explicit restriction in the copy can narrow a claim. Broader
            # claims cannot reuse a price offered only under that restriction.
            if claim.limits and not all(mentions_limit(normalize_groups(compact(source.sentence)), term) for term in claim.limits):
                return False
            for term in source.limits - claim.limits:
                if not mentions_limit(normalized_copy, term) or re.search(r"不限|全场|无须|无需|不用|不必|不需要|不支持", normalized_copy):
                    return False
            return True
        matched = [s for s in scoped if s.key == claim.key and s.negative == claim.negative and s.conditions == claim.conditions and has_limits(s)]
        reason = ""
        source = None
        if matched:
            source = next((s for s in matched if not availability_issue(s, claim, today)), matched[0])
            # A second incompatible value for the same product, condition, and
            # measurement calls for human review. Different products may coexist.
            for other in scoped:
                if not has_limits(other) or other.conditions != claim.conditions or (other.key == claim.key and other.negative == claim.negative):
                    continue
                if availability_issue(other, claim, today):
                    continue
                if other.key == claim.key and other.negative != claim.negative:
                    reason = "资料中同时存在肯定与否定说法"
                    source = other
                    break
                if other.key == claim.key or other.negative != claim.negative:
                    continue
                if claim.kind == "reading" and source.key[0] == other.key[0] and (
                        source.associated & other.associated or not source.associated or not other.associated):
                    reason = "同一步骤有不同读数，请核对步骤、起始时间和目标值"
                    source = other
                    break
                if claim.kind in ("price", "capacity") or (claim.kind == "spec" and source.key[0] != "ingredient" and source.key[0] == other.key[0]):
                    reason = "所选资料有多个数值，请注明对应商品或适用条件"
                    source = other
                    break
            if not reason:
                reason = availability_issue(source, claim, today)
        else:
            source = next((s for s in scoped if s.key == claim.key), next(iter(scoped), None))
            if source and PRIVATE.search(source.sentence):
                reason = "该资料含内部信息，不能作为公开承诺的依据"
            elif claim.kind == "urgency":
                reason = "人数上限不能推断余量，请核对带当日日期的库存或名额记录"
            elif source and source.negative != claim.negative:
                reason = "资料对该说法的肯定或否定与稿件不同"
            elif source and claim.kind == "price" and source.conditions != claim.conditions and any(
                    term in PRICE_TERMS or term.endswith("人价") for term in source.conditions ^ claim.conditions):
                reason = "计价人数或款项类型不同，请保留每人价、合计、订金或全款的原始口径"
            elif source and source.key == claim.key and (source.conditions != claim.conditions or not has_limits(source)):
                reason = "适用条件需要核对，请对照前后句和原文"
            else:
                reason = "所选文字资料缺少对应依据"
        # Offer only a numeric edit, never replace a product name or an offer qualifier.
        suggestion = None
        if (not matched and len(pool) == len(scoped) == 1 and claim.kind in ("price", "capacity")
                and not claim.negative and not source.negative and source.key != claim.key
                and source.conditions == claim.conditions and has_limits(source)
                and not availability_issue(source, claim, today)):
            reason = f"{LABELS[claim.kind]}数值不同，资料写的是「{source.literal}」"
            if not source.subjects or named:
                suggestion = re.sub(NUM, str(source.key), claim.literal, count=1)
        check = {"kind": claim.kind, "value": claim.literal, "sentence": sentence,
                 "status": "review" if reason else "matched", "reason": reason}
        if reason and (claim.kind in ("price", "capacity", "urgency", "validity", "promotion")
                       or source and (PRIVATE.search(source.sentence) or "已到期" in reason)):
            check["blocking"] = True
        if source and not reason:
            ends = [day for role, day in dated_bounds(source) if role == "end"]
            if claim.kind == "urgency":
                ends.append(today)
            if ends:
                check["valid_through"] = min(ends).isoformat()
        if claim.negative:
            check["negative"] = True
        if suggestion:
            check["suggestion"] = suggestion
        if source:
            check["source"] = {"asset_id": source.asset_id, "quote": excerpt(source.sentence, source.literal)}
        if reason:
            issues.append(f"{LABELS[claim.kind]}待核对「{sentence}」。{reason}。")
        checks.append(check)
    return checks, issues
