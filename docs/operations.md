# Operations and gallery recovery

[Project overview](../README.md) · [Matching evaluation](evaluation.md)

## Service health

| Endpoint | What it checks |
| --- | --- |
| `/health` | The gateway process responds. |
| `/service-ready` | The database and required schema are available. Recovery workflows can operate while gallery search is pending. |
| `/ready` | Every active record has a template that can be authenticated against the running model. An incomplete or incompatible gallery returns HTTP 503. |
| `/gallery/status` | Authenticated overview of active identities, stored templates, and pending recovery. |
| `/metrics` | Prometheus-compatible service metrics for administrators. |

## Recover an existing gallery

1. **Take a coordinated backup.** Preserve the database, existing Fernet key, model weights, shards, and sidecar files. Keep the previous software version for rollback. Preserve and reconcile any new enrollments before rolling back.
2. **Prepare the schema.** Run `python -m init_system` against the intended database. The additive bootstrap creates `face_templates`, `operator_sessions`, and `biometric_decisions` on an older installation. Development startup also runs this step.
3. **Reconcile the historical evidence.** Run `python -m scripts.reconcile_gallery --check-photos`. It reports counts. A reproduced digest corroborates the historical photo bytes. A conflicting identity binding requires independent review. A missing digest match can also result from a change in model or preprocessing.
4. **Recover the verified record.** An administrator opens **Records → Recover template** or **Enrollment → Recover a missing template**, confirms the national ID, and supplies an independently reviewed source or fresh capture. The system records the operator and decision reference. It refuses to overwrite an approved template or reuse an exact template bound elsewhere.
5. **Check coverage.** Compare the overview with the approved roster. A recovered identity is immediately eligible for claimed-ID verification. Gallery search resumes once all active templates pass validation. Confirm known, unknown, and ambiguous probes on a copy, including after a restart. Deactivate records only when their status justifies it.

## Deployment

- **Browser and gateway.** Use HTTPS in production, configure the frontend origin in `CORS_ORIGINS`, and set `VITE_API_URL` for the frontend build. Keep both on the same site for the rotating HttpOnly refresh cookie. The access token is held in browser memory. Restrict inbound traffic to your ingress and configure Uvicorn's trusted proxy addresses.
- **Data services.** Configure PostgreSQL, shared Redis rate limiting, two independent signing keys, and the existing template encryption key. Keep databases, photos, keys, logs, and backups outside the source distribution. Rotate any credentials that were previously exposed.
- **Containers.** The Compose stack starts the API, PostgreSQL, and Redis. Supply `POSTGRES_PASSWORD` and `CONTAINER_DATABASE_URL` for the Compose database. Kubernetes deployment needs a provisioned database, schema migration, prepared model weights, HTTPS ingress, and an externally managed `insa-secrets` Secret. [Compose](../deployment/docker/docker-compose.yml) · [Kubernetes manifests](../deployment/kubernetes)
- **Models and integrations.** Prepare model weights for the environment and confirm their usage rights. Local registry lookup is the default. Validate the external provider contract before enabling `NATIONAL_REGISTRY_ADAPTER=fayda`. External OCR requires `ALLOW_EXTERNAL_OCR=true` and a provider key. The API omits raw document text from its response.
- **Accounts.** The seed command provisions only the roles with supplied passwords. Existing accounts are preserved. Use `python -m scripts.seed_users --force` to rotate the supplied passwords and revoke those users' existing sessions.

## Development checks

Run `python -m pytest -q` from the repository root. The tests use disposable databases and sessions. Model and OCR tests require local model assets. In `frontend/`, run `npm run lint` and `npm run build`.

For a load test, install Locust separately and use an isolated gallery. The workload reads `LOAD_USERNAME`, `LOAD_PASSWORD`, `LOAD_PROBE_FILE`, and `LOAD_CLAIM`. [Load-test workload](../tests/load_test.py)
