from __future__ import annotations

import logging
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.agent.tools import TOOL_TITLES
from app.config import get_settings
from app.models import ApproveRequest, CreateRunResponse, RunRecord
from app.service import AgentService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger(__name__)

settings = get_settings()
service = AgentService(settings)


@asynccontextmanager
async def lifespan(_: FastAPI):
    service.recover()
    log.info("agent harness started: java=%s store=%s", settings.java_base_url, settings.data_dir)
    yield


app = FastAPI(title="Doc Format Agent Harness", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict:
    return {
        "status": "UP",
        "java": settings.java_base_url,
        "vectorStore": settings.vector_store,
        "embedding": settings.embedding_provider,
        "llm": {
            "enabled": settings.llm_enabled,
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "planner": settings.llm_planner_enabled,
            "reflect": settings.llm_reflect_enabled,
        },
        "runs": len(service.list(100)),
    }


@app.get("/api/tools")
async def tools() -> dict:
    return {"tools": service.registry.names, "titles": TOOL_TITLES}


@app.post("/api/runs", response_model=CreateRunResponse)
async def create_run(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    template_id: int = Form(...),
    custom_rules: str = Form(""),
) -> CreateRunResponse:
    if not file.filename or not file.filename.lower().endswith(".docx"):
        raise HTTPException(status_code=415, detail="只支持 .docx 文件")
    payload = await file.read()
    if len(payload) > 30 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="文件超过 30MB")

    fd, tmp_name = tempfile.mkstemp(suffix=".docx", dir=settings.upload_dir)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        tmp.write_bytes(payload)
        record = await service.create_run(
            template_id=template_id,
            source=tmp,
            file_name=file.filename,
            custom_rules=custom_rules,
        )
    except Exception as exc:  # noqa: BLE001
        log.exception("create run failed")
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        tmp.unlink(missing_ok=True)

    background.add_task(service.execute, record.run_id)
    return CreateRunResponse(run_id=record.run_id, status=record.status)


@app.get("/api/runs", response_model=list[RunRecord])
async def list_runs(limit: int = 20) -> list[RunRecord]:
    return service.list(min(max(limit, 1), 100))


@app.get("/api/runs/{run_id}", response_model=RunRecord)
async def get_run(run_id: str) -> RunRecord:
    record = service.get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="run not found")
    return record


@app.post("/api/runs/{run_id}/approve", response_model=RunRecord)
async def approve_run(run_id: str, request: ApproveRequest) -> RunRecord:
    try:
        return service.approve(run_id, request.approved, request.comment)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="run not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.delete("/api/runs/{run_id}", status_code=204)
async def delete_run(run_id: str) -> None:
    record = service.get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="run not found")
    if record.source_path:
        Path(record.source_path).unlink(missing_ok=True)
    service.store.delete(run_id)
