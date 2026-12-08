"""经验库的纯本地关键词搜索，不调用模型，也不保存索引。"""

from __future__ import annotations

import re

from .retrieval import tokens


def _fields(library: dict, entry: dict, contributor: dict) -> dict[str, str]:
    context = entry["context"]
    return {
        "标题": entry["title"],
        "问题": entry["problem"],
        "做法": "\n".join(entry["steps"]),
        "适用情况": "\n".join(str(value) for value in
                         (context["stage"], context["baseline"], context["goal"],
                          *context["constraints"]) if value),
        "原理与效果": "\n".join(str(value) for value in
                            (entry["rationale"], entry["observed_outcome"]) if value),
        "边界与待确认": "\n".join(entry["limitations"] + entry["open_questions"]),
        "来源摘要": "\n".join(evidence["summary"] for evidence in entry["evidence"]),
        "学科与贡献者": " ".join(entry["subjects"] + [contributor["alias"], library["title"]]),
    }


def search_libraries(libraries: list[dict], query: str = "", *, library_id: str | None = None,
                     subject: str | None = None, topic: str | None = None,
                     status: str = "reviewed", limit: int = 200) -> tuple[list[dict], int]:
    """返回按相关度排序的条目和总命中数；空关键词用于按筛选条件浏览。"""
    if status not in {"reviewed", "draft", "all"}:
        raise ValueError("无效的审核状态")
    if limit < 0:
        raise ValueError("limit 不能为负数")
    phrases = [part.casefold() for part in re.findall(r"[\u4e00-\u9fff]+|[a-zA-Z0-9]+", query)]
    query_tokens = set(tokens(query))
    matches = []
    seen = set()
    for library in libraries:
        if library["library_id"] in seen or (library_id and library["library_id"] != library_id):
            continue
        seen.add(library["library_id"])
        people = {person["id"]: person for person in library["contributors"]}
        for entry in library["experiences"]:
            if status != "all" and entry["review"]["status"] != status:
                continue
            if subject and subject not in entry["subjects"]:
                continue
            if topic and entry["topic"] != topic:
                continue
            contributor = people[entry["contributor_id"]]
            fields = _fields(library, entry, contributor)
            score = 0
            hit_fields = []
            matched_tokens = set()
            exact_phrase = False
            for name, value in fields.items():
                normalized = value.casefold()
                field_tokens = set(tokens(normalized))
                common = query_tokens & field_tokens
                overlap = len(common)
                exact = sum(phrase in normalized for phrase in phrases)
                if query_tokens and not overlap and not exact:
                    continue
                if query_tokens:
                    matched_tokens.update(common)
                    exact_phrase |= bool(exact)
                    weight = 4 if name in {"标题", "问题", "学科与贡献者"} else 1
                    score += weight * (overlap + 3 * exact)
                    hit_fields.append(name)
            if query_tokens and (not score or (len(query_tokens) > 1 and
                                                len(matched_tokens) * 2 < len(query_tokens)
                                                and not exact_phrase)):
                continue
            matches.append({"library_id": library["library_id"], "library_title": library["title"],
                            "library_revision": library["revision"], "entry": entry,
                            "contributor": contributor, "score": score, "matched_fields": hit_fields})
    matches.sort(key=lambda result: (-result["score"], result["library_title"],
                                     result["entry"]["id"]))
    return matches[:limit], len(matches)
