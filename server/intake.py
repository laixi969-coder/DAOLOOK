"""提交前的单问题追问（内容效果升级·第一优先）。

同一次只问真正阻止成稿的一个问题；能省略的缺失信息就省略。
规则完全确定性、透明可测：不调用模型、不产生费用、不进入任务队列。
判断只看本次所选文字资料与临时资料，图片资料不参与。
"""

import re

from .claim_checks import EXCLUDED_ASSET_KINDS, UNCONFIRMED, extract
from .content_quality import PRICE_QUESTION

# 追问只筛缺项，是否能宣称该渠道支持下单由成稿核对。
_CONTACT = re.compile(
    r"(微信|加微|VX|V信|wx|wechat|私信|评论区|留言|电话|手机号|联系|咨询|扫码|二维码|店铺|小店|链接|下单|购买|预约|到店)",
    re.IGNORECASE,
)
_PURCHASE = re.compile(r"(链接|店铺|小店|微店|淘宝|天猫|京东|拼多多|到店|门店|柜台|扫码|二维码|私信|微信|电话|留言|购物车|小程序|官网|https?://)", re.I)

MAX_ANSWER = 500

QUESTIONS = {
    "price_answer": "要回答这个价格问题，按什么单位收费，包含哪些项目，哪些另计？",
    "price_conflict": "资料里出现了多个不同的价格。以哪个为准？请直接回答价格和对应的产品或规格。",
    "sales_missing": "这批内容的目标是引导下单，但所选资料里没有价格或购买方式。价格是多少、在哪里下单？",
    "purchase_path": "价格已经有了。顾客具体在哪里下单或预约？",
    "leads_missing": "这批内容的目标是带来咨询，但所选资料里没有写用户怎么联系你。咨询方式是什么（如微信、私信或到店）？",
}


def texts(assets, temporary=""):
    values = []
    for asset in assets or []:
        content = asset.get("content")
        if asset.get("kind") not in EXCLUDED_ASSET_KINDS and isinstance(content, str) and content.strip():
            values.append(content)
    if isinstance(temporary, str) and temporary.strip():
        values.append(temporary)
    return values


def blocking_question(goal, assets, temporary="", observation=None):
    """返回 {id, question} 或 None。一次最多一个问题；冲突优先于缺失。"""
    corpus = "\n".join(texts(assets, temporary))
    if not corpus.strip():
        return None  # 完全没有资料时不追问，由接口层必填校验兜底
    # Keep the product bound to its price. Two clearly labelled variants are not a conflict.
    offers = [c for c in extract(corpus) if c.kind == "price" and not (c.negative or c.question or UNCONFIRMED.search(c.sentence))]
    prices = {c.key for c in offers}
    if len(prices) > 1:
        variants = {}
        for offer in offers:
            labels = offer.subjects
            if len(labels) != 1 or variants.setdefault(next(iter(labels)), offer.key) != offer.key:
                amounts = "、".join(map(str, sorted(prices)))
                return {"id": "price_conflict", "question": QUESTIONS["price_conflict"].replace(
                    "多个不同的价格", f"多个不同的价格（{amounts}）")}
    if goal == "leads" and not prices and PRICE_QUESTION.search((observation or {}).get("text", "")):
        return {"id": "price_answer", "question": QUESTIONS["price_answer"]}
    corpus = "\n".join(part for part in re.split(r"[，,。！？；\n]", corpus)
                       if not UNCONFIRMED.search(part) and not re.search(r"不支持|不接受|未开放|无法|不可|已下架", part))
    if goal == "sales" and not _PURCHASE.search(corpus):
        key = "purchase_path" if prices else "sales_missing"
        return {"id": key, "question": QUESTIONS[key]}
    if goal == "leads" and not _CONTACT.search(corpus):
        return {"id": "leads_missing", "question": QUESTIONS["leads_missing"]}
    return None


def apply_answer(payload, question_id, answer):
    """把用户对追问的回答并入临时资料；回答进入生成为可引用事实。"""
    if not isinstance(answer, str):
        raise ValueError("回答格式不正确")
    answer = answer.strip()
    if not answer:
        raise ValueError("请填写回答，或选择跳过直接生成")
    if len(answer) > MAX_ANSWER:
        raise ValueError(f"回答最多 {MAX_ANSWER} 字")
    suffix = f"用户补充回答（{question_id}）：{answer}"
    payload["temporary"] = f"{payload['temporary']}\n{suffix}".strip() if payload.get("temporary", "").strip() else suffix
    return payload
