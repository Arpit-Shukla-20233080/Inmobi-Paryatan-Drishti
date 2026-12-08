"""Persistent embedded Chroma with caller-supplied vectors."""
from contextlib import contextmanager

from app.ai.embedding_service import EvidenceError


@contextmanager
def vector_operation():
    try:
        yield
    except EvidenceError:
        raise
    except Exception:
        raise EvidenceError("VECTOR_STORE_FAILURE") from None


class VectorRepository:
    def __init__(self, path, name, fingerprint):
        with vector_operation():
            import chromadb
            self.client = chromadb.PersistentClient(
                path=str(path), settings=chromadb.Settings(anonymized_telemetry=False),
            )
        self.name = name
        self.fingerprint = fingerprint

    def open(self, *, create=False, fresh=False):
        with vector_operation():
            exists = any(item.name == self.name for item in self.client.list_collections())
            if exists and fresh:
                raise EvidenceError("REBUILD_TARGET_EXISTS")
            if not exists and not create:
                raise EvidenceError("INDEX_MISSING")
            if create:
                collection = self.client.get_or_create_collection(
                    self.name, embedding_function=None, metadata={"fingerprint": self.fingerprint},
                    configuration={"hnsw": {"space": "cosine"}},
                )
            else:
                collection = self.client.get_collection(self.name, embedding_function=None)
            if (collection.metadata != {"fingerprint": self.fingerprint}
                    or collection.configuration.get("hnsw", {}).get("space") != "cosine"):
                raise EvidenceError("INCOMPATIBLE_INDEX")
            return collection

