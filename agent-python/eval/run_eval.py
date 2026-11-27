from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.agent.normalize import normalize_diffs
from app.agent.planner import plan_for
from app.config import Settings
from app.rag.service import RAGService

CASES = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))


def run() -> dict:
    results = []
    for case in CASES:
        plan = plan_for(
            case["template"],
            has_rag=case.get("has_rules", False),
            has_rules=case.get("has_rules", False),
            max_steps=12,
            token_budget=120000,
        )
        missing = [tool for tool in case.get("must_include", []) if tool not in plan.tools]
        forbidden = [tool for tool in case.get("must_exclude", []) if tool in plan.tools]
        results.append(
            {
                "case": case["name"],
                "tools": plan.tools,
                "passed": not missing and not forbidden,
                "missing": missing,
                "forbidden": forbidden,
            }
        )

    settings = Settings(vector_store="memory", embedding_dim=64, data_dir=ROOT / "data" / "eval")
    rag = RAGService(settings)
    rag.ingest_template(
        1,
        {
            "metadata": {
                "comments": [{"id": "1", "text": "摘要 300-600 字", "anchorPath": "body.p[3]"}],
                "sections": [],
            },
            "rules": [],
        },
    )
    hits = rag.search("摘要字数", 1)
    results.append(
        {
            "case": "rag-recall",
            "passed": bool(hits and hits[0].metadata.get("anchor") == "body.p[3]"),
            "hits": len(hits),
        }
    )

    normalized = normalize_diffs(
        [
            {"anchor": "body.p[1]", "severity": "low", "diffType": "字体"},
            {"anchor": "body.p[1]", "severity": "low", "diffType": "字体"},
            {"anchor": "body.p[2]", "severity": "high", "diffType": "字号"},
        ]
    )
    results.append(
        {
            "case": "normalize-dedupe",
            "passed": len(normalized) == 2 and normalized[0]["severity"] == "high",
            "count": len(normalized),
        }
    )

    passed = sum(1 for item in results if item["passed"])
    return {
        "passed": passed,
        "total": len(results),
        "accuracy": round(passed / len(results), 3),
        "results": results,
    }


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["passed"] == report["total"] else 1)
