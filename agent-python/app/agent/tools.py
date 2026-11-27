from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from app.rag.service import RAGService
from app.tools.java_client import JavaClient, JavaToolError

TOOL_TITLES = {
    "search_format_rules": "规范检索",
    "character-format": "字符格式",
    "paragraph-format": "段落格式",
    "numbering-format": "编号格式",
    "table-format": "表格格式",
    "image-format": "图片格式",
    "page-layout": "页面布局",
    "header-footer": "页眉页脚",
    "template-comment": "模板批注",
    "yaml-search": "YAML 检索",
    "dsh_compare": "DSH 语义比对",
}


@dataclass
class ToolOutcome:
    success: bool
    observation: str
    diffs: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    estimated_tokens: int = 0
    guidance: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class ToolRegistry:
    def __init__(self, java: JavaClient, rag: RAGService):
        self.java = java
        self.rag = rag

    @property
    def names(self) -> list[str]:
        return list(TOOL_TITLES)

    async def execute(
        self,
        name: str,
        template_id: int,
        template: dict[str, Any],
        target: dict[str, Any],
        custom_rules: str,
        guidance: list[str],
    ) -> ToolOutcome:
        try:
            if name == "search_format_rules":
                hits = self.rag.search("摘要 正文 关键词 表格 页眉 页脚 格式要求", template_id)
                if not hits:
                    return ToolOutcome(True, "未检索到额外规范片段", estimated_tokens=30)
                preview = "；".join(hit.text.replace("\n", " ")[:90] for hit in hits[:3])
                return ToolOutcome(
                    True,
                    f"检索到 {len(hits)} 条规范片段：{preview}",
                    estimated_tokens=60,
                    metadata={"hits": [asdict(hit) for hit in hits]},
                )
            if name == "dsh_compare":
                result = await self.java.compare(template, target, custom_rules, guidance)
                diffs = list(result.get("diffs") or [])
                return ToolOutcome(
                    True,
                    f"DSH 比对返回 {len(diffs)} 条差异",
                    diffs=diffs,
                    estimated_tokens=500,
                    metadata={"rawSummary": result.get("summary")},
                )
            result = await self.java.run_strategy(name, template, target, custom_rules)
            diffs = list(result.get("diffs") or [])
            dimension = result.get("dimension") or name
            return ToolOutcome(
                True,
                f"{dimension}发现 {len(diffs)} 条差异",
                diffs=diffs,
                estimated_tokens=40,
                guidance=str(result.get("guidance") or ""),
            )
        except JavaToolError as exc:
            return ToolOutcome(False, "工具调用失败，等待重规划", error=str(exc), estimated_tokens=20)
        except Exception as exc:  # noqa: BLE001
            return ToolOutcome(False, "工具异常，等待重规划", error=str(exc), estimated_tokens=20)
