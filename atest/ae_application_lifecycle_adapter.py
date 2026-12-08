"""ApolloExplorer disposable application-lifecycle adapter (consumer-owned).

Adopts the ATestFramework generic ``lifecycle.application`` contract (ADR-0013)
for a disposable WinUAE AmigaOS target. ApolloExplorer-specific knowledge
(server staging, launcher, TCP 30302 protocol, DIR fixture) lives here only.

Constraints:
- Never calls ``amiga_exec`` / unrestricted EXEC.
- ``execute`` admits ``observe_application_lifecycle`` only; it does not use
  ``observe_confined_shell_app`` as the acceptance vehicle and does not
  synthesise ``ATEST_APP_OK``. The launcher's Shell-route token only proves the
  Shell-route completed; lifecycle acceptance rests on the observed evidence.
- Authorisation comes from an externally sealed
  ``LifecycleObjectiveAuthorisation``; this adapter never self-authorises.
- Contact is limited to the disposable loopback AmiGent endpoint.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, ClassVar, Mapping

ATEST_ROOT = Path(__file__).resolve().parent
if str(ATEST_ROOT) not in sys.path:
    sys.path.insert(0, str(ATEST_ROOT))

from atestframework.adapt.amigent.app_shell_route import (  # noqa: E402
    bind_native_app,
    run_confined_app_shell_route,
)
from atestframework.adapt.amigent.disposable_endpoint import (  # noqa: E402
    DISPOSABLE_MACHINE_ID,
    assert_adapter_disposable_identity,
    require_disposable_endpoint,
    require_registered_disposable_for_loopback,
)
from atestframework.adapt.amigent.disposable_observations import (  # noqa: E402
    observe_filesystem_path,
    observe_filesystem_paths_absent,
    observe_screen_health,
    observe_tasks_state,
)
from atestframework.adapt.amigent.echo_shell_route_admission import (  # noqa: E402
    STAGING_DIR as SHELL_ROUTE_STAGING_DIR,
)
from atestframework.adapt.amigent.resource_measure import (  # noqa: E402
    measure_via_channel,
    snapshot_from_sysinfo,
)
from atestframework.adapt.errors import (  # noqa: E402
    AdapterError,
    CleanupError,
    CommunicationsError,
)
from atestframework.adapt.protocol import (  # noqa: E402
    AdapterStateView,
    BaselineSnapshot,
    CapabilitySet,
    ResourceSnapshot,
)
from atestframework.adapt.registry import (  # noqa: E402
    get_adapter_factory,
    register_adapter,
)
from atestframework.adapt.application_ready_baseline import (  # noqa: E402
    APPLICATION_READY_BASELINE_DOMAIN,
    ApplicationReadyBaselineAdmission,
    ApplicationReadyBaselineRegistry,
)
from atestframework.adapt.live_baseline import (  # noqa: E402
    LIVE_BASELINE_DOMAIN,
    LIVE_PROVENANCE_SOURCE,
    LIVE_PROVENANCE_TIER,
    build_live_baseline_artefact,
)
from atestframework.adapt.live_baseline import utc_timestamp as live_utc_timestamp  # noqa: E402
from atestframework.admit.disposable_registry import (  # noqa: E402
    DisposableTargetRegistration,
    DisposableTargetRegistry,
    LiveSessionAdmissionReceipt,
    TargetAdmissionError,
    verify_no_state_dir_bypass,
)
from atestframework.admit.registered_binding import (  # noqa: E402
    bound_run_id,
    is_genuine_binding,
)
from atestframework.lifecycle.application_lifecycle import (  # noqa: E402
    ABSOLUTE_MAX_RECLAIM_TOLERANCE_BYTES,
    ApplicationLifecycleEvidence,
    EvidenceProvenance,
    FilesystemCleanupObservation,
    ObservationArtefact,
    PhaseRecord,
    ProcessTerminationObservation,
    ResourceReclaimObservation,
    TargetHealthObservation,
    TerminationClass,
    VerificationStage,
    VerifiedAcquisition,
    ok_phase,
)
from atestframework.lifecycle.durable_artefacts import (  # noqa: E402
    DurableRetainedArtefactStore,
)
from atestframework.model.types import Operation  # noqa: E402
from atestframework.qualification_profile import (  # noqa: E402
    PROFILE_ID,
    PROFILE_OPERATING_SYSTEM,
    PROFILE_ROUTE_ID,
    build_application_ready_baseline_record,
)
from atestframework.target_config import TargetConfigError  # noqa: E402

from protocol.client import ApolloExplorerClient, ShutdownAck  # noqa: E402
from protocol.constants import MAIN_LISTEN_PORTNUMBER, PMT_CLOSING  # noqa: E402

ADAPTER_NAME = "ae_application_lifecycle"
LIFECYCLE_OP = "observe_application_lifecycle"

FIXTURE = json.loads(
    (ATEST_ROOT / "fixtures" / "ram_dir_fixture.json").read_text(encoding="utf-8")
)
DEFAULT_SERVER = (
    ATEST_ROOT
    / "artifacts"
    / "builds"
    / "d6b8583-a0a164b7571c"
    / "ApolloExplorerSrv"
)
DEFAULT_LAUNCHER = ATEST_ROOT / "artifacts" / "ae_lifecycle_launcher"
DEFAULT_ARTEFACT_ROOT = ATEST_ROOT / "evidence" / "adoption" / "artefacts"

# Session path acquired by the sealed prepare mkdir (under RAM:atest/).
SESSION_PATH = "RAM:atest/ae-lifecycle/"
_SESSION_PARENT = "RAM:atest"
SESSION_MARKER = SESSION_PATH + "owned-marker"
_SESSION_MARKER_BYTES = b"ATF-AE-LIFECYCLE-OWNED\n"

# Server staging: separate from Shell-route staging (route refuses pre-existing).
SERVER_DIR = "RAM:atest-ae"
SERVER_AMIGA_PATH = f"{SERVER_DIR}/ApolloExplorerSrv"
FIXTURE_DIR = FIXTURE["path"]  # RAM:AEFixture
MARKER_PATH = f"{FIXTURE_DIR}/marker.txt"
SUBDIR_PATH = f"{FIXTURE_DIR}/subdir"
_MARKER_BYTES = b"AE_MARK_0123"  # 12 bytes, as fixture size

EXPECTED_NAMES = tuple(FIXTURE["expected_names_excluding_root"])
EXPECTED_OUTPUT = "AE_DIR=" + ",".join(sorted(EXPECTED_NAMES))

# Documented Amiga server tasks (ApolloExplorerServerAmiga.c,
# AEDiscoveryThread.c, AEClientThread.c).
AE_TASK_NEEDLES = ("apolloexplorer", "aediscoverythread", "aeclientthread")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm_dir(path: str) -> str:
    return path.rstrip("/") + "/"


class _OwnershipUnavailable(Exception):
    """The listing needed to establish ownership failed or was ambiguous."""


def _directory_present(list_dir: Any, parent: str, name: str) -> bool:
    """Return directory presence from its parent's successful listing."""
    try:
        entries = list(list_dir(parent))
    except Exception as exc:  # noqa: BLE001
        raise _OwnershipUnavailable(f"listing {parent} failed: {exc}") from exc
    present = False
    for entry in entries:
        entry_name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(entry_name, str) or not entry_name:
            raise _OwnershipUnavailable(f"unrecognised entry in {parent} listing")
        if entry_name.lower() != name.lower():
            continue
        kind = entry.get("type")
        if kind is not None and str(kind).upper() not in {"DIR", "DRAWER"}:
            raise _OwnershipUnavailable(
                f"{name} in {parent} exists and is not a directory"
            )
        present = True
    return present


def _nested_directory_present(list_dir: Any, path: str) -> bool:
    """Check a nested drawer without listing a parent known to be absent."""
    leaf = path.rstrip("/")
    if ":" not in leaf:
        raise _OwnershipUnavailable(f"path is not Amiga absolute: {path}")
    volume, rest = leaf.split(":", 1)
    parts = [part for part in rest.split("/") if part]
    if not parts:
        raise _OwnershipUnavailable(f"cannot assess volume root: {path}")
    current = f"{volume}:"
    for index, part in enumerate(parts):
        if not _directory_present(list_dir, current, part):
            return False
        if index < len(parts) - 1:
            current = f"{current}{part}" if current.endswith(":") else f"{current}/{part}"
    return True


@dataclass
class AeApplicationLifecycleAdapter:
    """Non-fictional disposable ApolloExplorer lifecycle adapter (ADR-0013)."""

    registered_adapter_name: ClassVar[str] = ADAPTER_NAME
    real_target_transport: ClassVar[bool] = True

    host: str
    port: int
    roster: str
    key: str
    amigent_src: Path | None = None
    environment: str = "workbench"
    # Contract opt-in (necessary, never sufficient without sealed authorisation).
    application_lifecycle_contract: bool = True
    # The runner admits non-fictional lifecycle only when this is True; contact
    # is still pinned to the disposable loopback endpoint below.
    disposable_lifecycle_observation: bool = True
    objective_authorised: bool = False
    require_tls: bool = False
    expected_machine_id: str = ""
    registration: DisposableTargetRegistration | None = None
    allow_unregistered_offline_test: bool = False
    last_session_receipt: LiveSessionAdmissionReceipt | None = None
    launcher_binary_path: Path | None = None
    server_binary_path: Path | None = None
    launcher_workload_id: str = "apolloexplorer.lifecycle_launcher"
    server_workload_id: str = "apolloexplorer.server"
    expected_launcher_sha256: str | None = None
    expected_server_sha256: str | None = None
    max_binary_bytes: int | None = None
    ae_listen_port: int = MAIN_LISTEN_PORTNUMBER
    protocol_timeout: float = 20.0
    require_shell_task_termination: bool = True
    task_settle_seconds: float = 15.0
    # Durable artefacts.
    durable_artefact_root: Path | None = None
    artefact_store: DurableRetainedArtefactStore = field(
        default_factory=DurableRetainedArtefactStore
    )
    lifecycle_require_artefact_verification: bool = True
    lifecycle_max_artefact_staleness_seq: int = 32
    # Bound per run by the runner (bind_lifecycle_run_context).
    lifecycle_run_id: str = ""
    lifecycle_objective_id: str = ""
    lifecycle_target_id: str = ""
    lifecycle_session_id: str = ""
    lifecycle_max_tolerance: int = 0
    # Observed state.
    last_lifecycle_evidence: dict[str, Any] | None = None
    last_route: Any = None
    last_output: str = ""
    last_rc: int | None = None
    last_reclaim_delta_bytes: int | None = None
    baseline: BaselineSnapshot | None = None
    resource_source: str = ""
    paths: set[str] = field(default_factory=set)
    owned_paths: set[str] = field(default_factory=set)
    pending_acquisitions: list[VerifiedAcquisition] = field(default_factory=list)
    allocations: dict[str, int] = field(default_factory=dict)
    free_bytes: int = 0
    scratch_used_bytes: int = 0
    _contact_count: int = 0
    _acquired_dirs: list[str] = field(default_factory=list)
    owned_workspace_parent: str | None = None
    workspace_parent_events: list[dict[str, Any]] = field(default_factory=list)
    workspace_leaf_events: list[dict[str, Any]] = field(default_factory=list)
    workspace_ownership_unestablished: list[str] = field(default_factory=list)
    _server_started: bool = False
    _shutdown_sent: bool = False
    _shutdown_ack: dict[str, Any] | None = None
    _lifecycle_detail: dict[str, Any] = field(default_factory=dict)
    qualified_environment_admission: dict[str, Any] | None = None
    application_ready_registry: ApplicationReadyBaselineRegistry = field(
        default_factory=ApplicationReadyBaselineRegistry
    )
    application_ready_record: dict[str, Any] | None = None
    application_ready_admission: ApplicationReadyBaselineAdmission | None = None
    application_ready_artefact: dict[str, Any] | None = None
    live_baseline_markers: dict[str, Any] | None = None
    _last_sysinfo: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.registration is None and not self.allow_unregistered_offline_test:
            raise TargetAdmissionError(
                "ae_application_lifecycle requires an internally bound disposable "
                "target registration; fixed host/port construction is refused"
            )
        if self.registration is not None:
            self.expected_machine_id = self.registration.machine_id
        elif not self.expected_machine_id:
            self.expected_machine_id = DISPOSABLE_MACHINE_ID
        require_disposable_endpoint(
            host=self.host,
            port=self.port,
            roster=self.roster,
            machine_id=self.expected_machine_id,
            registration=self.registration,
        )
        if self.durable_artefact_root is None and self.registration is not None:
            self.durable_artefact_root = (
                Path(self.registration.authoritative_disposition_dir) / "artefacts"
            )
        self.lifecycle_max_tolerance = self._clamp(self.lifecycle_max_tolerance)
        if self.durable_artefact_root is not None:
            self.artefact_store = DurableRetainedArtefactStore(
                root=Path(self.durable_artefact_root)
            )
        # Genuine mode requires semantic payloads on retained artefacts.
        setattr(self.artefact_store, "require_semantic_payloads", True)

    # ------------------------------------------------------------------
    # Admission surface
    # ------------------------------------------------------------------

    def physical_contact_allowed(self) -> bool:
        return bool(self.objective_authorised)

    def validate_run_scope(self, defn: Any) -> None:
        self._before_contact(pre_run=True)

    def verify_authoritative_store(self, store: Any, *, ownership_id: str) -> None:
        if ownership_id != self.expected_machine_id:
            raise TargetAdmissionError(
                f"disposition ownership mismatch: {ownership_id!r} != "
                f"{self.expected_machine_id!r}"
            )
        binding = getattr(self, "registered_loopback_binding", None)
        if not is_genuine_binding(binding) or binding.machine_id != self.expected_machine_id:
            raise TargetAdmissionError(
                "ApolloExplorer lifecycle run is not bound to its authoritative "
                "registered disposition"
            )
        verify_no_state_dir_bypass(
            self.registration or DisposableTargetRegistry().load(self.expected_machine_id),
            getattr(store, "root", None),
        )

    def probe_capabilities(self) -> CapabilitySet:
        return CapabilitySet(
            capabilities=frozenset(
                {
                    "lifecycle.application",
                    "sim.baseline",
                    "sim.cleanup",
                    "sim.filesystem",
                    "ae.application_lifecycle",
                }
            ),
            environment=self.environment,
            fictional=False,
        )

    def seal_lifecycle_authorisation(self, defn: Any, *, target_id: str) -> Any:
        raise AdapterError(
            "ae lifecycle adapter refuses self-authorisation; supply a sealed "
            "LifecycleObjectiveAuthorisation externally"
        )

    def bind_lifecycle_run_context(
        self,
        *,
        run_id: str,
        objective_id: str,
        target_id: str,
        session_id: str,
        max_reclaim_tolerance_bytes: int = 0,
    ) -> None:
        self.lifecycle_run_id = run_id
        self.lifecycle_objective_id = objective_id
        self.lifecycle_target_id = target_id
        self.lifecycle_session_id = session_id
        self.lifecycle_max_tolerance = self._clamp(max_reclaim_tolerance_bytes)
        self._acquired_dirs = []
        self.owned_workspace_parent = None
        self.workspace_parent_events.clear()
        self.workspace_leaf_events.clear()
        self.workspace_ownership_unestablished.clear()
        self._server_started = False
        self._shutdown_sent = False
        self._shutdown_ack = None
        self._lifecycle_detail = {}
        self.pending_acquisitions.clear()
        self._use_run_artefact_store(run_id)

    def verified_session_acquisitions(self) -> list[VerifiedAcquisition]:
        items = list(self.pending_acquisitions)
        self.pending_acquisitions.clear()
        return items

    @staticmethod
    def _clamp(value: int) -> int:
        return max(0, min(int(value), ABSOLUTE_MAX_RECLAIM_TOLERANCE_BYTES))

    def _before_contact(self, *, pre_run: bool = False) -> None:
        assert_adapter_disposable_identity(self)
        binding = getattr(self, "registered_loopback_binding", None)
        if binding is not None and binding.machine_id != self.expected_machine_id:
            raise AdapterError(
                f"run binding {binding.machine_id!r} does not match registered "
                f"machine {self.expected_machine_id!r}"
            )
        receipt = require_registered_disposable_for_loopback(
            host=self.host,
            port=self.port,
            adapter_name=self.registered_adapter_name,
            binding=binding,
            allow_active_self_lock=True,
            pre_run_admission=pre_run,
        )
        assert receipt is not None
        self.registration = receipt.registration
        self.last_session_receipt = receipt
        if self.durable_artefact_root is None:
            self.durable_artefact_root = receipt.authoritative_disposition_dir / "artefacts"
        if self.lifecycle_run_id:
            self._use_run_artefact_store(self.lifecycle_run_id)

    def _use_run_artefact_store(self, run_id: str) -> None:
        if self.durable_artefact_root is None:
            return
        root = Path(self.durable_artefact_root) / run_id
        current = getattr(self.artefact_store, "root", None)
        if current is not None and Path(current).resolve() == root.resolve():
            return
        self.artefact_store = (
            DurableRetainedArtefactStore.load(root)
            if (root / "index.json").is_file()
            else DurableRetainedArtefactStore(root=root)
        )
        setattr(self.artefact_store, "require_semantic_payloads", True)

    # ------------------------------------------------------------------
    # Resources / baseline
    # ------------------------------------------------------------------

    def read_resources(self) -> ResourceSnapshot:
        self._contact_count += 1
        self._before_contact()
        self._env()
        if self.amigent_src is not None and str(self.amigent_src) not in sys.path:
            sys.path.insert(0, str(self.amigent_src))
        from amigent import safety

        safety.resume(self.host)
        time.sleep(0.2)
        try:
            snap, source = measure_via_channel(
                self._open_channel,
                scratch_used_bytes=self.scratch_used_bytes,
                reserve_bytes=1024 * 1024,
                on_sysinfo=self._observe_sysinfo,
            )
        except CommunicationsError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise CommunicationsError(f"resource measurement failed: {exc}") from exc
        self.free_bytes = snap.free_bytes
        self.resource_source = source
        return snap

    def capture_baseline(self) -> BaselineSnapshot:
        self.live_baseline_markers = None
        self._last_sysinfo = None
        snap = self.read_resources()
        self.baseline = BaselineSnapshot(
            free_bytes=snap.free_bytes,
            paths=tuple(sorted(self.paths)),
            owned_paths=tuple(sorted(self.owned_paths)),
            environment=self.environment,
            notes="ae_application_lifecycle_winuae",
        )
        if self._last_sysinfo is not None:
            self._retain_live_baseline(self._last_sysinfo, snap.free_bytes)
            if self.qualified_environment_admission is not None:
                self._establish_application_ready_baseline(self._last_sysinfo)
        return self.baseline

    def _observe_sysinfo(self, info: dict[str, Any]) -> None:
        self._last_sysinfo = {
            "observed_at": live_utc_timestamp(),
            "sysinfo": dict(info),
        }

    @staticmethod
    def _memory_from_sysinfo(info: dict[str, Any]) -> dict[str, int]:
        try:
            total = int(str(info["total_free"]).strip())
            chip = int(str(info["chip_free"]).strip())
            fast = int(str(info["fast_free"]).strip())
        except (KeyError, TypeError, ValueError) as exc:
            raise AdapterError(
                "application-ready sysinfo lacks total/chip/fast free-memory fields"
            ) from exc
        if total != chip + fast:
            raise AdapterError(
                "application-ready sysinfo total_free does not equal chip_free + fast_free"
            )
        return {"total_free": total, "chip_free": chip, "fast_free": fast}

    def _retain_live_baseline(
        self, reading: dict[str, Any], free_bytes: int
    ) -> None:
        binding = getattr(self, "registered_loopback_binding", None)
        run_id = bound_run_id(binding)
        if not run_id or not is_genuine_binding(binding):
            return
        _snap, observer = snapshot_from_sysinfo(reading["sysinfo"])
        self._use_run_artefact_store(run_id)
        record = self.artefact_store.retain(
            domain=LIVE_BASELINE_DOMAIN,
            payload=build_live_baseline_artefact(
                run_id=run_id,
                session_id=binding.session_id,
                target_id=binding.machine_id,
                objective_id=binding.objective_id,
                observer=observer,
                observed_at=reading["observed_at"],
                free_bytes=free_bytes,
                sysinfo=reading["sysinfo"],
            ),
        )
        self.live_baseline_markers = {
            "live_current_run_observation": True,
            "live_baseline_provenance_tier": LIVE_PROVENANCE_TIER,
            "live_baseline_provenance_source": LIVE_PROVENANCE_SOURCE,
            "live_baseline_run_id": run_id,
            "live_baseline_session_id": binding.session_id,
            "live_baseline_target_id": binding.machine_id,
            "live_baseline_observer": observer,
            "live_baseline_observed_at_utc": reading["observed_at"],
            "live_baseline_artefact_id": record.artefact_id,
            "live_baseline_content_digest": record.content_digest,
        }

    def public_baseline_metadata(self) -> dict[str, Any] | None:
        if self.live_baseline_markers is None:
            return None
        return {"fictional": False, "live": dict(self.live_baseline_markers)}

    def _establish_application_ready_baseline(
        self, reading: dict[str, Any]
    ) -> None:
        package = self.qualified_environment_admission or {}
        evidence = package.get("qualification_evidence")
        binding = getattr(self, "registered_loopback_binding", None)
        run_id = bound_run_id(binding)
        if not run_id or not is_genuine_binding(binding):
            raise AdapterError(
                "application-ready baseline requires a run-bound admission"
            )
        if not isinstance(evidence, dict):
            raise AdapterError(
                "qualified environment admission has no qualification evidence"
            )
        for field, actual in (
            ("objective_id", binding.objective_id),
            ("target_id", binding.machine_id),
            ("session_id", binding.session_id),
        ):
            if evidence.get(field) != actual:
                raise AdapterError(
                    f"qualification evidence {field} does not match application run"
                )
        record = build_application_ready_baseline_record(
            self._memory_from_sysinfo(reading["sysinfo"]),
            qualification_evidence=evidence,
            cold_baseline=package.get("cold_baseline") or {},
            observed_at=str(reading["observed_at"]),
            run_id=str(evidence.get("run_id") or ""),
            objective_id=binding.objective_id,
            target_id=binding.machine_id,
            operating_system=PROFILE_OPERATING_SYSTEM,
            route_id=PROFILE_ROUTE_ID,
            boot_id=str(evidence.get("boot_id") or ""),
            session_id=binding.session_id,
        )
        admission = self.application_ready_registry.establish(record)
        retained = self.artefact_store.retain(
            domain=APPLICATION_READY_BASELINE_DOMAIN,
            payload={
                "binding": {
                    "run_id": run_id,
                    "qualification_run_id": evidence["run_id"],
                    "objective_id": binding.objective_id,
                    "target_id": binding.machine_id,
                    "session_id": binding.session_id,
                    "verification_stage": "baseline",
                },
                "raw": {
                    "record": record,
                    "qualification_evidence": evidence,
                    "qualified_environment_admission": package,
                    "qualified_environment_admission_digest": package.get(
                        "content_digest"
                    ),
                },
                "semantic": {
                    "fresh_live_reading": True,
                    "profile_id": PROFILE_ID,
                    "application_ready_free_bytes": record["reading"]["total_free"],
                },
            },
        )
        self.application_ready_record = record
        self.application_ready_admission = admission
        self.application_ready_artefact = {
            "artefact_id": retained.artefact_id,
            "content_digest": retained.content_digest,
        }

    def application_ready_baseline_free_bytes(self) -> int | None:
        if self.application_ready_record is None:
            return None
        return int(self.application_ready_record["reading"]["total_free"])

    # ------------------------------------------------------------------
    # Prepare
    # ------------------------------------------------------------------

    def prepare(
        self, ops: tuple[Operation, ...], *, max_scratch_bytes: int
    ) -> dict[str, Any]:
        self._contact_count += 1
        self.pending_acquisitions.clear()
        with self._helpers(screen=False) as helpers:
            for op in ops:
                if op.op.lower() != "mkdir":
                    raise AdapterError("ae lifecycle prepare admits mkdir only")
                path = _norm_dir(str(op.args["path"]))
                if path != SESSION_PATH:
                    raise AdapterError(f"refusing prepare mkdir of unauthorised path {path}")
                if path in self.owned_paths:
                    raise AdapterError(f"refusing duplicate prepare of {path}")
                # MakeDir is not mkdir -p. Own the parent only when observed absent
                # then created here; never claim ownership of pre-existing parents.
                self._acquire_workspace_parent(helpers)
                self._acquire_workspace_leaf(helpers, path, authorised_op="mkdir")
                try:
                    helpers["put_bytes"](_SESSION_MARKER_BYTES, SESSION_MARKER)
                except Exception as exc:  # noqa: BLE001
                    raise AdapterError(
                        f"workspace marker write failed after acquiring {path}: {exc}"
                    ) from exc
                self.paths.add(SESSION_MARKER)
                self.owned_paths.add(SESSION_MARKER)
                self.allocations[SESSION_MARKER] = len(_SESSION_MARKER_BYTES)
                self.scratch_used_bytes += len(_SESSION_MARKER_BYTES)
        return {
            "phase": "prepare",
            "paths": sorted(self.paths),
            "owned_paths": sorted(self.owned_paths),
            "free_bytes": self.free_bytes,
            "workspace_parent": self._workspace_parent_summary(),
        }

    # ------------------------------------------------------------------
    # Execute
    # ------------------------------------------------------------------

    def execute(
        self, ops: tuple[Operation, ...], *, max_scratch_bytes: int
    ) -> dict[str, Any]:
        self._contact_count += 1
        if len(ops) != 1 or ops[0].op.lower() != LIFECYCLE_OP:
            raise AdapterError(
                f"ae lifecycle execute admits {LIFECYCLE_OP} only"
            )
        if dict(ops[0].args):
            raise AdapterError(f"{LIFECYCLE_OP} takes no arguments here")
        if SESSION_PATH not in self.owned_paths:
            raise AdapterError("session path not acquired under prepare")
        self._before_contact()

        server_path = Path(self.server_binary_path or DEFAULT_SERVER)
        launcher_path = Path(self.launcher_binary_path or DEFAULT_LAUNCHER)
        if not server_path.is_file() or not launcher_path.is_file():
            raise AdapterError("server or launcher binary missing under artifacts/")
        if not self.expected_server_sha256 or not self.expected_launcher_sha256:
            raise AdapterError(
                "expected_server_sha256 and expected_launcher_sha256 are required; "
                "deployed binaries cannot establish their own expected identity"
            )
        max_bin = int(self.max_binary_bytes or max_scratch_bytes)
        server_bytes = bind_native_app(
            server_path,
            workload_id=self.server_workload_id,
            expected_binary_sha256=self.expected_server_sha256,
            max_binary_bytes=max_bin,
        )
        launcher_bytes = bind_native_app(
            launcher_path,
            workload_id=self.launcher_workload_id,
            expected_binary_sha256=self.expected_launcher_sha256,
            max_binary_bytes=max_bin,
        )
        staged = len(server_bytes) + len(launcher_bytes)
        if staged > max_scratch_bytes:
            raise AdapterError("max_scratch_bytes too small for AE server+launcher")

        if self._port_open(self.ae_listen_port):
            raise AdapterError(
                f"AE listen port {self.ae_listen_port} already open — isolation refusal"
            )

        with self._helpers(screen=True) as helpers:
            # Never delete non-owned residue: refuse instead.
            for residue in (SHELL_ROUTE_STAGING_DIR, SERVER_DIR, FIXTURE_DIR):
                state, _ = self._probe_path(helpers, residue)
                if state != "absent":
                    raise AdapterError(
                        f"pre-existing or unverifiable path {residue} "
                        f"({state}) — isolation refusal (not session-owned)"
                    )

            self._acquire_dir(helpers, SERVER_DIR, authorised_op=LIFECYCLE_OP)
            helpers["put_bytes"](server_bytes, SERVER_AMIGA_PATH)
            self.paths.add(SERVER_AMIGA_PATH)
            self.owned_paths.add(SERVER_AMIGA_PATH)
            self.allocations[SERVER_AMIGA_PATH] = len(server_bytes)
            self.scratch_used_bytes += len(server_bytes)

            self._acquire_dir(helpers, FIXTURE_DIR, authorised_op=LIFECYCLE_OP)
            helpers["put_bytes"](_MARKER_BYTES, MARKER_PATH)
            helpers["mkdir"](SUBDIR_PATH)
            self.paths.update({MARKER_PATH, SUBDIR_PATH})
            self.owned_paths.update({MARKER_PATH, SUBDIR_PATH})

            self._focus_workbench(helpers["screen"])
            # The launcher may start the server even if the route later fails.
            self._server_started = True
            route = run_confined_app_shell_route(
                app_bytes=launcher_bytes,
                list_dir=helpers["list_dir"],
                mkdir=helpers["mkdir"],
                put_bytes=helpers["put_bytes"],
                delete=helpers["delete"],
                read_text=helpers["read_text"],
                screen_text=helpers["screen_text"],
                type_text=helpers["screen"].type_text,
                key=helpers["screen"].press,
                ui_tree=helpers["screen"].ui_tree,
                menus=helpers["screen"].menus,
                menu_select=self._menu_select_fn(helpers["screen"]),
                move=helpers["screen"].move,
                button=helpers["screen"].button,
                click=helpers["screen"].click,
                tasks=helpers["tasks"],
                require_shell_task_termination=self.require_shell_task_termination,
                poll_seconds=120.0,
            )
        self.last_route = route
        self.last_rc = route.rc
        self._lifecycle_detail["shell_route"] = {
            "outcome": route.outcome,
            "reason": route.reason,
            "oracle_ok": route.oracle_ok,
            "rc": route.rc,
        }
        if route.outcome != "PASS" or not route.oracle_ok or route.rc != 0:
            raise AdapterError(
                f"launcher Shell-route did not complete: {route.outcome}: "
                f"{route.reason} oracle={route.oracle_detail}"
            )

        ready = self._wait_port(self.ae_listen_port, timeout=25.0)
        self._lifecycle_detail["ae_port_ready"] = ready
        if not ready:
            raise AdapterError(
                f"ApolloExplorerSrv did not accept TCP on 127.0.0.1:"
                f"{self.ae_listen_port} after launcher start"
            )

        names, version, dir_error = self._protocol_exercise()
        closed = self._wait_port_closed(self.ae_listen_port, timeout=15.0)
        self._lifecycle_detail["listen_port_reclaimed"] = closed
        if dir_error is not None:
            raise AdapterError(f"DIR fixture request failed: {dir_error}")
        if set(names) != set(EXPECTED_NAMES):
            raise AdapterError(
                f"DIR fixture mismatch: got {sorted(names)!r} "
                f"expected {sorted(EXPECTED_NAMES)!r}"
            )
        # Let any Software Failure requester surface before observing health.
        time.sleep(1.0)

        self.last_output = "AE_DIR=" + ",".join(sorted(names))
        version_token = (
            f"{version.major}.{version.minor}.{version.rev}{version.release_type}"
        )
        self._lifecycle_detail.update(
            {"version": version_token, "dir_names": sorted(names)}
        )

        stage = VerificationStage.EXECUTE
        owned = tuple(sorted(self._acquired_dirs))
        with self._helpers(screen=False) as helpers:
            health_raw, health_obs = self._observe_health(helpers)
            fs_raw, still = self._observe_filesystem(helpers, owned)
        term_raw, term_class, orderly = self._observe_termination(
            fresh_final=True, crash_signal=bool(health_obs["software_failure_detected"])
        )
        baseline_free = (
            self.baseline.free_bytes if self.baseline is not None else self.free_bytes
        )
        final_free = self.read_resources().free_bytes
        self.last_reclaim_delta_bytes = abs(final_free - baseline_free)

        artefacts = self._retain_observation_set(
            stage=stage,
            health_raw=health_raw,
            health_obs=health_obs,
            term_raw=term_raw,
            term_class=term_class,
            orderly=orderly,
            fs_raw=fs_raw,
            owned=owned,
            still_present=still,
            baseline_free=baseline_free,
            final_free=final_free,
        )
        evidence = self._build_evidence(
            stage=stage,
            artefacts=artefacts,
            owned=owned,
            still_present=still,
            baseline_free=baseline_free,
            final_free=final_free,
            health_obs=health_obs,
            term_class=term_class,
            orderly=orderly,
            shutdown_completed=orderly,
            reclamation_completed=False,
            observer="ae.application_lifecycle.winuae",
            startup_detail="launcher Shell-route completed (route completion only)",
            readiness_detail=f"TCP {self.ae_listen_port} + handshake {version_token}",
            execution_detail="DIR fixture matched via protocol client",
        )
        self.last_lifecycle_evidence = evidence.to_public_dict()
        if not self._shutdown_sent or not self._shutdown_ack:
            err = self._lifecycle_detail.get("shutdown_error") or (
                "PMT_CLOSING shutdown acknowledgement not observed"
            )
            raise AdapterError(f"protocol shutdown verification failed: {err}")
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

    def _protocol_exercise(self) -> tuple[list[str], Any, str | None]:
        """Handshake, DIR fixture, PMT_SHUTDOWN_SERVER. Returns (names, version, err)."""
        names: list[str] = []
        dir_error: str | None = None
        try:
            client_cm = ApolloExplorerClient(
                host="127.0.0.1",
                listen_port=self.ae_listen_port,
                timeout=self.protocol_timeout,
            )
            client = client_cm.__enter__()
        except Exception as exc:  # noqa: BLE001
            raise AdapterError(f"protocol client setup failed: {exc}") from exc
        try:
            try:
                version = client.connect_and_ready()
            except Exception as exc:  # noqa: BLE001
                raise AdapterError(f"protocol handshake failed: {exc}") from exc
            try:
                entries = client.list_directory(FIXTURE["path"])
                names = [e.filename for e in entries if e.filename != FIXTURE["path"]]
            except Exception as exc:  # noqa: BLE001
                dir_error = str(exc)
            try:
                ack: ShutdownAck = client.shutdown_server()
                self._shutdown_ack = {
                    "msg_type": int(ack.msg_type),
                    "msg_type_hex": f"0x{ack.msg_type:08x}",
                    "message": ack.message,
                    "socket_closed": bool(ack.socket_closed),
                }
                self._lifecycle_detail["shutdown_ack"] = dict(self._shutdown_ack)
                self._shutdown_sent = bool(
                    ack.msg_type == PMT_CLOSING and ack.socket_closed
                )
            except Exception as exc:  # noqa: BLE001
                self._shutdown_sent = False
                self._shutdown_ack = None
                self._lifecycle_detail["shutdown_error"] = str(exc)
        finally:
            client_cm.__exit__(None, None, None)
        return names, version, dir_error

    # ------------------------------------------------------------------
    # Cleanup / verification
    # ------------------------------------------------------------------

    def cleanup(self, ops: tuple[Operation, ...]) -> dict[str, Any]:
        self._contact_count += 1
        self._before_contact()
        authorised_session = False
        for op in ops:
            if op.op.lower() != "rmdir":
                raise CleanupError("ae lifecycle cleanup admits rmdir only")
            path = _norm_dir(str(op.args.get("path", "")))
            if path != SESSION_PATH:
                raise CleanupError(f"refusing cleanup of unowned path {path}")
            if path not in self.owned_paths and self.owned_workspace_parent is None:
                raise CleanupError(f"refusing cleanup of unowned path {path}")
            # A prepare failure can leave only the parent acquired.  The sealed
            # session cleanup operation still authorises release of that
            # specifically tracked parent.
            authorised_session = True

        # Session-owned server still listening (failed run): orderly stop first.
        if self._server_started and self._port_open(self.ae_listen_port):
            self._safety_shutdown()

        with self._helpers(screen=False) as helpers:
            # Owned AE trees (children first) — only paths this session acquired.
            for tree in (FIXTURE_DIR, SERVER_DIR):
                if tree in self.owned_paths or tree in self._acquired_dirs:
                    self._delete_owned_tree(helpers, tree)
            if authorised_session:
                for target in (SESSION_MARKER, SESSION_PATH.rstrip("/")):
                    if target in self.owned_paths or _norm_dir(target) in self.owned_paths:
                        self._delete_owned_path(helpers, target)
                self._release_workspace_parent(helpers)
            # Prune ownership only for paths confirmed absent.
            for path in sorted(self.owned_paths):
                state, _ = self._probe_path(helpers, path)
                if state == "absent":
                    self.owned_paths.discard(path)
                    self.paths.discard(path)
                    self.scratch_used_bytes = max(
                        0, self.scratch_used_bytes - self.allocations.pop(path, 0)
                    )
        self.read_resources()
        return {
            "phase": "cleanup",
            "paths": sorted(self.paths),
            "owned_paths": sorted(self.owned_paths),
            "free_bytes": self.free_bytes,
            "workspace_parent": self._workspace_parent_summary(),
        }

    def cleanup_safe(self) -> tuple[bool, str]:
        return True, "cleanup limited to session-owned AE paths"

    def verify_cleanup(
        self,
        baseline: BaselineSnapshot,
        *,
        reclaim_baseline_free_bytes: int | None = None,
    ) -> tuple[bool, list[str]]:
        issues: list[str] = []
        if self._port_open(self.ae_listen_port):
            issues.append(f"AE port {self.ae_listen_port} still open")
        if self.owned_paths:
            issues.append(f"owned artefacts remain: {sorted(self.owned_paths)}")
        if self.owned_workspace_parent is not None:
            issues.append(
                f"owned workspace parent remains: {self.owned_workspace_parent}"
            )
        if self.workspace_ownership_unestablished:
            issues.append(
                "workspace ownership unestablished after failed creation: "
                f"{self.workspace_ownership_unestablished}"
            )
        self._before_contact()
        with self._helpers(screen=False) as helpers:
            for path in sorted(set(self._acquired_dirs) | set(self.owned_paths)):
                state, _ = self._probe_path(helpers, path)
                if state != "absent":
                    issues.append(f"owned path not confirmed absent: {path} ({state})")
            # Independently verify owned parent absence when this run created it.
            created_parent = any(
                e.get("path") == _SESSION_PARENT and e.get("outcome") == "created_owned"
                for e in self.workspace_parent_events
            )
            if created_parent:
                state, detail = self._probe_path(helpers, _SESSION_PARENT)
                if state != "absent":
                    issues.append(
                        f"owned workspace parent {_SESSION_PARENT} not confirmed "
                        f"absent ({state}: {detail})"
                    )
        tolerance = self._clamp(self.lifecycle_max_tolerance)
        reclaim_baseline = (
            int(reclaim_baseline_free_bytes)
            if reclaim_baseline_free_bytes is not None
            else baseline.free_bytes
        )
        delta = abs(self.free_bytes - reclaim_baseline)
        self.last_reclaim_delta_bytes = delta
        if delta > tolerance:
            issues.append(
                f"free_bytes delta {delta} exceeds tolerance {tolerance} "
                f"(final={self.free_bytes} baseline={reclaim_baseline})"
            )
        return (not issues), issues

    def collect_lifecycle_final_verification(
        self,
        *,
        owned_paths: tuple[str, ...] = (),
        baseline_free_bytes: int | None = None,
    ) -> dict[str, Any]:
        owned = tuple(owned_paths) or tuple(sorted(self._acquired_dirs))
        self._before_contact()
        with self._helpers(screen=False) as helpers:
            health_raw, health_obs = self._observe_health(helpers)
            fs_raw, still = self._observe_filesystem(helpers, owned)
        term_raw, term_class, orderly = self._observe_termination(
            fresh_final=True, crash_signal=bool(health_obs["software_failure_detected"])
        )
        final_free = self.read_resources().free_bytes
        baseline = (
            baseline_free_bytes
            if baseline_free_bytes is not None
            else (self.baseline.free_bytes if self.baseline is not None else final_free)
        )
        self.last_reclaim_delta_bytes = abs(final_free - baseline)
        stage = VerificationStage.POST_CLEANUP
        artefacts = self._retain_observation_set(
            stage=stage,
            health_raw=health_raw,
            health_obs=health_obs,
            term_raw=term_raw,
            term_class=term_class,
            orderly=orderly,
            fs_raw=fs_raw,
            owned=owned,
            still_present=still,
            baseline_free=baseline,
            final_free=final_free,
        )
        reclaimed_fs = fs_raw.get("presence_status") == "confirmed_absent" and not still
        evidence = self._build_evidence(
            stage=stage,
            artefacts=artefacts,
            owned=owned,
            still_present=still,
            baseline_free=baseline,
            final_free=final_free,
            health_obs=health_obs,
            term_class=term_class,
            orderly=orderly,
            shutdown_completed=orderly,
            reclamation_completed=reclaimed_fs,
            observer="ae.application_lifecycle.winuae.final",
            startup_detail="launcher Shell-route completed (route completion only)",
            readiness_detail="TCP + handshake observed during execute",
            execution_detail="DIR fixture matched during execute",
        )
        return evidence.to_public_dict()

    # ------------------------------------------------------------------
    # Observations
    # ------------------------------------------------------------------

    def _observe_health(
        self, helpers: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Reuse framework fail-closed screen-text health observation."""
        return observe_screen_health(
            helpers["screen_text"],
            observer="ae.screen_text",
        )

    def _observe_filesystem(
        self, helpers: dict[str, Any], owned: tuple[str, ...]
    ) -> tuple[dict[str, Any], tuple[str, ...]]:
        """Reuse framework fail-closed filesystem absence/presence observation."""
        obs = observe_filesystem_paths_absent(
            helpers["list_dir"],
            owned,
            observer="ae.amiga_list",
        )
        still = tuple(str(p) for p in obs.get("still_present") or ())
        return obs, still

    def _observe_termination(
        self, *, fresh_final: bool, crash_signal: bool
    ) -> tuple[dict[str, Any], TerminationClass, bool]:
        """Classify from documented PMT_CLOSING + independent tasks/port state."""
        route = self.last_route
        route_ok = bool(
            route is not None
            and getattr(route, "rc", None) == 0
            and getattr(route, "oracle_ok", False)
            and getattr(route, "outcome", "") == "PASS"
        )
        tasks_obs: dict[str, Any] = {}
        deadline = time.monotonic() + max(self.task_settle_seconds, 0.0)
        port_open = self._port_open(self.ae_listen_port)
        while True:
            tasks_obs = observe_tasks_state(
                self._read_tasks,
                forbidden_needles=AE_TASK_NEEDLES,
                observer="ae.tasks",
            )
            port_open = self._port_open(self.ae_listen_port)
            tasks_ok = bool(
                tasks_obs.get("observed") and tasks_obs.get("tasks_observation_ok")
            )
            ae_tasks = list(tasks_obs.get("forbidden_tasks_observed") or [])
            shell_tasks = list(tasks_obs.get("interactive_shell_tasks") or [])
            active_cmds = list(tasks_obs.get("active_shell_commands") or [])
            if (
                tasks_ok
                and not ae_tasks
                and not shell_tasks
                and not active_cmds
                and not port_open
            ) or time.monotonic() >= deadline:
                break
            time.sleep(1.0)

        tasks_ok = bool(
            tasks_obs.get("observed") and tasks_obs.get("tasks_observation_ok")
        )
        ae_tasks = list(tasks_obs.get("forbidden_tasks_observed") or [])
        shell_tasks = list(tasks_obs.get("interactive_shell_tasks") or [])
        active_cmds = list(tasks_obs.get("active_shell_commands") or [])
        ae_present = bool(ae_tasks)
        shell_present = bool(shell_tasks or active_cmds)
        ack = dict(self._shutdown_ack or {})
        ack_ok = bool(
            self._shutdown_sent
            and ack.get("msg_type") == PMT_CLOSING
            and ack.get("socket_closed") is True
        )

        raw = {
            "observer": "ae.tasks+listener+protocol",
            "observed_at": _utc_now(),
            "rc": getattr(route, "rc", None) if route is not None else None,
            "outcome": getattr(route, "outcome", None) if route is not None else None,
            "oracle_ok": getattr(route, "oracle_ok", None) if route is not None else None,
            "normalised_stdout": (
                getattr(route, "normalised_stdout", None) if route is not None else None
            ),
            "tasks_observation_ok": tasks_ok,
            "task_count": int(tasks_obs.get("task_count") or 0),
            # Key name is the framework entailment key; it carries the AE tasks.
            "echo_task_present": ae_present or shell_present,
            "ae_task_present": ae_present,
            "ae_tasks_observed": ae_tasks,
            "interactive_shell_tasks_observed": shell_tasks,
            "active_shell_commands_observed": active_cmds,
            "tasks_snapshot": list(tasks_obs.get("tasks_snapshot") or []),
            "tasks_error": str(tasks_obs.get("tasks_error") or ""),
            "listen_port": self.ae_listen_port,
            "listen_port_open": port_open,
            "shutdown_request_delivered": self._shutdown_sent,
            "shutdown_protocol_ack": ack,
            "shutdown_protocol_verified": ack_ok,
            "software_failure_signal": bool(crash_signal),
            "fresh_final_observation": bool(fresh_final),
        }
        if crash_signal:
            return raw, TerminationClass.CRASH, False
        if not tasks_ok:
            return raw, TerminationClass.UNKNOWN, False
        if port_open or ae_present or shell_present:
            return raw, TerminationClass.STILL_RUNNING, False
        if not route_ok:
            return raw, TerminationClass.UNKNOWN, False
        if ack_ok:
            return raw, TerminationClass.ORDERLY, True
        return raw, TerminationClass.PORT_CLOSED_WITHOUT_ORDERLY, False

    # ------------------------------------------------------------------
    # Retention / evidence
    # ------------------------------------------------------------------

    def _binding_dict(self, stage: str) -> dict[str, str]:
        return {
            "run_id": self.lifecycle_run_id,
            "objective_id": self.lifecycle_objective_id,
            "target_id": self.lifecycle_target_id,
            "session_id": self.lifecycle_session_id,
            "verification_stage": stage,
        }

    def _retain_observation_set(
        self,
        *,
        stage: VerificationStage,
        health_raw: dict[str, Any],
        health_obs: dict[str, Any],
        term_raw: dict[str, Any],
        term_class: TerminationClass,
        orderly: bool,
        fs_raw: dict[str, Any],
        owned: tuple[str, ...],
        still_present: tuple[str, ...],
        baseline_free: int,
        final_free: int,
    ) -> tuple[ObservationArtefact, ...]:
        bind = self._binding_dict(stage.value)
        arts: list[ObservationArtefact] = []

        def retain(domain: str, raw: dict[str, Any], semantic: dict[str, Any]) -> None:
            record = self.artefact_store.retain(
                domain=domain,
                payload={"binding": bind, "raw": raw, "semantic": semantic},
            )
            arts.append(
                ObservationArtefact(
                    domain=domain,
                    artefact_id=record.artefact_id,
                    content_digest=record.content_digest,
                    captured_seq=record.captured_seq,
                )
            )

        retain(
            "target_health",
            health_raw,
            {
                "healthy": bool(health_obs.get("healthy")),
                "software_failure_detected": bool(
                    health_obs.get("software_failure_detected")
                ),
            },
        )
        retain(
            "process_termination",
            term_raw,
            {
                "classification": term_class.value,
                "orderly_shutdown_acknowledged": orderly,
                "listen_port_open": bool(term_raw.get("listen_port_open")),
            },
        )
        retain(
            "filesystem",
            fs_raw,
            {"owned_paths": list(owned), "still_present": list(still_present)},
        )
        retain(
            "resources",
            {
                "observer": "ae.sysinfo",
                "observed_at": _utc_now(),
                "resource_source": self.resource_source,
                "baseline_free_bytes": baseline_free,
                "final_free_bytes": final_free,
                "reclaim_delta_bytes": abs(final_free - baseline_free),
                "tolerance_bytes": self._clamp(self.lifecycle_max_tolerance),
            },
            {
                "baseline_free_bytes": baseline_free,
                "final_free_bytes": final_free,
            },
        )
        return tuple(arts)

    def _build_evidence(
        self,
        *,
        stage: VerificationStage,
        artefacts: tuple[ObservationArtefact, ...],
        owned: tuple[str, ...],
        still_present: tuple[str, ...],
        baseline_free: int,
        final_free: int,
        health_obs: dict[str, Any],
        term_class: TerminationClass,
        orderly: bool,
        shutdown_completed: bool,
        reclamation_completed: bool,
        observer: str,
        startup_detail: str,
        readiness_detail: str,
        execution_detail: str,
    ) -> ApplicationLifecycleEvidence:
        health_observed = bool(health_obs.get("observed"))
        sf = bool(health_obs.get("software_failure_detected"))
        return ApplicationLifecycleEvidence(
            startup=ok_phase(observer, startup_detail),
            readiness=ok_phase(observer, readiness_detail),
            execution=ok_phase(observer, execution_detail),
            shutdown=ok_phase(
                observer,
                "PMT_SHUTDOWN_SERVER -> PMT_CLOSING; tasks exited; listener closed",
            )
            if shutdown_completed
            else PhaseRecord(
                completed=False,
                observer=observer,
                detail="not orderly",
                adapter_claimed_ok=False,
            ),
            reclamation=ok_phase(observer, "owned paths confirmed absent")
            if reclamation_completed
            else PhaseRecord(
                completed=False,
                observer=observer,
                detail="pending",
                adapter_claimed_ok=False,
            ),
            target_health=TargetHealthObservation(
                observed=health_observed,
                healthy=bool(health_obs.get("healthy")) if health_observed else False,
                software_failure_detected=sf,
                software_failure_code="screen_token" if sf else None,
                alert_text=str(health_obs.get("quality") or ""),
                observer=observer,
            ),
            termination=ProcessTerminationObservation(
                observed=True,
                classification=term_class,
                listen_port_open=self._port_open(self.ae_listen_port),
                orderly_shutdown_acknowledged=orderly,
                observer=observer,
                detail="ae_protocol_shutdown_observed"
                if orderly
                else "termination_not_orderly",
            ),
            filesystem=FilesystemCleanupObservation(
                observed=True,
                owned_paths=owned,
                still_present=still_present,
                observer=observer,
            ),
            resources=ResourceReclaimObservation(
                observed=True,
                baseline_free_bytes=baseline_free,
                final_free_bytes=final_free,
                tolerance_bytes=self._clamp(self.lifecycle_max_tolerance),
                observer=observer,
            ),
            provenance=EvidenceProvenance.OBSERVED,
            verification_stage=stage,
            run_id=self.lifecycle_run_id,
            objective_id=self.lifecycle_objective_id,
            target_id=self.lifecycle_target_id,
            session_id=self.lifecycle_session_id,
            session_owned_paths=owned,
            observation_artefacts=artefacts,
            adapter_declared_success=True,
            notes="ApolloExplorer server lifecycle on disposable WinUAE",
        )

    def _acquire_workspace_parent(self, helpers: dict[str, Any]) -> None:
        if self.owned_workspace_parent is not None:
            return
        event: dict[str, Any] = {
            "event": "acquire",
            "path": _SESSION_PARENT,
            "observed_at": _utc_now(),
        }
        self.workspace_parent_events.append(event)
        try:
            present = _directory_present(helpers["list_dir"], "RAM:", "atest")
        except _OwnershipUnavailable as exc:
            event["outcome"] = "refused_ownership_unavailable"
            event["error"] = str(exc)
            raise AdapterError(
                f"refusing prepare before mutation: ownership of {_SESSION_PARENT} "
                f"cannot be established ({exc})"
            ) from exc
        if present:
            event["outcome"] = "pre_existing_not_owned"
            return
        try:
            helpers["mkdir"](_SESSION_PARENT)
        except Exception as exc:  # noqa: BLE001
            event["outcome"] = "mkdir_failed_ownership_unestablished"
            event["error"] = str(exc)
            self.workspace_ownership_unestablished.append(_SESSION_PARENT)
            raise AdapterError(
                f"workspace parent {_SESSION_PARENT} creation failed; its presence "
                f"and ownership are unestablished ({exc})"
            ) from exc
        event["outcome"] = "created_owned"
        self.owned_workspace_parent = _SESSION_PARENT

    def _acquire_workspace_leaf(
        self, helpers: dict[str, Any], path: str, *, authorised_op: str
    ) -> None:
        leaf = path.rstrip("/")
        event: dict[str, Any] = {
            "event": "acquire",
            "path": leaf,
            "observed_at": _utc_now(),
        }
        self.workspace_leaf_events.append(event)
        if self.owned_workspace_parent is not None:
            event["absence_basis"] = "parent_created_by_run"
        else:
            try:
                present = _nested_directory_present(helpers["list_dir"], leaf)
            except _OwnershipUnavailable as exc:
                event["outcome"] = "refused_ownership_unavailable"
                event["error"] = str(exc)
                raise AdapterError(
                    f"refusing prepare before mutation: ownership of {leaf} "
                    f"cannot be established ({exc})"
                ) from exc
            if present:
                event["outcome"] = "refused_pre_existing"
                raise AdapterError(
                    f"refusing prepare: {leaf} already exists and is not owned by this run"
                )
            event["absence_basis"] = "observed_absent"
        try:
            helpers["mkdir"](leaf)
        except Exception as exc:  # noqa: BLE001
            event["outcome"] = "mkdir_failed_ownership_unestablished"
            event["error"] = str(exc)
            self.workspace_ownership_unestablished.append(leaf)
            raise AdapterError(
                f"workspace {leaf} creation failed; its presence and ownership "
                f"are unestablished ({exc})"
            ) from exc
        event["outcome"] = "created_owned"
        self.paths.add(path)
        self.owned_paths.add(path)
        self._retain_acquisition(
            path,
            authorised_op=authorised_op,
            presence_status="present",
            error="",
            absence_basis=str(event.get("absence_basis") or "created_owned"),
        )

    def _release_workspace_parent(self, helpers: dict[str, Any]) -> None:
        parent = self.owned_workspace_parent
        if parent is None:
            return
        event: dict[str, Any] = {
            "event": "release",
            "path": parent,
            "observed_at": _utc_now(),
        }
        try:
            entries = list(helpers["list_dir"](parent) or [])
        except Exception as exc:  # noqa: BLE001
            event["outcome"] = "retained_listing_failed"
            event["error"] = str(exc)
            self.workspace_parent_events.append(event)
            return
        remaining = [
            str(e.get("name") if isinstance(e, dict) else e)
            for e in entries
            if str(e.get("name") if isinstance(e, dict) else e) not in {"", ".", ".."}
        ]
        if remaining:
            event["outcome"] = "retained_not_empty"
            event["entries"] = sorted(remaining)
            self.workspace_parent_events.append(event)
            return
        try:
            helpers["delete"](parent)
        except Exception as exc:  # noqa: BLE001
            event["outcome"] = "delete_failed"
            event["error"] = str(exc)
            self.workspace_parent_events.append(event)
            return
        self.owned_workspace_parent = None
        event["outcome"] = "removed"
        self.workspace_parent_events.append(event)

    def _workspace_parent_summary(self) -> dict[str, Any]:
        return {
            "path": _SESSION_PARENT,
            "owned": self.owned_workspace_parent is not None,
            "events": [dict(e) for e in self.workspace_parent_events],
            "leaf_events": [dict(e) for e in self.workspace_leaf_events],
            "ownership_unestablished": list(self.workspace_ownership_unestablished),
        }

    def _retain_acquisition(
        self,
        path: str,
        *,
        authorised_op: str,
        presence_status: str,
        error: str,
        absence_basis: str,
    ) -> None:
        # Track ownership before durable retention so a later retain failure
        # cannot leave an untracked created path behind.
        self.paths.add(path)
        self.owned_paths.add(path)
        if path not in self._acquired_dirs:
            self._acquired_dirs.append(path)
        try:
            record = self.artefact_store.retain(
                domain="filesystem",
                payload={
                    "binding": self._binding_dict(VerificationStage.EXECUTE.value),
                    "raw": {
                        "event": "acquisition",
                        "path": path,
                        "authorised_op": authorised_op,
                        "observed_at": _utc_now(),
                        "presence_status": presence_status,
                        "error": error,
                        "absence_basis": absence_basis,
                    },
                    "semantic": {"owned_paths": [path], "still_present": [path]},
                },
            )
        except Exception as exc:  # noqa: BLE001
            raise AdapterError(
                f"durable acquisition retention failed for {path} after ownership "
                f"was established; cleanup must still release it ({exc})"
            ) from exc
        self.pending_acquisitions.append(
            VerifiedAcquisition(
                path=path,
                artefact_id=record.artefact_id,
                content_digest=record.content_digest,
                authorised_op=authorised_op,
            )
        )

    def _acquire_dir(
        self, helpers: dict[str, Any], path: str, *, authorised_op: str
    ) -> None:
        """Own a directory only after confirmed pre-create absence and mkdir."""
        try:
            present = _nested_directory_present(helpers["list_dir"], path)
        except _OwnershipUnavailable as exc:
            raise AdapterError(
                f"refusing acquisition of {path}: ownership cannot be established "
                f"({exc})"
            ) from exc
        if present:
            raise AdapterError(
                f"refusing acquisition of pre-existing unowned path {path}"
            )
        try:
            helpers["mkdir"](path.rstrip("/"))
        except Exception as exc:  # noqa: BLE001
            self.workspace_ownership_unestablished.append(path)
            raise AdapterError(
                f"creation of {path} failed; ownership unestablished ({exc})"
            ) from exc
        self._retain_acquisition(
            path,
            authorised_op=authorised_op,
            presence_status="present",
            error="",
            absence_basis="observed_absent_then_created",
        )

    def _delete_owned_path(self, helpers: dict[str, Any], path: str) -> None:
        """Delete one owned path; failures remain for verify_cleanup."""
        normalised = path.rstrip("/")
        if (
            normalised not in {p.rstrip("/") for p in self.owned_paths}
            and _norm_dir(path) not in self.owned_paths
            and path not in self.owned_paths
        ):
            raise CleanupError(f"refusing delete of unowned path {path}")
        try:
            helpers["delete"](normalised)
        except Exception:  # noqa: BLE001
            pass

    def _delete_owned_tree(self, helpers: dict[str, Any], path: str) -> None:
        """Delete only the fixed children created by this workload."""
        if path not in self.owned_paths and path not in self._acquired_dirs:
            raise CleanupError(f"refusing tree delete of unowned path {path}")
        allowed = {
            SERVER_DIR.rstrip("/"): {"ApolloExplorerSrv": "file"},
            str(FIXTURE_DIR).rstrip("/"): {
                "marker.txt": "file",
                "subdir": "empty_dir",
            },
        }.get(path.rstrip("/"))
        if allowed is None:
            raise CleanupError(f"no fixed cleanup manifest for owned tree {path}")
        try:
            entries = list(helpers["list_dir"](path) or [])
        except Exception:  # noqa: BLE001
            return
        names = {
            str(ent.get("name"))
            for ent in entries
            if isinstance(ent, dict) and ent.get("name") not in {"", ".", "..", None}
        }
        # An unexpected child has no acquisition record.  Preserve the whole
        # tree so verification fails rather than recursively deleting it.
        if names - set(allowed):
            return
        for ent in entries:
            name = ent.get("name") if isinstance(ent, dict) else None
            if not name or name in {".", ".."}:
                continue
            child = path.rstrip("/") + "/" + name
            if allowed[name] == "empty_dir":
                try:
                    nested = list(helpers["list_dir"](child) or [])
                except Exception:  # noqa: BLE001
                    return
                if any(
                    isinstance(item, dict)
                    and item.get("name") not in {"", ".", "..", None}
                    for item in nested
                ):
                    return
            try:
                helpers["delete"](child)
            except Exception:  # noqa: BLE001
                return
        try:
            helpers["delete"](path.rstrip("/"))
        except Exception:  # noqa: BLE001
            return

    # ------------------------------------------------------------------
    # Protocol-adjacent helpers
    # ------------------------------------------------------------------

    def signal_stage(self, stage: int) -> None:
        self._contact_count += 1

    def fetch_evidence(self, kinds: tuple[str, ...]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for kind in kinds:
            if kind == "stdout":
                out[kind] = self.last_output
            elif kind == "baseline":
                out[kind] = {
                    "free_bytes": self.free_bytes,
                    "paths": sorted(self.paths),
                    "environment": self.environment,
                }
            elif kind == "paths":
                out[kind] = sorted(self.paths)
            elif kind == "application_lifecycle" and self.last_lifecycle_evidence:
                out[kind] = dict(self.last_lifecycle_evidence)
            elif kind == "ae_lifecycle":
                out[kind] = dict(self._lifecycle_detail)
        return out

    def state_view(self) -> AdapterStateView:
        return AdapterStateView(
            free_bytes=self.free_bytes,
            paths=tuple(sorted(self.paths)),
            owned_paths=tuple(sorted(self.owned_paths)),
            last_output=self.last_output,
            scratch_used_bytes=self.scratch_used_bytes,
            last_rc=self.last_rc,
        )

    def transfer_ok(self) -> bool:
        return True

    def host_persist_ok(self) -> bool:
        return True

    def result_write_ok(self) -> bool:
        return True

    def perform_recovery_checks(self) -> dict[str, Any]:
        return {"ae_port_open": self._port_open(self.ae_listen_port)}

    def _safety_shutdown(self) -> None:
        """Stop only the session-started server via the protocol client."""
        try:
            with ApolloExplorerClient(
                host="127.0.0.1",
                listen_port=self.ae_listen_port,
                timeout=self.protocol_timeout,
            ) as client:
                client.connect_and_ready()
                ack = client.shutdown_server()
                self._shutdown_ack = {
                    "msg_type": int(ack.msg_type),
                    "msg_type_hex": f"0x{ack.msg_type:08x}",
                    "message": ack.message,
                    "socket_closed": bool(ack.socket_closed),
                }
                self._shutdown_sent = bool(
                    ack.msg_type == PMT_CLOSING and ack.socket_closed
                )
        except Exception as exc:  # noqa: BLE001
            self._lifecycle_detail["safety_shutdown_error"] = str(exc)
        self._wait_port_closed(self.ae_listen_port, timeout=15.0)

    def _delete_tree(self, helpers: dict[str, Any], path: str) -> None:
        """Delete an owned directory tree (children first); errors are verified later."""
        state, _ = self._probe_path(helpers, path)
        if state == "absent":
            return
        try:
            entries = helpers["list_dir"](path) or []
        except Exception:  # noqa: BLE001
            entries = []
        for ent in entries:
            name = ent.get("name") if isinstance(ent, dict) else None
            if not name or name in {".", ".."}:
                continue
            child = path.rstrip("/") + "/" + name
            kind = str(ent.get("type") or "").upper()
            if "DIR" in kind or "DRAWER" in kind:
                self._delete_tree(helpers, child)
            else:
                try:
                    helpers["delete"](child)
                except Exception:  # noqa: BLE001
                    pass
        try:
            helpers["delete"](path)
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _probe_path(helpers: dict[str, Any], path: str) -> tuple[str, str]:
        """Reuse framework path presence probe (errors are never 'absent')."""
        raw, _ = observe_filesystem_path(
            helpers["list_dir"],
            path,
            expect_present=False,
            observer="ae.amiga_list",
        )
        status = str(raw.get("presence_status") or "")
        if status == "confirmed_absent":
            return "absent", str(raw.get("error") or "")
        if status == "present":
            return "present", ""
        return "error", str(raw.get("error") or status or "list_failed")

    def _read_tasks(self) -> list[str]:
        self._before_contact()
        ch = self._open_channel(timeout=30.0)
        try:
            rows = ch.tasks()
            if not isinstance(rows, list):
                raise AdapterError("tasks() did not return a list")
            return [str(r) for r in rows]
        finally:
            try:
                ch.close()
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------
    # AmiGent channel helpers (patterns from ae_lifecycle_adapter.py)
    # ------------------------------------------------------------------

    def _env(self) -> None:
        os.environ["AMIGENT_TESTING"] = "1"
        if not self.require_tls:
            os.environ["AMIGENT_TLS"] = "off"
        os.environ["AMIGENT_HOST"] = self.roster
        os.environ["AMIGENT_KEY"] = self.key

    def _open_channel(self, timeout: float = 60.0):
        self._env()
        if self.amigent_src is not None and str(self.amigent_src) not in sys.path:
            sys.path.insert(0, str(self.amigent_src))
        from amigent import safety
        from amigent.channel import AmigaChannel

        safety.resume(self.host)
        ch = AmigaChannel(
            self.roster, self.port, timeout=timeout, key=self.key, address=self.host
        )
        ch.connect()
        return ch

    def _helpers(self, *, screen: bool):
        """Context manager yielding channel helpers; always closes the screen."""
        self._before_contact()
        helpers = self._bind_channel_helpers(screen=screen)

        class _Ctx:
            def __enter__(inner):
                return helpers

            def __exit__(inner, *exc):
                scr = helpers.get("screen")
                if scr is not None:
                    try:
                        scr.close()
                    except Exception:  # noqa: BLE001
                        pass
                return False

        return _Ctx()

    def _bind_channel_helpers(self, *, screen: bool) -> dict[str, Any]:
        self._env()
        if self.amigent_src is not None and str(self.amigent_src) not in sys.path:
            sys.path.insert(0, str(self.amigent_src))
        from amigent import safety, screentext
        from amigent.amigentd import Amigentd

        safety.resume(self.host)
        time.sleep(0.3)
        channel = self._open_channel

        def list_dir(path: str):
            ch = channel()
            try:
                return ch.list_dir(path, recursive=False)
            finally:
                ch.close()

        def mkdir(path: str):
            ch = channel()
            try:
                ch.makedir(path)
            finally:
                ch.close()

        def put_bytes(data: bytes, amiga_path: str):
            ch = channel()
            try:
                ch.write_file(amiga_path, data, append=False)
            finally:
                ch.close()

        def delete(path: str):
            ch = channel()
            try:
                ch.delete(path)
            finally:
                ch.close()

        def read_text(path: str) -> str:
            ch = channel()
            try:
                data = ch.read_file(path)
                if isinstance(data, bytes):
                    return data.decode("iso-8859-1", errors="replace")
                return str(data)
            finally:
                ch.close()

        def screen_text() -> str:
            ch = channel()
            try:
                return screentext.render(
                    screentext.parse(ch.screen_text()), "", "", None, False
                )
            finally:
                ch.close()

        def tasks() -> list[str]:
            return self._read_tasks()

        helpers: dict[str, Any] = {
            "list_dir": list_dir,
            "mkdir": mkdir,
            "put_bytes": put_bytes,
            "delete": delete,
            "read_text": read_text,
            "screen_text": screen_text,
            "tasks": tasks,
        }
        if screen:
            scr = Amigentd(self.roster, self.port, timeout=60, key=self.key)
            try:
                scr.connect()
            except Exception as exc:  # noqa: BLE001
                raise CommunicationsError(str(exc)) from exc
            helpers["screen"] = scr
        return helpers

    @staticmethod
    def _focus_workbench(screen: Any) -> None:
        try:
            tree = screen.ui_tree()
            for w in tree if isinstance(tree, list) else []:
                if (
                    isinstance(w, dict)
                    and w.get("kind") == "window"
                    and "workbench" in str(w.get("title", "")).lower()
                ):
                    screen.click(
                        int(w["x"]) + max(40, int(w["w"]) // 2),
                        int(w["y"]) + 8,
                        "left",
                        False,
                    )
                    time.sleep(0.3)
                    break
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _menu_select_fn(screen: Any):
        def menu_select(path: str) -> str:
            parts = [p.strip().lower() for p in path.split("/") if p.strip()]
            entries = screen.menus()

            def find(kind, prefix, name):
                hits = [
                    e
                    for e in entries
                    if e["kind"] == kind
                    and e["path"][: len(prefix)] == prefix
                    and e["text"].strip().lower() == name
                ] or [
                    e
                    for e in entries
                    if e["kind"] == kind
                    and e["path"][: len(prefix)] == prefix
                    and e["text"].strip().lower().startswith(name)
                ]
                if not hits:
                    raise AdapterError(f"no menu entry {name!r}")
                return hits[0]

            chain = []
            prefix: list = []
            for kind, name in zip(("menu", "item", "sub"), parts):
                entry = find(kind, prefix, name)
                if not entry["enabled"]:
                    raise AdapterError(f"{entry['text']!r} disabled")
                chain.append(entry)
                prefix = entry["path"]
            if len(chain) < 2:
                raise AdapterError("need menu/item")

            def centre(entry: dict) -> tuple[int, int]:
                return (
                    int(entry["x"]) + max(1, int(entry["w"]) // 2),
                    int(entry["y"]) + max(1, int(entry["h"]) // 2),
                )

            screen.move(*centre(chain[0]))
            time.sleep(0.05)
            screen.button("right", True)
            time.sleep(0.15)
            for entry in chain[1:]:
                screen.move(*centre(entry))
                time.sleep(0.15)
            screen.button("right", False)
            return " / ".join(e["text"] for e in chain)

        return menu_select

    # ------------------------------------------------------------------
    # Host network helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _port_open(port: int) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            return False

    def _wait_port(self, port: int, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._port_open(port):
                return True
            time.sleep(0.5)
        return False

    def _wait_port_closed(self, port: int, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self._port_open(port):
                return True
            time.sleep(0.5)
        return not self._port_open(port)


def _factory(options: Mapping[str, Any]) -> AeApplicationLifecycleAdapter:
    from atestframework.adapt.application_ready_baseline import (
        validate_qualified_environment_admission,
    )
    from atestframework.secrets import resolve_path_option, resolve_secret_ref

    opts = dict(options)
    bound_reg = opts.get("_bound_registration") or opts.get("registration")
    if not isinstance(bound_reg, DisposableTargetRegistration):
        raise TargetConfigError(
            "ae_application_lifecycle requires internal _bound_registration"
        )
    if not bound_reg.key_path:
        raise TargetConfigError("bound registration has no key_path")
    key = resolve_secret_ref({"key_path": bound_reg.key_path})
    amigent_src = resolve_path_option(opts, "amigent_src")
    if not (amigent_src / "amigent" / "__init__.py").is_file():
        raise TargetConfigError(
            "adapter_options.amigent_src must contain amigent/__init__.py"
        )

    def opt_path(name: str) -> Path | None:
        return resolve_path_option(opts, name) if opts.get(name) else None

    def required_sha(name: str) -> str:
        value = str(opts.get(name) or "").strip().lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise TargetConfigError(f"adapter_options.{name} must be a SHA-256 digest")
        return value

    qualified_admission = None
    if opts.get("qualified_environment_admission_path"):
        qualified_path = resolve_path_option(
            opts, "qualified_environment_admission_path"
        )
        if not qualified_path.is_file():
            raise TargetConfigError(
                "adapter_options.qualified_environment_admission_path is not a file"
            )
        try:
            qualified_admission = validate_qualified_environment_admission(
                json.loads(qualified_path.read_text(encoding="utf-8")),
                profile_id=PROFILE_ID,
            )
        except Exception as exc:  # noqa: BLE001
            raise TargetConfigError(
                f"qualified environment admission refused: {exc}"
            ) from exc

    return AeApplicationLifecycleAdapter(
        host=bound_reg.endpoint_host,
        port=bound_reg.endpoint_port,
        roster=bound_reg.endpoint_host,
        key=key,
        amigent_src=amigent_src,
        environment=bound_reg.environment,
        objective_authorised=bool(opts.get("objective_authorised", False)),
        require_tls=bool(opts.get("require_tls", False)),
        expected_machine_id=bound_reg.machine_id,
        registration=bound_reg,
        launcher_binary_path=opt_path("launcher_binary_path"),
        server_binary_path=opt_path("server_binary_path"),
        expected_launcher_sha256=required_sha("expected_launcher_sha256"),
        expected_server_sha256=required_sha("expected_server_sha256"),
        max_binary_bytes=(
            int(opts["max_binary_bytes"])
            if opts.get("max_binary_bytes") is not None
            else None
        ),
        durable_artefact_root=(
            Path(bound_reg.authoritative_disposition_dir) / "artefacts"
        ),
        qualified_environment_admission=qualified_admission,
    )


if get_adapter_factory(ADAPTER_NAME) is None:
    register_adapter(ADAPTER_NAME, _factory)
