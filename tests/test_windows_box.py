"""Native boundary checks. Use only local disposable files and an owned loopback listener."""

import json
import os
import shutil
import socket
from pathlib import Path
from unittest.mock import patch

import pytest

if os.name == "nt":
    from examples import windows_box as box
else:
    pytest.skip("Windows AppContainer tests", allow_module_level=True)

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Windows node.exe required")


def test_os_enforces_read_only_files_no_secrets_and_no_network(tmp_path, monkeypatch):
    # Use native Node APIs, outside QuickJS, to exercise the OS restriction itself.
    monkeypatch.setenv("AGENTGATE_AGENT_KEY", "temporary-test-key")
    canary = tmp_path / "host.txt"
    canary.write_bytes(b"host-only")
    code = """
    const fs=require('node:fs'),net=require('node:net');
    const {host,port}=JSON.parse(fs.readFileSync(0,'utf8'));
    function test(fn){try {fn();return 'allowed'} catch(e) {return e.code}}
    const results={
      control:fs.readFileSync('control.txt','utf8'),
      secret:!!process.env.AGENTGATE_AGENT_KEY,
      read:test(()=>fs.readFileSync(host)),
      change:test(()=>fs.writeFileSync(host,'changed')),
      create:test(()=>fs.writeFileSync(host+'.new','new',{flag:'wx'})),
      runtime:test(()=>fs.writeFileSync('control.txt','modified'))
    };
    const target=require('node:path').resolve('probe.exe');
    results.canSeeProgram=fs.existsSync(target);
    const attempt=require('node:child_process').spawnSync(target,['/?'],{
      stdio:'ignore',windowsHide:true,timeout:1000
    });
    results.childDenied=!!attempt.error && !attempt.pid && attempt.status===null;
    const done=network=>process.stdout.write(JSON.stringify({...results,network}));
    const socket=net.connect({host:'127.0.0.1',port});
    socket.setTimeout(1500);
    socket.once('connect',()=>{socket.destroy();done('connected')});
    socket.once('timeout',()=>{socket.destroy();done('timeout')});
    socket.once('error',err=>done(err.code));
    """
    with socket.socket() as listener, box.private_runtime() as (root, sid):
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        (root / "control.txt").write_bytes(b"readable")
        shutil.copyfile(
            Path(os.environ["SystemRoot"]) / "System32" / "where.exe",
            root / "probe.exe",
        )
        payload = json.dumps(
            {"host": str(canary), "port": listener.getsockname()[1]}
        ).encode()
        result = json.loads(box._run(root, [NODE, "-e", code], sid, payload, 6, 1024))
        assert result["control"] == "readable" and not result["secret"]
        assert result["canSeeProgram"] and result["childDenied"], result
        for operation in ("read", "change", "create", "runtime", "network"):
            assert result[operation] in ("EPERM", "EACCES"), result
        assert (root / "control.txt").read_bytes() == b"readable"
    assert not root.exists()
    assert (
        canary.read_bytes() == b"host-only" and not (tmp_path / "host.txt.new").exists()
    )


def test_verification_failure_never_resumes_and_releases_profile():
    with (
        patch.object(box, "_check_package_rights", side_effect=OSError("verification")),
        patch.object(box, "resume") as resume,
        patch.object(box, "delete_profile", wraps=box.delete_profile) as delete,
    ):
        with (
            pytest.raises(OSError, match="verification"),
            box.private_runtime() as (root, sid),
        ):
            box._run(root, [NODE, "--version"], sid, b"", 4, 64)
        resume.assert_not_called()
        delete.assert_called_once()
        assert not root.exists()
        assert delete.call_args.args[0].startswith("AgentGate.Worker.")


def test_preexisting_profile_is_never_reused_or_deleted():
    with (
        patch.object(box, "new_profile", return_value=-1),
        patch.object(box, "delete_profile") as delete,
    ):
        with pytest.raises(OSError), box.private_runtime():
            pytest.fail("profile creation failed")
        delete.assert_not_called()


def test_timeout_terminates_worker_and_cleans_up():
    with pytest.raises(TimeoutError), box.private_runtime() as (root, sid):
        box._run(
            root, [NODE, "-e", "setInterval(()=>{},1000)"], sid, b"X" * 65536, 0.4, 3
        )
    assert not root.exists()


def test_bounded_output_and_large_input():
    with box.private_runtime() as (root, sid):
        command = [
            NODE,
            "-e",
            "process.stdout.write(String(require('node:fs').readFileSync(0).length))",
        ]
        assert box._run(root, command, sid, b"A" * 400000, 6, 6) == b"400000"
        with pytest.raises(OSError, match="çıktı"):
            box._run(root, command, sid, b"A" * 400000, 6, 3)


def test_only_runtime_files_are_staged(tmp_path):
    source = Path(__file__).resolve().parents[1] / "isolated"
    if not (source / "node_modules").is_dir():
        pytest.skip("QuickJS not installed")
    box._copy_runtime(source, tmp_path)
    assert (tmp_path / "worker.cjs").is_file()
    assert not (tmp_path / "agent.js").exists()
    assert not (tmp_path / "package-lock.json").exists()
    assert not list(tmp_path.rglob("*.map"))


def test_bad_child_policy_fails_before_resume():
    with (
        patch.object(box, "get_mitigation", return_value=True),
        patch.object(box, "resume") as resume,
    ):
        with (
            pytest.raises(OSError, match="Alt süreç"),
            box.private_runtime() as (root, sid),
        ):
            box._run(root, [NODE, "--version"], sid, b"", 5, 64)
        resume.assert_not_called()


def test_access_check_rejects_broad_package_rights():
    with (
        patch.object(box, "_can_read", return_value=True),
        patch.object(box, "resume") as resume,
    ):
        with (
            pytest.raises(OSError, match="Paket erişim"),
            box.private_runtime() as (root, sid),
        ):
            box._run(root, [NODE, "--version"], sid, b"", 5, 64)
        resume.assert_not_called()


def test_worker_refuses_readable_or_missing_control_file():
    source = Path(__file__).resolve().parents[1] / "isolated"
    if not (source / "node_modules").is_dir():
        pytest.skip("QuickJS not installed")
    with box.private_runtime() as (root, sid):
        box._copy_runtime(source, root)
        worker = root / "worker.cjs"
        command = [NODE, "--preserve-symlinks", "--preserve-symlinks-main", str(worker)]
        for path in (worker, root / "missing"):
            message = {
                "source": "function decide(){return -1}",
                "input": {"offers": []},
                "boundary": {"canary": str(path), "port": 9},
            }
            with pytest.raises(OSError, match="işlemi durdu"):
                box._run(root, command, sid, json.dumps(message).encode(), 6, 3)


def test_write_all_handles_partial_pipe_writes_and_zero_write():
    class PartialStream:
        def __init__(self, limit):
            self.limit = limit
            self.buf = bytearray()

        def write(self, data):
            chunk = bytes(data[: self.limit])
            self.buf.extend(chunk)
            return len(chunk)

    stream = PartialStream(limit=7)
    payload = b"0123456789abcdef" * 5
    box._write_all(stream, payload)
    assert bytes(stream.buf) == payload

    with pytest.raises(OSError, match="tamamlanamadı"):
        box._write_all(PartialStream(limit=0), b"hello")
