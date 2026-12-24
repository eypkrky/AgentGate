"""Launch an operator-selected single-file program with no host credentials."""

import hashlib
import json
import re
import shutil
from ctypes import wintypes as w
from pathlib import Path

from . import windows_box as box

drive_type = box.api(box.kernel, "GetDriveTypeW", w.UINT, w.LPCWSTR)
PROBE = Path(__file__).resolve().parents[1] / "isolated" / "boundary.cjs"
LIMITS = {".exe": 512 * 1024 * 1024, ".cjs": 1024 * 1024}


def local_program(source):
    # Reject device, network, stream and ambiguous names before any I/O.
    path = Path(source)
    if (path.drive and not re.fullmatch("[a-zA-Z]:", path.drive)) or (
        path.anchor and not path.is_absolute()
    ):
        raise ValueError("Yerel bir disk yolu gerekli.")
    if any(
        part == ".."
        or part.endswith((" ", "."))
        or ":" in part
        or Path(part).is_reserved()
        for part in path.parts[bool(path.anchor) :]
    ):
        raise ValueError("Geçersiz ajan yolu.")
    path = path.absolute()
    if not re.fullmatch("[a-zA-Z]:", path.drive) or drive_type(path.anchor) != 3:
        raise ValueError("Sabit yerel disk gerekli.")
    if path.suffix.lower() not in LIMITS:
        raise ValueError("Ajan tek bir .exe veya .cjs dosyası olmalı.")
    for parent in reversed(path.parents):
        box.validate_item(parent, directory=True)
    box.validate_item(path)
    return path


def _stage(source, target, expected):
    # Copy only this file. Do not inherit adjacent DLLs, config or NTFS streams.
    limit = LIMITS[target.suffix]
    size = source.stat().st_size
    if not 0 < size <= limit:
        raise ValueError("Ajan dosya boyutu geçersiz.")
    digest = hashlib.sha256()
    with source.open("rb") as reader, target.open("xb") as writer:
        remaining = size
        while remaining:
            chunk = reader.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise OSError("Ajan dosyası kopyalanamadı.")
            writer.write(chunk)
            digest.update(chunk)
            remaining -= len(chunk)
        if reader.read(1):
            raise OSError("Ajan dosyası değişti.")
    box.validate_item(target)
    actual = digest.hexdigest()
    if expected is not None and actual != expected.lower():
        raise ValueError("Ajan dosyasının SHA-256 değeri eşleşmedi.")
    return actual


def _verify_boundary(folder, sid, node):
    # A separate trusted probe runs before the external agent is even present.
    # Both processes have their own verified job and token for the same SID.
    box.validate_item(PROBE)
    check = folder / "boundary.cjs"
    shutil.copyfile(PROBE, check)
    with box.boundary_targets() as targets:
        reply = box._run(
            folder,
            [*node, str(check)],
            sid,
            json.dumps(targets).encode(),
            timeout=6,
            max_output=2,
        )
    if reply != b"OK":
        raise OSError("Harici ajan için Windows erişim denetimi başarısız.")
    check.unlink()


def run_external(source, data, *, sha256=None, version_only=False):
    program = local_program(source)
    suffix = program.suffix.lower()
    if version_only and (suffix != ".exe" or data):
        raise ValueError("Sürüm kontrolü yalnızca bağımsız .exe içindir.")
    if len(data) > 1024 * 1024:
        raise ValueError("Ajan girdisi fazla büyük.")
    node = shutil.which("node.exe")
    if not node:
        raise OSError("Yalıtım denetimi için Node.js gerekiyor.")
    node = box.node_command(node)
    with box.private_runtime() as (folder, sid):
        _verify_boundary(folder, sid, node)
        staged = folder / ("agent" + suffix)
        fingerprint = _stage(program, staged, sha256)
        command = [*node, str(staged)] if suffix == ".cjs" else [str(staged)]
        if version_only:
            command.append("--version")
        result = box._run(
            folder,
            command,
            sid,
            data,
            timeout=15,
            max_output=96 if version_only else 12,
        )
        return result, fingerprint
