from __future__ import annotations

from pathlib import Path

from mcp.server.mcpserver import MCPServer

from app.config import get_settings
from app.service import AgentService

settings = get_settings()
service = AgentService(settings)
mcp = MCPServer("doc-format-agent")


@mcp.tool()
async def validate_document(template_id: int, file_path: str, custom_rules: str = "") -> dict:
    """Run the document format agent for a local .docx file.

    The returned run may be COMPLETED or WAITING_APPROVAL. Use approve_run when
    human review is required.
    """
    path = Path(file_path)
    if not path.is_file() or path.suffix.lower() != ".docx":
        return {"error": f"docx not found: {file_path}"}
    record = await service.create_run(template_id, path, path.name, custom_rules)
    await service.execute(record.run_id)
    final = service.get(record.run_id)
    return final.model_dump(mode="json") if final else {"error": "run disappeared"}


@mcp.tool()
async def get_run(run_id: str) -> dict:
    """Get plan, trace, budget and diffs for an agent run."""
    record = service.get(run_id)
    return record.model_dump(mode="json") if record else {"error": "run not found"}


@mcp.tool()
async def approve_run(run_id: str, approved: bool, comment: str = "") -> dict:
    """Approve or reject a run waiting at the human-in-the-loop gate."""
    try:
        record = service.approve(run_id, approved, comment)
    except (KeyError, ValueError) as exc:
        return {"error": str(exc)}
    return record.model_dump(mode="json")


@mcp.tool()
async def search_knowledge(template_id: int, query: str, limit: int = 5) -> dict:
    """Search template comments, rules and paragraphs in the retrieval index."""
    hits = service.rag.search(query, template_id, limit)
    return {
        "hits": [
            {
                "text": hit.text,
                "anchor": hit.metadata.get("anchor"),
                "kind": hit.metadata.get("kind"),
                "score": round(hit.score, 4),
            }
            for hit in hits
        ]
    }


if __name__ == "__main__":
    mcp.run(
        transport=settings.mcp_transport,
        host=settings.mcp_host,
        port=settings.mcp_port,
    )
