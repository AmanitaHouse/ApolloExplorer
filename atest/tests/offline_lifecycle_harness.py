"""Controlled offline ApolloExplorer LifecycleRunner integration harness.

The harness drives the real consumer adapter methods and the framework's
``LifecycleRunner.run`` without opening a socket, launching WinUAE, or
contacting an Amiga target.  Only transport-facing operations are replaced:
resource readings, filesystem helpers, and the ApolloExplorer protocol
exercise.  Prepare, cleanup, durable acquisition/observation retention,
application-ready baseline establishment, and lifecycle evidence construction
remain the consumer adapter's implementations.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator
from unittest.mock import patch

import ae_application_lifecycle_adapter as app_mod
import disposition_record as disposition_record_mod
import qualified_acceptance as acceptance
from atestframework.adapt.application_ready_baseline import (
    build_qualification_evidence_record,
    build_qualified_environment_admission,
)
from atestframework.adapt.protocol import ResourceSnapshot
from atestframework.admit.disposable_registry import (
    DisposableTargetRegistration,
    ObjectiveAuthorisationGrant,
    ProvisioningProvenance,
    WritableStorageMount,
    inspect_registered_disposition,
    registration_binding_for,
)
from atestframework.admit.registered_binding import (
    RegisteredLoopbackBinding,
    _GENUINE_BINDINGS,
    revoke_binding,
)
from atestframework.disposition.store import DispositionStore, TargetDisposition
from atestframework.lifecycle.application_lifecycle import (
    VerificationStage,
    seal_lifecycle_objective_authorisation,
)
from atestframework.lifecycle.runner import LifecycleRunner
from atestframework.model.load import load_test_file
from atestframework.qualification_profile import (
    PROFILE_ID,
    PROFILE_OPERATING_SYSTEM,
    PROFILE_ROUTE_ID,
)
from atestframework.results.types import InfrastructureOutcome
from protocol.constants import PMT_CLOSING

ATEST = Path(__file__).resolve().parents[1]
SPEC = ATEST / "specs" / "ae_qualified_application_lifecycle.json"
OBJECTIVE_ID = "APOLLOEXPLORER_RESOURCE_RECLAMATION_CORRECTION_OFFLINE"
MACHINE_ID = "offline-ae-qualified-machine"
SESSION_ID = "offline-ae-qualified-session"
QUALIFICATION_RUN_ID = "offline-ae-qualification"
BASELINE_FREE_BYTES = 9_000_000
TOLERANCE_BYTES = 64


def _write_once_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")


class _OfflineFilesystem:
    """Small deterministic model of the RAM: trees owned by the AE adapter."""

    def __init__(self) -> None:
        self.nodes: dict[str, bytes | None] = {}

    @staticmethod
    def _normalise(path: str) -> str:
        value = str(path).rstrip("/")
        return value or str(path)

    @staticmethod
    def _prefix(path: str) -> str:
        return path if path.endswith(":") else path + "/"

    def list_dir(self, path: str) -> list[dict[str, str]]:
        parent = self._normalise(path)
        if parent != "RAM:" and (
            parent not in self.nodes or self.nodes[parent] is not None
        ):
            raise FileNotFoundError(f"object not found: {parent}")
        prefix = self._prefix(parent)
        entries: list[dict[str, str]] = []
        for candidate, value in sorted(self.nodes.items()):
            if not candidate.startswith(prefix):
                continue
            relative = candidate[len(prefix) :]
            if not relative or "/" in relative:
                continue
            entries.append(
                {"name": relative, "type": "DIR" if value is None else "FILE"}
            )
        return entries

    def mkdir(self, path: str) -> None:
        target = self._normalise(path)
        if target in self.nodes:
            raise FileExistsError(f"object exists: {target}")
        parent = target.rsplit("/", 1)[0] if "/" in target else target.split(":", 1)[0] + ":"
        if parent != "RAM:" and (
            parent not in self.nodes or self.nodes[parent] is not None
        ):
            raise FileNotFoundError(f"object not found: {parent}")
        self.nodes[target] = None

    def put_bytes(self, data: bytes, path: str) -> None:
        target = self._normalise(path)
        parent = target.rsplit("/", 1)[0]
        if parent not in self.nodes or self.nodes[parent] is not None:
            raise FileNotFoundError(f"object not found: {parent}")
        self.nodes[target] = bytes(data)

    def delete(self, path: str) -> None:
        target = self._normalise(path)
        if target not in self.nodes:
            raise FileNotFoundError(f"object not found: {target}")
        prefix = self._prefix(target)
        if self.nodes[target] is None and any(
            candidate.startswith(prefix) for candidate in self.nodes
        ):
            raise OSError(f"directory not empty: {target}")
        del self.nodes[target]


class OfflineAeApplicationLifecycleAdapter(
    app_mod.AeApplicationLifecycleAdapter
):
    """AE consumer adapter with deterministic helpers and no target transport."""

    real_target_transport = False

    def __init__(
        self,
        *,
        durable_artefact_root: Path,
        qualified_environment_admission: dict[str, Any],
        reclaim_delta_bytes: int,
    ) -> None:
        super().__init__(
            host="127.0.0.1",
            port=16801,
            roster="127.0.0.1",
            key="offline-no-secret",
            durable_artefact_root=durable_artefact_root,
            objective_authorised=True,
            allow_unregistered_offline_test=True,
            qualified_environment_admission=qualified_environment_admission,
            task_settle_seconds=0.0,
        )
        self._filesystem = _OfflineFilesystem()
        self._reclaim_delta_bytes = int(reclaim_delta_bytes)
        self._controlled_execute_completed = False

    def validate_run_scope(self, defn: Any) -> None:
        del defn

    def verify_authoritative_store(self, store: Any, *, ownership_id: str) -> None:
        del store, ownership_id

    def _before_contact(self, *, pre_run: bool = False) -> None:
        del pre_run

    @contextmanager
    def _helpers(self, *, screen: bool = False) -> Iterator[dict[str, Any]]:
        del screen
        yield {
            "list_dir": self._filesystem.list_dir,
            "mkdir": self._filesystem.mkdir,
            "put_bytes": self._filesystem.put_bytes,
            "delete": self._filesystem.delete,
            "screen_text": lambda: "Workbench healthy",
        }

    def _read_tasks(self) -> list[str]:
        return ["T\t1\tWorkbench\tWorkbench\tprocess\t1\twait"]

    def _port_open(self, port: int) -> bool:
        del port
        return False

    def read_resources(self) -> ResourceSnapshot:
        self._contact_count += 1
        cleaned = (
            self._controlled_execute_completed
            and not self.owned_paths
            and self.owned_workspace_parent is None
        )
        free_bytes = (
            BASELINE_FREE_BYTES - self._reclaim_delta_bytes
            if cleaned
            else BASELINE_FREE_BYTES
        )
        chip_free = 3_000_000
        self._observe_sysinfo(
            {
                "total_free": str(free_bytes),
                "chip_free": str(chip_free),
                "fast_free": str(free_bytes - chip_free),
            }
        )
        self.free_bytes = free_bytes
        self.resource_source = "sysinfo.total_free"
        return ResourceSnapshot(
            free_bytes=free_bytes,
            reserve_bytes=1_048_576,
            scratch_used_bytes=self.scratch_used_bytes,
            verified=True,
        )

    def execute(
        self, ops: tuple[Any, ...], *, max_scratch_bytes: int
    ) -> dict[str, Any]:
        """Controlled protocol success using the adapter's evidence machinery."""
        self._contact_count += 1
        if len(ops) != 1 or ops[0].op.lower() != app_mod.LIFECYCLE_OP:
            raise AssertionError("offline harness received an unexpected execute op")
        if dict(ops[0].args):
            raise AssertionError("offline lifecycle execute must not have arguments")
        if app_mod.SESSION_PATH not in self.owned_paths:
            raise AssertionError("prepare did not acquire the AE session path")

        with self._helpers(screen=False) as helpers:
            self._acquire_dir(
                helpers, app_mod.SERVER_DIR, authorised_op=app_mod.LIFECYCLE_OP
            )
            server_bytes = b"offline-apolloexplorer-server"
            helpers["put_bytes"](server_bytes, app_mod.SERVER_AMIGA_PATH)
            self.paths.add(app_mod.SERVER_AMIGA_PATH)
            self.owned_paths.add(app_mod.SERVER_AMIGA_PATH)
            self.allocations[app_mod.SERVER_AMIGA_PATH] = len(server_bytes)
            self.scratch_used_bytes += len(server_bytes)

            self._acquire_dir(
                helpers, app_mod.FIXTURE_DIR, authorised_op=app_mod.LIFECYCLE_OP
            )
            helpers["put_bytes"](app_mod._MARKER_BYTES, app_mod.MARKER_PATH)
            helpers["mkdir"](app_mod.SUBDIR_PATH)
            self.paths.update({app_mod.MARKER_PATH, app_mod.SUBDIR_PATH})
            self.owned_paths.update({app_mod.MARKER_PATH, app_mod.SUBDIR_PATH})

            health_raw, health_obs = self._observe_health(helpers)
            owned = tuple(sorted(self._acquired_dirs))
            fs_raw, still_present = self._observe_filesystem(helpers, owned)

        self.last_output = app_mod.EXPECTED_OUTPUT
        self.last_rc = 0
        self.last_route = SimpleNamespace(
            rc=0,
            outcome="PASS",
            oracle_ok=True,
            normalised_stdout=self.last_output,
        )
        self._shutdown_sent = True
        self._shutdown_ack = {
            "msg_type": PMT_CLOSING,
            "msg_type_hex": f"0x{PMT_CLOSING:08x}",
            "message": "Server is shutting down.",
            "socket_closed": True,
        }
        self._server_started = True
        term_raw, term_class, orderly = self._observe_termination(
            fresh_final=True, crash_signal=False
        )
        baseline_free = (
            self.baseline.free_bytes if self.baseline is not None else self.free_bytes
        )
        final_free = self.read_resources().free_bytes
        artefacts = self._retain_observation_set(
            stage=VerificationStage.EXECUTE,
            health_raw=health_raw,
            health_obs=health_obs,
            term_raw=term_raw,
            term_class=term_class,
            orderly=orderly,
            fs_raw=fs_raw,
            owned=owned,
            still_present=still_present,
            baseline_free=baseline_free,
            final_free=final_free,
        )
        evidence = self._build_evidence(
            stage=VerificationStage.EXECUTE,
            artefacts=artefacts,
            owned=owned,
            still_present=still_present,
            baseline_free=baseline_free,
            final_free=final_free,
            health_obs=health_obs,
            term_class=term_class,
            orderly=orderly,
            shutdown_completed=orderly,
            reclamation_completed=False,
            observer="ae.application_lifecycle.offline",
            startup_detail="controlled launcher completion",
            readiness_detail="controlled protocol handshake",
            execution_detail="controlled DIR fixture matched",
        )
        self.last_lifecycle_evidence = evidence.to_public_dict()
        self._controlled_execute_completed = True
        return {
            "phase": "execute",
            "output": self.last_output,
            "rc": self.last_rc,
            "application_lifecycle": dict(self.last_lifecycle_evidence),
            "adapter_declared_success": True,
            "paths": sorted(self.paths),
            "owned_paths": sorted(self.owned_paths),
            "scratch_used_bytes": self.scratch_used_bytes,
            "free_bytes": self.free_bytes,
        }


@dataclass(frozen=True)
class OfflineRun:
    scenario: str
    root: Path
    disposition: Path
    run_id: str
    machine_id: str
    session_id: str
    objective_id: str
    qualification_run_id: str
    result: dict[str, Any]
    facts: dict[str, Any]
    problems: tuple[str, ...]
    assessment: dict[str, Any]
    disposition_after: str
    disposition_verified: bool
    contact_admitted: bool
    contact_reason: str
    subsequent_contact_refused: bool

    @property
    def run_dir(self) -> Path:
        return self.disposition / "runs" / self.run_id

    @property
    def artefact_dir(self) -> Path:
        return self.disposition / "artefacts" / self.run_id


def _verified_teardown() -> dict[str, Any]:
    return {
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
    }


def _accepted_profile_fragment() -> dict[str, Any]:
    return {
        "initialisation": {"verdict": "ACCEPT"},
        "qualification": {"verdict": "ACCEPT"},
        "framework_resources": {"verdict": "ACCEPT"},
    }


def _qualified_environment_admission() -> dict[str, Any]:
    profile = _accepted_profile_fragment()
    evidence = build_qualification_evidence_record(
        evidence_id=f"{QUALIFICATION_RUN_ID}:qualification",
        profile_id=PROFILE_ID,
        initialisation=profile["initialisation"],
        qualification=profile["qualification"],
        framework_resources=profile["framework_resources"],
        run_id=QUALIFICATION_RUN_ID,
        objective_id=OBJECTIVE_ID,
        target_id=MACHINE_ID,
        operating_system=PROFILE_OPERATING_SYSTEM,
        route_id=PROFILE_ROUTE_ID,
        boot_id=SESSION_ID,
        session_id=SESSION_ID,
    )
    memory = {
        "total_free": BASELINE_FREE_BYTES,
        "chip_free": 3_000_000,
        "fast_free": BASELINE_FREE_BYTES - 3_000_000,
    }
    cold_markers = {
        "live_current_run_observation": True,
        "live_baseline_provenance_tier": "observed",
        "live_baseline_provenance_source": "registered_disposable_current_run",
        "live_baseline_run_id": QUALIFICATION_RUN_ID,
        "live_baseline_session_id": SESSION_ID,
        "live_baseline_target_id": MACHINE_ID,
        "live_baseline_observer": "sysinfo.total_free",
        "live_baseline_observed_at_utc": "2026-12-08T00:00:00Z",
        "live_baseline_artefact_id": "offline-qualification-baseline",
        "live_baseline_content_digest": "a" * 64,
    }
    return build_qualified_environment_admission(
        qualification_evidence=evidence,
        cold_baseline=memory,
        cold_baseline_provenance={
            "schema": "atestframework.live_baseline_admission.v1",
            "run_id": QUALIFICATION_RUN_ID,
            "target_id": MACHINE_ID,
            "session_id": SESSION_ID,
            "objective_id": OBJECTIVE_ID,
            "free_bytes": BASELINE_FREE_BYTES,
            "markers": cold_markers,
        },
        profile_id=PROFILE_ID,
    )


def _registration(
    root: Path, disposition: Path, registry_root: Path
) -> DisposableTargetRegistration:
    storage = root / "offline-storage"
    storage.mkdir()
    registration = DisposableTargetRegistration(
        machine_id=MACHINE_ID,
        emulator_kind="offline",
        emulator_exe=str((root / "unused-emulator").resolve()),
        emulator_sha256="0" * 64,
        config_path=str((root / "unused-config").resolve()),
        config_sha256="1" * 64,
        endpoint_host="127.0.0.1",
        endpoint_port=16801,
        authoritative_disposition_dir=str(disposition.resolve()),
        writable_storage=(
            WritableStorageMount(
                role="offline_ram_model",
                kind="directory",
                path=str(storage.resolve()),
            ),
        ),
        readonly_storage=(),
        provenance=ProvisioningProvenance(
            source_kind="controlled_offline_fixture",
            source_description="No emulator or target; deterministic helper model",
            base_os_reference="offline lifecycle contract only",
            provisioned_at="2026-12-08T00:00:00Z",
        ),
        permitted_capabilities=(
            "lifecycle.application",
            "sim.baseline",
            "sim.cleanup",
            "sim.filesystem",
        ),
        permitted_adapters=(app_mod.ADAPTER_NAME,),
        objective_grants=(
            ObjectiveAuthorisationGrant(
                objective_id=OBJECTIVE_ID,
                authorised_under="offline integration test",
                permitted_capabilities=(
                    "lifecycle.application",
                    "sim.baseline",
                    "sim.cleanup",
                    "sim.filesystem",
                ),
                permitted_prepare_ops=("mkdir",),
                permitted_execute_ops=(app_mod.LIFECYCLE_OP,),
                permitted_cleanup_ops=("rmdir",),
                max_reclaim_tolerance_bytes=TOLERANCE_BYTES,
            ),
        ),
        environment="workbench",
        registered_at="2026-12-08T00:00:00Z",
        disposition_initialised_at="2026-12-08T00:00:01Z",
    )
    registration.validate_structure()
    registry_root.mkdir()
    return registration


def _authorisation(defn: Any) -> Any:
    return seal_lifecycle_objective_authorisation(
        objective_id=OBJECTIVE_ID,
        target_id=acceptance.APPLICATION_WORKLOAD_TARGET_ID,
        session_id=SESSION_ID,
        test_id=defn.id,
        permitted_prepare=[
            {"op": operation.op, "args": dict(operation.args)}
            for operation in defn.prepare
        ],
        permitted_execute=[
            {"op": operation.op, "args": dict(operation.args)}
            for operation in defn.execute
        ],
        permitted_cleanup=[
            {"op": operation.op, "args": dict(operation.args)}
            for operation in defn.cleanup
        ],
        fictional=False,
        max_reclaim_tolerance_bytes=TOLERANCE_BYTES,
    )


def _assessment_summary(
    *,
    result: dict[str, Any],
    facts: dict[str, Any],
    problems: list[str],
    disposition_after: TargetDisposition,
    disposition_verified: bool,
) -> dict[str, Any]:
    return {
        "qualification": {
            "accepted": True,
            "disposition_verified": True,
            "evidence_problems": [],
            "application_contacted_when_blocked": False,
        },
        "application": {
            "result": result,
            "evidence": {
                "reclaim_delta_bytes": facts.get("reclaim_delta_bytes"),
                "reclaim_baseline_free_bytes": facts.get(
                    "reclaim_baseline_free_bytes"
                ),
                "reclaim_final_free_bytes": facts.get("reclaim_final_free_bytes"),
                "non_reclaim_evidence_problems": facts.get(
                    "non_reclaim_evidence_problems"
                )
                or [],
            },
            "evidence_problems": problems,
            "disposition_after": disposition_after.value,
            "disposition_verified": disposition_verified,
        },
        "managed_session": _verified_teardown(),
    }


def run_offline_lifecycle(
    root: Path,
    *,
    scenario: str,
    reclaim_delta_bytes: int,
) -> OfflineRun:
    """Run stages 1–9, inspect persisted records, and assess the result."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=False)
    disposition = root / "disposition"
    registry_root = root / "registry"
    store = DispositionStore(disposition)
    registration = _registration(root, disposition, registry_root)
    record = store.load_target(MACHINE_ID)
    record.registration_binding = registration_binding_for(
        registration,
        registry_root=registry_root,
        initialised_at=registration.disposition_initialised_at,
    )
    store.save_target(record)

    adapter = OfflineAeApplicationLifecycleAdapter(
        durable_artefact_root=disposition / "artefacts",
        qualified_environment_admission=_qualified_environment_admission(),
        reclaim_delta_bytes=reclaim_delta_bytes,
    )
    binding = RegisteredLoopbackBinding(
        machine_id=MACHINE_ID,
        adapter_name=app_mod.ADAPTER_NAME,
        objective_id=OBJECTIVE_ID,
        registry_root=str(registry_root.resolve()),
        authoritative_disposition_dir=str(disposition.resolve()),
        endpoint_host="127.0.0.1",
        endpoint_port=16801,
        session_id=SESSION_ID,
        session_pid=os.getpid(),
        session_creation_token="offline-controlled-session",
    )
    _GENUINE_BINDINGS.add(binding)
    adapter.registered_loopback_binding = binding
    receipt = SimpleNamespace(
        session_id=SESSION_ID,
        session_pid=os.getpid(),
        session_creation_token="offline-controlled-session",
    )
    defn = load_test_file(SPEC)
    runner = LifecycleRunner(
        store,
        adapter,
        target_id=acceptance.APPLICATION_WORKLOAD_TARGET_ID,
        machine_id=MACHINE_ID,
    )

    try:
        with patch(
            "atestframework.admit.registered_binding.require_bound_loopback_contact",
            return_value=receipt,
        ):
            returned = runner.run(
                defn, lifecycle_authorisation=_authorisation(defn)
            )
        result_path = store.runs / returned.run_id / "result.json"
        result = json.loads(result_path.read_text(encoding="utf-8"))
        facts, problems = acceptance.inspect_application_evidence(
            disposition,
            returned.run_id,
            machine_id=MACHINE_ID,
            session_id=SESSION_ID,
            objective_id=OBJECTIVE_ID,
            expected_qualification_run_id=QUALIFICATION_RUN_ID,
            expected_qualification_profile=_accepted_profile_fragment(),
        )
        contact_admitted, contact_reason, contact_disposition = (
            inspect_registered_disposition(
                registration, registry_root=registry_root
            )
        )
        (
            disposition_verified,
            disposition_reason,
            disposition_after,
            disposition_detail,
        ) = disposition_record_mod.verify_registered_disposition_record(
            registration,
            registry_root=registry_root,
            expected_run_id=(
                returned.run_id
                if contact_disposition == TargetDisposition.TAINTED
                else None
            ),
        )
        summary = _assessment_summary(
            result=result,
            facts=facts,
            problems=problems,
            disposition_after=disposition_after,
            disposition_verified=disposition_verified,
        )
        assessed = acceptance.assess(summary)

        subsequent_contact_refused = False
        refusal: dict[str, Any] = {}
        if disposition_after == TargetDisposition.TAINTED:
            contacts_before = adapter._contact_count
            blocked = LifecycleRunner(
                store,
                adapter,
                target_id=acceptance.APPLICATION_WORKLOAD_TARGET_ID,
                machine_id=MACHINE_ID,
            ).run(defn, lifecycle_authorisation=_authorisation(defn))
            subsequent_contact_refused = (
                blocked.infrastructure == InfrastructureOutcome.PREREQUISITE_BLOCKED
                and adapter._contact_count == contacts_before
            )
            refusal = {
                "result_run_id": blocked.run_id,
                "infrastructure": blocked.infrastructure.value,
                "messages": list(blocked.messages),
                "adapter_contacts_before": contacts_before,
                "adapter_contacts_after": adapter._contact_count,
                "refused_before_contact": subsequent_contact_refused,
            }

        execution_record = {
            "schema": "apolloexplorer.offline_lifecycle_integration.v1",
            "scenario": scenario,
            "transport": "controlled_offline_helpers",
            "winuae_launched": False,
            "target_contacted": False,
            "runner_entrypoint": "LifecycleRunner.run",
            "adapter": "AeApplicationLifecycleAdapter controlled subclass",
            "run_id": returned.run_id,
            "machine_id": MACHINE_ID,
            "session_id": SESSION_ID,
            "objective_id": OBJECTIVE_ID,
            "qualification_run_id": QUALIFICATION_RUN_ID,
            "result": result,
            "inspection": {
                "facts": facts,
                "problems": problems,
            },
            "disposition": {
                "value": disposition_after.value,
                "record_verified": disposition_verified,
                "record_reason": disposition_reason,
                "taint_run_id": disposition_detail.get("taint_run_id"),
                "contact_admitted": contact_admitted,
                "contact_reason": contact_reason,
            },
            "subsequent_contact_attempt": refusal,
            "assessment": assessed,
        }
        _write_once_json(root / "offline-execution.json", execution_record)
        return OfflineRun(
            scenario=scenario,
            root=root,
            disposition=disposition,
            run_id=returned.run_id,
            machine_id=MACHINE_ID,
            session_id=SESSION_ID,
            objective_id=OBJECTIVE_ID,
            qualification_run_id=QUALIFICATION_RUN_ID,
            result=result,
            facts=facts,
            problems=tuple(problems),
            assessment=assessed,
            disposition_after=disposition_after.value,
            disposition_verified=disposition_verified,
            contact_admitted=contact_admitted,
            contact_reason=contact_reason,
            subsequent_contact_refused=subsequent_contact_refused,
        )
    finally:
        revoke_binding(binding)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def package_offline_run(run: OfflineRun, destination: Path) -> None:
    """Copy only portable run records and artefacts into a write-once package."""
    destination.mkdir(parents=True, exist_ok=False)
    shutil.copytree(run.run_dir, destination / "run")
    shutil.copytree(run.artefact_dir, destination / "artefacts")
    shutil.copy2(run.root / "offline-execution.json", destination / "offline-execution.json")
    digests = {
        path.relative_to(destination).as_posix(): _sha256(path)
        for path in sorted(destination.rglob("*"))
        if path.is_file()
    }
    _write_once_json(
        destination / "MANIFEST.json",
        {
            "schema": "apolloexplorer.offline_lifecycle_package.v1",
            "scenario": run.scenario,
            "run_id": run.run_id,
            "verdict": run.assessment["verdict"],
            "disposition": run.disposition_after,
            "portable": True,
            "file_sha256": digests,
        },
    )


def generate_offline_integration_package(destination: Path) -> None:
    """Generate both write-once committed scenarios from actual runner runs."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="ae-offline-lifecycle-") as temp:
        temp_root = Path(temp)
        passed = run_offline_lifecycle(
            temp_root / "functional-pass",
            scenario="functional-pass",
            reclaim_delta_bytes=0,
        )
        defect = run_offline_lifecycle(
            temp_root / "defect-delta-176",
            scenario="defect-delta-176",
            reclaim_delta_bytes=176,
        )
        package_offline_run(passed, destination / passed.scenario)
        package_offline_run(defect, destination / defect.scenario)
    _write_once_json(
        destination / "MANIFEST.json",
        {
            "schema": "apolloexplorer.offline_lifecycle_collection.v1",
            "runner_entrypoint": "LifecycleRunner.run",
            "winuae_launched": False,
            "target_contacted": False,
            "scenarios": {
                passed.scenario: {
                    "run_id": passed.run_id,
                    "verdict": passed.assessment["verdict"],
                    "disposition": passed.disposition_after,
                },
                defect.scenario: {
                    "run_id": defect.run_id,
                    "verdict": defect.assessment["verdict"],
                    "disposition": defect.disposition_after,
                    "subsequent_contact_refused": defect.subsequent_contact_refused,
                },
            },
        },
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    generate_offline_integration_package(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
