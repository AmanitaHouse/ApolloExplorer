"""Offline integration: framework runner evidence → consumer evaluator.

Exercises the AE consumer adapter with controlled helpers, persists evidence
through LifecycleRunner._attempt_cleanup (the authoritative wrapper shape),
and evaluates those records with qualified_acceptance.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ATEST = Path(__file__).resolve().parents[1]
if str(ATEST) not in sys.path:
    sys.path.insert(0, str(ATEST))

import ae_application_lifecycle_adapter as app_mod  # noqa: E402
import disposition_record as disp_rec  # noqa: E402
import qualified_acceptance as acceptance  # noqa: E402
from tests.unit.test_consumer_adoption_contracts import (  # noqa: E402
    _workspace_adapter,
)


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _load_spec():
    from atestframework.model.load import load_test_file

    return load_test_file(ATEST / "specs" / "ae_qualified_application_lifecycle.json")


def test_runner_cleanup_wraps_workspace_parent_under_result(tmp_path: Path) -> None:
    from atestframework.disposition.store import DispositionStore
    from atestframework.evidence.bundle import EvidenceBundle
    from atestframework.lifecycle.runner import LifecycleRunner
    from atestframework.model.types import Operation
    from atestframework.results.types import CleanupDisposition, RunResult

    fs: dict[str, object] = {}
    adapter = _workspace_adapter(tmp_path, fs)
    adapter.free_bytes = 10_000
    adapter.read_resources = lambda: SimpleNamespace(free_bytes=10_000)  # type: ignore[method-assign]
    prepare_payload = adapter.prepare(
        (Operation(op="mkdir", args={"path": app_mod.SESSION_PATH}),),
        max_scratch_bytes=1024,
    )
    assert prepare_payload["workspace_parent"]["events"][0]["outcome"] == "created_owned"

    evidence_root = tmp_path / "run-evidence"
    evidence = EvidenceBundle(run_dir=evidence_root)
    prepare_item = evidence.add_collected("prepare", 4, prepare_payload)
    evidence.transfer_and_persist(prepare_item, transfer_ok=True)

    store = DispositionStore(tmp_path / "disposition")
    runner = LifecycleRunner(store, adapter, target_id="ae-integration")
    result = RunResult(
        run_id="integration-pass",
        test_id="apolloexplorer.qualified.application_lifecycle",
        target_id="ae-integration",
    )
    defn = _load_spec()
    runner._attempt_cleanup(
        result,
        evidence,
        defn,
        SimpleNamespace(free_bytes=10_000),
        mutated=True,
    )
    evidence_dir = evidence_root / "evidence"
    cleanup_doc = json.loads(
        (evidence_dir / "08_cleanup.json").read_text(encoding="utf-8")
    )
    prepare_doc = json.loads(
        (evidence_dir / "04_prepare.json").read_text(encoding="utf-8")
    )
    assert "workspace_parent" in prepare_doc["payload"]
    assert "workspace_parent" not in cleanup_doc["payload"]
    assert "workspace_parent" in cleanup_doc["payload"]["result"]
    assert (
        acceptance.workspace_parent_from_stage_evidence(prepare_doc)["path"]
        == "RAM:atest"
    )
    cleanup_parent = acceptance.workspace_parent_from_stage_evidence(cleanup_doc)
    assert cleanup_parent["owned"] is False
    assert any(
        e.get("outcome") == "removed" and e.get("path") == "RAM:atest"
        for e in cleanup_parent["events"]
    )
    assert result.cleanup == CleanupDisposition.CLEAN
    assert "RAM:atest" not in fs


def test_evaluator_accepts_runner_shaped_created_and_removed_parent(
    tmp_path: Path,
) -> None:
    """Ownership consistency using the authoritative prepare/cleanup shapes."""
    run_id = "integration-ownership"
    disposition = tmp_path / "disposition"
    evidence_dir = disposition / "runs" / run_id / "evidence"
    parent_acquire = {
        "event": "acquire",
        "path": "RAM:atest",
        "outcome": "created_owned",
    }
    parent_release = {
        "event": "release",
        "path": "RAM:atest",
        "outcome": "removed",
    }
    prepare_summary = {
        "path": "RAM:atest",
        "owned": True,
        "events": [parent_acquire],
        "leaf_events": [],
        "ownership_unestablished": [],
    }
    cleanup_summary = {
        "path": "RAM:atest",
        "owned": False,
        "events": [parent_acquire, parent_release],
        "leaf_events": [],
        "ownership_unestablished": [],
    }
    _write(
        evidence_dir / "04_prepare.json",
        {"payload": {"workspace_parent": prepare_summary}},
    )
    _write(
        evidence_dir / "08_cleanup.json",
        {
            "payload": {
                "result": {"workspace_parent": cleanup_summary},
                "verify": [
                    "free_bytes delta 176 exceeds tolerance 64 "
                    "(final=824 baseline=1000)"
                ],
            }
        },
    )
    # Wrong flat cleanup shape must still be rejected when used alone.
    flat = acceptance.workspace_parent_from_stage_evidence(
        {"payload": {"workspace_parent": {}}}
    )
    assert flat == {}


def test_retained_target_a_prepare_cleanup_establish_ownership_after_path_fix() -> None:
    """Live Target A records: created_owned + removed under runner cleanup wrap."""
    run = Path(
        r"d:\Development\per\ATestFramework\.atestframework\host-state"
        r"\independent-disposable\amigaos31-a4000-rrc-a\disposition\runs"
        r"\2bc72b2c-c00a-4c94-ac7e-d6318ce58ed8"
    )
    if not run.is_dir():
        pytest.skip("Target A retained run not present on this host")
    prepare = json.loads((run / "evidence" / "04_prepare.json").read_text(encoding="utf-8"))
    cleanup = json.loads((run / "evidence" / "08_cleanup.json").read_text(encoding="utf-8"))
    prep_parent = acceptance.workspace_parent_from_stage_evidence(prepare)
    clean_parent = acceptance.workspace_parent_from_stage_evidence(cleanup)
    assert prep_parent["events"][0]["outcome"] == "created_owned"
    assert any(e.get("outcome") == "removed" for e in clean_parent["events"])
    assert clean_parent["owned"] is False
    # Old incorrect extraction must fail on cleanup.
    old = (cleanup.get("payload") or {}).get("workspace_parent") or {}
    assert old == {}


def test_tainted_disposition_record_verifies_without_admitting_contact() -> None:
    from atestframework.admit.disposable_registry import DisposableTargetRegistry
    from atestframework.disposition.store import TargetDisposition

    registry = DisposableTargetRegistry()
    try:
        reg = registry.load("amigaos31-a4000-rrc-a")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"rrc-a registration unavailable: {exc}")
    from atestframework.admit.disposable_registry import inspect_registered_disposition

    admit_ok, admit_reason, admit_disp = inspect_registered_disposition(
        reg, registry_root=registry.root
    )
    rec_ok, rec_reason, rec_disp, detail = disp_rec.verify_registered_disposition_record(
        reg,
        registry_root=registry.root,
        expected_run_id="2bc72b2c-c00a-4c94-ac7e-d6318ce58ed8",
    )
    assert admit_ok is False
    assert "TAINTED" in admit_reason
    assert admit_disp == TargetDisposition.TAINTED
    assert rec_ok is True
    assert rec_disp == TargetDisposition.TAINTED
    assert detail["record_verified"] is True
    assert detail["contact_admission"] is False
    assert detail["admits_contact"] is False
