from __future__ import annotations

import json
import time
from dataclasses import asdict
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agent.normalize import normalize_diffs
from app.agent.planner import (
    Plan,
    apply_coverage,
    build_plan_messages,
    build_reflect_messages,
    parse_llm_plan,
    parse_reflect_decision,
    plan_for,
    rule_next_tool,
    template_summary,
)
from app.agent.tools import TOOL_TITLES, ToolRegistry
from app.config import Settings
from app.llm.client import LLMClient, LLMError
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
    candidates: list[str]
    next_tool: str
    executed: list[str]
    successful: list[str]
    attempts: dict[str, int]
    steps: list[dict[str, Any]]
    observations: list[str]
    diffs: list[dict[str, Any]]
    guidance: list[str]
    decisions: list[dict[str, Any]]
    token_used: int
    llm_tokens: int
    reflect_calls: int
    round: int
    error: str
    done: bool


class AgentGraph:
    """LangGraph implementation of plan -> decide -> act -> observe -> decide.

    The Planner chooses a candidate tool set. The Reflector then observes the
    latest tool result and chooses the next tool (or finishes). When the LLM is
    unavailable, both decisions fall back to deterministic rules so the demo
    remains usable offline.
    """

    def __init__(
        self,
        settings: Settings,
        store: RunStore,
        registry: ToolRegistry,
        llm: LLMClient | None = None,
    ):
        self.settings = settings
        self.store = store
        self.registry = registry
        self.llm = llm
        self.graph = self._build()

    def _build(self):
        workflow = StateGraph(AgentState)
        workflow.add_node("plan", self._plan)
        workflow.add_node("decide", self._decide)
        workflow.add_node("execute", self._execute)
        workflow.add_node("finalize", self._finalize)
        workflow.set_entry_point("plan")
        workflow.add_edge("plan", "decide")
        workflow.add_conditional_edges(
            "decide",
            lambda state: "execute" if state.get("next_tool") else "finalize",
            {"execute": "execute", "finalize": "finalize"},
        )
        workflow.add_edge("execute", "decide")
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
            "candidates": [],
            "next_tool": "",
            "executed": [],
            "successful": [],
            "attempts": {},
            "steps": [],
            "observations": [],
            "diffs": [],
            "guidance": [],
            "decisions": [],
            "token_used": 0,
            "llm_tokens": 0,
            "reflect_calls": 0,
            "round": 0,
            "done": False,
        }
        try:
            await self.graph.ainvoke(
                initial,
                config={"recursion_limit": max(30, self.settings.max_steps * 3 + 10)},
            )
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

    def _llm_enabled(self) -> bool:
        return bool(self.llm and self.llm.enabled)

    async def _plan(self, state: AgentState) -> dict[str, Any]:
        record = self._record(state)
        started = time.perf_counter()
        plan: Plan
        decision: dict[str, Any] | None = None
        token_used = 0
        llm_tokens = 0

        if self._llm_enabled() and self.settings.llm_planner_enabled:
            try:
                messages = build_plan_messages(
                    state["template"],
                    bool(state.get("has_rag")),
                    bool(state.get("has_rules")),
                    self.settings.max_steps,
                    self.settings.token_budget,
                    state.get("custom_rules") or "",
                )
                data, response = await self.llm.chat_json(messages)  # type: ignore[union-attr]
                plan = parse_llm_plan(
                    data,
                    self.settings.max_steps,
                    self.settings.token_budget,
                    model=response.model,
                )
                token_used += response.total_tokens
                llm_tokens += response.total_tokens
                decision = self._decision(
                    phase="plan",
                    source="llm",
                    model=response.model,
                    reason=plan.rationale,
                    tool=None,
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
            except (LLMError, ValueError, KeyError) as exc:
                if not self.settings.llm_fallback_rule_planner:
                    raise
                plan = plan_for(
                    state["template"],
                    bool(state.get("has_rag")),
                    bool(state.get("has_rules")),
                    self.settings.max_steps,
                    self.settings.token_budget,
                )
                plan.rationale = f"LLM Planner 不可用，回退规则规划：{exc}"
                plan.source = "rule-fallback"
                decision = self._decision(
                    phase="plan",
                    source="rule-fallback",
                    model=self.settings.llm_model,
                    reason=str(exc),
                    tool=None,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
        else:
            plan = plan_for(
                state["template"],
                bool(state.get("has_rag")),
                bool(state.get("has_rules")),
                self.settings.max_steps,
                self.settings.token_budget,
            )
            decision = self._decision(
                phase="plan",
                source="rule",
                model="",
                reason="LLM Planner 未启用，使用规则规划。",
                tool=None,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )

        plan = apply_coverage(
            plan,
            state["template"],
            bool(state.get("has_rules")),
            self.settings.max_steps,
        )
        record.status = RunStatus.RUNNING
        record.plan = asdict(plan)
        record.token_budget = plan.token_budget
        record.decisions = [decision] if decision else []
        record.llm_tokens = llm_tokens
        record.token_used = token_used
        record.state = {
            "phase": "planned",
            "planSource": plan.source,
            "candidates": plan.tools,
        }
        self.store.update(record)
        return {
            "plan": asdict(plan),
            "candidates": list(plan.tools),
            "next_tool": "",
            "executed": [],
            "successful": [],
            "attempts": {},
            "steps": [],
            "observations": [],
            "diffs": [],
            "guidance": [],
            "decisions": [decision] if decision else [],
            "token_used": token_used,
            "llm_tokens": llm_tokens,
            "reflect_calls": 0,
            "round": 0,
        }

    async def _decide(self, state: AgentState) -> dict[str, Any]:
        record = self._record(state)
        steps = state.get("steps") or []
        token_used = int(state.get("token_used") or 0)
        token_budget = int(state.get("plan", {}).get("token_budget") or self.settings.token_budget)
        candidates = list(state.get("candidates") or [])
        executed = list(state.get("executed") or [])
        successful = list(state.get("successful") or [])
        attempts = dict(state.get("attempts") or {})
        observations = list(state.get("observations") or [])
        decisions = list(state.get("decisions") or [])
        llm_tokens = int(state.get("llm_tokens") or 0)

        if len(steps) >= self.settings.max_steps:
            return {"next_tool": "", "done": False, "observations": [*observations, "达到最大工具步数，结束"]}
        if token_used >= token_budget:
            return {"next_tool": "", "done": False, "observations": [*observations, "token 预算耗尽，结束"]}

        failed = [tool for tool in attempted_tools(attempts) if tool not in successful]
        reflect_calls = int(state.get("reflect_calls") or 0)
        next_tool: str | None = None
        source = "rule"
        model = ""
        reason = ""
        prompt_tokens = 0
        completion_tokens = 0
        started = time.perf_counter()

        rule_tool = rule_next_tool(
            candidates=candidates,
            executed=executed,
            failed=failed,
            attempts=attempts,
            comments=bool(state["template"].get("comments")),
            max_rounds=self.settings.max_plan_rounds,
        )
        candidates_done = all(tool in executed for tool in candidates) if candidates else True
        # Free providers (Pollinations) allow only one reply every 45 seconds.
        # The default therefore executes the plan deterministically and asks the
        # LLM for one checkpoint reflection after all planned tools, or after a
        # failure. Configure llm_reflect_every_step=true for DeepSeek/Ollama.
        checkpoint = candidates_done and (bool(failed) or rule_tool is None)
        use_llm = (
            self._llm_enabled()
            and self.settings.llm_reflect_enabled
            and (
                self.settings.llm_reflect_every_step
                or (checkpoint and reflect_calls < self.settings.llm_reflect_max_calls)
            )
        )

        if use_llm:
            try:
                messages = build_reflect_messages(
                    plan=state.get("plan", {}),
                    template_summary_value=template_summary(
                        state["template"], state.get("custom_rules") or ""
                    ),
                    executed=executed,
                    successful=successful,
                    attempts=attempts,
                    observations=observations,
                    steps_remaining=max(0, self.settings.max_steps - len(steps)),
                    tokens_remaining=max(0, token_budget - token_used),
                    max_rounds=self.settings.max_plan_rounds,
                )
                data, response = await self.llm.chat_json(messages)  # type: ignore[union-attr]
                proposed, reason = parse_reflect_decision(data)
                token_used += response.total_tokens
                llm_tokens += response.total_tokens
                prompt_tokens = response.prompt_tokens
                completion_tokens = response.completion_tokens
                model = response.model
                reflect_calls += 1
                next_tool = self._validate_next_tool(
                    proposed, successful, attempts, failed
                )
                source = "llm" if next_tool is not None else "llm-finish"
                if proposed and next_tool is None:
                    reason = f"LLM 选择 {proposed}，但该工具已成功或重试超限，改为结束。{reason}".strip()
            except (LLMError, ValueError, KeyError) as exc:
                if not self.settings.llm_fallback_rule_planner:
                    raise
                source = "rule-fallback"
                reason = f"LLM Reflect 不可用，回退规则决策：{exc}"
                next_tool = rule_tool
        else:
            next_tool = rule_tool
            reason = (
                "按计划执行下一个本地检查。"
                if next_tool
                else "计划内工具已执行完毕。"
            )

        # A plan must execute at least one tool; otherwise an over-eager model
        # could finish without inspecting anything.
        if not steps and next_tool is None and candidates:
            next_tool = candidates[0]
            source = f"{source}-guard"
            reason = "首次决策不允许直接结束，先执行计划中的第一个工具。"

        decision = self._decision(
            phase="reflect",
            source=source,
            model=model,
            reason=reason or ("结束任务" if next_tool is None else f"选择 {next_tool}"),
            tool=next_tool,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
        decisions.append(decision)
        record.decisions = decisions
        record.llm_tokens = llm_tokens
        record.token_used = token_used
        record.state = {
            **record.state,
            "phase": "decided",
            "nextTool": next_tool,
            "executed": executed,
            "successful": successful,
            "attempts": attempts,
            "reflectCalls": reflect_calls,
        }
        self.store.update(record)

        new_observations = observations
        if next_tool:
            new_observations = [*observations, f"决策：下一步调用 {next_tool}"]
        return {
            "next_tool": next_tool or "",
            "decisions": decisions,
            "token_used": token_used,
            "llm_tokens": llm_tokens,
            "reflect_calls": reflect_calls,
            "observations": new_observations,
            "round": int(state.get("round") or 0) + 1,
        }

    async def _execute(self, state: AgentState) -> dict[str, Any]:
        record = self._record(state)
        tool = state.get("next_tool") or ""
        if not tool:
            return {"next_tool": ""}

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

        executed = list(state.get("executed") or [])
        if tool not in executed:
            executed.append(tool)
        successful = list(state.get("successful") or [])
        if outcome.success and tool not in successful:
            successful.append(tool)

        token_used = int(state.get("token_used") or 0) + outcome.estimated_tokens
        record.steps = self._steps(
            {**state, "steps": [*state.get("steps", []), step.model_dump(mode="json")]}
        )
        record.token_used = token_used
        record.observations = observations
        record.state = {
            **record.state,
            "phase": "executing",
            "lastTool": tool,
            "executed": executed,
            "successful": successful,
            "attempts": attempts,
        }
        self.store.update(record)

        return {
            "next_tool": "",
            "steps": [*state.get("steps", []), step.model_dump(mode="json")],
            "attempts": attempts,
            "observations": observations,
            "diffs": diffs,
            "guidance": guidance,
            "executed": executed,
            "successful": successful,
            "token_used": token_used,
        }

    def _validate_next_tool(
        self,
        proposed: str | None,
        successful: list[str],
        attempts: dict[str, int],
        failed: list[str],
    ) -> str | None:
        if proposed is None:
            return None
        if proposed in successful:
            return None
        if proposed in failed and attempts.get(proposed, 0) >= self.settings.max_plan_rounds:
            return None
        return proposed

    async def _finalize(self, state: AgentState) -> dict[str, Any]:
        record = self._record(state)
        diffs = normalize_diffs(list(state.get("diffs") or []))
        high = sum(1 for diff in diffs if diff.get("severity") == "high")
        middle = sum(1 for diff in diffs if diff.get("severity") == "middle")
        low = sum(1 for diff in diffs if diff.get("severity") == "low")
        summary = f"共发现 {len(diffs)} 处格式差异，其中高危 {high} 处、中危 {middle} 处、低危 {low} 处。"

        approval_required = (
            high >= self.settings.approval_high_threshold
            or middle >= self.settings.approval_middle_threshold
        )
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
        record.llm_tokens = int(state.get("llm_tokens") or 0)
        record.state = {
            **record.state,
            "phase": "finalized",
            "diffs": len(diffs),
            "approvalRequired": approval_required,
        }
        self.store.update(record)
        return {"diffs": diffs, "done": True}

    @staticmethod
    def _decision(
        *,
        phase: str,
        source: str,
        model: str,
        reason: str,
        tool: str | None,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        duration_ms: int = 0,
    ) -> dict[str, Any]:
        return {
            "phase": phase,
            "source": source,
            "model": model,
            "reason": reason,
            "tool": tool,
            "promptTokens": prompt_tokens,
            "completionTokens": completion_tokens,
            "durationMs": duration_ms,
        }

    @staticmethod
    def dump_plan(plan: Plan) -> str:
        return json.dumps(asdict(plan), ensure_ascii=False)


def attempted_tools(attempts: dict[str, int]) -> list[str]:
    return list(attempts)
