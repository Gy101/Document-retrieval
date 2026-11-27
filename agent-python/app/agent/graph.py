from __future__ import annotations

import json
import time
from dataclasses import asdict
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agent.normalize import normalize_diffs
from app.agent.planner import Plan, plan_for
from app.agent.tools import TOOL_TITLES, ToolRegistry
from app.config import Settings
from app.models import AgentStep, RunRecord, RunStatus, StepStatus
from app.store import RunStore


class AgentState(TypedDict, total=False):
    run_id: str
    template: dict[str, Any]
    target: dict[str, Any]
    custom_rules: str
    has_rag: bool
    has_rules: bool
    plan: dict[str, Any]
    pending: list[str]
    attempts: dict[str, int]
    steps: list[dict[str, Any]]
    observations: list[str]
    diffs: list[dict[str, Any]]
    guidance: list[str]
    token_used: int
    round: int
    error: str
    done: bool


class AgentGraph:
    """LangGraph implementation of plan -> act -> observe -> replan -> finalize."""

    def __init__(self, settings: Settings, store: RunStore, registry: ToolRegistry):
        self.settings = settings
        self.store = store
        self.registry = registry
        self.graph = self._build()

    def _build(self):
        workflow = StateGraph(AgentState)
        workflow.add_node("plan", self._plan)
        workflow.add_node("execute", self._execute)
        workflow.add_node("reflect", self._reflect)
        workflow.add_node("finalize", self._finalize)
        workflow.set_entry_point("plan")
        workflow.add_edge("plan", "execute")
        workflow.add_conditional_edges(
            "execute",
            lambda state: "execute" if state.get("pending") else "reflect",
            {"execute": "execute", "reflect": "reflect"},
        )
        workflow.add_conditional_edges(
            "reflect",
            lambda state: "execute" if state.get("pending") else "finalize",
            {"execute": "execute", "finalize": "finalize"},
        )
        workflow.add_edge("finalize", END)
        return workflow.compile()

    async def run(
        self,
        run_id: str,
        template: dict[str, Any],
        target: dict[str, Any],
        custom_rules: str,
        has_rules: bool,
    ) -> None:
        record = self.store.get(run_id)
        if not record:
            return
        initial: AgentState = {
            "run_id": run_id,
            "template": template,
            "target": target,
            "custom_rules": custom_rules,
            "has_rag": self.registry.rag.has_template(record.template_id),
            "has_rules": has_rules,
            "pending": [],
            "attempts": {},
            "steps": [],
            "observations": [],
            "diffs": [],
            "guidance": [],
            "token_used": 0,
            "round": 0,
            "done": False,
        }
        try:
            await self.graph.ainvoke(initial)
        except Exception as exc:  # noqa: BLE001
            record = self.store.get(run_id) or record
            record.status = RunStatus.FAILED
            record.error = str(exc)
            record.approval_status = "NONE"
            self.store.update(record)

    def _record(self, state: AgentState) -> RunRecord:
        record = self.store.get(state["run_id"])
        if record is None:
            raise RuntimeError(f"run not found: {state['run_id']}")
        return record

    def _steps(self, state: AgentState) -> list[AgentStep]:
        return [AgentStep.model_validate(step) for step in state.get("steps", [])]

    async def _plan(self, state: AgentState) -> dict[str, Any]:
        record = self._record(state)
        plan: Plan = plan_for(
            state["template"],
            bool(state.get("has_rag")),
            bool(state.get("has_rules")),
            self.settings.max_steps,
            self.settings.token_budget,
        )
        record.status = RunStatus.RUNNING
        record.plan = asdict(plan)
        record.token_budget = plan.token_budget
        record.state = {"phase": "planned", "pending": plan.tools}
        self.store.update(record)
        return {
            "plan": asdict(plan),
            "pending": list(plan.tools),
            "round": 0,
            "steps": [],
            "attempts": {},
            "observations": [],
            "diffs": [],
            "guidance": [],
            "token_used": 0,
        }

    async def _execute(self, state: AgentState) -> dict[str, Any]:
        record = self._record(state)
        pending = list(state.get("pending") or [])
        if not pending:
            return {}

        token_used = int(state.get("token_used") or 0)
        if token_used >= int(state.get("plan", {}).get("token_budget") or self.settings.token_budget):
            return {"pending": [], "observations": [*state.get("observations", []), "token 预算耗尽，提前结束"]}

        tool = pending.pop(0)
        started = time.perf_counter()
        outcome = await self.registry.execute(
            tool,
            record.template_id,
            state["template"],
            state["target"],
            state.get("custom_rules") or "",
            list(state.get("guidance") or []),
        )
        duration_ms = int((time.perf_counter() - started) * 1000)

        step = AgentStep(
            seq=len(state.get("steps") or []) + 1,
            tool=tool,
            title=TOOL_TITLES.get(tool, tool),
            status=StepStatus.OK if outcome.success else StepStatus.FAILED,
            input_summary=f"处理模板 {record.template_id}",
            observation=outcome.observation,
            diff_count=len(outcome.diffs),
            duration_ms=duration_ms,
            estimated_tokens=outcome.estimated_tokens,
        )

        attempts = dict(state.get("attempts") or {})
        attempts[tool] = attempts.get(tool, 0) + 1
        observations = list(state.get("observations") or [])
        if outcome.error:
            observations.append(f"{tool}: {outcome.error}")
        else:
            observations.append(f"{tool}: {outcome.observation}")

        diffs = list(state.get("diffs") or [])
        diffs.extend(outcome.diffs)
        guidance = list(state.get("guidance") or [])
        if outcome.guidance:
            guidance.append(outcome.guidance)

        token_used += outcome.estimated_tokens
        record = self._record(state)
        record.steps = self._steps({**state, "steps": [*state.get("steps", []), step.model_dump(mode="json")]})
        record.token_used = token_used
        record.observations = observations
        record.state = {
            **record.state,
            "phase": "executing",
            "pending": pending,
            "attempts": attempts,
            "round": state.get("round", 0),
        }
        self.store.update(record)

        return {
            "pending": pending,
            "steps": [*state.get("steps", []), step.model_dump(mode="json")],
            "attempts": attempts,
            "observations": observations,
            "diffs": diffs,
            "guidance": guidance,
            "token_used": token_used,
        }

    async def _reflect(self, state: AgentState) -> dict[str, Any]:
        record = self._record(state)
        attempts = dict(state.get("attempts") or {})
        pending: list[str] = []
        max_retry_rounds = max(1, self.settings.max_plan_rounds)

        steps = state.get("steps") or []
        for tool, count in attempts.items():
            last = next((step for step in reversed(steps) if step.get("tool") == tool), None)
            failed = last is not None and last.get("status") == StepStatus.FAILED.value
            if failed and count < max_retry_rounds and tool not in (state.get("pending") or []):
                pending.append(tool)

        executed = {step["tool"] for step in state.get("steps", [])}
        if state["template"].get("comments") and "template-comment" not in executed and "template-comment" not in pending:
            pending.append("template-comment")
            attempts.setdefault("template-comment", 0)
            observations = list(state.get("observations") or [])
            observations.append("观察到模板包含批注，补跑 template-comment")
        else:
            observations = list(state.get("observations") or [])

        record = self._record(state)
        record.state = {
            **record.state,
            "phase": "reflected",
            "pending": pending,
            "attempts": attempts,
        }
        self.store.update(record)
        return {
            "pending": pending,
            "attempts": attempts,
            "observations": observations,
            "round": int(state.get("round") or 0) + 1,
        }

    async def _finalize(self, state: AgentState) -> dict[str, Any]:
        record = self._record(state)
        diffs = normalize_diffs(list(state.get("diffs") or []))
        high = sum(1 for diff in diffs if diff.get("severity") == "high")
        middle = sum(1 for diff in diffs if diff.get("severity") == "middle")
        low = sum(1 for diff in diffs if diff.get("severity") == "low")
        summary = f"共发现 {len(diffs)} 处格式差异，其中高危 {high} 处、中危 {middle} 处、低危 {low} 处。"

        approval_required = high >= self.settings.approval_high_threshold or middle >= self.settings.approval_middle_threshold
        reason = ""
        if approval_required:
            reason = f"发现 {high} 处高危、{middle} 处中危差异，达到人工审批阈值，结果暂未写入。"
            record.status = RunStatus.WAITING_APPROVAL
            record.approval_status = "PENDING"
        else:
            record.status = RunStatus.COMPLETED
            record.approval_status = "NOT_REQUIRED"

        record.diffs = diffs
        record.summary = summary
        record.high_count = high
        record.middle_count = middle
        record.low_count = low
        record.approval_required = approval_required
        record.approval_reason = reason
        record.token_used = int(state.get("token_used") or 0)
        record.state = {
            **record.state,
            "phase": "finalized",
            "diffs": len(diffs),
            "approvalRequired": approval_required,
        }
        self.store.update(record)
        return {"diffs": diffs, "done": True}

    @staticmethod
    def dump_plan(plan: Plan) -> str:
        return json.dumps(asdict(plan), ensure_ascii=False)
