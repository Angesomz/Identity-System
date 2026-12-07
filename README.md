# INSA Identity System

A FastAPI and React operator application for enrolling identities, verifying a claimed national ID and searching the active gallery. PostgreSQL holds the identity, protected template and audit transaction. The local FAISS shards are historical recovery evidence. The online matcher uses exact cosine comparison against the database. Each gateway instance reads the same committed templates.

The original project overview documents the distributed architecture and its design goals. [Original architecture and roadmap](https://github.com/Angesomz/Identity-System/blob/8ffebdf21f5850477f4e17db072b8ba35cb0fc85/README.md)

## Run locally

Use Python 3.10 or later and Node 22. Install the backend dependencies with `python -m pip install -r requirements.txt`. Set DATABASE_URL, REDIS_URL, ENCRYPTION_KEY, SECRET_KEY and REFRESH_SECRET_KEY in the project environment. Preserve the existing encryption key when upgrading. Use a separate database and newly generated keys for development fixtures. The browser and gateway must use the same site for the HttpOnly, SameSite refresh cookie. Configure the allowed frontend origin using CORS_ORIGINS and the backend URL using VITE_API_URL.

```text
python -m init_system
python -m scripts.download_model
python -m scripts.seed_users
python -m gateway.main
```

The account seed command reads ADMIN_PASSWORD, OPERATOR_PASSWORD and AUDITOR_PASSWORD from the process environment and provisions only supplied accounts. Existing accounts are preserved. An explicit `--force` rotates supplied passwords and revokes their sessions. Supply a different high-entropy password for each role. Run `npm ci` and `npm run dev` from frontend. The default local frontend is http://localhost:5173 and the gateway is http://localhost:8000.

## Matching and recovery

Enrollment commits an identity, its encrypted template and its audit evidence together. The encrypted payload binds the database identity key, national ID and detector/recognizer fingerprint. Each read validates that binding and its digest. Deactivation immediately excludes the identity from comparison. Each enrollment or recovery requires a single sufficiently large, detectable face. Image comparison alone provides no live-presence assurance. REQUIRE_LIVE_CAPTURE=true disables still-image biometric operations until a validated live-capture provider is integrated.

Verification loads only the claimed active identity's approved template. Identification scans active records in one database statement, compares raw cosine similarity and evaluates the two best distinct identities even when the caller requests only one result. A missing, corrupt or incompatible active template makes whole-gallery identification unavailable. A recovered individual can be verified while the rest of the gallery is under review. Encrypted exact search is appropriate for the present small gallery. Benchmark at representative scale before adopting a separate index service.

| Policy setting | Starting value | Behavior |
| --- | --- | --- |
| MATCH_THRESHOLD | 0.40 | Below this value the outcome is no match. |
| VERIFY_ACCEPT | 0.55 | At or above this value a claimed identity passes the comparison. |
| IDENTIFY_ACCEPT | 0.55 | Minimum top score for identification acceptance. |
| IDENTIFY_MARGIN | 0.05 | A smaller top-two gap sends the identification to review. |

The review threshold is inclusive. The acceptance thresholds are inclusive. Scores are raw similarities, and the defaults are provisional. Capture thresholds, false acceptance, false rejection, unknown-subject searches, demographics, devices and operator-review burden need validation with independently labeled captures. To evaluate a policy, run `python -m scripts.evaluate_matching trials.csv`. Each row represents one independent trial with columns mode (verify or identify), genuine_or_enrolled (0/1), correct_top1 (0/1 for identification), score and optional runner_up. Pass both positive and negative trials per mode. For identification use the intended gallery size and include unknown probes. The output includes denominators and manual-review counts. Keep calibration subjects disjoint from final evaluation subjects.

To run the installed model on a local face-pair dataset, use `python -m scripts.evaluate_face_pairs "PATH_TO_DATASET" --gallery-size 54`. The default split reads `test.csv` with columns `Image1`, `Image2` and `class` (`similar` or `different`). Images come from `Faces/`. Every labeled pair is counted, including captures that require a retry. The optional search simulation checks filename-derived subject groups against the pair labels, selects one usable reference image per enrolled subject in deterministic hash order, and searches with the remaining images. The script prints aggregate outcomes and keeps embeddings in memory. All thresholds come from the same policy as the gateway.

### Local Face Recognition dataset results

The supplied test split contained 1,000 labeled pairs and 1,549 distinct original photos. Its filename-derived subject groups were disjoint from the training split and agreed with all supplied pair labels. The run used the installed buffalo_l detector and recognizer with model fingerprint `1f1ada9ba62bb8b8295a8ab7e5cbae2c31f50be997640a3a7a1d05bb51ca6197`, a 0.40 review threshold, 0.55 acceptance thresholds and a 0.05 identification margin.

| Trial | Total | Correct accept | Wrong accept | Review | No match | Capture retry |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Same-person verification | 500 | 290 | 0 | 23 | 5 | 182 |
| Different-person verification | 500 | 0 | 0 | 0 | 358 | 142 |
| Search with an enrolled subject | 84 | 55 | 0 | 5 | 0 | 24 |
| Search with an unknown subject | 1,411 | 0 | 0 | 0 | 1,152 | 259 |

The search simulation used 54 dataset subjects with one usable reference each. Reference photos were excluded from the probes. In verification, 290 of 318 scorable genuine comparisons passed automatically (91.2%). Counting capture retries, 290 of all 500 genuine attempts passed (58.0%). Multiple detected faces accounted for 271 of 283 unusable distinct photos, followed by nine with no detected face and three too small or unclear. Original uploads containing multiple people should prompt a single-person recapture. Lowering the similarity threshold cannot resolve a capture rejection.

These figures describe this dataset. Some photos appear in more than one pair. The test has no binding to the operational national IDs and supplies no estimate of performance for a national-scale gallery.

### Upgrading an existing gallery

1. Take protected, coordinated backups of PostgreSQL, the Fernet key and model weights, and make read-only copies of all shard and sidecar files. Retain the previous software version for rollback. Development startup also runs the additive bootstrap. The schema bootstrap creates face_templates, operator_sessions and biometric_decisions. It leaves old tables, photos and shards in place. Rollback after new writes requires preserving and reconciling those enrollments.
2. Run `python -m scripts.reconcile_gallery --check-photos` from the repository root. It prints counts only. A source photo that reproduces an old digest corroborates the historical bytes. A conflicting identity binding still requires independent review. A missing digest match can also reflect model or preprocessing changes.
3. For each independently confirmed subject, an admin chooses **Enrollment → Recover a missing template**, confirms the ID and supplies the reviewed source or a fresh capture. Recovery refuses to replace an approved template or reuse an exact template bound elsewhere. Both operator and request reference are recorded. Never retire an identity solely to make the coverage check pass.
4. Compare the dashboard totals with the approved roster. Verify a known and an unknown subject, test ambiguous cases, and exercise restart and rollback on a copy. The gallery readiness endpoint reports pending recovery until every active record has a stored template. Individual scoring also authenticates each template. Reconfirm stored templates if model fingerprints or identity bindings change.

## Operations and tests

- `/health` reports process liveness. `/service-ready` checks database/schema availability, so administrators can still reach recovery workflows. `/ready` checks active coverage and validates template bindings against the running model. Authorized users can read `/gallery/status`. Administrators can read `/metrics`.
- New browser sessions use an in-memory access token and a rotating HttpOnly refresh cookie. Production requires HTTPS, explicit signing keys, a shared Redis service, and secrets supplied outside the image. Restrict inbound traffic to the trusted ingress and configure Uvicorn's trusted proxy addresses for that deployment.
- Prepare model weights for the intended operating environment and confirm usage rights. Optional external OCR requires both ALLOW_EXTERNAL_OCR=true and a provider key. Raw document text stays out of the API result. Validate the registry provider against its actual contract before enabling NATIONAL_REGISTRY_ADAPTER=fayda.
- Run `python -m pytest -q` from the repository root and `npm run lint`, `npm run build` in frontend. Tests provision disposable databases and sessions. Full model/OCR tests require the local model assets. Locust is an optional separate load-test dependency. Use tests/load_test.py only against an isolated gallery, with LOAD_USERNAME, LOAD_PASSWORD, LOAD_PROBE_FILE and LOAD_CLAIM configured.
- Docker Compose runs the API with PostgreSQL and Redis. Supply POSTGRES_PASSWORD and CONTAINER_DATABASE_URL for the Compose database and configure the gateway environment. Kubernetes requires a provisioned database, schema migration, prepared model weights, HTTPS ingress and an externally managed insa-secrets Secret. Keep the database, photos, model keys, logs and backups outside source distribution and restrict/rotate any credentials previously used from demo setups.
