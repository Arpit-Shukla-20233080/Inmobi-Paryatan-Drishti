"""Open a private copy so embedded Chroma cannot maintain the production index files."""
from contextlib import closing
import gc
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from time import sleep

from app.ai.embedding_service import EvidenceError
from app.repositories.vector_repository import VectorRepository


def vector_files(root):
    database = root / "chroma.sqlite3"
    if not database.is_file():
        raise EvidenceError("INDEX_MISSING")
    files = [database, *(root.glob("*/data_level0.bin")), *(root.glob("*/header.bin")),
             *(root.glob("*/length.bin")), *(root.glob("*/link_lists.bin")),
             *(root.glob("*/index_metadata.pickle"))]
    journal = root / "chroma.sqlite3-wal"
    if journal.is_file():
        files.append(journal)
    return tuple((p.relative_to(root), p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(files)
                 if p.resolve().is_relative_to(root))


class VectorSnapshot:
    def __init__(self, root, name, fingerprint):
        self.root = root
        self.stamp = vector_files(root)
        self.temp = TemporaryDirectory(prefix="paryatan-mcp-index-")
        self.repository = None
        try:
            destination = Path(self.temp.name)
            with closing(sqlite3.connect((root / "chroma.sqlite3").as_uri() + "?mode=ro", uri=True, timeout=2)) as source:
                with closing(sqlite3.connect(destination / "chroma.sqlite3")) as copy:
                    source.backup(copy, pages=256)
            for relative, _, _ in self.stamp:
                if len(relative.parts) == 2:
                    output = destination / relative
                    output.parent.mkdir(exist_ok=True)
                    shutil.copyfile(root / relative, output)
            if self.stamp != vector_files(root):
                raise EvidenceError("INDEX_INCOMPLETE")
            self.repository = VectorRepository(destination, name, fingerprint)
            self.repository.open()
        except BaseException:
            self.close()
            raise

    def close(self):
        try:
            if self.repository is not None:
                self.repository.client.close()
                self.repository = None
        finally:
            # Windows can briefly retain a native SQLite handle after Chroma closes.
            for attempt in range(6):
                try:
                    self.temp.cleanup()
                    break
                except OSError as exc:
                    if getattr(exc, "winerror", None) not in {5, 32, 33, 267} or attempt == 5:
                        raise
                    gc.collect()
                    sleep(0.05 * 2**attempt)

