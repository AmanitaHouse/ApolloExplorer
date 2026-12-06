# ApolloExplorer × ATestFramework 0.1.0rc1 — independent consumer

ApolloExplorer-owned `atest/` directory. Installs the **published** developer
preview package; keeps suites, oracles, evidence and disposition **outside**
the ATestFramework repository.

## Bounds (ratified objective)

- Disposable AmigaOS before any physical ApolloOS (physical contact: **out of scope**).
- No unrestricted EXEC; no framework modifications; no catalogue expansion.
- Consumer-specific protocol knowledge stays in this tree (`protocol/`, extensions).
- Where the published framework cannot support an operation, **record the
  limitation** — do not silently bypass lifecycle or safety controls.

## Quick start

```bash
cd atest
python3 -m venv .venv
source .venv/bin/activate          # Windows WSL: same
python -m pip install -U pip
python -m pip install "git+https://github.com/AmanitaHouse/ATestFramework.git@v0.1.0rc1"
python tools/run_adoption.py
```

Or run stages individually:


```bash
atest list-adapters
PYTHONPATH=. atest suite suite.manifest.json \
  --target-config targets/simulated.json \
  --extension consumer_extensions
python tools/verify_build_identity.py
python tools/host_protocol_rehearsal.py
python tools/check_network_isolation.py
python tools/check_tcp_prereqs.py
python tools/attempt_disposable_lifecycle.py
```

## Layout

| Path | Role |
| --- | --- |
| `targets/` | Adapter / machine / key refs (no secrets in JSON) |
| `tests/` + `suite.manifest.json` | Simulated lifecycle wiring |
| `fixtures/` | Predetermined RAM DIR oracle |
| `protocol/` | AE TCP client + loopback mock (app-owned) |
| `consumer_extensions.py` | Trusted sim ops/assertions for AE lifecycle |
| `tools/` | Build identity, TCP/isolation, disposable attempt, orchestration |
| `evidence/adoption/` | Findings artefacts (local; gitignored runs) |
| `.atestframework/` | Framework-managed results / evidence / disposition |

## Documented application lifecycle

Amiga server CLI (`ReadArgs`): `NAME/K,NOICON/s`. Session start for headless
adoption uses `NOICON`. Orderly stop: `PMT_SHUTDOWN_SERVER` (or Ctrl-C / BREAK
path in the Amiga sources). Network: listen `30302`, discovery `30301`.

## Review

See [`REVIEW.md`](REVIEW.md) and [`findings.md`](findings.md).
