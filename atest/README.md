# ApolloExplorer × ATestFramework — independent consumer

ApolloExplorer-owned `atest/` directory. Consumes an **installed**
`atestframework` package pinned to a specific reviewed commit; keeps suites,
oracles, evidence and disposition **outside** the ATestFramework repository.

## Bounds (ratified objective)

- Disposable AmigaOS before any physical ApolloOS (physical contact: **out of scope**).
- No unrestricted EXEC; no hardcoded `ATestFramework/src` source-tree imports.
- Consumer-specific protocol knowledge stays in this tree (`protocol/`, extensions,
  `ae_application_lifecycle_adapter.py`).
- Legacy `ae_disposable_lifecycle` (`ae_lifecycle_adapter.py` + `targets/disposable_lifecycle.json`)
  is **disabled** after run `b70adab4` rejection (retained as historical evidence only).

## Quick start

```bash
cd atest
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv-win\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install "git+https://github.com/AmanitaHouse/ATestFramework.git@efae401eadb2113c0fa0c635186d8c4b2c927add"
python tools/run_ae_lifecycle_adoption.py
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
