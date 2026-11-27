from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from app.agent.graph import AgentGraph
from app.agent.tools import ToolOutcome
from app.config import Settings
from app.models import RunRecord, RunStatus
from app.store import RunStore


class FakeRag:
    def has_template(self, template_id: int) -> bool:
        return True


class FakeRegistry:
    def __init__(self, fail_table_once: bool = False):
        self.rag = FakeRag()
        self.fail_table_once = fail_table_once
        self.calls: list[str] = []

    async def execute(self, name, template_id, template, target, custom_rules, guidance):
        self.calls.append(name)
        if name == "search_format_rules":
            return ToolOutcome(True, "检索到摘要规范", estimated_tokens=10)
        if name == "character-format":
            return ToolOutcome(
                True,
                "字符格式发现 1 条差异",
                diffs=[{"severity": "high", "anchorPath": "body.p[1]", "diffType": "字体"}],
                estimated_tokens=20,
            )
        if name == "table-format" and self.fail_table_once and self.calls.count(name) == 1:
            return ToolOutcome(False, "工具暂时失败", error="timeout", estimated_tokens=5)
        if name == "dsh_compare":
            return ToolOutcome(True, "DSH 比对返回 0 条差异", estimated_tokens=50)
        return ToolOutcome(True, f"{name} 完成", estimated_tokens=10)


def workspace() -> Path:
    base = Path(__file__).resolve().parents[1] / "data" / "test-graph"
    shutil.rmtree(base, ignore_errors=True)
    base.mkdir(parents=True, exist_ok=True)
    return base


def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        upload_dir=tmp_path / "uploads",
        approval_high_threshold=1,
        approval_middle_threshold=1,
        max_steps=8,
        max_plan_rounds=2,
        token_budget=10_000,
    )


def draft(store: RunStore, run_id: str = "run-test") -> RunRecord:
    record = RunRecord(run_id=run_id, template_id=1, file_name="target.docx")
    record.plan = {"tools": []}
    store.create(record)
    return record


def template() -> dict:
    return {
        "sections": [
            {
                "pageSetup": {"widthPt": 595},
                "blocks": [
                    {"type": "paragraph", "paragraph": {"index": 0, "text": "摘要"}},
                    {"type": "table", "table": {"rows": []}},
                ],
            }
        ],
        "images": [],
        "headers": [],
        "footers": [],
        "comments": [],
    }


def test_graph_runs_plan_and_waits_for_approval():
    cfg = settings(workspace())
    store = RunStore(cfg)
    record = draft(store)
    graph = AgentGraph(cfg, store, FakeRegistry())

    asyncio.run(graph.run(record.run_id, template(), {"sections": []}, "", False))

    saved = store.get(record.run_id)
    assert saved is not None
    assert saved.status is RunStatus.WAITING_APPROVAL
    assert saved.approval_status == "PENDING"
    assert saved.high_count == 1
    assert saved.steps
    assert saved.plan["tools"][-1] == "dsh_compare"


def test_graph_retries_failed_tool():
    cfg = settings(workspace())
    store = RunStore(cfg)
    record = draft(store, "run-retry")
    registry = FakeRegistry(fail_table_once=True)
    graph = AgentGraph(cfg, store, registry)

    asyncio.run(graph.run(record.run_id, template(), {"sections": []}, "", False))

    saved = store.get(record.run_id)
    assert saved is not None
    assert registry.calls.count("table-format") == 2
    assert any(step.tool == "table-format" and step.status.value == "FAILED" for step in saved.steps)
    assert saved.status is RunStatus.WAITING_APPROVAL
