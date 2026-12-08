"""Verify embedded Chroma with supplied vectors and temporary storage."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

os.environ["ANONYMIZED_TELEMETRY"] = "False"

import chromadb
from chromadb.config import Settings

COLLECTION = "phase01_smoke"


def client_at(directory):
    return chromadb.PersistentClient(path=str(directory), settings=Settings(anonymized_telemetry=False))


def verify_persisted(directory):
    client = client_at(directory)
    collection = client.get_collection(COLLECTION, embedding_function=None)
    result = collection.query(query_embeddings=[[1.0, 0.0]], where={"test_group": "a"}, n_results=1)
    assert result["ids"] == [["vector-a"]], result["ids"]
    assert collection.count() == 2
    client.delete_collection(COLLECTION)
    assert not client.list_collections()
    print(f"ChromaDB {chromadb.__version__}: query, filtering, process-restart persistence and cleanup passed")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--seed":
        client = client_at(Path(sys.argv[2]))
        collection = client.create_collection(COLLECTION, embedding_function=None)
        collection.add(
            ids=["vector-a", "vector-b"],
            embeddings=[[0.0, 1.0], [1.0, 0.0]],
            metadatas=[{"test_group": "a"}, {"test_group": "b"}],
        )
    elif len(sys.argv) == 2:
        verify_persisted(Path(sys.argv[1]))
    else:
        with TemporaryDirectory(prefix="paryatandrishti-chroma-") as directory:
            subprocess.run([sys.executable, __file__, "--seed", directory], check=True)
            subprocess.run([sys.executable, __file__, directory], check=True)
