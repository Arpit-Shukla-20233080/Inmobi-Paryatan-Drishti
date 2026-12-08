"""Offline BGE document and query encoding."""
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from app.core.config import ROOT

QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
MODEL_FILES = [
    "config.json", "config_sentence_transformers.json", "modules.json", "sentence_bert_config.json",
    "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "vocab.txt",
    "model.safetensors", "1_Pooling/config.json",
]


class EvidenceError(RuntimeError):
    """Safe operation failure code."""


class EmbeddingService:
    def __init__(self, settings):
        self.settings = settings
        self.model = None

    def load(self):
        if self.model is not None:
            return self
        start = perf_counter()
        try:
            cache = ROOT / (self.settings.model_cache_directory or self.settings.storage_root / "model_cache")
            if not (cache / "huggingface").is_dir():
                raise ValueError("Local cache is missing")
            from huggingface_hub import snapshot_download

            snapshot = Path(snapshot_download(
                repo_id=self.settings.embedding_model, cache_dir=cache / "huggingface", local_files_only=True,
                allow_patterns=MODEL_FILES,
            ))
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(str(snapshot), device="cpu", trust_remote_code=False,
                                        local_files_only=True, model_kwargs={"use_safetensors": True})
            dim_fn = getattr(model, "get_sentence_embedding_dimension", None) or getattr(model, "get_embedding_dimension")
            if (dim_fn() != self.settings.embedding_dimension
                    or not model.tokenizer.is_fast or str(model.device) != "cpu"
                    or self.settings.chunk_max_tokens > min(model.max_seq_length, model.tokenizer.model_max_length)):
                raise ValueError("Cached model is incompatible")
        except Exception:
            raise EvidenceError("EMBEDDING_MODEL_UNAVAILABLE") from None
        self.model = model
        self.tokenizer = model.tokenizer
        self.revision = snapshot.name
        self.max_length = min(model.max_seq_length, self.tokenizer.model_max_length)
        self.load_ms = round((perf_counter() - start) * 1000, 3)
        return self

    def metadata(self):
        s = self.settings
        return dict(model=s.embedding_model, revision=self.revision, device=s.embedding_device,
                    dimension=s.embedding_dimension, normalize=s.embedding_normalize, query_prefix=QUERY_PREFIX,
                    max_length=self.max_length, distance=s.chroma_distance_metric, chunking=s.chunking_version,
                    max_tokens=s.chunk_max_tokens, overlap=s.chunk_overlap_tokens)

    def fingerprint(self):
        return sha256(json.dumps(self.metadata(), sort_keys=True).encode()).hexdigest()

    def encode(self, passages, *, query=False):
        import numpy as np

        self.load()
        texts = [QUERY_PREFIX + text if query else text for text in passages]
        if not texts:
            return []
        if any(len(self.tokenizer(text, truncation=False)["input_ids"]) > self.max_length for text in texts):
            raise EvidenceError("INVALID_QUERY" if query else "CHUNK_LIMIT_EXCEEDED")
        try:
            vectors = np.asarray(self.model.encode(texts, batch_size=self.settings.embedding_batch_size,
                                                   normalize_embeddings=True, show_progress_bar=False))
            if (vectors.shape != (len(texts), self.settings.embedding_dimension)
                    or not np.isfinite(vectors).all()
                    or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-4)):
                raise ValueError("Invalid normalized vectors")
        except Exception:
            raise EvidenceError("EMBEDDING_GENERATION_FAILED") from None
        return vectors.tolist()

