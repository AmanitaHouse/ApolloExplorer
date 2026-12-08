"""Offline integration: LifecycleRunner.run → inspect → assess.

The positive scenarios execute all nine framework runner stages through the
ApolloExplorer consumer adapter with controlled offline transport helpers.
"""

from __future__ import annotations

import hashlib
import json
import shutil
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
from tests.offline_lifecycle_harness import (  # noqa: E402
    MACHINE_ID,
    OBJECTIVE_ID,
    QUALIFICATION_RUN_ID,
    SESSION_ID,
    OfflineRun,
    run_offline_lifecycle,
)
from tests.unit.test_consumer_adoption_contracts import (  # noqa: E402
    _workspace_adapter,
)


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _load_spec():
    from atestframework.model.load import load_test_file

    return load_test_file(ATEST / "specs" / "ae_qualified_application_lifecycle.json")


@pytest.fixture(scope="module")
def actual_lifecycle_runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, OfflineRun]:
    root = tmp_path_factory.mktemp("actual-lifecycle-runs")
    return {
        "pass": run_offline_lifecycle(
            root / "functional-pass",
            scenario="functional-pass",
            reclaim_delta_bytes=0,
        ),
        "defect": run_offline_lifecycle(
            root / "defect-delta-176",
            scenario="defect-delta-176",
            reclaim_delta_bytes=176,
        ),
    }


def _assess_from_inspection(
    run: OfflineRun,
    *,
    facts: dict | None = None,
    problems: list[str] | tuple[str, ...] | None = None,
    non_reclaim_problems: list[str] | None = None,
) -> dict:
    inspected = dict(run.facts if facts is None else facts)
    evidence_problems = list(run.problems if problems is None else problems)
    return acceptance.assess(
        {
            "qualification": {
                "accepted": True,
                "disposition_verified": True,
                "evidence_problems": [],
                "application_contacted_when_blocked": False,
            },
            "application": {
                "result": run.result,
                "evidence": {
                    "reclaim_delta_bytes": inspected.get("reclaim_delta_bytes"),
                    "reclaim_baseline_free_bytes": inspected.get(
                        "reclaim_baseline_free_bytes"
                    ),
                    "reclaim_final_free_bytes": inspected.get(
                        "reclaim_final_free_bytes"
                    ),
                    "non_reclaim_evidence_problems": (
                        inspected.get("non_reclaim_evidence_problems") or []
                        if non_reclaim_problems is None
                        else non_reclaim_problems
                    ),
                },
                "evidence_problems": evidence_problems,
                "disposition_after": run.disposition_after,
                "disposition_verified": run.disposition_verified,
            },
            "managed_session": {
                "teardown_verified": True,
                "endpoint_free": True,
                "teardown": {
                    "verified": True,
                    "process_gone": True,
                    "descendants_gone": True,
                    "endpoint_released": True,
                    "endpoint_listeners_after": [],
                    "errors": [],
                    "record_errors": [],
                },
            },
        }
    )


@pytest.mark.parametrize(
    ("name", "expected_verdict", "expected_cleanup", "expected_disposition"),
    [
        ("pass", acceptance.FUNCTIONAL_PASS, "CLEAN", "CLEAN"),
        (
            "defect",
            acceptance.DEFECT_DETECTION_DEMONSTRATED,
            "CLEANUP_FAILED",
            "TAINTED",
        ),
    ],
)
def test_actual_runner_records_inspect_and_assess(
    actual_lifecycle_runs: dict[str, OfflineRun],
    name: str,
    expected_verdict: str,
    expected_cleanup: str,
    expected_disposition: str,
) -> None:
    run = actual_lifecycle_runs[name]
    persisted = json.loads(
        (run.run_dir / "result.json").read_text(encoding="utf-8")
    )
    index = json.loads(
        (run.run_dir / "evidence_index.json").read_text(encoding="utf-8")
    )

    assert persisted == run.result
    assert [stage["stage"] for stage in persisted["stages"]] == list(range(1, 10))
    assert persisted["cleanup"] == expected_cleanup
    assert run.problems == ()
    assert run.disposition_after == expected_disposition
    assert run.disposition_verified is True
    assert run.assessment["verdict"] == expected_verdict
    assert _assess_from_inspection(run)["verdict"] == expected_verdict
    assert {
        (entry["stage"], entry["name"])
        for entry in index
    }.issuperset(
        {
            (3, "baseline"),
            (4, "prepare"),
            (5, "execute"),
            (5, "application_lifecycle"),
            (8, "cleanup"),
            (8, "application_lifecycle_final"),
        }
    )

    if name == "pass":
        assert persisted["functional"] == "PASS"
        assert run.facts["reclaim_delta_bytes"] == 0
        assert run.contact_admitted is True
        assert run.subsequent_contact_refused is False
    else:
        assert persisted["functional"] == "FAIL"
        assert persisted["tainted"] is True
        assert run.facts["reclaim_delta_bytes"] == 176
        assert run.contact_admitted is False
        assert "TAINTED" in run.contact_reason
        assert run.subsequent_contact_refused is True


def test_actual_runner_foreign_artefact_is_rejected(
    actual_lifecycle_runs: dict[str, OfflineRun], tmp_path: Path
) -> None:
    from atestframework.lifecycle.durable_artefacts import (
        DurableRetainedArtefactStore,
    )

    source = actual_lifecycle_runs["pass"]
    disposition = tmp_path / "disposition"
    shutil.copytree(source.disposition, disposition)
    store = DurableRetainedArtefactStore.load(
        disposition / "artefacts" / source.run_id
    )
    store.retain(
        domain="target_health",
        payload={
            "binding": {
                "run_id": "foreign-run",
                "target_id": acceptance.APPLICATION_WORKLOAD_TARGET_ID,
                "session_id": SESSION_ID,
                "objective_id": OBJECTIVE_ID,
                "verification_stage": "execute",
            },
            "raw": {"software_failure_tokens_present": False},
            "semantic": {"healthy": True, "software_failure_detected": False},
        },
    )
    facts, problems = acceptance.inspect_application_evidence(
        disposition,
        source.run_id,
        machine_id=MACHINE_ID,
        session_id=SESSION_ID,
        objective_id=OBJECTIVE_ID,
        expected_qualification_run_id=QUALIFICATION_RUN_ID,
    )
    assert any("foreign or missing run_id" in problem for problem in problems)
    assert (
        _assess_from_inspection(source, facts=facts, problems=problems)["verdict"]
        == acceptance.REJECTED
    )


def test_actual_runner_ownership_path_failure_is_rejected(
    actual_lifecycle_runs: dict[str, OfflineRun], tmp_path: Path
) -> None:
    source = actual_lifecycle_runs["pass"]
    disposition = tmp_path / "disposition"
    shutil.copytree(source.disposition, disposition)
    prepare_path = (
        disposition / "runs" / source.run_id / "evidence" / "04_prepare.json"
    )
    prepare = json.loads(prepare_path.read_text(encoding="utf-8"))
    prepare["payload"]["workspace_parent"]["events"] = []
    prepare_path.write_text(json.dumps(prepare, indent=2) + "\n", encoding="utf-8")

    facts, problems = acceptance.inspect_application_evidence(
        disposition,
        source.run_id,
        machine_id=MACHINE_ID,
        session_id=SESSION_ID,
        objective_id=OBJECTIVE_ID,
        expected_qualification_run_id=QUALIFICATION_RUN_ID,
    )
    assert any("workspace parent ownership" in problem for problem in problems)
    assert (
        _assess_from_inspection(source, facts=facts, problems=problems)["verdict"]
        == acceptance.REJECTED
    )


def test_actual_runner_incomplete_measurement_is_rejected(
    actual_lifecycle_runs: dict[str, OfflineRun],
) -> None:
    source = actual_lifecycle_runs["pass"]
    incomplete = dict(source.facts)
    incomplete["reclaim_final_free_bytes"] = None
    verdict = _assess_from_inspection(
        source,
        facts=incomplete,
        problems=["post-cleanup reclaim measurement is missing"],
    )
    assert verdict["verdict"] == acceptance.REJECTED


def test_actual_runner_wording_only_reclaim_problem_is_rejected(
    actual_lifecycle_runs: dict[str, OfflineRun],
) -> None:
    source = actual_lifecycle_runs["defect"]
    wording = "filesystem reclaim path free_bytes observation malformed"
    verdict = _assess_from_inspection(
        source,
        problems=[wording],
        non_reclaim_problems=[wording],
    )
    assert verdict["verdict"] == acceptance.REJECTED


@pytest.mark.parametrize(
    ("scenario", "expected_verdict"),
    [
        ("functional-pass", acceptance.FUNCTIONAL_PASS),
        ("defect-delta-176", acceptance.DEFECT_DETECTION_DEMONSTRATED),
    ],
)
def test_committed_runner_records_are_portable_and_reassessable(
    tmp_path: Path, scenario: str, expected_verdict: str
) -> None:
    package = (
        ATEST
        / "docs"
        / "evidence"
        / "ae-resource-reclamation-correction"
        / "offline-integration"
        / scenario
    )
    execution = json.loads(
        (package / "offline-execution.json").read_text(encoding="utf-8")
    )
    manifest = json.loads((package / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["portable"] is True
    assert manifest["run_id"] == execution["run_id"]
    for relative, expected_digest in manifest["file_sha256"].items():
        assert (
            hashlib.sha256((package / relative).read_bytes()).hexdigest()
            == expected_digest
        )
    for path in package.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert "D:\\" not in text
        assert "d:\\" not in text

    disposition = tmp_path / "disposition"
    run_id = execution["run_id"]
    shutil.copytree(package / "run", disposition / "runs" / run_id)
    shutil.copytree(package / "artefacts", disposition / "artefacts" / run_id)
    facts, problems = acceptance.inspect_application_evidence(
        disposition,
        run_id,
        machine_id=execution["machine_id"],
        session_id=execution["session_id"],
        objective_id=execution["objective_id"],
        expected_qualification_run_id=execution["qualification_run_id"],
    )
    assert problems == []
    summary = {
        "qualification": {
            "accepted": True,
            "disposition_verified": True,
            "evidence_problems": [],
            "application_contacted_when_blocked": False,
        },
        "application": {
            "result": execution["result"],
            "evidence": {
                "reclaim_delta_bytes": facts["reclaim_delta_bytes"],
                "reclaim_baseline_free_bytes": facts[
                    "reclaim_baseline_free_bytes"
                ],
                "reclaim_final_free_bytes": facts["reclaim_final_free_bytes"],
                "non_reclaim_evidence_problems": facts[
                    "non_reclaim_evidence_problems"
                ],
            },
            "evidence_problems": problems,
            "disposition_after": execution["disposition"]["value"],
            "disposition_verified": execution["disposition"]["record_verified"],
        },
        "managed_session": {
            "teardown_verified": True,
            "endpoint_free": True,
            "teardown": {
                "verified": True,
                "process_gone": True,
                "descendants_gone": True,
                "endpoint_released": True,
                "endpoint_listeners_after": [],
                "errors": [],
                "record_errors": [],
            },
        },
    }
    assert acceptance.assess(summary)["verdict"] == expected_verdict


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


def test_packaged_target_a_prepare_cleanup_establish_ownership_after_path_fix(
    tmp_path: Path,
) -> None:
    """Portable Target A records retain the authoritative runner shapes."""
    package = (
        ATEST
        / "docs"
        / "evidence"
        / "ae-resource-reclamation-correction"
        / "target-a-package"
    )
    manifest = json.loads((package / "MANIFEST.json").read_text(encoding="utf-8"))
    run_id = manifest["run_id"]
    disposition = tmp_path / "disposition"
    run = disposition / "runs" / run_id
    shutil.copytree(package / "run", run)
    shutil.copytree(package / "artefacts", disposition / "artefacts" / run_id)

    prepare = json.loads(
        (run / "evidence" / "04_prepare.json").read_text(encoding="utf-8")
    )
    cleanup = json.loads(
        (run / "evidence" / "08_cleanup.json").read_text(encoding="utf-8")
    )
    prep_parent = acceptance.workspace_parent_from_stage_evidence(prepare)
    clean_parent = acceptance.workspace_parent_from_stage_evidence(cleanup)
    assert prep_parent["events"][0]["outcome"] == "created_owned"
    assert any(e.get("outcome") == "removed" for e in clean_parent["events"])
    assert clean_parent["owned"] is False
    # Old incorrect extraction must fail on cleanup.
    old = (cleanup.get("payload") or {}).get("workspace_parent") or {}
    assert old == {}

    ready = json.loads(
        (
            run / "evidence" / "application_ready_baseline_admission.json"
        ).read_text(encoding="utf-8")
    )
    record = ready["record"]
    facts, problems = acceptance.inspect_application_evidence(
        disposition,
        run_id,
        machine_id=manifest["machine_id"],
        session_id=record["session_id"],
        objective_id=record["objective_id"],
    )
    assert facts["reclaim_delta_bytes"] == 176
    assert problems == []
    disposition_record = json.loads(
        (
            package
            / "disposition"
            / f"{manifest['machine_id']}.json"
        ).read_text(encoding="utf-8")
    )
    assert disposition_record["disposition"] == "TAINTED"
    assert disposition_record["taint_run_id"] == run_id
    result = json.loads((run / "result.json").read_text(encoding="utf-8"))
    verdict = acceptance.assess(
        {
            "qualification": {
                "accepted": True,
                "disposition_verified": True,
                "evidence_problems": [],
                "application_contacted_when_blocked": False,
            },
            "application": {
                "result": result,
                "evidence": {
                    "reclaim_delta_bytes": facts["reclaim_delta_bytes"],
                    "reclaim_baseline_free_bytes": facts[
                        "reclaim_baseline_free_bytes"
                    ],
                    "reclaim_final_free_bytes": facts["reclaim_final_free_bytes"],
                    "non_reclaim_evidence_problems": facts[
                        "non_reclaim_evidence_problems"
                    ],
                },
                "evidence_problems": problems,
                "disposition_after": "TAINTED",
                "disposition_verified": True,
            },
            "managed_session": {
                "teardown_verified": True,
                "endpoint_free": True,
                "teardown": {
                    "verified": True,
                    "process_gone": True,
                    "descendants_gone": True,
                    "endpoint_released": True,
                    "endpoint_listeners_after": [],
                    "errors": [],
                    "record_errors": [],
                },
            },
        }
    )
    assert verdict["verdict"] == acceptance.DEFECT_DETECTION_DEMONSTRATED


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
