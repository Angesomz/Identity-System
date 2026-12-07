"""Read-only comparison of local legacy image evidence, SQL digests and FAISS labels.

Run with python -m scripts.reconcile_gallery [--check-photos]. Only aggregate
counts are reported. Recovery writes use the authenticated administrator route.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
from pathlib import Path

import faiss
import numpy as np
from fastapi import HTTPException
from sqlalchemy import inspect, select, text

from database.connection import SessionLocal
from database.models import Embedding, UserIdentity
from services.face_processing.capture import decode_image

ROOT = Path(__file__).resolve().parents[1]


def compare(check_photos):
    counts = Counter()
    hashes = defaultdict(set)
    labels = set()
    for path in sorted((ROOT / "vector_cluster").glob("shard_*.faiss")):
        index = faiss.read_index(str(path))
        for offset, label in enumerate(faiss.vector_to_array(index.id_map)):
            raw = index.index.reconstruct(offset).astype("<f4").tobytes()
            hashes[hashlib.sha256(raw).hexdigest()].add(int(label))
            labels.add(int(label))
    with SessionLocal() as db:
        if db.bind.dialect.name == "postgresql":
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        owners = defaultdict(set)
        by_person = defaultdict(set)
        for owner, label, digest in db.execute(select(Embedding.identity_id, Embedding.vector_index_id, Embedding.vector_hash)):
            owners[digest].add(owner)
            if label == owner:
                by_person[owner].add(digest)
        disputed = set()
        for digest, ids in hashes.items():
            if owners[digest] and owners[digest] != ids:
                disputed.update(owners[digest] | ids)
                counts["cross_label_digests"] += 1
        photos_exist = "photo_base64" in {c["name"] for c in inspect(db.connection()).get_columns("identities")}
        image_col = "photo_base64" if check_photos and photos_exist else "NULL"
        for identity_id, photo in db.execute(text(f"SELECT id, {image_col} FROM identities WHERE is_active = true")):
            counts["active"] += 1
            counts["active_labels_missing"] += identity_id not in labels
            if identity_id in disputed:
                counts["disputed_active"] += 1
                continue
            if not check_photos:
                continue
            if not photo:
                counts["missing_source_photo"] += 1
                continue
            from services.face_processing.engine import BiometricEngine
            try:
                image = decode_image(photo)
                faces = BiometricEngine().analyze_face(image)
                if len(faces) != 1:
                    counts["requires_recapture"] += 1
                    continue
                face = faces[0]
                vector = face.embedding
                norm = np.linalg.norm(vector)
                if not np.isfinite(norm) or norm == 0:
                    counts["requires_recapture"] += 1
                    continue
                digest = hashlib.sha256((vector / norm).astype("<f4").tobytes()).hexdigest()
                key = "photo_digest_corroborated" if digest in by_person[identity_id] and owners[digest] == {identity_id} else "photo_digest_unconfirmed"
                counts[key] += 1
            except (HTTPException, ValueError, TypeError):
                counts["unreadable_source"] += 1
    return dict(sorted(counts.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-photos", action="store_true")
    print(compare(parser.parse_args().check_photos))
