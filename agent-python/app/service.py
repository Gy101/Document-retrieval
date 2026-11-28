from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any

from app.agent.graph import AgentGraph
from app.agent.tools import ToolRegistry
from app.config import Settings
from app.llm.client import LLMClient
from app.models import RunRecord, RunStatus
from app.rag.service import RAGService
from app.store import RunStore
from app.tools.java_client import JavaClient, JavaToolError

log = logging.getLogger(__name__)


class AgentService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.store = RunStore(settings)
        self.java = JavaClient(settings)
        self.rag = RAGService(settings)
        self.registry = ToolRegistry(self.java, self.rag)
        self.llm = LLMClient(settings)
        self.graph = AgentGraph(settings, self.store, self.registry, self.llm)

    async def create_run(
        self,
        template_id: int,
        source: Path,
        file_name: str,
        custom_rules: str = "",
    ) -> RunRecord:
        run_id = uuid.uuid4().hex
        target_path = self.settings.upload_dir / f"{run_id}.docx"
        target_path.write_bytes(source.read_bytes())

        template = await self.java.template_metadata(template_id)
        knowledge = await self.java.template_knowledge(template_id)
        target = await self.java.parse_docx(target_path, file_name)

        rules = knowledge.get("rules") or []
        self.rag.ingest_template(template_id, knowledge)

        record = RunRecord(
            run_id=run_id,
            template_id=template_id,
            file_name=file_name,
            source_path=str(target_path),
            custom_rules=custom_rules,
        )
        record.token_budget = self.settings.token_budget
        record.plan = {"availableTools": self.registry.names}
        record.state = {
            "phase": "queued",
            "hasRules": bool(rules),
            "rulesSource": knowledge.get("rulesSource"),
        }
        self.store.create(record)
        log.info("created run %s template=%s rules=%s", run_id, template_id, len(rules))
        return record

    async def execute(self, run_id: str) -> None:
        record = self.store.get(run_id)
        if record is None:
            return
        try:
            template = await self.java.template_metadata(record.template_id)
            knowledge = await self.java.template_knowledge(record.template_id)
            target = await self.java.parse_docx(Path(record.source_path), record.file_name)
            rules = knowledge.get("rules") or []
            self.rag.ingest_template(record.template_id, knowledge)
            await self.graph.run(
                run_id,
                template,
                target,
                record.custom_rules,
                bool(rules),
            )
        except JavaToolError as exc:
            record = self.store.get(run_id) or record
            record.status = RunStatus.FAILED
            record.error = str(exc)
            self.store.update(record)
        except Exception as exc:  # noqa: BLE001
            log.exception("run %s failed", run_id)
            record = self.store.get(run_id) or record
            record.status = RunStatus.FAILED
            record.error = str(exc)
            self.store.update(record)

    def get(self, run_id: str) -> RunRecord | None:
        return self.store.get(run_id)

    def list(self, limit: int = 20) -> list[RunRecord]:
        return self.store.list(limit)

    def approve(self, run_id: str, approved: bool, comment: str = "") -> RunRecord:
        record = self.store.get(run_id)
        if record is None:
            raise KeyError(run_id)
        if record.status is not RunStatus.WAITING_APPROVAL:
            raise ValueError(f"run is {record.status.value}, not waiting for approval")
        record.approval_status = "APPROVED" if approved else "REJECTED"
        record.approval_comment = comment
        record.status = RunStatus.COMPLETED if approved else RunStatus.REJECTED
        record.state = {
            **record.state,
            "phase": "approved" if approved else "rejected",
            "approved": approved,
        }
        return self.store.update(record)

    def recover(self) -> None:
        """On process restart, mark unfinished non-approval runs as failed.

        WAITING_APPROVAL runs are intentionally kept: they are durable state and
        can still be approved after a restart.
        """
        for record in self.store.list(100):
            if record.status is RunStatus.RUNNING:
                record.status = RunStatus.FAILED
                record.error = "Agent 服务重启，运行中断"
                self.store.update(record)


