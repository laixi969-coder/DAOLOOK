"""Project-owned observations and traceable topic plans, separate from business facts.

Feedback is read from its current published record, never copied into an accumulating
counter. Records describe evidence, not the number of people or causal conclusions.
"""
import copy
import hashlib
import json
import re
from .db import dumps, now, uid

SOURCES = {
    "merchant_record": "商家转述 / 经验记录",
    "customer_quote": "客户咨询原话（用户提供）",
    "field_observation": "服务现场观察",
    "own_comment": "自己内容下的评论（用户提供）",
    "market_comment": "同行评论 / 评价（用户提供）",
    "search_record": "搜索记录（用户提供）",
    "market_topic": "市场话题 / 热门标题",
    "hypothesis": "待验证的想法",
    "published_feedback": "发布后的客户问题摘要（手动记录）",
    "business_material": "业务资料中的顾虑线索",
}
INPUT_SOURCES = set(SOURCES) - {"published_feedback", "business_material"}
LIMITS = {"text": 2000, "context": 300, "reference": 500, "occurred_on": 10}


def clean(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - (set(LIMITS) | {"source"}):
        raise ValueError("客户问题格式不正确")
    result = {}
    for key, limit in LIMITS.items():
        item = value.get(key, "")
        if not isinstance(item, str) or len(item) > limit:
            raise ValueError(f"客户问题 {key} 最多 {limit} 字")
        result[key] = item.strip()
    source = value.get("source", "merchant_record")
    if not isinstance(source, str) or source not in INPUT_SOURCES:
        raise ValueError("请选择有效的问题来源")
    result["source"] = source
    if result["occurred_on"]:
        import datetime
        try:
            datetime.date.fromisoformat(result["occurred_on"])
        except ValueError:
            raise ValueError("发生日期需为 YYYY-MM-DD")
    if not result["text"]:
        return None
    return result


def view(row):
    data = json.loads(row["data"])
    return {**data, "id": row["id"], "source_label": SOURCES[data["source"]],
            "recorded_at": row["updated_at"]}


def save(c, project, value, ident=None):
    value = clean(value)
    if value is None:
        raise ValueError("请填写客户原话或观察记录")
    fingerprint = hashlib.sha256(dumps(value).encode()).hexdigest()
    existing = c.execute("SELECT id FROM question_observations WHERE project_id=? AND fingerprint=?",
                         (project, fingerprint)).fetchone()
    if ident:
        if not c.execute("SELECT 1 FROM question_observations WHERE id=? AND project_id=?", (ident, project)).fetchone():
            raise ValueError("问题记录不存在或不属于当前项目")
        if existing and existing[0] != ident:
            raise ValueError("已有相同记录，无需重复保存")
        c.execute("UPDATE question_observations SET data=?,fingerprint=?,updated_at=? WHERE id=? AND project_id=?",
                  (dumps(value), fingerprint, now(), ident, project))
        return ident
    if existing:
        return existing[0]  # Double submit/repeat does not imply repeated demand.
    if c.execute("SELECT count(*) FROM question_observations WHERE project_id=?", (project,)).fetchone()[0] >= 500:
        raise ValueError("项目已有 500 条问题记录，请先整理旧记录")
    ident = uid()
    c.execute("INSERT INTO question_observations VALUES (?,?,?,?,?,?)",
              (ident, project, dumps(value), fingerprint, now(), now()))
    return ident


def saved(c, project, limit=20, offset=0):
    return [view(r) for r in c.execute(
        "SELECT * FROM question_observations WHERE project_id=? ORDER BY updated_at DESC,id DESC LIMIT ? OFFSET ?",
        (project, limit, offset))]


def feedback(c, project, platform=None, limit=20, account_id=None):
    # One current note per creation. Clearing a note, unpublishing or deleting the
    # creation immediately removes it from future retrieval; unknown is not zero.
    rows = c.execute(
        "SELECT o.id,o.data,r.data AS results,r.updated_at,k.published_at,k.account_id,COALESCE(b.traffic_type,'unknown') AS traffic_type,COALESCE(json_extract(o.data,'$.target_platform'),s.platform) AS effective_platform "
        "FROM creation_results r JOIN creation_outputs o ON o.id=r.creation_id "
        "JOIN source_contents s ON s.id=o.source_id JOIN creation_tracking k ON k.creation_id=o.id "
        "LEFT JOIN publication_bindings b ON b.creation_id=o.id AND b.account_id=k.account_id "
        "WHERE (? IS NULL OR k.account_id=?) AND o.project_id=? AND o.deleted_at IS NULL AND k.status='published' "
        "AND julianday(k.published_at)<=julianday('now') "
        "AND COALESCE(json_extract(o.data,'$.demo'),0)=0 "
        "AND length(trim(COALESCE(json_extract(r.data,'$.note'),'')))>0 "
        "AND (? IS NULL OR COALESCE(json_extract(o.data,'$.target_platform'),s.platform)=? "
        "OR (?='overseas' AND COALESCE(json_extract(o.data,'$.target_platform'),s.platform) IN ('tiktok','instagram','youtube'))) "
        "ORDER BY r.updated_at DESC,o.id DESC LIMIT ?",
        (account_id, account_id, project, platform, platform, platform, limit)).fetchall()
    result = []
    for row in rows:
        output, metrics = json.loads(row["data"]), json.loads(row["results"])
        text = metrics.get("note", "").strip()
        if output.get("demo") or not text:
            continue
        result.append({"id": "feedback:" + row["id"], "creation_id": row["id"],
                       "text": text, "source": "published_feedback", "source_label": SOURCES["published_feedback"],
                       "context": output.get("title", ""), "reference": "", "occurred_on": "",
                       "account_id": row["account_id"], "traffic_type": row["traffic_type"],
                       "recorded_at": row["updated_at"], "published_at": row["published_at"],
                       "platform": row["effective_platform"], "goal": output.get("goal"),
                       "results": {k: v for k, v in metrics.items() if k != "note"}})
        if len(result) >= limit:
            break
    return result


def topic_terms(topic):
    """Remove generic questions before tokenizing, including overlapping bigrams."""
    topic = re.sub("怎么|多少|可以|能否|是否|支持|私信|咨询|预约|收费|购买|下单|需要|什么|一个|价格|客户|问题|有没有",
                   " ", topic[:2000])
    tokens = set(re.findall(r"[a-z0-9]{2,}", topic.lower()))
    for phrase in re.findall(r"[\u4e00-\u9fff]+", topic):
        tokens.update(phrase[i:i+2] for i in range(len(phrase)-1))
    return tokens


def context(c, project, platform, topic, current_id=None, facts=None, assets=None, account_id=None):
    candidates = saved(c, project, 500) + feedback(c, project, platform, 30, account_id)
    texts = {a["id"]: a.get("content", "") for a in assets or [] if a.get("kind") != "图片"}
    for index, fact in enumerate(facts or []):
        quote = fact.get("quote", "")
        if (fact.get("category") == "常见顾虑" and not fact.get("demo") and quote
                and quote in texts.get(fact.get("asset_id"), "")):
            candidates.append({"id": f"material:{fact['asset_id']}:{index}", "text": quote,
                               "source": "business_material", "source_label": SOURCES["business_material"],
                               "context": "资料中的表述，不能证明有客户实际提问", "reference": fact["asset_id"]})
    # Transparent lexical retrieval only; model must still check audience/business
    # relevance. No popularity, confidence percentage or occurrence count.
    tokens = topic_terms(topic)
    def relevance(item):
        text = (item["text"] + " " + item.get("context", "")).lower()
        return sum(token in text for token in tokens)
    candidates.sort(key=lambda x: (x["id"] == current_id, relevance(x), x.get("recorded_at", "")), reverse=True)
    selected = [item for item in candidates if item["id"] == current_id or relevance(item) > 0][:12]
    if current_id and not any(x["id"] == current_id for x in selected):
        row = c.execute("SELECT * FROM question_observations WHERE id=? AND project_id=?", (current_id, project)).fetchone()
        if row:
            selected = [view(row), *selected][:12]
    return [{k: v for k, v in item.items() if k != "results"} for item in selected]


_CONTACT = re.compile(r"(?<!\d)(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")


def model_text(text):
    return _CONTACT.sub("（联系方式已隐藏）", text)


def model_observation(item):
    # Reference links and account metadata stay in the project. Quote validation
    # still uses the source, so a rewritten/redacted fragment cannot certify itself.
    return {key: model_text(value) if key in ("text", "context") else value
            for key, value in item.items()
            if key in ("id", "source", "source_label", "text", "context", "occurred_on", "platform", "goal")}


INSTRUCTION = """内部选题依据 topic_plan={problem, relevance, answer, takeaway, approach, refs:[{id,quote}]}。
problem 聚焦一个问题或展示主题；relevance 写谁在何时为何关心、取舍和替代办法；answer 给有证据且有边界的答案；takeaway 给可亲自验证的动作或具体体验。approach 从比较/反差/风险说明/判断/答疑/故事/展示选一。
question_observations 仅作相关线索，不证明答案。优先真实问题，分开转述、原话、行为、推断；不同人不能拼接，记录数不等于人数。同行、搜索、资料、假设不能证明自家需求，不公开私下原话。
refs 只能引用 question_observations 的 id 和 text 连续原句。若 question_observations 为空，每篇必须返回 "refs":[]。
assets 和 temporary 的引用只写进 evidence 的 asset_id 和 quote。不要把个别售后问题夸大为普遍风险或制造紧迫感。"""


def example():
    return {"problem": "需要弄清楚的具体问题或展示主题", "relevance": "谁在什么场景下关心，为什么与业务相关",
            "answer": "有依据且说明适用范围的核心答案", "takeaway": "能带走的判断、方法或体验",
            "approach": "答疑", "refs": []}


def validate(outputs, observations):
    known = {o["id"]: o for o in observations}
    for output in outputs:
        plan = output.get("topic_plan")
        if not isinstance(plan, dict):
            raise ValueError("每条稿件需要 topic_plan 选题依据")
        for key in ("problem", "relevance", "answer", "takeaway"):
            if not isinstance(plan.get(key), str) or not 1 <= len(plan[key].strip()) <= 600:
                raise ValueError("选题依据需补全具体问题、人群场景、核心答案和收获（每项最多 600 字）")
        if plan.get("approach") not in ("比较", "反差", "风险说明", "判断", "答疑", "故事", "展示"):
            raise ValueError("选题切入方式无效")
        refs = plan.get("refs")
        if not isinstance(refs, list) or len(refs) > 3:
            raise ValueError("每个选题最多引用 3 条问题记录")
        if refs and not known:
            raise ValueError("本次没有问题记录，所有 topic_plan.refs 必须为 []，资料原文只放入 evidence")
        seen = set()
        for ref in refs:
            if not isinstance(ref, dict) or not isinstance(ref.get("id"), str) or ref["id"] not in known:
                raise ValueError("选题来源必须来自本次问题记录")
            quote = ref.get("quote")
            if not isinstance(quote, str) or not 2 <= len(quote.strip()) <= 500 or quote not in known[ref["id"]]["text"]:
                raise ValueError("问题引用必须是来源中的原文连续短句")
            if ref["id"] in seen:
                raise ValueError("同一选题的问题引用不可重复")
            seen.add(ref["id"])


def attach(outputs, observations, demo=False):
    known = {o["id"]: o for o in observations}
    for output in outputs:
        plan = output.get("topic_plan")
        if demo:
            plan = {"problem": output.get("title", "演示选题"), "relevance": "演示模板，真实服务会判断与业务及人群的关系",
                    "answer": "演示未分析问题或验证答案", "takeaway": "体验选题依据的查看方式", "approach": "展示", "refs": []}
            output["topic_plan"] = plan
        refs = plan.get("refs", [])
        sources = [{**copy.deepcopy(known[r["id"]]), "quote": r["quote"]} for r in refs]
        output["topic_basis"] = {"status": ("demo" if demo else "hypothesis" if not refs or all(s["source"] == "hypothesis" for s in sources)
                                            else "clue" if all(s["source"] in ("hypothesis", "market_topic", "market_comment", "search_record", "business_material") for s in sources)
                                            else "sourced"),
                                 "sources": sources, "answer_sources": copy.deepcopy(output.get("evidence", [])),
                                 "review_required": False}
    return outputs


def mark_edited(output, original):
    # A rewrite may change the question or claim. Preserve provenance as historical
    # context, never accept a model-supplied replacement for verified source metadata.
    if "topic_basis" in original:
        output["topic_basis"] = {**copy.deepcopy(original["topic_basis"]), "review_required": True}
        output["topic_plan"] = copy.deepcopy(original.get("topic_plan", {}))
    else:
        output.pop("topic_basis", None)
        output.pop("topic_plan", None)
    return output
