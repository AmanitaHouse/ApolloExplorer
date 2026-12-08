"""Unit tests for ApolloExplorer atest consumer contracts (offline)."""

from __future__ import annotations

import json
import socket
import sys
import threading
from pathlib import Path

import pytest

ATEST_ROOT = Path(__file__).resolve().parents[2]
if str(ATEST_ROOT) not in sys.path:
    sys.path.insert(0, str(ATEST_ROOT))

import ae_application_lifecycle_adapter as app_mod  # noqa: E402
import ae_lifecycle_adapter as legacy_mod  # noqa: E402
import consumer_extensions  # noqa: E402
from atestframework.adapt.errors import AdapterError  # noqa: E402
from atestframework.adapt.registry import (  # noqa: E402
    clear_adapter_registry,
    get_adapter_factory,
)
from atestframework.lifecycle.application_lifecycle import TerminationClass  # noqa: E402
from protocol import constants as C  # noqa: E402
from protocol import framing  # noqa: E402
from protocol.client import ApolloExplorerClient  # noqa: E402
from protocol.mock_server import MockApolloExplorerServer  # noqa: E402
from tools import run_ae_lifecycle_adoption as adoption_mod  # noqa: E402


def test_shutdown_server_verifies_pmt_closing_and_eof():
    with MockApolloExplorerServer(listen_port=0) as server:
        with ApolloExplorerClient(listen_port=server.listen_port, timeout=3.0) as client:
            ver = client.connect_and_ready()
            assert (ver.major, ver.minor, ver.rev) == (
                C.VERSION_MAJOR,
                C.VERSION_MINOR,
                C.VERSION_REVISION,
            )
            ack = client.shutdown_server()
            assert ack.msg_type == C.PMT_CLOSING
            assert "shutting down" in ack.message.lower()
            assert ack.socket_closed is True


def test_shutdown_server_refuses_missing_pmt_closing():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    listen_port = srv.getsockname()[1]

    def serve() -> None:
        bs, _ = srv.accept()
        sess = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sess.bind(("127.0.0.1", 0))
        sess.listen(1)
        bs.sendall(framing.pack_new_client_port(sess.getsockname()[1]))
        bs.close()
        cli, _ = sess.accept()
        sess.close()
        cli.recv(12)  # GET_VERSION
        cli.sendall(framing.pack_version(1, 3, 0, ord("U")))
        cli.recv(12)  # PMT_SHUTDOWN_SERVER
        # Simulate silent close without documented PMT_CLOSING
        cli.close()
        srv.close()

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    try:
        with ApolloExplorerClient(listen_port=listen_port, timeout=2.0) as client:
            client.connect_and_ready()
            with pytest.raises((ConnectionError, RuntimeError)):
                client.shutdown_server()
    finally:
        t.join(timeout=2.0)


def test_observe_termination_requires_all_ae_tasks_and_shell_absent_and_pmt_closing():
    class _FakeRoute:
        rc = 0
        oracle_ok = True
        outcome = "PASS"
        normalised_stdout = "ATEST_APP_OK"

    adapter = app_mod.AeApplicationLifecycleAdapter(
        host="127.0.0.1",
        port=16801,
        roster="127.0.0.1",
        key="test-key",
        amigent_src=None,
        task_settle_seconds=0.0,
        allow_unregistered_offline_test=True,
    )
    adapter.last_route = _FakeRoute()
    adapter._port_open = lambda _port: False  # type: ignore[method-assign]
    adapter._shutdown_sent = True
    adapter._shutdown_ack = {
        "msg_type": C.PMT_CLOSING,
        "message": "Server is shutting down.",
        "socket_closed": True,
    }

    # Discovery thread still present -> STILL_RUNNING
    adapter._read_tasks = lambda: [  # type: ignore[method-assign]
        "T\t1\tBackground CLI\tC:amigentd\tprocess\t2\twait",
        "T\t2\tAEDiscoveryThread\t\tprocess\t0\twait",
    ]
    _, cls_disc, ord_disc = adapter._observe_termination(
        fresh_final=True, crash_signal=False
    )
    assert cls_disc == TerminationClass.STILL_RUNNING
    assert ord_disc is False

    # AEClientThread still present -> STILL_RUNNING
    adapter._read_tasks = lambda: [  # type: ignore[method-assign]
        "T\t1\tBackground CLI\tC:amigentd\tprocess\t2\twait",
        "T\t3\tAEClientThread\t\tprocess\t0\twait",
    ]
    _, cls_cli, ord_cli = adapter._observe_termination(
        fresh_final=True, crash_signal=False
    )
    assert cls_cli == TerminationClass.STILL_RUNNING
    assert ord_cli is False

    # Interactive Shell still present -> STILL_RUNNING
    adapter._read_tasks = lambda: [  # type: ignore[method-assign]
        "T\t1\tBackground CLI\tC:amigentd\tprocess\t2\twait",
        "T\t4\tShell Process\t\tprocess\t0\twait",
    ]
    _, cls_sh, ord_sh = adapter._observe_termination(
        fresh_final=True, crash_signal=False
    )
    assert cls_sh == TerminationClass.STILL_RUNNING
    assert ord_sh is False

    # Missing PMT_CLOSING ack -> PORT_CLOSED_WITHOUT_ORDERLY
    adapter._read_tasks = lambda: [  # type: ignore[method-assign]
        "T\t1\tBackground CLI\tC:amigentd\tprocess\t2\twait",
        "T\t5\tWorkbench\tWorkbench\tprocess\t1\twait",
    ]
    adapter._shutdown_ack = None
    _, cls_noack, ord_noack = adapter._observe_termination(
        fresh_final=True, crash_signal=False
    )
    assert cls_noack == TerminationClass.PORT_CLOSED_WITHOUT_ORDERLY
    assert ord_noack is False

    # Clean tasks + closed port + PMT_CLOSING ack -> ORDERLY
    adapter._shutdown_ack = {
        "msg_type": C.PMT_CLOSING,
        "message": "Server is shutting down.",
        "socket_closed": True,
    }
    _, cls_ok, ord_ok = adapter._observe_termination(
        fresh_final=True, crash_signal=False
    )
    assert cls_ok == TerminationClass.ORDERLY
    assert ord_ok is True


def test_legacy_adapter_and_configs_disabled_while_evidence_preserved():
    clear_adapter_registry()
    assert get_adapter_factory("ae_disposable_lifecycle") is None

    with pytest.raises(AdapterError, match="disabled"):
        legacy_mod.AeDisposableLifecycleAdapter(
            host="127.0.0.1",
            port=16801,
            roster="127.0.0.1",
            key="k",
            amigent_src=Path("."),
            objective_authorised=True,
        )

    with pytest.raises(AdapterError, match="disabled"):
        legacy_mod._factory({})

    target_cfg = json.loads(
        (ATEST_ROOT / "targets" / "disposable_lifecycle.json").read_text(
            encoding="utf-8"
        )
    )
    assert target_cfg.get("disabled") is True
    assert target_cfg["adapter_options"]["objective_authorised"] is False
    assert target_cfg.get("historical_evidence_only") is True

    test_cfg = json.loads(
        (ATEST_ROOT / "tests" / "disposable_ae_lifecycle.json").read_text(
            encoding="utf-8"
        )
    )
    assert test_cfg.get("disabled") is True
    assert "ae.disposable_lifecycle.disabled_legacy" in test_cfg["required_capabilities"]

    ok, detail = consumer_extensions._eval_genuine_lifecycle(None, "", None, None)
    assert ok is False
    assert "disabled" in detail.lower()

    # Historical b70adab4 review evidence preserved
    summary = json.loads(
        (ATEST_ROOT / "evidence" / "review" / "GENUINE_LIFECYCLE_SUMMARY.json").read_text(
            encoding="utf-8"
        )
    )
    assert summary["run_id"].startswith("b70adab4")
    assert summary["acceptance"] == "REJECTED"


def test_installed_framework_verification_checks_pinned_commit():
    ok, err, meta = adoption_mod._verify_installed_framework(
        adoption_mod.PINNED_FRAMEWORK_COMMIT
    )
    assert ok is True, f"expected pinned installed package ok, got err={err} meta={meta}"
    assert meta["installed_commit"] == adoption_mod.PINNED_FRAMEWORK_COMMIT
    assert meta["editable"] is False

    bad_ok, bad_err, _ = adoption_mod._verify_installed_framework("0" * 40)
    assert bad_ok is False
    assert "commit mismatch" in bad_err


def test_acceptance_requires_verified_emulator_teardown():
    clean = dict(
        functional="PASS",
        infrastructure="COMPLETED",
        cleanup="CLEAN",
        tainted=False,
        post_disposition="CLEAN",
        artefacts_ok=True,
    )
    assert adoption_mod.acceptance_passed(**clean, teardown_verified=True) is True
    assert adoption_mod.acceptance_passed(**clean, teardown_verified=False) is False
    failed = dict(clean, functional="FAIL", cleanup="CLEANUP_FAILED", tainted=True,
                  post_disposition="TAINTED")
    assert adoption_mod.acceptance_passed(**failed, teardown_verified=True) is False


def test_harness_refuses_tainted_target_before_launching_emulator(tmp_path, monkeypatch):
    import atestframework.session as session_pkg
    from atestframework.disposition.store import DispositionStore

    disposition = tmp_path / "disposition"
    store = DispositionStore(disposition)
    store.mark_tainted("disposable-amigaos-a4000", "free memory not restored to baseline")
    key = tmp_path / "k.key"
    key.write_text("k", encoding="ascii")

    def _no_launch(*_a, **_k):
        raise AssertionError("emulator must not be launched for a non-CLEAN target")

    monkeypatch.setattr(session_pkg, "ManagedSession", _no_launch)
    monkeypatch.setattr(adoption_mod, "ADOPTION_DIR", tmp_path / "adoption")
    monkeypatch.setattr(adoption_mod, "_port_open", lambda _p: False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_ae_lifecycle_adoption.py",
            "--disposition-root", str(disposition),
            "--key-path", str(key),
            "--session-record-dir", str(tmp_path / "sessions"),
        ],
    )
    historical = tmp_path / "adoption" / "AE_LIFECYCLE_ADOPTION_RUN.json"
    historical.parent.mkdir(parents=True)
    historical.write_text('{"run_id": "289d6efd", "status": "FAIL"}\n', encoding="utf-8")
    assert adoption_mod.main() == 2
    assert adoption_mod.main() == 2
    summaries = sorted((tmp_path / "adoption" / "runs").glob("*/AE_LIFECYCLE_ADOPTION_RUN.json"))
    assert len(summaries) == 2
    summary = json.loads(summaries[0].read_text(encoding="utf-8"))
    assert summary["status"] == "BLOCKED"
    assert "TAINTED" in summary["reason"]
    assert "session" not in summary
    assert not (tmp_path / "sessions").exists()
    assert historical.read_text(encoding="utf-8") == '{"run_id": "289d6efd", "status": "FAIL"}\n'


def test_evidence_output_is_write_once_and_refuses_protected_locations(tmp_path, monkeypatch):
    import evidence_output as eo

    existing = tmp_path / "result.json"
    existing.write_text("historical", encoding="utf-8")
    with pytest.raises(eo.EvidenceOverwriteRefused):
        eo.write_once_json(existing, {"new": True})
    assert existing.read_text(encoding="utf-8") == "historical"
    for root in eo.PROTECTED_ROOTS:
        with pytest.raises(eo.EvidenceOverwriteRefused):
            eo.write_diagnostic_json(root / "x", "probe.json", {})
    assert not any((root / "x").exists() for root in eo.PROTECTED_ROOTS)

    monkeypatch.setenv(eo.DIAGNOSTICS_DIR_ENV, str(eo.EVIDENCE_ROOT / "adoption"))
    with pytest.raises(eo.EvidenceOverwriteRefused):
        eo.diagnostics_dir("probe", root=tmp_path / "diagnostics")
    monkeypatch.delenv(eo.DIAGNOSTICS_DIR_ENV)
    first = eo.diagnostics_dir("probe", root=tmp_path / "diagnostics")
    second = eo.diagnostics_dir("probe", root=tmp_path / "diagnostics")
    assert first != second


def test_offline_diagnostic_writes_only_a_fresh_diagnostics_directory(tmp_path, monkeypatch):
    import evidence_output as eo
    from tools import host_protocol_rehearsal

    protected = {
        p: p.stat().st_mtime_ns
        for root in eo.PROTECTED_ROOTS if root.exists()
        for p in root.rglob("*") if p.is_file()
    }
    monkeypatch.setattr(eo, "DIAGNOSTICS_ROOT", tmp_path / "diagnostics")
    monkeypatch.delenv(eo.DIAGNOSTICS_DIR_ENV, raising=False)
    assert host_protocol_rehearsal.main() == 0
    assert host_protocol_rehearsal.main() == 0
    outputs = sorted((tmp_path / "diagnostics").glob("*/host_protocol_rehearsal.json"))
    assert len(outputs) == 2
    assert json.loads(outputs[0].read_text(encoding="utf-8"))["status"] == "pass"
    assert {
        p: p.stat().st_mtime_ns for p in protected
    } == protected


def test_consumer_tools_write_evidence_only_through_write_once_helpers():
    offenders = []
    # Host-side evidence packaging may rearrange retained copies; live harness
    # writers remain write-once.
    skip = {
        "package_ae_qualified_review_evidence.py",
        "package_ae_rrc_target_a_evidence.py",
        "reassess_ae_retained_evidence.py",
        "verify_ae_network_isolation.py",
    }
    for path in sorted((ATEST_ROOT / "tools").glob("*.py")):
        if path.name in skip:
            continue
        text = path.read_text(encoding="utf-8")
        for needle in (".write_text(", ".write_bytes(", "shutil.rmtree(", 'open("w', "open('w"):
            if needle in text:
                offenders.append(f"{path.name}: {needle}")
    assert offenders == []


def test_session_parent_removed_only_when_created_and_empty(tmp_path):
    from contextlib import contextmanager
    from atestframework.model.types import Operation

    fs: dict[str, bytes | None] = {}  # None => dir, bytes => file

    def list_dir(path: str):
        p = path.rstrip("/")
        if p == "RAM:":
            children = [k for k in fs if k.startswith("RAM:") and "/" not in k[4:]]
            return [{"name": c[4:], "type": "DIR" if fs[c] is None else "FILE"} for c in children]
        if p not in fs:
            raise FileNotFoundError("object not found")
        prefix = p + "/"
        children = [k[len(prefix):] for k in fs if k.startswith(prefix) and "/" not in k[len(prefix):]]
        return [{"name": c, "type": "DIR" if fs[prefix + c] is None else "FILE"} for c in children]

    def mkdir(path: str):
        fs[path.rstrip("/")] = None

    def put_bytes(data: bytes, path: str):
        fs[path.rstrip("/")] = data

    def delete(path: str):
        p = path.rstrip("/")
        if p in fs:
            del fs[p]

    adapter = app_mod.AeApplicationLifecycleAdapter(
        host="127.0.0.1",
        port=16801,
        roster="127.0.0.1",
        key="k",
        durable_artefact_root=tmp_path,
        objective_authorised=True,
        allow_unregistered_offline_test=True,
    )
    adapter.bind_lifecycle_run_context(
        run_id="r1",
        objective_id="obj",
        target_id="disposable-amigaos-a4000",
        session_id="s1",
    )

    @contextmanager
    def fake_helpers(*, screen: bool = False):
        yield {
            "list_dir": list_dir,
            "mkdir": mkdir,
            "put_bytes": put_bytes,
            "delete": delete,
        }

    adapter._helpers = fake_helpers  # type: ignore[method-assign]
    adapter._before_contact = lambda: None  # type: ignore[method-assign]
    adapter._port_open = lambda _p: False  # type: ignore[method-assign]
    adapter.read_resources = lambda: type("S", (), {"free_bytes": 9_000_000})()  # type: ignore[method-assign]

    # Case 1: RAM:atest absent beforehand -> created and removed cleanly
    adapter.prepare((Operation(op="mkdir", args={"path": app_mod.SESSION_PATH}),), max_scratch_bytes=1024)
    assert "RAM:atest" in fs
    assert adapter.owned_workspace_parent == "RAM:atest"
    adapter.cleanup((Operation(op="rmdir", args={"path": app_mod.SESSION_PATH}),))
    assert "RAM:atest" not in fs
    assert adapter.owned_workspace_parent is None

    # Case 2: RAM:atest pre-existing -> preserved on cleanup
    fs.clear()
    fs["RAM:atest"] = None
    adapter.bind_lifecycle_run_context(
        run_id="r2",
        objective_id="obj",
        target_id="disposable-amigaos-a4000",
        session_id="s2",
    )
    adapter.prepare((Operation(op="mkdir", args={"path": app_mod.SESSION_PATH}),), max_scratch_bytes=1024)
    assert adapter.owned_workspace_parent is None
    adapter.cleanup((Operation(op="rmdir", args={"path": app_mod.SESSION_PATH}),))
    assert "RAM:atest" in fs


def _workspace_adapter(tmp_path, fs, *, fail_put=False, failed_deletes=frozenset()):
    from contextlib import contextmanager

    def list_dir(path: str):
        p = path.rstrip("/")
        if p == "RAM:":
            children = [k for k in fs if k.startswith("RAM:") and "/" not in k[4:]]
            return [{"name": c[4:], "type": "DIR" if fs[c] is None else "FILE"} for c in children]
        if p not in fs:
            raise FileNotFoundError("object not found")
        prefix = p + "/"
        children = [k[len(prefix):] for k in fs if k.startswith(prefix) and "/" not in k[len(prefix):]]
        return [{"name": c, "type": "DIR" if fs[prefix + c] is None else "FILE"} for c in children]

    def mkdir(path: str):
        fs[path.rstrip("/")] = None

    def put_bytes(data: bytes, path: str):
        if fail_put:
            raise OSError("injected marker write failure")
        fs[path.rstrip("/")] = data

    def delete(path: str):
        p = path.rstrip("/")
        if p in failed_deletes:
            raise OSError("injected delete failure")
        fs.pop(p, None)

    @contextmanager
    def fake_helpers(*, screen: bool = False):
        yield {
            "list_dir": list_dir,
            "mkdir": mkdir,
            "put_bytes": put_bytes,
            "delete": delete,
        }

    adapter = app_mod.AeApplicationLifecycleAdapter(
        host="127.0.0.1",
        port=16801,
        roster="127.0.0.1",
        key="k",
        durable_artefact_root=tmp_path,
        objective_authorised=True,
        allow_unregistered_offline_test=True,
    )
    adapter.bind_lifecycle_run_context(
        run_id="ownership-test",
        objective_id="obj",
        target_id="disposable-amigaos-a4000",
        session_id="session",
    )
    adapter._helpers = fake_helpers  # type: ignore[method-assign]
    adapter._before_contact = lambda: None  # type: ignore[method-assign]
    adapter._port_open = lambda _p: False  # type: ignore[method-assign]
    adapter.read_resources = lambda: type("S", (), {"free_bytes": 1000})()  # type: ignore[method-assign]
    adapter.free_bytes = 1000
    return adapter


def test_partial_prepare_is_tracked_and_cleaned(tmp_path):
    from atestframework.model.types import Operation

    fs = {}
    adapter = _workspace_adapter(tmp_path, fs, fail_put=True)
    op = (Operation(op="mkdir", args={"path": app_mod.SESSION_PATH}),)
    with pytest.raises(Exception, match="marker write failed"):
        adapter.prepare(op, max_scratch_bytes=1024)
    assert adapter.owned_workspace_parent == "RAM:atest"
    assert app_mod.SESSION_PATH in adapter.owned_paths
    adapter.cleanup((Operation(op="rmdir", args={"path": app_mod.SESSION_PATH}),))
    assert fs == {}
    assert not adapter.owned_paths
    assert adapter.owned_workspace_parent is None


def test_ambiguous_parent_ownership_is_refused_before_mutation(tmp_path):
    from contextlib import contextmanager
    from atestframework.model.types import Operation

    fs = {}
    adapter = _workspace_adapter(tmp_path, fs)

    @contextmanager
    def ambiguous_helpers(*, screen: bool = False):
        yield {
            "list_dir": lambda _path: (_ for _ in ()).throw(OSError("ambiguous")),
            "mkdir": lambda path: fs.setdefault(path, None),
            "put_bytes": lambda data, path: fs.setdefault(path, data),
            "delete": lambda path: fs.pop(path, None),
        }

    adapter._helpers = ambiguous_helpers  # type: ignore[method-assign]
    with pytest.raises(Exception, match="ownership"):
        adapter.prepare(
            (Operation(op="mkdir", args={"path": app_mod.SESSION_PATH}),),
            max_scratch_bytes=1024,
        )
    assert fs == {}
    assert not adapter.owned_paths


def test_failed_parent_removal_fails_closed(tmp_path):
    from atestframework.adapt.protocol import BaselineSnapshot
    from atestframework.model.types import Operation

    fs = {}
    adapter = _workspace_adapter(
        tmp_path, fs, failed_deletes=frozenset({"RAM:atest"})
    )
    adapter.prepare(
        (Operation(op="mkdir", args={"path": app_mod.SESSION_PATH}),),
        max_scratch_bytes=1024,
    )
    adapter.cleanup((Operation(op="rmdir", args={"path": app_mod.SESSION_PATH}),))
    ok, issues = adapter.verify_cleanup(
        BaselineSnapshot(
            free_bytes=1000,
            paths=(),
            owned_paths=(),
            environment="test",
        )
    )
    assert not ok
    assert any("workspace parent" in issue for issue in issues)


def test_recursive_cleanup_preserves_unowned_unexpected_child(tmp_path):
    fs = {
        app_mod.SERVER_DIR: None,
        f"{app_mod.SERVER_DIR}/ApolloExplorerSrv": b"owned",
        f"{app_mod.SERVER_DIR}/pre-existing.txt": b"unowned",
    }
    adapter = _workspace_adapter(tmp_path, fs)
    adapter.owned_paths.add(app_mod.SERVER_DIR)
    adapter._acquired_dirs.append(app_mod.SERVER_DIR)
    with adapter._helpers(screen=False) as helpers:
        adapter._delete_owned_tree(helpers, app_mod.SERVER_DIR)
    assert f"{app_mod.SERVER_DIR}/pre-existing.txt" in fs
    assert f"{app_mod.SERVER_DIR}/ApolloExplorerSrv" in fs
    assert app_mod.SERVER_DIR in fs


def test_parent_only_acquisition_is_cleaned(tmp_path):
    """Parent created before a later leaf failure must still be released."""
    fs = {}
    adapter = _workspace_adapter(tmp_path, fs)
    with adapter._helpers(screen=False) as helpers:
        adapter._acquire_workspace_parent(helpers)
        assert adapter.owned_workspace_parent == "RAM:atest"
        assert "RAM:atest" in fs
        adapter._release_workspace_parent(helpers)
    assert "RAM:atest" not in fs
    assert adapter.owned_workspace_parent is None


def test_durable_retention_failure_keeps_ownership_for_cleanup(tmp_path):
    from atestframework.model.types import Operation

    fs = {}
    adapter = _workspace_adapter(tmp_path, fs)

    def boom(**_kwargs):
        raise OSError("injected durable retain failure")

    adapter.artefact_store.retain = boom  # type: ignore[method-assign]
    with pytest.raises(Exception, match="durable acquisition retention failed"):
        adapter.prepare(
            (Operation(op="mkdir", args={"path": app_mod.SESSION_PATH}),),
            max_scratch_bytes=1024,
        )
    assert adapter.owned_workspace_parent == "RAM:atest"
    assert app_mod.SESSION_PATH in adapter.owned_paths
    adapter.cleanup((Operation(op="rmdir", args={"path": app_mod.SESSION_PATH}),))
    assert fs == {}
    assert not adapter.owned_paths
    assert adapter.owned_workspace_parent is None


def test_refused_deletion_of_unowned_path(tmp_path):
    from atestframework.adapt.errors import CleanupError

    fs = {"RAM:foreign": None}
    adapter = _workspace_adapter(tmp_path, fs)
    with adapter._helpers(screen=False) as helpers:
        with pytest.raises(CleanupError, match="unowned"):
            adapter._delete_owned_path(helpers, "RAM:foreign")
        with pytest.raises(CleanupError, match="unowned"):
            adapter._delete_owned_tree(helpers, "RAM:foreign")
    assert "RAM:foreign" in fs
