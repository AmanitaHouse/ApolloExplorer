"""Consumer-owned evidence checks for qualified ApolloExplorer lifecycle runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FUNCTIONAL_PASS = "FUNCTIONAL_PASS"
DEFECT_DETECTION_DEMONSTRATED = "DEFECT_DETECTION_DEMONSTRATED"
REJECTED = "REJECTED"

RECLAIM_TOLERANCE_BYTES = 64
APPLICATION_WORKLOAD_TARGET_ID = "apolloexplorer-qualified-application"
EXPECTED_OWNED_PATHS = frozenset(
    {"RAM:AEFixture", "RAM:atest-ae", "RAM:atest/ae-lifecycle/"}
)
MappingLike = dict[str, Any] | None

# Required domains and stages for a complete AE application evidence set.
REQUIRED_DOMAIN_STAGES: dict[str, frozenset[str]] = {
    "baseline_observation": frozenset({"baseline"}),
    "application_ready_baseline": frozenset({"baseline"}),
    "filesystem": frozenset({"execute", "post_cleanup"}),
    "target_health": frozenset({"execute", "post_cleanup"}),
    "process_termination": frozenset({"execute", "post_cleanup"}),
    "resources": frozenset({"execute", "post_cleanup"}),
}


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def workspace_parent_from_stage_evidence(doc: MappingLike) -> dict[str, Any]:
    """Extract workspace_parent from authoritative runner evidence shapes.

    Prepare persists the adapter payload directly
    (``payload.workspace_parent``). Cleanup wraps the adapter result
    (``payload.result.workspace_parent``). Do not invent other schemas.
    """
    if not isinstance(doc, dict):
        return {}
    payload = doc.get("payload")
    if not isinstance(payload, dict):
        return {}
    direct = payload.get("workspace_parent")
    if isinstance(direct, dict):
        return direct
    nested = payload.get("result")
    if isinstance(nested, dict):
        wrapped = nested.get("workspace_parent")
        if isinstance(wrapped, dict):
            return wrapped
    return {}


def _qualification_profile_is_complete(profile: MappingLike) -> bool:
    if not isinstance(profile, dict):
        return False
    qualification = profile.get("qualification") or {}
    stability = qualification.get("stability") or {}
    framework = profile.get("framework_resources") or {}
    cleanup = profile.get("post_qualification_cleanup") or {}
    cycles = stability.get("cycles") or []
    framework_cycles = framework.get("cycles") or []
    minimum_cycles = stability.get("minimum_cycles")
    cycles_supplied = stability.get("cycles_supplied")
    if (
        type(minimum_cycles) is not int  # noqa: E721
        or type(cycles_supplied) is not int  # noqa: E721
    ):
        return False
    return all(
        (
            profile.get("schema")
            == "atestframework.qualified_profile_assessment.v1",
            isinstance(profile.get("profile_id"), str),
            bool(profile.get("profile_id")),
            profile.get("verdict") == "ACCEPT",
            (profile.get("initialisation") or {}).get("verdict") == "ACCEPT",
            qualification.get("verdict") == "ACCEPT",
            stability.get("verdict") == "STABLE",
            stability.get("failures") == [],
            minimum_cycles >= 5,
            cycles_supplied == len(cycles),
            len(cycles) >= minimum_cycles,
            framework.get("verdict") == "ACCEPT",
            framework.get("failures") == [],
            framework.get("independent_of_memory") is True,
            len(framework_cycles) >= 5,
            cleanup.get("verdict") == "ACCEPT",
            cleanup.get("failures") == [],
            (profile.get("cold_start_comparison") or {}).get("independent") is True,
        )
    )


def verify_qualification_handoff(
    disposition: Path,
    run_id: str,
    *,
    machine_id: str,
    session_id: str,
    objective_id: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[str]]:
    """Verify the clean accepted profile and its cold Stage 3 provenance."""
    from atestframework.lifecycle.durable_artefacts import (
        DurableRetainedArtefactStore,
        decode_observation_payload,
    )

    problems: list[str] = []
    run_dir = disposition / "runs" / run_id
    result = _read_json(run_dir / "result.json")
    if not (
        result.get("run_id") == run_id
        and result.get("functional") == "PASS"
        and result.get("infrastructure") == "COMPLETED"
        and result.get("cleanup") == "CLEAN"
        and result.get("tainted") is False
        and result.get("evidence_completeness") == "COMPLETE"
        and not result.get("messages")
    ):
        problems.append("qualification result is not a retained complete clean pass")
    try:
        store = DurableRetainedArtefactStore.load(disposition / "artefacts" / run_id)
    except Exception as exc:  # noqa: BLE001
        return None, None, problems + [f"qualification artefacts refused: {exc}"]
    profiles: list[dict[str, Any]] = []
    for record in store._records.values():
        issues = store.verify(
            artefact_id=record.artefact_id,
            expected_digest=record.content_digest,
            domain=record.domain,
        )
        if issues:
            problems.append(f"{record.artefact_id} digest verification failed: {issues}")
            continue
        try:
            payload = decode_observation_payload(record.content)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"qualification artefact undecodable: {exc}")
            continue
        binding = payload.get("binding") or {}
        if binding.get("run_id") and binding.get("run_id") != run_id:
            problems.append(
                f"{record.artefact_id} foreign run_id refused "
                f"(got {binding.get('run_id')!r})"
            )
            continue
        if record.domain != "reclamation_diagnostic":
            continue
        profile = (
            ((payload.get("raw") or {}).get("qualification") or {}).get(
                "profile_assessment"
            )
            or {}
        )
        if profile and all(
            (
                binding.get("run_id") == run_id,
                binding.get("target_id") == machine_id,
                binding.get("session_id") == session_id,
                binding.get("objective_id") == objective_id,
                binding.get("verification_stage") == "cleanup",
            )
        ):
            profiles.append(profile)
    profile = profiles[0] if len(profiles) == 1 else None
    if profile is None or not _qualification_profile_is_complete(profile):
        problems.append(
            "exactly one bound complete accepted qualification profile is required"
        )
    provenance = _read_json(run_dir / "evidence" / "live_baseline_admission.json")
    if not provenance:
        problems.append("qualification cold Stage 3 admission is missing")
    elif (
        provenance.get("run_id") != run_id
        or provenance.get("target_id") != machine_id
        or provenance.get("session_id") != session_id
        or provenance.get("objective_id") != objective_id
    ):
        problems.append("qualification cold Stage 3 admission binding mismatch")
    return profile, provenance or None, problems


def _trusted_target_ids(
    *,
    machine_id: str,
    ready: MappingLike,
    live_markers: MappingLike,
) -> set[str]:
    """Machine id plus the fixed AE workload id only when admissions agree."""
    allowed = {machine_id}
    record = (ready or {}).get("record") or {}
    if (
        record.get("target_id") == machine_id
        and (ready or {}).get("application_run_id")
    ):
        allowed.add(APPLICATION_WORKLOAD_TARGET_ID)
    markers = live_markers or {}
    if markers.get("live_baseline_target_id") == machine_id:
        allowed.add(APPLICATION_WORKLOAD_TARGET_ID)
    return allowed


def inspect_application_evidence(
    disposition: Path,
    run_id: str,
    *,
    machine_id: str,
    session_id: str,
    objective_id: str,
    expected_qualification_run_id: str | None = None,
    expected_qualification_profile: MappingLike = None,
) -> tuple[dict[str, Any], list[str]]:
    """Reload, digest-check and semantically validate application evidence."""
    from atestframework.lifecycle.durable_artefacts import (
        DurableRetainedArtefactStore,
        decode_observation_payload,
    )

    problems: list[str] = []
    facts: dict[str, Any] = {"run_id": run_id}
    run_dir = disposition / "runs" / run_id
    result = _read_json(run_dir / "result.json")
    facts["result"] = result
    if result.get("run_id") != run_id:
        problems.append("retained result run_id mismatch")
    if not result:
        problems.append("retained application result is missing")

    ready = _read_json(
        run_dir / "evidence" / "application_ready_baseline_admission.json"
    )
    facts["application_ready_admission"] = ready
    if not ready or ready.get("application_run_id") != run_id:
        problems.append("sealed application-ready admission is missing or mismatched")
    ready_record = (ready or {}).get("record") or {}
    try:
        from atestframework.adapt.application_ready_baseline import (
            validate_application_ready_record,
            validate_qualified_environment_admission,
        )
        from atestframework.adapt.live_baseline import validate_live_markers

        ready_record = validate_application_ready_record(ready_record)
        profile_id = str(ready_record["profile_id"])
        qualified_admission = validate_qualified_environment_admission(
            (ready or {}).get("qualified_environment_admission"),
            profile_id=profile_id,
        )
        validate_live_markers(((ready or {}).get("live_baseline_admission") or {}).get("markers"))
    except Exception as exc:  # noqa: BLE001
        qualified_admission = {}
        problems.append(f"sealed application-ready provenance refused: {exc}")
    if ready_record.get("target_id") != machine_id:
        problems.append("application-ready admission machine identity mismatch")
    if ready_record.get("session_id") != session_id:
        problems.append("application-ready admission session mismatch")
    if ready_record.get("objective_id") != objective_id:
        problems.append("application-ready admission objective mismatch")
    ready_free = ((ready_record.get("reading") or {}).get("total_free"))
    live = _read_json(run_dir / "evidence" / "live_baseline_admission.json")
    facts["live_baseline_admission"] = live
    live_markers = ((live or {}).get("markers") or {})
    if live:
        if (
            live.get("run_id") != run_id
            or live.get("target_id") != machine_id
            or live.get("session_id") != session_id
            or live.get("objective_id") != objective_id
        ):
            problems.append("live baseline admission binding mismatch")
        if isinstance(ready_free, int) and live.get("free_bytes") != ready_free:
            problems.append(
                "application-ready reading disagrees with live baseline admission"
            )

    qual_id = str(ready_record.get("run_id") or "")
    if (
        expected_qualification_run_id is not None
        and qual_id != expected_qualification_run_id
    ):
        problems.append("application-ready admission cites a different qualification run")
    if qual_id and qual_id == run_id:
        problems.append(
            "application-ready admission must cite the qualification run, not the "
            "application run"
        )
    qualified_evidence = (qualified_admission or {}).get("qualification_evidence") or {}
    if (
        ready_record.get("qualification_evidence_id")
        != qualified_evidence.get("evidence_id")
        or ready_record.get("qualification_evidence_digest")
        != qualified_evidence.get("content_digest")
        or qualified_evidence.get("run_id") != qual_id
    ):
        problems.append("application-ready qualification evidence id is inconsistent")
    if expected_qualification_profile is not None and any(
        qualified_evidence.get(name) != expected_qualification_profile.get(name)
        for name in ("initialisation", "qualification", "framework_resources")
    ):
        problems.append(
            "application-ready qualification evidence disagrees with the verified profile"
        )

    prepare = _read_json(run_dir / "evidence" / "04_prepare.json")
    cleanup = _read_json(run_dir / "evidence" / "08_cleanup.json")
    prepare_parent = workspace_parent_from_stage_evidence(prepare)
    cleanup_parent = workspace_parent_from_stage_evidence(cleanup)
    prepare_events = prepare_parent.get("events") or []
    cleanup_events = cleanup_parent.get("events") or []
    parent_created = any(
        event.get("path") == "RAM:atest"
        and event.get("outcome") == "created_owned"
        for event in prepare_events
        if isinstance(event, dict)
    )
    parent_pre_existing = any(
        event.get("path") == "RAM:atest"
        and event.get("outcome") == "pre_existing_not_owned"
        for event in prepare_events
        if isinstance(event, dict)
    )
    parent_removed = any(
        event.get("path") == "RAM:atest" and event.get("outcome") == "removed"
        for event in cleanup_events
        if isinstance(event, dict)
    )
    prepare_unestablished = prepare_parent.get("ownership_unestablished") or []
    cleanup_unestablished = cleanup_parent.get("ownership_unestablished") or []
    parent_unestablished = bool(prepare_unestablished) or bool(cleanup_unestablished)
    if (
        prepare_parent.get("path") != "RAM:atest"
        or cleanup_parent.get("path") != "RAM:atest"
        or parent_created == parent_pre_existing
        or parent_unestablished
        or (parent_created and not parent_removed)
        or cleanup_parent.get("owned") is not False
    ):
        problems.append(
            "workspace parent ownership and release evidence is missing or inconsistent"
        )

    try:
        store = DurableRetainedArtefactStore.load(disposition / "artefacts" / run_id)
    except Exception as exc:  # noqa: BLE001
        return facts, problems + [f"application artefacts refused: {exc}"]

    counts: dict[str, int] = {}
    stage_seen: dict[str, set[str]] = {}
    post_cleanup: dict[str, dict[str, Any]] = {}
    execute_term: dict[str, Any] | None = None
    execute_health: dict[str, Any] | None = None
    post_fs: dict[str, Any] | None = None
    matched_run_artefacts = 0
    acquisition_paths: list[str] = []
    role_keys: list[tuple[str, str, str]] = []
    decoded_by_id: dict[str, tuple[Any, dict[str, Any]]] = {}

    for record in store._records.values():
        issues = store.verify(
            artefact_id=record.artefact_id,
            expected_digest=record.content_digest,
            domain=record.domain,
        )
        if issues:
            problems.append(f"{record.artefact_id} digest verification failed: {issues}")
            continue
        try:
            payload = decode_observation_payload(record.content)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{record.artefact_id} undecodable: {exc}")
            continue
        binding = payload.get("binding") or {}
        decoded_by_id[record.artefact_id] = (record, payload)
        bound_run = binding.get("run_id")
        if bound_run != run_id:
            problems.append(
                f"{record.artefact_id} foreign or missing run_id refused "
                f"(got {bound_run!r})"
            )
            continue
        matched_run_artefacts += 1
        if binding.get("session_id") != session_id:
            problems.append(f"{record.artefact_id} session_id binding mismatch")
        if binding.get("objective_id") != objective_id:
            problems.append(f"{record.artefact_id} objective_id binding mismatch")
        target = binding.get("target_id")
        expected_target = (
            machine_id
            if record.domain in {"baseline_observation", "application_ready_baseline"}
            else APPLICATION_WORKLOAD_TARGET_ID
        )
        if target != expected_target:
            problems.append(
                f"{record.artefact_id} target_id binding refused "
                f"(got {target!r}; expected {expected_target!r})"
            )
        stage = str(binding.get("verification_stage") or "")
        role_keys.append((record.domain, stage, record.artefact_id))
        counts[record.domain] = counts.get(record.domain, 0) + 1
        stage_seen.setdefault(record.domain, set()).add(stage)
        raw = payload.get("raw") or {}
        semantic = payload.get("semantic") or {}
        if record.domain == "filesystem" and raw.get("event") == "acquisition":
            path = str(raw.get("path") or "")
            acquisition_paths.append(path)
            if (
                raw.get("presence_status") != "present"
                or raw.get("error") not in {"", None}
                or semantic.get("owned_paths") != [path]
                or semantic.get("still_present") != [path]
            ):
                problems.append(
                    f"{record.artefact_id} ambiguous or inconsistent acquisition refused"
                )
        if record.domain == "resources" and stage == "post_cleanup":
            post_cleanup["resources"] = payload
            if not isinstance(raw.get("baseline_free_bytes"), int) or not isinstance(
                raw.get("final_free_bytes"), int
            ):
                problems.append(f"{record.artefact_id} missing reclaim integers")
        if record.domain == "filesystem" and stage == "post_cleanup":
            post_fs = payload
            still = raw.get("still_present")
            if still not in ([], None) and semantic.get("still_present") not in ([], None):
                problems.append(
                    f"{record.artefact_id} post-cleanup filesystem still has residue"
                )
            if raw.get("presence_status") not in {None, "confirmed_absent"} and still:
                problems.append(
                    f"{record.artefact_id} post-cleanup presence_status not absent"
                )
        if record.domain == "process_termination" and stage == "execute":
            execute_term = raw
        if record.domain == "target_health" and stage == "execute":
            execute_health = raw
        if record.domain == "process_termination" and stage == "post_cleanup":
            if raw.get("listen_port_open") is True:
                problems.append(f"{record.artefact_id} listen port still open")
            if str(raw.get("classification") or "").upper() not in {
                "ORDERLY",
                "ORDERLY_SHUTDOWN",
                "TERMINATED",
            } and not raw.get("orderly_shutdown_acknowledged"):
                # Accept ORDERLY / acknowledged shutdown; refuse silent unknowns.
                if raw.get("ae_task_present") is True:
                    problems.append(f"{record.artefact_id} AE tasks still present")
        if record.domain == "baseline_observation" and stage == "baseline":
            if not isinstance(raw.get("free_bytes"), int):
                problems.append(f"{record.artefact_id} baseline free_bytes missing")
            elif isinstance(ready_free, int) and raw.get("free_bytes") != ready_free:
                problems.append(
                    f"{record.artefact_id} disagrees with application-ready free bytes"
                )

    facts["domain_counts"] = counts
    facts["matched_run_artefacts"] = matched_run_artefacts
    if matched_run_artefacts == 0:
        problems.append("no artefacts bound to the application run_id")

    for domain, required_stages in REQUIRED_DOMAIN_STAGES.items():
        seen = stage_seen.get(domain) or set()
        missing = sorted(required_stages - seen)
        if missing:
            problems.append(
                f"domain {domain!r} missing required stages {missing} (seen {sorted(seen)})"
            )
        # Uniqueness for singleton baseline domains.
        if domain in {"baseline_observation", "application_ready_baseline"}:
            if counts.get(domain, 0) != 1:
                problems.append(
                    f"domain {domain!r} must appear exactly once (got {counts.get(domain, 0)})"
                )

    expected_counts = {
        "baseline_observation": 1,
        "application_ready_baseline": 1,
        "filesystem": 5,
        "target_health": 2,
        "process_termination": 2,
        "resources": 2,
    }
    if counts != expected_counts:
        problems.append(
            f"durable artefact role counts differ: got {counts!r}; "
            f"expected {expected_counts!r}"
        )
    stage_counts: dict[tuple[str, str], int] = {}
    for domain, stage, _artefact_id in role_keys:
        stage_counts[(domain, stage)] = stage_counts.get((domain, stage), 0) + 1
    expected_stage_counts = {
        ("baseline_observation", "baseline"): 1,
        ("application_ready_baseline", "baseline"): 1,
        ("filesystem", "execute"): 4,
        ("filesystem", "post_cleanup"): 1,
        ("target_health", "execute"): 1,
        ("target_health", "post_cleanup"): 1,
        ("process_termination", "execute"): 1,
        ("process_termination", "post_cleanup"): 1,
        ("resources", "execute"): 1,
        ("resources", "post_cleanup"): 1,
    }
    if stage_counts != expected_stage_counts:
        problems.append(
            f"durable artefact stage roles differ: got {stage_counts!r}; "
            f"expected {expected_stage_counts!r}"
        )
    if set(acquisition_paths) != EXPECTED_OWNED_PATHS or len(acquisition_paths) != 3:
        problems.append(
            "acquisition evidence must uniquely cover the three required owned paths"
        )

    ready_ref = (ready or {}).get("artefact") or {}
    ready_pair = decoded_by_id.get(str(ready_ref.get("artefact_id") or ""))
    if (
        ready_pair is None
        or ready_pair[0].domain != "application_ready_baseline"
        or ready_pair[0].content_digest != ready_ref.get("content_digest")
        or (ready_pair[1].get("raw") or {}).get("record") != ready_record
        or (ready_pair[1].get("raw") or {}).get(
            "qualified_environment_admission_digest"
        )
        != (qualified_admission or {}).get("content_digest")
    ):
        problems.append(
            "application-ready admission is not connected to its retained baseline artefact"
        )
    live_ref = str(live_markers.get("live_baseline_artefact_id") or "")
    live_pair = decoded_by_id.get(live_ref)
    if (
        live_pair is None
        or live_pair[0].domain != "baseline_observation"
        or live_pair[0].content_digest
        != live_markers.get("live_baseline_content_digest")
        or (live_pair[1].get("raw") or {}).get("free_bytes") != ready_free
    ):
        problems.append(
            "live baseline admission is not connected to its retained observation"
        )

    resources = (post_cleanup.get("resources") or {}).get("raw") or {}
    baseline = resources.get("baseline_free_bytes")
    final = resources.get("final_free_bytes")
    delta = resources.get("reclaim_delta_bytes")
    facts.update(
        reclaim_baseline_free_bytes=baseline,
        reclaim_final_free_bytes=final,
        reclaim_delta_bytes=delta,
    )
    if not all(isinstance(value, int) for value in (baseline, final, delta)):
        problems.append("post-cleanup reclaim measurement is missing")
    else:
        if delta != abs(baseline - final):
            problems.append("post-cleanup reclaim measurement is inconsistent")
        if isinstance(ready_free, int) and baseline != ready_free:
            problems.append(
                "reclaim baseline does not agree with sealed application-ready free bytes"
            )

    # Functional lifecycle semantics from retained execute evidence.
    functional_ok = True
    if execute_term is None:
        problems.append("execute process_termination evidence missing")
        functional_ok = False
    else:
        if execute_term.get("shutdown_protocol_verified") is False:
            problems.append("execute shutdown protocol not verified")
            functional_ok = False
        if execute_term.get("orderly_shutdown_acknowledged") is False:
            problems.append("execute orderly shutdown not acknowledged")
            functional_ok = False
        if execute_term.get("listen_port_open") is True:
            problems.append("execute evidence still shows listen port open")
            functional_ok = False
    if execute_health is None:
        problems.append("execute target_health evidence missing")
        functional_ok = False
    elif execute_health.get("software_failure_tokens_present") is True:
        problems.append("execute target health observed software failure tokens")
        functional_ok = False
    if post_fs is None:
        problems.append("post-cleanup filesystem evidence missing")
        functional_ok = False

    facts["functional_evidence_ok"] = functional_ok and not any(
        "shutdown" in p or "health" in p or "filesystem" in p or "tasks" in p
        for p in problems
        if p.startswith("execute") or "post-cleanup filesystem" in p
    )
    # Explicit flag used by assess(): all non-reclaim evidence problems.
    non_reclaim_problems = [
        p
        for p in problems
        if "reclaim" not in p.lower() and "free_bytes delta" not in p.lower()
    ]
    facts["non_reclaim_evidence_problems"] = non_reclaim_problems
    facts["filesystem_post_cleanup"] = {
        "still_present": ((post_fs or {}).get("raw") or {}).get("still_present"),
        "owned_paths": ((post_fs or {}).get("semantic") or {}).get("owned_paths"),
    }

    # Validate the complete lifecycle structures and their durable observation
    # references with the framework validator.  Resource restoration is checked
    # separately below so it can be the sole admitted defect.
    from atestframework.lifecycle.application_lifecycle import (
        LifecycleEvidenceBinding,
        validate_application_lifecycle_evidence,
    )

    binding = LifecycleEvidenceBinding(
        run_id=run_id,
        objective_id=objective_id,
        target_id=APPLICATION_WORKLOAD_TARGET_ID,
        session_id=session_id,
        allow_simulated=False,
        require_retained_artefact_verification=True,
        max_artefact_staleness_seq=32,
    )
    execute_file = _read_json(run_dir / "evidence" / "05_application_lifecycle.json")
    final_file = _read_json(
        run_dir / "evidence" / "08_application_lifecycle_final.json"
    )
    execute_evidence = execute_file.get("payload")
    final_payload = final_file.get("payload") or {}
    final_evidence = final_payload.get("evidence")
    owned_paths = final_payload.get("runner_session_owned_paths")
    if set(owned_paths or ()) != EXPECTED_OWNED_PATHS:
        problems.append("authoritative lifecycle ownership set is missing or inconsistent")
    for label, evidence_value, stage in (
        ("execute", execute_evidence, "execute"),
        ("post_cleanup", final_evidence, "post_cleanup"),
    ):
        try:
            lifecycle_issues = validate_application_lifecycle_evidence(
                evidence_value,
                binding=binding,
                verification_stage=stage,
                authoritative_owned_paths=owned_paths,
                framework_baseline_free_bytes=ready_free,
                max_tolerance_bytes=RECLAIM_TOLERANCE_BYTES,
                require_filesystem_clean=stage == "post_cleanup",
                require_resource_reclaim=False,
                artefact_store=store,
            )
        except Exception as exc:  # noqa: BLE001
            lifecycle_issues = [f"validator raised: {exc}"]
        problems.extend(
            f"{label} lifecycle evidence: {issue}" for issue in lifecycle_issues
        )
    return facts, problems


def _stage_status(result: MappingLike, stage: int) -> str | None:
    for row in (result or {}).get("stages") or ():
        if row.get("stage") == stage:
            return str(row.get("status") or "")
    return None


def _teardown_complete(managed: MappingLike) -> bool:
    teardown = (managed or {}).get("teardown") or {}
    return all(
        (
            (managed or {}).get("teardown_verified") is True,
            (managed or {}).get("endpoint_free") is True,
            teardown.get("verified") is True,
            teardown.get("process_gone") is True,
            teardown.get("descendants_gone") is True,
            teardown.get("endpoint_released") is True,
            teardown.get("endpoint_listeners_after") == [],
            teardown.get("errors") == [],
            teardown.get("record_errors") == [],
        )
    )


def assess(summary: dict[str, Any]) -> dict[str, Any]:
    """Derive the acceptance verdict; teardown alone can never pass."""
    qualification = summary.get("qualification") or {}
    application = summary.get("application") or {}
    result = application.get("result") or {}
    evidence = application.get("evidence") or {}
    problems = list(qualification.get("evidence_problems") or ())
    problems.extend(application.get("evidence_problems") or ())

    teardown = _teardown_complete(summary.get("managed_session"))
    qualified = qualification.get("accepted") is True and not qualification.get(
        "application_contacted_when_blocked", False
    )
    dispositions_verified = (
        qualification.get("disposition_verified") is True
        and application.get("disposition_verified") is True
    )

    delta = evidence.get("reclaim_delta_bytes")
    if delta is None:
        # Fall back to nested result stage detail only when evidence omitted delta.
        delta = None
    reclaim_ok = isinstance(delta, int) and delta <= RECLAIM_TOLERANCE_BYTES

    stages_functional = all(_stage_status(result, n) == "completed" for n in (5, 6))
    all_stages_completed = all(
        _stage_status(result, n) == "completed" for n in range(1, 10)
    )
    defect_stages = all(
        _stage_status(result, n) == ("failed" if n == 8 else "completed")
        for n in range(1, 10)
    )
    stage8 = _stage_status(result, 8)
    infrastructure_ok = result.get("infrastructure") == "COMPLETED"
    result_messages = [str(value) for value in (result.get("messages") or ())]
    reclaim_terms = ("reclaim", "free memory", "free_bytes", "baseline")
    only_reclaim_result_failures = all(
        any(term in value.lower() for term in reclaim_terms)
        for value in (
            *result_messages,
            str(result.get("taint_reason") or ""),
        )
        if value
    )
    non_reclaim_problems = list(evidence.get("non_reclaim_evidence_problems") or ())
    # If inspect did not classify problems, every evidence problem is blocking.
    # Do not treat arbitrary strings containing "reclaim" / "free_bytes" as a
    # reclamation-only failure: missing, inconsistent or malformed measurement
    # evidence must remain REJECTED.
    if "non_reclaim_evidence_problems" not in evidence:
        non_reclaim_problems = list(application.get("evidence_problems") or ())

    baseline_free = evidence.get("reclaim_baseline_free_bytes")
    final_free = evidence.get("reclaim_final_free_bytes")
    measurement_complete = (
        isinstance(delta, int)
        and delta >= 0
        and isinstance(baseline_free, int)
        and isinstance(final_free, int)
        and baseline_free >= 0
        and final_free >= 0
        and delta == abs(int(baseline_free) - int(final_free))
    )

    functional_pass_core = (
        qualified
        and dispositions_verified
        and teardown
        and not problems
        and not non_reclaim_problems
        and infrastructure_ok
        and stages_functional
        and all_stages_completed
        and result.get("functional") == "PASS"
        and result.get("cleanup") == "CLEAN"
        and result.get("evidence_completeness") == "COMPLETE"
        and not result_messages
        and result.get("tainted") is False
        and application.get("disposition_after") == "CLEAN"
        and reclaim_ok
        and measurement_complete
        and isinstance(delta, int)
        and delta <= RECLAIM_TOLERANCE_BYTES
    )

    defect_detection = (
        qualified
        and dispositions_verified
        and teardown
        and not problems
        and not non_reclaim_problems
        and infrastructure_ok
        and stages_functional
        and defect_stages
        and result.get("functional") == "FAIL"
        and result.get("cleanup") == "CLEANUP_FAILED"
        and result.get("evidence_completeness") == "COMPLETE"
        and only_reclaim_result_failures
        and result.get("tainted") is True
        and application.get("disposition_after") == "TAINTED"
        and stage8 == "failed"
        and measurement_complete
        and isinstance(delta, int)
        and delta > RECLAIM_TOLERANCE_BYTES
    )

    verdict = (
        FUNCTIONAL_PASS
        if functional_pass_core
        else DEFECT_DETECTION_DEMONSTRATED
        if defect_detection
        else REJECTED
    )
    return {
        "schema": "apolloexplorer.qualified_lifecycle_acceptance.v1",
        "scope": "qualified_environment",
        "verdict": verdict,
        "exit_code": 0 if verdict == FUNCTIONAL_PASS else 2 if defect_detection else 1,
        "teardown_verified": teardown,
        "reclaim_within_tolerance": reclaim_ok,
        "reclaim_delta_bytes": delta,
        "evidence_problems": problems,
    }
