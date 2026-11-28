from __future__ import annotations

import asyncio

from app.agent.graph import AgentGraph
from app.agent.planner import apply_coverage, parse_llm_plan
from app.agent.tools import ToolOutcome
from app.config import Settings
from app.llm.client import LLMResponse
from app.models import RunRecord, RunStatus
from app.store import RunStore
from tests.test_graph import FakeRegistry, template, workspace


class FakeLLM:
    enabled = True

    def __init__(self):
        self.calls = 0
        self.messages: list[list[dict]] = []

    async def chat_json(self, messages, **_kwargs):
        self.calls += 1
        self.messages.append(messages)
        if self.calls == 1:
            return (
                {
                    "rationale": "只选择表格和 DSH，故意漏掉字符与段落",
                    "tools": ["table-format"],
                },
                LLMResponse(
                    content="{}",
                    model="fake-llm",
                    provider="fake",
                    prompt_tokens=100,
                    completion_tokens=20,
                    total_tokens=120,
                ),
            )
        return (
            {"action": "finish", "reason": "本地检查与 DSH 已完成"},
            LLMResponse(
                content="{}",
                model="fake-llm",
                provider="fake",
                prompt_tokens=80,
                completion_tokens=10,
                total_tokens=90,
            ),
        )


def cfg() -> Settings:
    base = workspace()
    return Settings(
        data_dir=base,
        upload_dir=base / "uploads",
        max_steps=8,
        max_plan_rounds=2,
        token_budget=10_000,
        llm_enabled=True,
        llm_planner_enabled=True,
        llm_reflect_enabled=True,
        llm_reflect_every_step=False,
        llm_reflect_max_calls=1,
        llm_min_interval_seconds=0,
    )


def test_parse_llm_plan_filters_and_forces_dsh():
    plan = parse_llm_plan(
        {"rationale": "test", "tools": ["table-format", "bogus", "table-format"]},
        max_steps=8,
        token_budget=1000,
        model="fake",
    )
    assert plan.tools[-1] == "dsh_compare"
    assert plan.tools.count("table-format") == 1
    assert "bogus" not in plan.tools


def test_apply_coverage_fills_structural_checks():
    base = parse_llm_plan({"tools": ["dsh_compare"]}, 8, 1000, "fake")
    covered = apply_coverage(base, template(), False, 8)
    assert "character-format" in covered.tools
    assert "paragraph-format" in covered.tools
    assert "table-format" in covered.tools
    assert covered.tools[-1] == "dsh_compare"
    assert covered.source.endswith("+guardrail")


def test_graph_uses_llm_plan_and_checkpoint_reflection():
    settings = cfg()
    store = RunStore(settings)
    record = RunRecord(run_id="run-llm", template_id=1, file_name="target.docx")
    store.create(record)
    llm = FakeLLM()
    graph = AgentGraph(settings, store, FakeRegistry(), llm=llm)

    asyncio.run(graph.run(record.run_id, template(), {"sections": []}, "", False))

    saved = store.get(record.run_id)
    assert saved is not None
    assert llm.calls == 2
    assert saved.plan["source"] == "llm+guardrail"
    assert saved.plan["model"] == "fake-llm"
    assert saved.decisions[0]["source"] == "llm"
    assert saved.decisions[-1]["source"] == "llm-finish"
    assert saved.llm_tokens == 210
    assert saved.status is RunStatus.COMPLETED
