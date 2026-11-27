from __future__ import annotations

import json
import threading
from pathlib import Path

from app.config import Settings
from app.models import RunRecord, utc_now


class RunStore:
    """Small durable store for agent runs.

    PostgreSQL is used for RAG/chunks; run snapshots are JSON files so the demo
    can restart without a database. The interface mirrors a future SQL store.
    """

    def __init__(self, settings: Settings):
        self.root = settings.data_dir / "runs"
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _path(self, run_id: str) -> Path:
        return self.root / f"{run_id}.json"

    def create(self, record: RunRecord) -> RunRecord:
        with self._lock:
            self._write(record)
            return record

    def get(self, run_id: str) -> RunRecord | None:
        path = self._path(run_id)
        if not path.is_file():
            return None
        with self._lock:
            return RunRecord.model_validate_json(path.read_text(encoding="utf-8"))

    def update(self, record: RunRecord) -> RunRecord:
        with self._lock:
            record.updated_at = utc_now()
            self._write(record)
            return record

    def list(self, limit: int = 20) -> list[RunRecord]:
        files = sorted(self.root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        records: list[RunRecord] = []
        for path in files[:limit]:
            try:
                records.append(RunRecord.model_validate_json(path.read_text(encoding="utf-8")))
            except Exception:
                continue
        return records

    def delete(self, run_id: str) -> None:
        with self._lock:
            self._path(run_id).unlink(missing_ok=True)

    def _write(self, record: RunRecord) -> None:
        path = self._path(record.run_id)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(record.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(path)
