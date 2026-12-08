"""Consumer-owned evidence checks for qualified ApolloExplorer lifecycle runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FUNCTIONAL_PASS = "FUNCTIONAL_PASS"
DEFECT_DETECTION_DEMONSTRATED = "DEFECT_DETECTION_DEMONSTRATED"
REJECTED = "REJECTED"

# AE retains execute + post-cleanup observation sets (filesystem may include
# prepare/execute/cleanup stages). Counts are minima for required domains.
REQUIRED_QUALIFIED_DOMAIN_MINIMA = {
    "baseline_observation": 1,
    "application_ready_baseline": 1,
    "filesystem": 2,
    "target_health": 2,
    "process_termination": 2,
    "resources": 2,
}
APPLICATION_WORKLOAD_TARGET_ID = "apolloexplorer-qualified-application"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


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
        if record.domain != "reclamation_diagnostic":
            continue
        try:
            payload = decode_observation_payload(record.content)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"qualification artefact undecodable: {exc}")
            continue
        binding = payload.get("binding") or {}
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
    if profile is None or profile.get("verdict") != "ACCEPT":
        problems.append("exactly one bound accepted qualification profile is required")
    provenance = _read_json(
        run_dir / "evidence" / "live_baseline_admission.json"
    )
    if not provenance:
        problems.append("qualification cold Stage 3 admission is missing")
    return profile, provenance or None, problems


def inspect_application_evidence(
    disposition: Path,
    run_id: str,
    *,
    machine_id: str,
    session_id: str,
    objective_id: str,
) -> tuple[dict[str, Any], list[str]]:
    """Reload and digest-check the qualified 11-artefact contract."""
    from atestframework.lifecycle.durable_artefacts import (
        DurableRetainedArtefactStore,
        decode_observation_payload,
    )

    problems: list[str] = []
    facts: dict[str, Any] = {"run_id": run_id}
    run_dir = disposition / "runs" / run_id
    result = _read_json(run_dir / "result.json")
    facts["result"] = result
    ready = _read_json(
        run_dir / "evidence" / "application_ready_baseline_admission.json"
    )
    facts["application_ready_admission"] = ready
    if not ready or ready.get("application_run_id") != run_id:
        problems.append("sealed application-ready admission is missing or mismatched")
    try:
        store = DurableRetainedArtefactStore.load(disposition / "artefacts" / run_id)
    except Exception as exc:  # noqa: BLE001
        return facts, [f"application artefacts refused: {exc}"]
    counts: dict[str, int] = {}
    post_cleanup: dict[str, dict[str, Any]] = {}
    for record in store._records.values():
        counts[record.domain] = counts.get(record.domain, 0) + 1
        issues = store.verify(
            artefact_id=record.artefact_id,
            expected_digest=record.content_digest,
            domain=record.domain,
        )
        if issues:
            problems.append(f"{record.artefact_id} digest verification failed: {issues}")
            continue
        payload = decode_observation_payload(record.content)
        binding = payload.get("binding") or {}
        if (
            binding.get("run_id") == run_id
            and binding.get("verification_stage") == "post_cleanup"
        ):
            post_cleanup[record.domain] = payload
        if binding.get("run_id") == run_id:
            allowed_targets = {machine_id, APPLICATION_WORKLOAD_TARGET_ID}
            result_target = str(result.get("target_id") or "").strip()
            if result_target:
                allowed_targets.add(result_target)
            if binding.get("target_id") not in allowed_targets:
                problems.append(
                    f"{record.artefact_id} target_id binding mismatch "
                    f"(got {binding.get('target_id')!r})"
                )
            for name, expected in (
                ("session_id", session_id),
                ("objective_id", objective_id),
            ):
                if binding.get(name) != expected:
                    problems.append(f"{record.artefact_id} {name} binding mismatch")
    facts["domain_counts"] = counts
    missing_domains = [
        f"{domain}<{minimum}"
        for domain, minimum in REQUIRED_QUALIFIED_DOMAIN_MINIMA.items()
        if counts.get(domain, 0) < minimum
    ]
    if missing_domains:
        problems.append(
            f"qualified durable domain counts below minima: {missing_domains} "
            f"(observed {counts!r})"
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
    elif delta != abs(baseline - final):
        problems.append("post-cleanup reclaim measurement is inconsistent")
    return facts, problems


def assess(summary: dict[str, Any]) -> dict[str, Any]:
    """Derive the acceptance verdict; teardown alone can never pass."""
    qualification = summary.get("qualification") or {}
    application = summary.get("application") or {}
    result = application.get("result") or {}
    problems = list(qualification.get("evidence_problems") or ())
    problems.extend(application.get("evidence_problems") or ())
    teardown = (summary.get("managed_session") or {}).get("teardown_verified") is True
    qualified = qualification.get("accepted") is True and not qualification.get(
        "application_contacted_when_blocked", False
    )
    clean_pass = (
        qualified
        and teardown
        and not problems
        and result.get("functional") == "PASS"
        and result.get("infrastructure") == "COMPLETED"
        and result.get("cleanup") == "CLEAN"
        and result.get("tainted") is False
        and application.get("disposition_after") == "CLEAN"
    )
    reclaim_only = (
        qualified
        and teardown
        and not problems
        and result.get("functional") == "FAIL"
        and result.get("cleanup") == "CLEANUP_FAILED"
        and result.get("tainted") is True
        and application.get("disposition_after") == "TAINTED"
        and isinstance((application.get("evidence") or {}).get("reclaim_delta_bytes"), int)
        and (application.get("evidence") or {}).get("reclaim_delta_bytes") > 64
    )
    verdict = (
        FUNCTIONAL_PASS
        if clean_pass
        else DEFECT_DETECTION_DEMONSTRATED
        if reclaim_only
        else REJECTED
    )
    return {
        "schema": "apolloexplorer.qualified_lifecycle_acceptance.v1",
        "scope": "qualified_environment",
        "verdict": verdict,
        "exit_code": 0 if verdict == FUNCTIONAL_PASS else 2 if reclaim_only else 1,
        "teardown_verified": teardown,
        "evidence_problems": problems,
    }
