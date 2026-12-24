"""A real external program, with native Node APIs and an independent LPAC probe."""

import hashlib
import json
import os
import shutil
import socket
from pathlib import Path
from unittest.mock import patch

import pytest

if os.name == "nt":
    from examples import windows_external as external
else:
    pytest.skip("Windows AppContainer tests", allow_module_level=True)

NODE = shutil.which("node.exe")
pytestmark = pytest.mark.skipif(not NODE, reason="Windows Node.js required")


def program(root, source):
    path = root / "dış ajan.cjs"
    path.write_text(source, encoding="utf-8")
    return path


def test_external_native_apis_restricted(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTGATE_AGENT_KEY", "private")
    monkeypatch.setenv("AGENTGATE_DELEGATION", "private")
    monkeypatch.setenv("NODE_OPTIONS", "--require=missing.cjs")
    marker = tmp_path / "outside.txt"
    marker.write_bytes(b"private")
    source = program(
        tmp_path,
        """
    const fs = require("node:fs")
    const {host,port} = JSON.parse(fs.readFileSync(0, "utf8"))
    function denied(action) {
      try { action() } catch (e) { if (["EPERM","EACCES"].includes(e.code)) return }
      process.exit(1)
    }
    if (Object.keys(process.env).some(k => /^(AGENTGATE_|NODE_OPTIONS)/i.test(k))) process.exit(2)
    if (fs.readdirSync(".").join() !== "agent.cjs") process.exit(3)
    denied(() => fs.readFileSync(host))
    denied(() => fs.writeFileSync(host, "modified"))
    denied(() => fs.writeFileSync(host + ".new", "new", {flag:"wx"}))
    denied(() => fs.openSync(__filename, "r+"))
    const child = require("node:child_process").spawnSync(process.execPath, ["--version"],
      {windowsHide:true,stdio:"ignore",timeout:1000})
    if (!child.error || child.pid || child.status !== null) process.exit(4)
    const s = require("node:net").connect({host:"127.0.0.1",port})
    s.once("connect", () => process.exit(5))
    s.once("error", e => {
      if (!["EPERM","EACCES"].includes(e.code)) process.exit(6)
      process.stdout.write("SELECT 0")
    })
    """,
    )
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        data = json.dumps(
            {"host": str(marker), "port": listener.getsockname()[1]}
        ).encode()
        assert external.run_external(source, data, sha256=digest) == (
            b"SELECT 0",
            digest,
        )
    assert marker.read_bytes() == b"private"
    assert not (tmp_path / "outside.txt.new").exists()


def test_version_probe_uses_real_native_executable():
    version, fingerprint = external.run_external(Path(NODE), b"", version_only=True)
    assert version.startswith(b"v") and len(fingerprint) == 64


def test_probe_must_pass_before_staging(tmp_path):
    source = program(tmp_path, "process.exit(1)")
    with (
        patch.object(external.box, "_run", return_value=b"NO") as run,
        patch.object(external, "_stage") as stage,
        pytest.raises(OSError, match="erişim"),
    ):
        external.run_external(source, b"{}")
    stage.assert_not_called()
    run.assert_called_once()
    assert not run.call_args.args[0].exists()


def test_pin_mismatch_prevents_agent_start(tmp_path):
    source = program(tmp_path, "process.exit(1)")
    with (
        patch.object(external.box, "_run", return_value=b"OK") as run,
        pytest.raises(ValueError, match="SHA-256"),
    ):
        external.run_external(source, b"{}", sha256="0" * 64)
    run.assert_called_once()
    assert not run.call_args.args[0].exists()


@pytest.mark.parametrize(
    "path",
    [
        r"\\invalid.example\share\agent.exe",
        r"\\?\C:\agent.exe",
        r"C:\agent.exe:stream.exe",
        "C:agent.exe",
        "..\\agent.exe",
        "agent.cmd",
        "agent.ps1",
        "agent.bat",
        "NUL.exe",
    ],
)
def test_nonlocal_or_shell_paths_rejected(path):
    with (
        patch.object(external.box, "private_runtime") as runtime,
        pytest.raises(ValueError),
    ):
        external.run_external(path, b"{}")
    runtime.assert_not_called()


def test_no_linked_or_oversize_scripts(tmp_path):
    linked = program(tmp_path, "process.exit()")
    alias = tmp_path / "link.cjs"
    alias.hardlink_to(linked)
    with pytest.raises(OSError, match="bağlantı"):
        external.local_program(linked)
    alias.unlink()
    linked.write_bytes(b"x" * (1024 * 1024 + 1))
    with pytest.raises(ValueError, match="boyutu"):
        external._stage(linked, tmp_path / "target.cjs", None)


def test_nonzero_exit_or_oversized_response_is_not_a_decision(tmp_path):
    with pytest.raises(OSError, match="durdu"):
        external.run_external(
            program(tmp_path, 'process.stdout.write("SELECT 0");process.exitCode=1'),
            b"",
        )
    with pytest.raises(OSError, match="çıktı"):
        external.run_external(
            program(tmp_path, 'process.stdout.write("SELECT 0\\nSKIP")'), b""
        )


def test_standalone_exe_chooses_and_declines(tmp_path):
    from checks.build_agent import build, compiler
    from examples.external_agent import decide, self_check

    if not compiler().is_file():
        pytest.skip("Framework C# compiler unavailable")
    binary = tmp_path / "FileAgent.exe"
    build(binary)
    self_check(binary, None)
    offers = [{"tool": "files.update", "resource": "örnek.txt"}]
    assert decide(binary, "örnek.txt değiştir", "files.update", offers) == 0
    assert decide(binary, "örnek.txt değiştir", "files.update", offers * 2) == -1
    assert decide(binary, "sil", "files.delete", offers) == -1
