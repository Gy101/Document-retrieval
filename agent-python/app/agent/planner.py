from __future__ import annotations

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


@dataclass
class Plan:
    rationale: str
    tools: list[str] = field(default_factory=list)
    max_steps: int = 12
    token_budget: int = 120_000


def _paragraphs(meta: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for section in meta.get("sections") or []:
        for block in section.get("blocks") or []:
            if block.get("type") == "paragraph" and block.get("paragraph"):
                result.append(block["paragraph"])
    return result


def plan_for(
    template: dict[str, Any],
    has_rag: bool,
    has_rules: bool,
    max_steps: int,
    token_budget: int,
) -> Plan:
    sections = template.get("sections") or []
    paragraphs = _paragraphs(template)
    tables = [block for section in sections for block in section.get("blocks") or [] if block.get("type") == "table"]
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

    # Keep the most important tools when a very small budget is configured.
    if len(tools) > max_steps:
        keep = {"search_format_rules", "dsh_compare", "template-comment"}
        trimmed = [tool for tool in tools if tool in keep]
        for tool in tools:
            if len(trimmed) >= max_steps:
                break
            if tool not in trimmed:
                trimmed.append(tool)
        tools = [tool for tool in tools if tool in trimmed]

    return Plan(
        rationale="；".join(reasons) + "。",
        tools=tools,
        max_steps=max_steps,
        token_budget=token_budget,
    )
