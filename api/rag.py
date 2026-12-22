"""RAG: 보호자 질문과 비슷한 AI Hub 반려견 상담 자료를 찾습니다."""

import threading
from typing import Protocol

from .db import Repository


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class BGEM3Embedder:
    """BAAI/bge-m3 (1024차원). 처음 쓸 때 한 번만 불러옵니다.

    GPU(CUDA)가 있으면 fp16으로 올리고, 없으면 CPU로 돌립니다.
    """

    def __init__(self, model_name: str = "BAAI/bge-m3") -> None:
        self.model_name = model_name
        self._model = None
        self._lock = threading.Lock()  # 미리 불러오기와 첫 상담이 겹쳐도 한 번만 불러옵니다 (GPU 메모리 보호)

    def _load(self):
        with self._lock:
            return self._load_once()

    def _load_once(self):
        if self._model is None:
            import torch
            from sentence_transformers import SentenceTransformer

            device = "cuda" if torch.cuda.is_available() else "cpu"
            model = SentenceTransformer(self.model_name, device=device)
            if device == "cuda":
                model = model.half()
            self._model = model
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = self._load().encode(texts, normalize_embeddings=True, batch_size=16)
        return [v.tolist() for v in vectors]


def search_vet_docs(query: str, repo: Repository, embedder: Embedder,
                    k: int = 4, min_score: float = 0.55) -> dict:
    """유사도가 min_score보다 낮은 자료는 버립니다. 하나도 없으면 found=False."""
    [vector] = embedder.embed([query])
    docs = [d for d in repo.search_docs(vector, k) if d["score"] >= min_score]
    return {
        "found": bool(docs),
        "docs": [
            {
                "doc_id": d["id"],
                "title": d["title"],
                "question": d.get("question"),
                "answer": d["answer"],
                "source": d["source_name"],
                "url": d.get("source_url"),
                "score": round(float(d["score"]), 3),
            }
            for d in docs
        ],
    }
