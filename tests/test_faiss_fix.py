import numpy as np
from vector_cluster.faiss_manager import FAISSManager


def test_legacy_index_can_reopen(tmp_path):
    path = str(tmp_path / "index.faiss")
    manager = FAISSManager(index_path=path)
    v = np.ones(512, dtype="float32")
    manager.add_vectors(v, np.array([42]))
    distances, labels = FAISSManager(index_path=path).search(v, 1)
    assert labels[0, 0] == 42 and distances[0, 0] > .99

def test_disk_failure_cannot_publish_in_memory(tmp_path, monkeypatch):
    import faiss
    import pytest
    path = str(tmp_path / "index.faiss")
    manager = FAISSManager(index_path=path)
    original = np.ones(512, dtype="float32")
    manager.add_vectors(original, [1])
    def fail(*args):
        raise OSError("simulated full disk")
    monkeypatch.setattr(faiss, "write_index", fail)
    with pytest.raises(OSError):
        manager.add_vectors(original, [2])
    assert manager.enrolled_ids == FAISSManager(index_path=path).enrolled_ids == {1}
