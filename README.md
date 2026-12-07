# INSA Identity System

An operator workspace for enrolling a face, verifying a claimed national ID, and identifying a person in an active gallery. Operators can inspect the match score, record a review outcome, and see which records need recovery.

[Architecture](#architecture) · [Screenshots](#operator-workflows) · [Local setup](#run-locally) · [Matching policy](#matching-policy) · [Evaluation](docs/evaluation.md) · [Operations and recovery](docs/operations.md)

![Gallery overview showing two active demo identities, one stored template, and one record awaiting recovery.](docs/screenshots/gallery-overview.png)

The overview shows why a gallery search can be unavailable while a claimed-ID verification still works. All screenshots use an isolated demo database.

## Architecture

The backend runs as **one FastAPI application**. Capture, enrollment, matching, and audit code share a process. SQL holds the authoritative identity-to-template binding, so every gateway instance sees committed enrollments and deactivations.

```mermaid
flowchart TD
    UI["React operator workspace"] --> API["FastAPI gateway"]
    subgraph Backend["Gateway process"]
        API --> AUTH["Session and role checks"]
        API --> CAP["Single-face capture and embedding"]
        CAP --> ENR["Enrollment and recovery"]
        CAP --> MATCH["Verification and identification"]
        MATCH --> POLICY["Score and ambiguity policy"]
        API --> DOC["Document OCR and registry lookup"]
    end
    AUTH --> DB[("SQL database")]
    API --> LIMIT[("Redis rate limits")]
    ENR --> DB
    MATCH --> DB
    POLICY --> AUDIT["Decision and audit records"]
    AUDIT --> DB
    DOC --> DB
    DOC -.-> EXT["Optional external providers"]
```

| Design choice | What it means for an operator |
| --- | --- |
| Identity, encrypted template, and enrollment audit commit together | A failed enrollment cannot leave a searchable template attached to a partially saved record. |
| Each template binds the identity key, national ID, and model fingerprint | A moved, damaged, or incompatible template stops the comparison. |
| Verification reads one claimed record. Identification scans active records and keeps the best candidates. | A nearby face cannot satisfy someone else’s claim. An incomplete gallery blocks identification until recovery. |
| Decisions store the operator, policy, model, scores, and request reference | A reviewer can trace a decision back to the comparison and record its disposition. |

The exact gallery scan favors consistency for the current small gallery. Search cost grows with active enrollment count. Historical FAISS shards support reconciliation. A separate search service would require representative latency benchmarks and a tested way to keep its index consistent with SQL. [Original architecture and roadmap](https://github.com/Angesomz/Identity-System/blob/8ffebdf21f5850477f4e17db072b8ba35cb0fc85/README.md)

## Operator workflows

### Verify a claimed identity

Enter the ID or extract it from a document, confirm the registry record, then submit a single-face capture. The result includes the raw cosine similarity and a reference to its audit decision. This example compares two versions of a reference image under a fictional enrollment.

![Verification result card showing a verified demo claim, its similarity score, and decision reference.](docs/screenshots/verification-decision.png)

### Find records that need recovery

The records screen distinguishes an active identity with a stored template, an active identity awaiting recovery, and an inactive record. An administrator can open **Recover template** directly from the affected row.

![Identity records page with three fictional records and a Recover template action for the active legacy record.](docs/screenshots/identity-records.png)

## Run locally

Use Python 3.10 and Node.js 22 to reproduce the local setup. Run backend commands from the repository root. The environment template uses SQLite for a fresh local installation. PostgreSQL is supported through `DATABASE_URL`.

1. **Install the backend.** Create and activate a virtual environment, then install the pinned dependencies.

   ```sh
   python -m venv .venv
   # PowerShell: .\.venv\Scripts\Activate.ps1
   # Linux/macOS: source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

2. **Configure the environment.** For a fresh installation, copy `.env.template` to `.env`. Set `ENCRYPTION_KEY` to a Fernet key and use two different random values for `SECRET_KEY` and `REFRESH_SECRET_KEY`. For an existing database, keep its original encryption key. [Environment template](.env.template)

   ```sh
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   python -c "import secrets; print(secrets.token_hex(32)); print(secrets.token_hex(32))"
   ```

3. **Prepare the database, model, and account.** Set `ADMIN_PASSWORD` in the shell environment before provisioning. The seed command creates the username `insa_admin` for that password. It also supports `OPERATOR_PASSWORD` and `AUDITOR_PASSWORD` for separate roles. The initial model setup needs access to the weights.

   ```sh
   python -m init_system
   python -m scripts.download_model
   python -m scripts.seed_users
   python -m gateway.main
   ```

4. **Start the workspace** in a second terminal.

   ```sh
   cd frontend
   npm ci
   npm run dev
   ```

   [Open the operator workspace](http://localhost:5173) · [Check the local gateway](http://localhost:8000/health)

## Matching policy

Both workflows require exactly one sufficiently large and detectable face. Capture failures prompt a retry before scoring. For a valid capture, the defaults apply to **raw cosine similarity**.

| Raw score | Claimed-ID verification | Gallery identification |
| --- | --- | --- |
| Below 0.40 | No match | No match |
| 0.40 up to, but excluding, 0.55 | Manual review | Manual review |
| 0.55 or higher | Accept the claim | Accept if the lead over the runner-up is at least 0.05, or there is only one eligible candidate. Otherwise request review. |

The thresholds are configurable through `MATCH_THRESHOLD`, `VERIFY_ACCEPT`, `IDENTIFY_ACCEPT`, and `IDENTIFY_MARGIN`. The installed still-image pipeline does not establish live presence. Enabling `REQUIRE_LIVE_CAPTURE` blocks biometric operations until a validated provider is integrated. [Decision policy](services/matching/decision_engine.py)

### Measured on the supplied test split

Of 500 same-person verification attempts, **290 passed automatically**, 23 went to review, five scored below the review threshold, and 182 required a new capture. Of 500 different-person attempts, 358 scored no match and 142 required a new capture. The model accepted zero different-person claims in this split. [Full results, 54-person gallery simulation, and reproduction commands](docs/evaluation.md)

## Repository guide

| Path | Responsibility |
| --- | --- |
| [frontend/src](frontend/src) | React workspace, camera and upload controls, records, and review actions |
| [gateway](gateway) | FastAPI routes, sessions, role checks, adapters, and request limits |
| [services/face_processing](services/face_processing) · [services/embedding](services/embedding) | Capture validation, model loading, and face embeddings |
| [services/matching](services/matching) · [services/enrollment](services/enrollment) | Template binding, exact search, threshold decisions, and enrollment |
| [database](database) | SQL models, encryption, and additive schema migration |
| [scripts](scripts) · [tests](tests) | Provisioning, gallery reconciliation, offline evaluation, and regression tests |
| [deployment](deployment) · [monitoring](monitoring) | Container configuration, Kubernetes manifests, and service metrics |
