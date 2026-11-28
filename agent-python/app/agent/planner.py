from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

STRATEGY_TOOLS = [
    "character-format",
    "paragraph-format",
    "numbering-format",
    "table-format",
    "image-format",
    "page-layout",
    "header-footer",
    "template-comment",
    "yaml-search",
]

TOOL_CATALOG: dict[str, str] = {
    "search_format_rules": "从模板批注、YAML 规则和规范片段中做 RAG 检索，返回可引用的要求。",
    "character-format": "比较字符级格式：字体、字号、加粗、颜色、引号字体等。",
    "paragraph-format": "比较段落级格式：对齐、缩进、行距、段前段后、样式。",
    "numbering-format": "比较章节编号、多级列表和编号样式。",
    "table-format": "比较表格整体版式、边框、底纹、表头模式；不比较行列数量。",
    "image-format": "比较图片尺寸、环绕方式和是否浮于文字下方。",
    "page-layout": "比较纸张、页边距、分栏、页面方向。",
    "header-footer": "比较页眉页脚文字、页码字段和类型。",
    "template-comment": "执行模板批注中的硬性要求，例如摘要 300-600 字、关键词 3-8 个。",
    "yaml-search": "执行当前启用的 YAML 自定义检索规则。",
    "dsh_compare": "调用大模型语义比对，综合判断跨章节、跨段落和规则无法覆盖的格式差异。",
}

PLAN_SYSTEM_PROMPT = """你是文档格式校验 Agent 的 Planner。
你的任务不是直接判断文档，而是根据模板结构选择一组最合适的校验工具。

原则：
1. 只选择真正需要的工具，避免无关的重复检查。
2. 模板含批注时，优先安排 template-comment。
3. 有 YAML 规则时，安排 yaml-search。
4. 有表格时安排 table-format；有图片时安排 image-format；有页眉页脚时安排 header-footer。
5. 最后必须安排 dsh_compare 做语义级综合比对。
6. 工具总数不能超过 max_steps。
7. 只返回 JSON，不要 Markdown，不要解释。

返回格式：
{"rationale":"一句话说明为什么选择这些工具","tools":["tool-a","tool-b"]}
"""

REFLECT_SYSTEM_PROMPT = """你是文档格式校验 Agent 的控制器。
你每次只能决定“下一步调用哪一个工具”，或者结束任务。

规则：
1. 不要重复调用已经成功的工具。
2. 工具失败时，可以在预算内重试一次，或者换一个更合适的工具。
3. 如果观察到模板有批注但还没执行 template-comment，应优先补跑。
4. 先执行本地确定性检查，最后再调用 dsh_compare 做语义综合比对。
5. 如果所有必要检查已完成，返回 finish。
5. 只返回 JSON，不要 Markdown，不要解释。

返回格式：
{"action":"tool","tool":"table-format","reason":"模板包含表格，需要检查表格版式"}
或
{"action":"finish","reason":"必要工具已执行完毕"}
"""


@dataclass
class Plan:
    rationale: str
    tools: list[str] = field(default_factory=list)
    max_steps: int = 12
    token_budget: int = 120_000
    source: str = "rule"
    model: str = ""


def _paragraphs(meta: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for section in meta.get("sections") or []:
        for block in section.get("blocks") or []:
            if block.get("type") == "paragraph" and block.get("paragraph"):
                result.append(block["paragraph"])
    return result


def template_summary(meta: dict[str, Any], custom_rules: str = "") -> dict[str, Any]:
    sections = meta.get("sections") or []
    paragraphs = _paragraphs(meta)
    tables = [
        block
        for section in sections
        for block in section.get("blocks") or []
        if block.get("type") == "table"
    ]
    comments = meta.get("comments") or []
    page_setup = sections[0].get("pageSetup") if sections else None
    return {
        "statistics": meta.get("statistics") or {},
        "sectionCount": len(sections),
        "paragraphCount": len(paragraphs),
        "tableCount": len(tables),
        "imageCount": len(meta.get("images") or []),
        "commentCount": len(comments),
        "headerCount": len(meta.get("headers") or []),
        "footerCount": len(meta.get("footers") or []),
        "hasNumbering": any(p.get("numbering") for p in paragraphs),
        "hasPageSetup": bool(page_setup),
        "sectionTitles": [
            (section.get("title") or "")[:40]
            for section in sections[:12]
            if section.get("title")
        ],
        "comments": [
            {
                "anchor": c.get("anchorPath"),
                "text": (c.get("text") or "")[:160],
            }
            for c in comments[:8]
        ],
        "customRules": (custom_rules or "")[:500],
    }


def _trim_tools(tools: list[str], max_steps: int) -> list[str]:
    if len(tools) <= max_steps:
        return tools
    required = {"dsh_compare", "template-comment", "search_format_rules"}
    trimmed = [tool for tool in tools if tool in required]
    for tool in tools:
        if len(trimmed) >= max_steps:
            break
        if tool not in trimmed:
            trimmed.append(tool)
    return [tool for tool in tools if tool in trimmed]


def plan_for(
    template: dict[str, Any],
    has_rag: bool,
    has_rules: bool,
    max_steps: int,
    token_budget: int,
) -> Plan:
    """Deterministic fallback used when the LLM planner is disabled or fails."""

    sections = template.get("sections") or []
    paragraphs = _paragraphs(template)
    tables = [
        block
        for section in sections
        for block in section.get("blocks") or []
        if block.get("type") == "table"
    ]
    images = template.get("images") or []
    comments = template.get("comments") or []
    headers = template.get("headers") or []
    footers = template.get("footers") or []
    page_setup = sections[0].get("pageSetup") if sections else None
    has_numbering = any(p.get("numbering") for p in paragraphs)

    tools: list[str] = []
    reasons: list[str] = []

    if has_rag:
        tools.append("search_format_rules")
        reasons.append("检索模板批注与规范原文作为引用依据")
    if paragraphs:
        tools.extend(["character-format", "paragraph-format"])
        reasons.append("模板包含正文段落，检查字符与段落格式")
    if has_numbering:
        tools.append("numbering-format")
        reasons.append("检测到多级编号")
    if tables:
        tools.append("table-format")
        reasons.append("模板包含表格，检查表格版式")
    if images:
        tools.append("image-format")
        reasons.append("模板包含图片，检查图片尺寸与环绕")
    if page_setup:
        tools.append("page-layout")
        reasons.append("存在页面设置，检查纸张与页边距")
    if headers or footers:
        tools.append("header-footer")
        reasons.append("存在页眉页脚，检查页码与文字")
    if comments:
        tools.append("template-comment")
        reasons.append("模板含批注，执行章节级硬性约束")
    if has_rules:
        tools.append("yaml-search")
        reasons.append("执行已启用的 YAML 检索规则")

    tools.append("dsh_compare")
    reasons.append("最后调用 DSH 做语义对齐与全量差异判断")

    tools = _trim_tools(tools, max_steps)
    return Plan(
        rationale="；".join(reasons) + "。",
        tools=tools,
        max_steps=max_steps,
        token_budget=token_budget,
        source="rule",
    )


def structure_tools(template: dict[str, Any], has_rules: bool) -> list[str]:
    """Deterministic coverage guardrails for an LLM plan.

    The Planner is allowed to choose the strategy and rationale, but a missing
    local check should not silently disappear because the model overlooked a
    structural signal. This keeps the agent useful while leaving ordering and
    extra tools to the LLM.
    """

    sections = template.get("sections") or []
    paragraphs = _paragraphs(template)
    tables = [
        block
        for section in sections
        for block in section.get("blocks") or []
        if block.get("type") == "table"
    ]
    tools: list[str] = []
    if paragraphs:
        tools.extend(["character-format", "paragraph-format"])
    if any(p.get("numbering") for p in paragraphs):
        tools.append("numbering-format")
    if tables:
        tools.append("table-format")
    if template.get("images"):
        tools.append("image-format")
    if sections and sections[0].get("pageSetup"):
        tools.append("page-layout")
    if template.get("headers") or template.get("footers"):
        tools.append("header-footer")
    if template.get("comments"):
        tools.append("template-comment")
    if has_rules:
        tools.append("yaml-search")
    return tools


def apply_coverage(
    plan: Plan,
    template: dict[str, Any],
    has_rules: bool,
    max_steps: int,
) -> Plan:
    required = structure_tools(template, has_rules)
    merged = [tool for tool in plan.tools if tool != "dsh_compare"]
    missing = [tool for tool in required if tool not in merged]
    for tool in missing:
        if tool not in merged:
            merged.append(tool)
    if "dsh_compare" not in merged:
        merged.append("dsh_compare")
    merged = _trim_tools(merged, max_steps)
    if missing:
        plan.source = f"{plan.source}+guardrail"
        plan.rationale = (
            plan.rationale.rstrip("。")
            + "；结构覆盖补齐："
            + "、".join(missing)
            + "。"
        )
        plan.tools = merged
    return plan


def build_plan_messages(
    template: dict[str, Any],
    has_rag: bool,
    has_rules: bool,
    max_steps: int,
    token_budget: int,
    custom_rules: str = "",
) -> list[dict[str, str]]:
    summary = template_summary(template, custom_rules)
    tool_lines = "\n".join(f"- {name}: {desc}" for name, desc in TOOL_CATALOG.items())
    user = (
        f"模板结构：\n{json.dumps(summary, ensure_ascii=False)}\n\n"
        f"RAG 可用：{has_rag}\nYAML 规则启用：{has_rules}\n"
        f"max_steps={max_steps}, token_budget={token_budget}\n\n"
        f"可用工具：\n{tool_lines}\n\n"
        "请选择 1 到 max_steps 个工具，必须包含 dsh_compare。"
    )
    return [
        {"role": "system", "content": PLAN_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def parse_llm_plan(
    data: dict[str, Any],
    max_steps: int,
    token_budget: int,
    model: str = "",
) -> Plan:
    raw_tools = data.get("tools")
    if not isinstance(raw_tools, list):
        raise ValueError("planner JSON 缺少 tools 数组")
    allowed = set(TOOL_CATALOG)
    tools: list[str] = []
    for item in raw_tools:
        if isinstance(item, str) and item in allowed and item not in tools:
            tools.append(item)
    if "dsh_compare" not in tools:
        tools.append("dsh_compare")
    if not tools:
        raise ValueError("planner 没有选择任何有效工具")
    tools = _trim_tools(tools, max_steps)
    rationale = str(data.get("rationale") or "LLM 根据模板结构选择了校验工具。").strip()
    return Plan(
        rationale=rationale[:1000],
        tools=tools,
        max_steps=max_steps,
        token_budget=token_budget,
        source="llm",
        model=model,
    )


def build_reflect_messages(
    *,
    plan: dict[str, Any],
    template_summary_value: dict[str, Any],
    executed: list[str],
    successful: list[str],
    attempts: dict[str, int],
    observations: list[str],
    steps_remaining: int,
    tokens_remaining: int,
    max_rounds: int,
) -> list[dict[str, str]]:
    tool_lines = "\n".join(f"- {name}: {desc}" for name, desc in TOOL_CATALOG.items())
    payload = {
        "plan": plan,
        "template": template_summary_value,
        "executedTools": executed,
        "successfulTools": successful,
        "attempts": attempts,
        "maxRetryRounds": max_rounds,
        "observations": [o[:1200] for o in observations[-12:]],
        "stepsRemaining": steps_remaining,
        "tokensRemaining": tokens_remaining,
        "availableTools": TOOL_CATALOG,
    }
    user = (
        "当前状态：\n"
        + json.dumps(payload, ensure_ascii=False)
        + "\n\n请决定下一步。只能从 availableTools 中选择一个工具，或返回 finish。"
    )
    return [
        {"role": "system", "content": REFLECT_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def parse_reflect_decision(data: dict[str, Any]) -> tuple[str | None, str]:
    action = str(data.get("action") or "").strip().lower()
    reason = str(data.get("reason") or "").strip()
    if action == "finish":
        return None, reason[:1000]
    tool = str(data.get("tool") or "").strip()
    if not tool:
        raise ValueError("reflect JSON 缺少 tool")
    if tool not in TOOL_CATALOG:
        raise ValueError(f"未知工具: {tool}")
    return tool, reason[:1000]


def rule_next_tool(
    *,
    candidates: list[str],
    executed: list[str],
    failed: list[str],
    attempts: dict[str, int],
    comments: bool,
    max_rounds: int,
) -> str | None:
    for tool in candidates:
        if tool not in executed:
            return tool
    for tool in failed:
        if attempts.get(tool, 0) < max_rounds:
            return tool
    if comments and "template-comment" not in executed:
        return "template-comment"
    return None
