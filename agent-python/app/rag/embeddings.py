from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod

import httpx
import numpy as np

from app.config import Settings

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")


def tokenize(text: str) -> list[str]:
    """Lightweight tokenizer for Chinese/English lexical scoring."""
    raw = _TOKEN_RE.findall(text.lower())
    tokens = list(raw)
    # Chinese bigrams improve recall without a segmentation dependency.
    chinese = [token for token in raw if len(token) == 1 and "\u4e00" <= token <= "\u9fff"]
    tokens.extend("".join(pair) for pair in zip(chinese, chinese[1:]))
    return tokens


class Embedder(ABC):
    dim: int

    @abstractmethod
    def embed(self, texts: list[str]) -> np.ndarray:
        raise NotImplementedError


class HashEmbedder(Embedder):
    """Deterministic local embedding.

    This is deliberately dependency-free so tests and demos work without an API
    key. Production can switch to OpenAI/BGE through DOC_AGENT_EMBEDDING_PROVIDER.
    """

    def __init__(self, dim: int = 256):
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        matrix = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for token in tokenize(text):
                digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
                index = int.from_bytes(digest[:4], "little") % self.dim
                sign = 1.0 if digest[4] % 2 == 0 else -1.0
                matrix[row, index] += sign
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return matrix / norms


class OpenAIEmbedder(Embedder):
    def __init__(self, settings: Settings):
        self.dim = settings.embedding_dim
        self.model = settings.embedding_model
        self.api_key = settings.openai_api_key
        self.base_url = settings.openai_base_url.rstrip("/")

    def embed(self, texts: list[str]) -> np.ndarray:
        if not self.api_key:
            raise RuntimeError("DOC_AGENT_OPENAI_API_KEY 未配置")
        response = httpx.post(
            f"{self.base_url}/embeddings",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": self.model, "input": texts},
            timeout=60.0,
        )
        response.raise_for_status()
        data = response.json()["data"]
        matrix = np.asarray([item["embedding"] for item in data], dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return matrix / norms


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider.lower() == "openai":
        return OpenAIEmbedder(settings)
    return HashEmbedder(settings.embedding_dim)
