"""Run a deterministic vector smoke check in a temporary gallery."""
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from vector_cluster.faiss_manager import FAISSManager

if __name__ == "__main__":
    with TemporaryDirectory() as location:
        manager = FAISSManager(index_path=str(Path(location) / "fixture.faiss"))
        vector = np.random.default_rng(42).normal(size=512).astype("float32")
        manager.add_vectors(vector, [1])
        scores, ids = manager.search(vector, 1)
        if ids.item() != 1 or scores.item() < .999:
            raise RuntimeError("Temporary gallery self-search failed.")
    print("Temporary gallery self-search passed.")
