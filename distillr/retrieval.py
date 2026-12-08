"""本地检索；每次从当前加载文件构建候选，不持久化过期索引。"""

from __future__ import annotations

import json
import re
from collections import Counter
from math import log


def tokens(text: str) -> list[str]:
    parts = re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", text.lower())
    result = []
    for part in parts:
        if re.match(r"[\u4e00-\u9fff]", part):
            result.extend(part[i:i + 2] for i in range(max(1, len(part) - 1)))
            result.extend(c for c in part if c in "数理化史政地生英")
        else:
            result.append(part)
    return result


def retrieve(libraries: list[dict], query: str, *, contributors: set[tuple[str, str]] | None = None,
             limit=8) -> list[dict]:
    records = []
    seen = set()
    for library in libraries:
        if library["library_id"] in seen:
            continue
        seen.add(library["library_id"])
        people = {c["id"]: c for c in library["contributors"]}
        for entry in library["experiences"]:
            if entry["review"]["status"] != "reviewed":
                continue
            person_key = (library["library_id"], entry["contributor_id"])
            if contributors is not None and person_key not in contributors:
                continue
            text = json.dumps({k: entry[k] for k in
                               ("title", "problem", "topic", "subjects", "context", "steps")}, ensure_ascii=False)
            records.append({"key": f"{library['library_id']}/{entry['id']}",
                            "library_id": library["library_id"],
                            "library_title": library.get("title", ""),
                            "library_revision": library["revision"],
                            "contributor": people[entry["contributor_id"]], "entry": entry,
                            "counts": Counter(tokens(text))})
    query_tokens = set(tokens(query))
    subjects = ("数学", "语文", "英语", "物理", "化学", "生物", "历史", "政治", "地理")
    requested = {subject for subject in subjects if subject in query}
    if not query_tokens or not records:
        return []
    freq = Counter(token for record in records for token in record["counts"])
    matches = []
    for record in records:
        score = sum((1 + log(1 + len(records) / (1 + freq[t]))) * min(3, record["counts"][t])
                    for t in query_tokens if t in record["counts"])
        entry_subjects = set(record["entry"].get("subjects", []))
        if requested and entry_subjects:
            score *= 1.5 if requested & entry_subjects else 0.35
        if score:
            matches.append((score, record))
    return [{k: v for k, v in record.items() if k != "counts"}
            for _, record in sorted(matches, key=lambda pair: -pair[0])[:limit]]
