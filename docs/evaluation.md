# Matching evaluation

[Project overview](../README.md) · [Decision policy](../services/matching/decision_engine.py)

## Results

The supplied test split contained **1,000 labeled pairs** and **1,549 distinct original photos**. The filename-derived subject groups agreed with all supplied pair labels. The training and test splits shared no subject groups. The run used the installed `buffalo_l` detector and recognizer with model fingerprint `1f1ada9ba62bb8b8295a8ab7e5cbae2c31f50be997640a3a7a1d05bb51ca6197`. The review and acceptance thresholds were 0.40 and 0.55 respectively. Identification required a lead of 0.05 over the runner-up.

| Trial | Total | Correct accept | Wrong accept | Review | No match | Capture retry |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Same-person verification | 500 | 290 | 0 | 23 | 5 | 182 |
| Different-person verification | 500 | 0 | 0 | 0 | 358 | 142 |
| Search with an enrolled subject | 84 | 55 | 0 | 5 | 0 | 24 |
| Search with an unknown subject | 1,411 | 0 | 0 | 0 | 1,152 | 259 |

**Capture quality drove the largest loss.** Of 283 unusable distinct images, 271 had multiple detected faces, nine had no detected face, and three were too small or unclear. Verification automatically accepted 290 of 318 scorable same-person comparisons (91.2%). Counting all 500 same-person attempts gives an automatic acceptance rate of 58.0%. Changing a score threshold cannot resolve a capture rejection.

The search simulation enrolled 54 dataset subjects with one usable reference image each and excluded those reference photos from the probes. Some photos appear in multiple verification pairs. These measurements describe this dataset and gallery size. Population error rates, live presence, field-device performance, and national-scale search performance require separate evaluation.

## Reproduce the image-pair run

Run from the repository root with the model weights installed. Supply a local directory containing `Faces/` and `test.csv`. The CSV columns are `Image1`, `Image2`, and `class`, with labels `similar` and `different`.

```sh
python -m scripts.evaluate_face_pairs "PATH_TO_DATASET" --gallery-size 54
```

The evaluator uses the gateway capture and decision policy, keeps embeddings in memory, and reports aggregate counts. It checks filename-derived subject groups against the pair labels before simulating a gallery. Deterministic hash ordering selects the subjects and their usable reference images. [Image-pair evaluator](../scripts/evaluate_face_pairs.py)

## Evaluate a different policy

Use independently labeled score trials, with calibration subjects kept separate from final evaluation subjects. Include both positive and negative trials per mode. Identification trials should use the intended gallery size and include unknown subjects. For field use, measure outcomes by device and capture conditions, check for differences across demographic groups, and count the resulting operator-review workload.

```sh
python -m scripts.evaluate_matching trials.csv
```

Each CSV row represents one trial. Provide `mode` (`verify` or `identify`), `genuine_or_enrolled` (0 or 1), `score`, and `correct_top1` (0 or 1) for identification. Include `runner_up` when there is a second candidate so the margin rule is evaluated. The output reports denominators, false-match or false-identification rates, missed positives, and review counts. [Score-trial evaluator](../scripts/evaluate_matching.py)
