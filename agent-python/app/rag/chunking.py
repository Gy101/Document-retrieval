from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Chunk:
    chunk_id: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


def _paragraph_text(block: dict[str, Any]) -> str:
    paragraph = block.get("paragraph") or {}
    return str(paragraph.get("text") or "").strip()


def chunk_knowledge(template_id: int, knowledge: dict[str, Any]) -> list[Chunk]:
    """Turn template metadata/rules/comments into citation-friendly chunks.

    Every chunk keeps a stable anchor so an answer can cite body.p[n] or a
    comment id instead of returning an unsourced paragraph.
    """
    metadata = knowledge.get("metadata") or {}
    chunks: list[Chunk] = []

    for comment in metadata.get("comments") or []:
        text = str(comment.get("text") or "").strip()
        if not text:
            continue
        anchor = comment.get("anchorPath") or f"body.p[{comment.get('paragraphIndex', 0)}]"
        chunks.append(
            Chunk(
                chunk_id=f"tpl:{template_id}:comment:{comment.get('id')}",
                text=f"模板批注：{text}",
                metadata={
                    "template_id": template_id,
                    "kind": "comment",
                    "comment_id": str(comment.get("id")),
                    "anchor": anchor,
                    "author": comment.get("author") or "",
                },
            )
        )

    for rule in knowledge.get("rules") or []:
        text = " ".join(
            str(rule.get(key) or "")
            for key in ("name", "pattern", "mode", "scope", "severity", "message", "suggestion")
        ).strip()
        if not text:
            continue
        chunks.append(
            Chunk(
                chunk_id=f"tpl:{template_id}:rule:{rule.get('id')}",
                text=f"模板检索规则：{text}",
                metadata={
                    "template_id": template_id,
                    "kind": "rule",
                    "rule_id": str(rule.get("id")),
                    "anchor": "template.rule",
                },
            )
        )

    for section_index, section in enumerate(metadata.get("sections") or []):
        section_title = f"第 {section_index + 1} 节"
        paragraph_counter = 0
        for block in section.get("blocks") or []:
            if block.get("type") != "paragraph":
                continue
            text = _paragraph_text(block)
            if not text:
                continue
            paragraph_index = block.get("paragraph", {}).get("index", paragraph_counter)
            paragraph_counter += 1
            if len(text) < 8:
                continue
            chunks.append(
                Chunk(
                    chunk_id=f"tpl:{template_id}:p:{paragraph_index}",
                    text=text,
                    metadata={
                        "template_id": template_id,
                        "kind": "paragraph",
                        "anchor": f"body.p[{paragraph_index}]",
                        "section": section_title,
                    },
                )
            )

    page_setup = None
    sections = metadata.get("sections") or []
    if sections:
        page_setup = sections[0].get("pageSetup")
    if page_setup:
        chunks.append(
            Chunk(
                chunk_id=f"tpl:{template_id}:page-setup",
                text=(
                    "页面设置："
                    f"宽 {page_setup.get('widthPt')}pt，高 {page_setup.get('heightPt')}pt，"
                    f"上 {page_setup.get('topMarginPt')}pt，下 {page_setup.get('bottomMarginPt')}pt，"
                    f"左 {page_setup.get('leftMarginPt')}pt，右 {page_setup.get('rightMarginPt')}pt，"
                    f"方向 {page_setup.get('orientation')}"
                ),
                metadata={
                    "template_id": template_id,
                    "kind": "page_setup",
                    "anchor": "section[0].pageSetup",
                },
            )
        )

    return chunks


def split_text(text: str, size: int = 600, overlap: int = 100) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks
