from __future__ import annotations

from typing import Any

_SEVERITY_RANK = {"high": 0, "middle": 1, "low": 2}


def _severity(value: Any) -> str:
    text = str(value or "middle").lower()
    if text in {"high", "middle", "low"}:
        return text
    if text in {"严重", "高危"}:
        return "high"
    if text in {"低", "提示"}:
        return "low"
    return "middle"


def _anchor(diff: dict[str, Any]) -> str:
    return str(diff.get("anchorPath") or diff.get("anchor") or diff.get("location") or "body.p[0]")


def normalize_diffs(raw: list[dict[str, Any]], max_diffs: int = 500) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        diff = dict(item)
        diff["severity"] = _severity(diff.get("severity"))
        diff["anchorPath"] = _anchor(diff)
        diff.setdefault("location", diff["anchorPath"])
        key = "|".join(
            str(diff.get(part) or "")
            for part in ("anchorPath", "diffType", "templateFormat", "actualFormat", "contentSnippet")
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(diff)

    result.sort(
        key=lambda d: (
            _SEVERITY_RANK.get(str(d.get("severity")), 9),
            str(d.get("anchorPath") or ""),
            str(d.get("diffType") or ""),
        )
    )
    for index, diff in enumerate(result[:max_diffs], start=1):
        diff["seq"] = index
        diff["diffNo"] = f"D{index:03d}"
    return result[:max_diffs]
