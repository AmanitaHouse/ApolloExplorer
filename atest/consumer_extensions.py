"""ApolloExplorer-owned atest extensions (simulated lifecycle + assertions).

Protocol knowledge stays in this consumer. Extensions only simulate AE lifecycle
stages for wiring rehearsal; disposable genuineness uses the host protocol
client and published adapters without bypassing safety controls.
"""

from __future__ import annotations

import json
from pathlib import Path

from atestframework.extensions import register_assertion, register_operation

_FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"
_RAM_FIXTURE = json.loads(
    (_FIXTURE_DIR / "ram_dir_fixture.json").read_text(encoding="utf-8")
)
_LIFECYCLE = json.loads(
    (_FIXTURE_DIR / "expected_lifecycle.json").read_text(encoding="utf-8")
)


def _session(adapter) -> dict:
    state = getattr(adapter, "_ae_session", None)
    if state is None:
        state = {
            "tcp_ok": False,
            "isolated": False,
            "started": False,
            "ready": False,
            "dir_ok": False,
            "shutdown": False,
            "reclaimed": False,
            "dir_names": [],
            "limitation": None,
        }
        adapter._ae_session = state
    return state


def _emit(adapter, outputs, text: str) -> None:
    adapter.last_output = text
    adapter.last_rc = 0
    outputs.append(text)


def _sim_tcp(adapter, op, *, phase, max_scratch_bytes, cleanup_mode, outputs):
    s = _session(adapter)
    s["tcp_ok"] = True
    _emit(adapter, outputs, "AE_TCP_OK")


def _sim_isolate(adapter, op, *, phase, max_scratch_bytes, cleanup_mode, outputs):
    s = _session(adapter)
    if not s["tcp_ok"]:
        raise ValueError("ae_isolate_server_network requires prior tcp prereqs")
    s["isolated"] = True
    _emit(adapter, outputs, "AE_ISOLATED_LOOPBACK")


def _sim_start(adapter, op, *, phase, max_scratch_bytes, cleanup_mode, outputs):
    s = _session(adapter)
    if not s["isolated"]:
        raise ValueError("ae_start_session_server requires network isolation")
    flags = op.args.get("flags", "NOICON")
    if "NOICON" not in str(flags).upper():
        raise ValueError("session start must use documented NOICON for headless")
    s["started"] = True
    _emit(adapter, outputs, "AE_SERVER_STARTED")


def _sim_ready(adapter, op, *, phase, max_scratch_bytes, cleanup_mode, outputs):
    s = _session(adapter)
    if not s["started"]:
        raise ValueError("ae_protocol_ready requires started server")
    ver = _LIFECYCLE["version"]
    s["ready"] = True
    _emit(
        adapter,
        outputs,
        f"AE_READY_{ver['major']}.{ver['minor']}.{ver['rev']}{ver['release_type']}",
    )


def _sim_dir(adapter, op, *, phase, max_scratch_bytes, cleanup_mode, outputs):
    s = _session(adapter)
    if not s["ready"]:
        raise ValueError("ae_dir_list_ram_fixture requires protocol readiness")
    path = str(op.args.get("path", ""))
    if path != _RAM_FIXTURE["path"]:
        raise ValueError(f"unexpected fixture path {path!r}")
    expected = list(_RAM_FIXTURE["expected_names_excluding_root"])
    s["dir_names"] = expected
    s["dir_ok"] = True
    _emit(adapter, outputs, "AE_DIR:" + ",".join(expected))


def _sim_shutdown(adapter, op, *, phase, max_scratch_bytes, cleanup_mode, outputs):
    s = _session(adapter)
    if not s["dir_ok"]:
        raise ValueError("ae_shutdown_server requires completed fixture exercise")
    mechanism = str(op.args.get("mechanism", "PMT_SHUTDOWN_SERVER"))
    if mechanism not in {"PMT_SHUTDOWN_SERVER", "Ctrl-C"}:
        raise ValueError(f"unsupported shutdown mechanism {mechanism!r}")
    s["shutdown"] = True
    s["started"] = False
    s["ready"] = False
    _emit(adapter, outputs, f"AE_SHUTDOWN_VIA_{mechanism}")


def _sim_reclaim(adapter, op, *, phase, max_scratch_bytes, cleanup_mode, outputs):
    s = _session(adapter)
    if not s["shutdown"]:
        raise ValueError("ae_verify_reclaim requires orderly shutdown")
    # Simulated independent reclaim: listen port closed, scratch absent.
    s["reclaimed"] = True
    dir_part = ",".join(s.get("dir_names") or [])
    _emit(
        adapter,
        outputs,
        f"{_LIFECYCLE['summary_token']};DIR={dir_part}",
    )


def _sim_record_limitation(
    adapter, op, *, phase, max_scratch_bytes, cleanup_mode, outputs
):
    s = _session(adapter)
    code = str(op.args.get("code", "UNSPECIFIED"))
    detail = str(op.args.get("detail", ""))
    s["limitation"] = {"code": code, "detail": detail}
    _emit(adapter, outputs, f"AE_LIMITATION:{code}")


register_operation(
    "ae_verify_tcp_prereqs",
    capability="ae.tcp_prereqs",
    mutating=False,
    write_scope="none",
    simulate=_sim_tcp,
)
register_operation(
    "ae_isolate_server_network",
    capability="ae.network_isolation",
    mutating=False,
    write_scope="none",
    simulate=_sim_isolate,
)
# Session start/shutdown are simulated protocol-control stages here (non-mutating
# in the adapter filesystem sense). RAM fixture mutation uses built-in mkdir/rmdir
# so framework cleanup gates remain honest.
register_operation(
    "ae_start_session_server",
    capability="ae.session_lifecycle",
    mutating=False,
    write_scope="none",
    simulate=_sim_start,
)
register_operation(
    "ae_protocol_ready",
    capability="ae.session_lifecycle",
    mutating=False,
    write_scope="none",
    simulate=_sim_ready,
)
register_operation(
    "ae_dir_list_ram_fixture",
    capability="ae.protocol_oracle",
    mutating=False,
    write_scope="none",
    simulate=_sim_dir,
)
register_operation(
    "ae_shutdown_server",
    capability="ae.session_lifecycle",
    mutating=False,
    write_scope="none",
    simulate=_sim_shutdown,
)
register_operation(
    "ae_verify_reclaim",
    capability="ae.session_lifecycle",
    mutating=False,
    write_scope="none",
    allow_in_cleanup=True,
    simulate=_sim_reclaim,
)
register_operation(
    "ae_record_limitation",
    capability="ae.findings",
    mutating=False,
    write_scope="none",
    simulate=_sim_record_limitation,
)


def _eval_lifecycle_ok(spec, output, view, observation):
    token = _LIFECYCLE["summary_token"]
    if not str(output).startswith(token):
        return False, f"ae_lifecycle_complete: missing {token!r} in {output!r}"
    return True, "ok"


def _eval_dir_fixture(spec, output, view, observation):
    expected = "DIR=" + ",".join(_RAM_FIXTURE["expected_names_excluding_root"])
    if expected not in str(output):
        return False, f"ae_dir_fixture_match: missing {expected!r} in {output!r}"
    return True, "ok"


def _eval_startswith(spec, output, view, observation):
    prefix = str(spec.args.get("value", ""))
    if not str(output).startswith(prefix):
        return False, f"output_startswith: missing {prefix!r}"
    return True, "ok"


# Idempotent if already registered by a prior import in the same process.
try:
    register_assertion("output_startswith", evaluate=_eval_startswith)
except Exception:
    pass


register_assertion("ae_lifecycle_complete", evaluate=_eval_lifecycle_ok)
register_assertion("ae_dir_fixture_match", evaluate=_eval_dir_fixture)


def _eval_genuine_lifecycle(spec, output, view, observation):
    """Independent oracle: disposable adapter recorded DIR/shutdown/reclaim."""
    from ae_lifecycle_adapter import LAST_GENUINE

    if not LAST_GENUINE.get("ok"):
        return False, "ae_genuine_lifecycle_ok: no successful genuine run recorded"
    if not LAST_GENUINE.get("dir_match"):
        return False, f"ae_genuine_lifecycle_ok: dir_match false ({LAST_GENUINE!r})"
    if not LAST_GENUINE.get("listen_port_reclaimed"):
        return False, "ae_genuine_lifecycle_ok: listen port not reclaimed"
    expected = "DIR=" + ",".join(_RAM_FIXTURE["expected_names_excluding_root"])
    if LAST_GENUINE.get("fixture_oracle") != expected:
        return False, (
            f"ae_genuine_lifecycle_ok: fixture_oracle "
            f"{LAST_GENUINE.get('fixture_oracle')!r} != {expected!r}"
        )
    return True, "ok"


register_assertion("ae_genuine_lifecycle_ok", evaluate=_eval_genuine_lifecycle)
