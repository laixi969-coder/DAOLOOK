"""In-process adaptation of hiccai-idea/scripts/retrieve_engine.py (see source.json)."""
import hashlib
import json
import re
from pathlib import Path

_ROOT = Path(__file__).parent / "resources" / "hiccai-idea"
# Operator order is part of the upstream seed contract.
_ROUTES = {
    "A": ("古典极简穿透", "OP-V01 OP-V02 OP-V07 OP-V08 OP-C02 OP-C03 OP-S01 OP-S03".split()),
    "B": ("深度情绪与戏剧反转", "OP-I01 OP-I02 OP-I03 OP-I04 OP-I05 OP-N01 OP-N02 OP-N03 OP-N05 OP-N06 OP-N07 OP-C01".split()),
    "C": ("暗黑挑衅与反营销锐度", "OP-S04 OP-S07 OP-S08 OP-S10 OP-I06 OP-I08 OP-N04".split()),
    "D": ("媒介/规则/包装/物理黑客",
          "OP-S02 OP-S06 OP-S09 OP-I07 OP-V03 OP-V06 OP-V08 OP-M01 OP-M02 OP-M03 OP-M04 OP-M05 OP-M06".split()),
    "E": ("听觉/纪实/文化升维", "OP-A01 OP-A02 OP-A03 OP-N08 OP-N09 OP-S05 OP-V04 OP-V05".split()),
}
_BOOSTS = {"video": ("BCE", 2), "visual": ("AD", 2.5), "copy": ("ABC", 2.5),
           "integrated": ("CDE", 2.5), "all": ("", 0)}

# Keep upstream search terms, but phrase the exercise for a merchant's own materials and permissions.
_QUESTIONS = {
    "OP-S07": "顾客常在哪一步看不懂行业惯例？能不能把自家真实条款当场演给他看？",
    "OP-S08": "面对质疑，能否用自己的产品做一个观众可以重复的对照？",
    "OP-S10": "如果这个片段只出现一次，留哪个看得见的线索，能让观众主动回看？",
    "OP-I08": "让介绍产品的人自己挑出一个真实局限，反而能让顾客看清它适合谁吗？",
    "OP-N01": "开场让观众为谁喝彩，片尾揭晓哪一个被忽略的角色，能让前面的动作有另一层意思？",
    "OP-V06": "能否用身边的安全道具做一个反差鲜明、条件透明的小演示？",
    "OP-A01": "把产品自己的声音提前一秒放出来，观众会误以为什么？画面怎样揭晓声源？",
    "OP-C03": "能让读者在看完文案的过程中，亲手验证一个看得见的产品细节吗？",
    "OP-M04": "在自己能使用的展示位置或平台功能里，哪个日常操作能自然演示产品？",
}


def _operators():
    operators = {}
    for line in (_ROOT / "operators-47.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("| `OP-"):
            ident, name, definition, trigger, examples, question = (col.strip() for col in line.split("|")[1:-1])
            ident, name = ident.strip("`"), name.strip("*")
            operators[ident] = {
                "name": name, "question": _QUESTIONS.get(ident, question.replace("**", "")),
                "text": f"{name} {definition} {trigger} {examples}".lower(),
            }
    return operators


_OPERATORS = _operators()
_CASES = json.loads((_ROOT / "cases-66.json").read_text(encoding="utf-8"))["cases"]


def _seed(text, digits=6):
    # The CLI uses these prefixes to break ties and rotate operators, never for security.
    return int(hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()[:digits], 16)


def _pick(items, seed):
    index = min(range(len(items)), key=lambda i: _seed(f"{seed}:{i}", 8))
    return items[index]


def retrieve(query: str, medium: str, batch: int) -> dict:
    """Return three pitfalls and three routes, each with three disjoint pairs of operators."""
    if (not isinstance(query, str) or not isinstance(medium, str) or medium not in _BOOSTS
            or type(batch) is not int or batch < 1):
        raise ValueError("请提供检索词、有效媒介和正整数批次")
    seed = f"v{batch}"
    tokens = set(re.findall(r"[a-z0-9]{2,}", query.lower()))
    for chunk in re.findall(r"[\u4e00-\u9fff]+", query):
        tokens.update(chunk[i:i + 2] for i in range(max(1, len(chunk) - 1)))

    def case_rank(case):
        industry = case["industry"].lower()
        text = " ".join([case["title"], case["brand"], industry, case["raw_brief"],
                         *case["dead_constraints"], *case["tone_tags"], case["creative_leap"]]).lower()
        score = sum(2 if len(t) >= 2 else 0.5 for t in tokens if t in text)
        score += 3 * sum(t in industry for t in tokens)
        if case["primary_medium"] == medium:
            score += 2.5
        return score, case["year"], case["id"]

    direct = sorted(_CASES, key=case_rank, reverse=True)[:3]
    traps = [f"{c['industry']} · 弃稿 {c['rejected_cliches'][0]} · 评委提醒 {c['jury_critique'][0]}" for c in direct]
    used_industries = {case["industry"] for case in direct}

    scores = {oid: 1.5 * sum(t in op["text"] for t in tokens) for oid, op in _OPERATORS.items()}
    favored, bonus = _BOOSTS[medium]
    route_scores = []
    for key, (_, ids) in _ROUTES.items():
        score = sum(scores[oid] for oid in ids) + (bonus if key in favored else 0)
        tie = (_seed(f"{query}:{seed}:{key}", 4) % 100) / 1000
        route_scores.append((score + tie, key))
    ordered = [key for _, key in sorted(route_scores, reverse=True)]
    chosen = ordered[:2] + [_pick(ordered[2:], f"{query}:{seed}:wildcard")]
    routes = []
    for index, key in enumerate(chosen):
        name, ids = _ROUTES[key]
        ranked = sorted(ids, key=lambda oid: (scores[oid], _seed(f"{seed}:{key}:{oid}")), reverse=True)
        second = _pick(ranked[1:], f"{seed}:{key}:op2")
        ranked.remove(second)
        ranked.insert(1, second)
        operators = [{"id": oid, "name": _OPERATORS[oid]["name"], "question": _OPERATORS[oid]["question"]}
                     for oid in ranked[:6]]

        main_ids = set(ranked[:2])
        route_ids = set(ids)
        preferred = "domestic" if index % 2 else "international"
        # Each route covers at least 11 industries. At most 3 direct + 4 prior industries are used.
        cases = sorted(
            (c for c in _CASES if c["industry"] not in used_industries
             and not route_ids.isdisjoint(c["operator_ids"])),
            key=lambda c: (len(main_ids.intersection(c["operator_ids"])),
                           c["region"] == preferred, _seed(f"{seed}:{c['id']}")),
            reverse=True,
        )
        first = cases[0]
        other = max((c for c in cases if c["industry"] != first["industry"]),
                    key=lambda c: c["region"] != first["region"])
        used_industries.update((first["industry"], other["industry"]))
        examples = [f"{c['industry']} · {c['creative_leap']}" for c in (first, other)]
        routes.append({"key": key, "name": name, "operators": operators, "examples": examples})
    return {"traps": traps, "routes": routes}
