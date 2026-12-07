"""Evaluate labeled image pairs locally using the gateway capture and decision policy."""
import argparse
import base64
from collections import Counter, defaultdict
import csv
import hashlib
from pathlib import Path
import re
import time

from fastapi import HTTPException

from services.embedding.arcface_engine import ArcFaceEngine
from services.face_processing.capture import capture_template, decode_image
from services.face_processing.detector import FaceDetector
from services.matching.decision_engine import DecisionEngine
from services.matching.gallery import similarity


def evaluate_gallery(pairs, names, captures, policy, size):
    """Run an offline search simulation with one reference image per enrolled subject."""
    def subject(name):
        match = re.fullmatch(r"(.+)_\d+\.jpg", name, re.IGNORECASE)
        if match is None:
            raise ValueError("Gallery simulation needs subject_number.jpg filenames.")
        return match[1]

    def order(value):
        return hashlib.sha256(value.encode("utf-8")).digest()

    if any((subject(row["Image1"]) == subject(row["Image2"])) != (row["class"] == "similar")
           for row in pairs):
        raise ValueError("Filename groups disagree with the supplied pair labels.")
    groups = defaultdict(list)
    for name in names:
        groups[subject(name)].append(name)
    refs = {}
    for owner in sorted(groups, key=order):
        photos = groups[owner]
        if len(photos) < 2:
            continue
        anchor = next((name for name in sorted(photos, key=order) if name in captures), None)
        if anchor:
            refs[owner] = anchor
        if len(refs) == size:
            break
    if len(refs) < size:
        raise ValueError("Insufficient distinct subjects with usable reference images.")
    reference_files = set(refs.values())
    outcomes = {"enrolled": Counter(), "unknown": Counter()}
    for name in names:
        if name in reference_files:
            continue
        owner = subject(name)
        counts = outcomes["enrolled" if owner in refs else "unknown"]
        if name not in captures:
            counts["CAPTURE_RETRY"] += 1
            continue
        ranked = sorted(((similarity(captures[name], captures[anchor]), label)
                         for label, anchor in refs.items()), reverse=True)
        score, best = ranked[0]
        result, _ = policy.decide(score, identification=True, runner_up=ranked[1][0])
        if result == "MATCH_FOUND":
            result = "CORRECT_ACCEPT" if best == owner else "WRONG_ACCEPT"
        counts[result] += 1
    print(f"Simulated gallery: {len(refs)} enrolled, one usable reference per subject")
    for label, counts in outcomes.items():
        print(label, "total", sum(counts.values()), dict(counts))


def evaluate(root, split, gallery_size):
    with (root / f"{split}.csv").open(encoding="utf-8-sig", newline="") as source:
        pairs = list(csv.DictReader(source))
    names = sorted({row[key] for row in pairs for key in ("Image1", "Image2")})
    if not pairs or any(row["class"] not in {"similar", "different"} for row in pairs):
        raise ValueError("Expected nonempty labeled similar/different pairs.")
    if any(not name or Path(name).name != name or ":" in name for name in names):
        raise ValueError("Expected simple image filenames.")
    detector, embedder = FaceDetector(), ArcFaceEngine()
    policy = DecisionEngine()
    print(f"Model {detector.engine.model_id}\nPolicy {policy.version}", flush=True)
    captures = {}
    failures = Counter()
    started = time.monotonic()
    for index, name in enumerate(names, 1):
        image_file = root / "Faces" / name
        try:
            image = decode_image(base64.b64encode(image_file.read_bytes()).decode("ascii"))
            captures[name] = capture_template(image, detector, embedder)
        except HTTPException as exc:
            if exc.status_code != 400:
                raise
            failures[exc.detail] += 1
        if index % 200 == 0 or index == len(names):
            print(f"Processed {index}/{len(names)} original images in {time.monotonic() - started:.0f}s", flush=True)
    outcomes = {"similar": Counter(), "different": Counter()}
    for row in pairs:
        first, second = (captures.get(row[key]) for key in ("Image1", "Image2"))
        result = "CAPTURE_RETRY"
        if first is not None and second is not None:
            result, _ = policy.decide(similarity(first, second))
        outcomes[row["class"]][result] += 1
    print(f"Usable images {len(captures)}/{len(names)}. Image capture failures {dict(failures)}")
    for label, counts in outcomes.items():
        print(label, "total", sum(counts.values()), dict(counts))
    if gallery_size:
        evaluate_gallery(pairs, names, captures, policy, gallery_size)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path, help="Dataset directory containing Faces and labeled CSVs")
    cli.add_argument("--split", choices=("train", "test"), default="test")
    cli.add_argument("--gallery-size", type=int, help="Also simulate an identification gallery of this size")
    args = cli.parse_args()
    if args.gallery_size is not None and args.gallery_size < 2:
        cli.error("--gallery-size must be at least two")
    evaluate(args.root, args.split, args.gallery_size)
