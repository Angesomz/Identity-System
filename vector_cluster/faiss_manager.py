"""Compatibility reader/writer for legacy single-process FAISS shards.

Active biometric routes use the protected database gallery. The binary index
itself is the membership authority for historical shards.
"""
import os
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile
import faiss
import numpy as np


class FAISSManager:
    def __init__(self, dimension=512, index_path="vector_cluster/index.faiss"):
        self.dimension = dimension
        self.index_path = str(Path(__file__).resolve().parents[1] / index_path)
        self._lock = threading.RLock()
        if Path(self.index_path).is_file():
            self.index = faiss.read_index(self.index_path)
            if self.index.d != dimension or self.index.metric_type != faiss.METRIC_INNER_PRODUCT:
                raise ValueError("Incompatible legacy index.")
        else:
            self.index = faiss.IndexIDMap(faiss.IndexFlatIP(dimension))
        self._enrolled_ids = set(map(int, faiss.vector_to_array(self.index.id_map)))
        if len(self._enrolled_ids) != self.index.ntotal:
            raise ValueError("Duplicate labels in legacy index.")

    def _persist(self, index):
        path = Path(self.index_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            name = temp.name
        try:
            faiss.write_index(index, name)
            with open(name, "rb+") as file:
                os.fsync(file.fileno())
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)

    def _vectors(self, value):
        data = np.atleast_2d(value).astype("float32")
        if data.ndim != 2 or data.shape[1] != self.dimension or not np.isfinite(data).all():
            raise ValueError("Invalid legacy vector.")
        if np.any(np.linalg.norm(data, axis=1) < 1e-8):
            raise ValueError("Zero-length legacy vector.")
        faiss.normalize_L2(data)
        return data

    def add_vectors(self, vectors, ids):
        vectors = self._vectors(vectors)
        ids = np.atleast_1d(ids).astype("int64")
        if len(ids) != len(vectors) or len(set(ids)) != len(ids):
            raise ValueError("Each vector needs one distinct label.")
        with self._lock:
            mask = [i not in self._enrolled_ids for i in ids]
            if not any(mask):
                return
            candidate = faiss.clone_index(self.index)
            candidate.add_with_ids(vectors[mask], ids[mask])
            self._persist(candidate)
            self.index = candidate
            self._enrolled_ids.update(map(int, ids[mask]))

    def search(self, query_vector, k=5):
        if k < 1:
            raise ValueError("k must be positive")
        with self._lock:
            return self.index.search(self._vectors(query_vector), min(k, max(1, self.index.ntotal)))

    def save(self):
        with self._lock:
            self._persist(self.index)

    @property
    def ntotal(self):
        with self._lock:
            return self.index.ntotal

    @property
    def enrolled_ids(self):
        with self._lock:
            return set(self._enrolled_ids)
