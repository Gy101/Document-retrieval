import shutil
from pathlib import Path

from app.config import Settings
from app.rag.service import RAGService

ROOT = Path("data") / "test-rag"


def knowledge():
    return {
        "metadata": {
            "comments": [
                {"id": "144", "text": "摘要正文 300-600 字，关键词 3-8 个", "anchorPath": "body.p[37]"}
            ],
            "sections": [
                {
                    "pageSetup": {"widthPt": 595, "heightPt": 842, "orientation": "PORTRAIT"},
                    "blocks": [
                        {
                            "type": "paragraph",
                            "paragraph": {"index": 37, "text": "摘要部分主要包括研究背景、方法与结论。"},
                        }
                    ],
                }
            ],
            "rules": [{"id": "r1", "name": "摘要字数", "pattern": "300-600", "mode": "required"}],
        }
    }


def test_ingest_and_search_with_anchor():
    settings = Settings(vector_store="memory", embedding_dim=64, data_dir=ROOT)
    service = RAGService(settings)
    assert service.ingest_template(3, knowledge()) >= 2
    assert service.has_template(3)

    hits = service.search("摘要字数 关键词", 3)
    assert hits
    assert any(hit.metadata["kind"] == "comment" for hit in hits)
    assert any(hit.metadata.get("anchor") == "body.p[37]" for hit in hits)


def test_delete_template_removes_chunks():
    settings = Settings(vector_store="memory", embedding_dim=64, data_dir=ROOT)
    service = RAGService(settings)
    service.ingest_template(9, knowledge())
    service.store.delete_template(9)
    assert not service.has_template(9)
    shutil.rmtree(ROOT, ignore_errors=True)
