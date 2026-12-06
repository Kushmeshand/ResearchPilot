"""Persistent local ChromaDB vector storage for ResearchPilot."""

from pathlib import Path
from typing import Any

import chromadb

from backend.app.models.schemas import RetrievedChunkSchema
from backend.app.services.chunking import TextChunk


def _build_where_filter(
    *,
    paper_ids: list[int] | None = None,
    project_id: int | None = None,
) -> dict[str, Any] | None:
    if paper_ids:
        if len(paper_ids) == 1:
            return {"paper_id": paper_ids[0]}
        return {"paper_id": {"$in": paper_ids}}
    if project_id is not None:
        return {"project_id": project_id}
    return None


class ChromaVectorStore:
    """Manages persistent ChromaDB vectors and metadata for research papers."""

    def __init__(self, persist_directory: Path, collection_name: str = "researchpilot_papers") -> None:
        self.persist_directory = persist_directory
        self.collection_name = collection_name
        self.persist_directory.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(self.persist_directory))
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def get_paper_chunk_ids(self, paper_id: int) -> set[str]:
        """Return the set of chunk IDs already indexed in ChromaDB for paper_id."""
        existing = self._collection.get(where={"paper_id": paper_id}, include=[])
        return set(existing.get("ids") or [])

    def upsert_chunk_batch(
        self,
        *,
        chunks: list[TextChunk],
        embeddings: list[list[float]],
        embedding_model: str | None = None,
    ) -> int:
        """Upsert a batch of chunks by deterministic chunk_id without duplicating existing vectors."""
        if len(chunks) != len(embeddings):
            raise ValueError("Number of chunks must match number of embeddings.")
        if not chunks:
            return 0

        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict[str, str | int | float | bool]] = []
        for chunk in chunks:
            ids.append(chunk.chunk_id)
            documents.append(chunk.text)
            meta: dict[str, str | int | float | bool] = {
                "paper_id": chunk.paper_id,
                "paper_title": chunk.paper_title,
                "page_number": chunk.page_number,
                "chunk_index": chunk.chunk_index,
            }
            if chunk.project_id is not None:
                meta["project_id"] = chunk.project_id
            if embedding_model:
                meta["embedding_model"] = embedding_model
            metadatas.append(meta)

        self._collection.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )
        return len(chunks)

    def upsert_paper_chunks(
        self,
        *,
        paper_id: int,
        chunks: list[TextChunk],
        embeddings: list[list[float]],
        embedding_model: str | None = None,
    ) -> int:
        """Replace all vectors for paper_id to guarantee idempotent, duplicate-free indexing."""
        if len(chunks) != len(embeddings):
            raise ValueError("Number of chunks must match number of embeddings.")

        self.delete_paper_vectors(paper_id)
        if not chunks:
            return 0
        return self.upsert_chunk_batch(
            chunks=chunks,
            embeddings=embeddings,
            embedding_model=embedding_model,
        )

    def delete_paper_vectors(self, paper_id: int) -> int:
        """Delete all stored chunks for a paper and return the number deleted."""
        existing = self._collection.get(where={"paper_id": paper_id}, include=[])
        existing_ids = existing.get("ids") or []
        if existing_ids:
            self._collection.delete(ids=existing_ids)
        return len(existing_ids)

    def count_paper_vectors(self, paper_id: int) -> int:
        """Return the number of indexed chunks for a specific paper."""
        existing = self._collection.get(where={"paper_id": paper_id}, include=[])
        return len(existing.get("ids") or [])

    def count_matching_vectors(
        self,
        *,
        paper_ids: list[int] | None = None,
        project_id: int | None = None,
    ) -> int:
        """Count indexed chunks matching optional paper or project filters."""
        where = _build_where_filter(paper_ids=paper_ids, project_id=project_id)
        if where is None:
            return self._collection.count()
        existing = self._collection.get(where=where, include=[])
        return len(existing.get("ids") or [])

    def query_similar(
        self,
        *,
        query_embedding: list[float],
        top_k: int = 5,
        paper_ids: list[int] | None = None,
        project_id: int | None = None,
    ) -> list[RetrievedChunkSchema]:
        """Retrieve top-k semantically similar chunks filtered by paper_ids or project_id."""
        matching_count = self.count_matching_vectors(
            paper_ids=paper_ids,
            project_id=project_id,
        )
        if matching_count == 0:
            return []

        n_results = max(1, min(top_k, matching_count))
        where = _build_where_filter(paper_ids=paper_ids, project_id=project_id)

        query_kwargs: dict[str, Any] = {
            "query_embeddings": [query_embedding],
            "n_results": n_results,
            "include": ["documents", "metadatas", "distances"],
        }
        if where is not None:
            query_kwargs["where"] = where

        raw = self._collection.query(**query_kwargs)
        docs = (raw.get("documents") or [[]])[0]
        metas = (raw.get("metadatas") or [[]])[0]
        distances = (raw.get("distances") or [[]])[0]

        results: list[RetrievedChunkSchema] = []
        for doc_text, meta, dist in zip(docs, metas, distances):
            if not isinstance(meta, dict):
                continue
            similarity = round(max(0.0, 1.0 - float(dist)), 4)
            results.append(
                RetrievedChunkSchema(
                    paper_id=int(meta["paper_id"]),
                    paper_title=str(meta["paper_title"]),
                    page_number=int(meta["page_number"]),
                    chunk_index=int(meta["chunk_index"]),
                    project_id=int(meta["project_id"]) if "project_id" in meta else None,
                    similarity_score=similarity,
                    excerpt=str(doc_text),
                )
            )
        return results
