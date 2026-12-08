"""Read-only verification of authoritative disposable-target disposition records.

Distinct from contact admission: a valid TAINTED record must refuse further
target contact while still verifying as an intact authoritative record.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from atestframework.admit.disposable_registry import (
    DisposableTargetRegistration,
    canonicalise_host_path,
    registration_binding_for,
    validate_target_id,
)
from atestframework.disposition.store import TargetDisposition, TargetRecord


def verify_registered_disposition_record(
    registration: DisposableTargetRegistration,
    *,
    registry_root: Path,
    expected_run_id: str | None = None,
) -> tuple[bool, str, TargetDisposition, dict[str, Any]]:
    """Verify record integrity without granting contact admission.

    Checks authoritative location, parseable record, target identity,
    registration binding and optional taint-run identity. Does not treat an
    admission refusal as proof that the record is verified.
    """
    detail: dict[str, Any] = {
        "schema": "apolloexplorer.disposition_record_verification.v1",
        "admits_contact": False,
    }
    tid = validate_target_id(registration.machine_id)
    detail["target_id"] = tid
    if not registration.disposition_initialised_at:
        return (
            False,
            f"target {tid} was registered without durable disposition initialisation",
            TargetDisposition.UNKNOWN,
            detail,
        )

    disp_id = canonicalise_host_path(
        registration.authoritative_disposition_dir, must_exist=False
    )
    root = Path(disp_id.canonical_path)
    detail["authoritative_disposition_dir"] = str(root)
    if not root.is_dir():
        return (
            False,
            f"authoritative disposition directory {root} for {tid} is missing",
            TargetDisposition.UNKNOWN,
            detail,
        )
    if disp_id.was_alias:
        return (
            False,
            f"authoritative disposition directory is an alias of {disp_id.canonical_path!r}",
            TargetDisposition.UNKNOWN,
            detail,
        )

    target_file = root / "targets" / f"{tid}.json"
    detail["record_path"] = str(target_file)
    if not target_file.is_file():
        return (
            False,
            f"authoritative disposition record {target_file} for {tid} is missing",
            TargetDisposition.UNKNOWN,
            detail,
        )
    try:
        raw = json.loads(target_file.read_text(encoding="utf-8"))
        rec = TargetRecord.from_dict(raw)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        return (
            False,
            f"corrupt disposition record for {tid}: {exc}",
            TargetDisposition.UNKNOWN,
            detail,
        )
    detail["disposition"] = rec.disposition.value
    detail["taint_run_id"] = rec.taint_run_id or ""
    detail["reason"] = rec.reason or ""
    if rec.target_id != tid:
        return (
            False,
            f"disposition record belongs to {rec.target_id!r}, not {tid!r}",
            TargetDisposition.UNKNOWN,
            detail,
        )

    binding = rec.registration_binding or {}
    if not binding:
        return (
            False,
            f"disposition record for {tid} carries no registration binding",
            TargetDisposition.UNKNOWN,
            detail,
        )
    expected = registration_binding_for(
        registration,
        registry_root=registry_root,
        initialised_at=registration.disposition_initialised_at,
    )
    norm = lambda p: os.path.normcase(os.path.normpath(str(p)))  # noqa: E731
    if str(binding.get("machine_id")) != tid:
        why = f"bound to machine {binding.get('machine_id')!r}"
    elif norm(binding.get("authoritative_disposition_dir", "")) != norm(
        expected["authoritative_disposition_dir"]
    ):
        why = "relocated relative to the current registration"
    elif norm(binding.get("registry_root", "")) != norm(registry_root):
        why = f"bound to a different registry {binding.get('registry_root')!r}"
    elif str(binding.get("initialised_at")) != registration.disposition_initialised_at:
        why = "initialised for a different registration"
    else:
        why = ""
    if why:
        return (
            False,
            f"disposition record for {tid} does not belong to this registration: {why}",
            TargetDisposition.UNKNOWN,
            detail,
        )

    if expected_run_id and rec.disposition == TargetDisposition.TAINTED:
        if (rec.taint_run_id or "") != expected_run_id:
            return (
                False,
                (
                    f"TAINTED record for {tid} is bound to run "
                    f"{rec.taint_run_id!r}, expected {expected_run_id!r}"
                ),
                rec.disposition,
                detail,
            )

    detail["record_verified"] = True
    detail["contact_admission"] = (
        rec.disposition == TargetDisposition.CLEAN
        or (
            rec.disposition == TargetDisposition.PENDING_OPERATOR_CONFIRMATION
            and rec.operator_confirmed
        )
    )
    return True, f"record verified ({rec.disposition.value})", rec.disposition, detail
