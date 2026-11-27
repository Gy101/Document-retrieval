from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from app.config import Settings


class JavaToolError(RuntimeError):
    pass


class JavaClient:
    """Typed client for the Java document engine's internal tool API."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._headers = {"X-Internal-Token": settings.java_internal_token}

    def _url(self, path: str) -> str:
        return self.settings.java_base_url.rstrip("/") + path

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        async with httpx.AsyncClient(timeout=self.settings.java_timeout_seconds) as client:
            try:
                response = await client.request(
                    method, self._url(path), headers=self._headers, **kwargs
                )
            except httpx.HTTPError as exc:
                raise JavaToolError(f"Java 工具不可达: {exc}") from exc
        if response.status_code >= 400:
            raise JavaToolError(
                f"Java 工具 {path} 返回 {response.status_code}: {response.text[:500]}"
            )
        return response.json()

    async def parse_docx(self, path: Path, file_name: str | None = None) -> dict[str, Any]:
        with path.open("rb") as handle:
            files = {
                "file": (
                    file_name or path.name,
                    handle,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            }
            return await self._request("POST", "/api/internal/tools/parse", files=files)

    async def template_metadata(self, template_id: int) -> dict[str, Any]:
        return await self._request("GET", f"/api/internal/tools/templates/{template_id}/metadata")

    async def template_knowledge(self, template_id: int) -> dict[str, Any]:
        return await self._request("GET", f"/api/internal/tools/templates/{template_id}/knowledge")

    async def run_strategy(
        self,
        strategy: str,
        template: dict[str, Any],
        target: dict[str, Any],
        custom_rules: str = "",
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/api/internal/tools/strategies",
            json={
                "strategy": strategy,
                "template": template,
                "target": target,
                "customRules": custom_rules,
            },
        )

    async def compare(
        self,
        template: dict[str, Any],
        target: dict[str, Any],
        custom_rules: str,
        guidance: list[str],
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/api/internal/tools/compare",
            json={
                "template": template,
                "target": target,
                "customRules": custom_rules,
                "promptGuidance": guidance,
            },
        )
