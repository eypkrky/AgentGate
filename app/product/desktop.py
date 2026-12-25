"""Narrow local tools. No client-provided host paths or system credentials."""

import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from subprocess import run as run_process
from types import MappingProxyType

from .decisions import Control

from .source import SourceError
from .tools import Tool

TEXT_LIMIT = 65536
RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"{prefix}{n}" for prefix in ("COM", "LPT") for n in range(10)),
}


def text_name(name):
    return (
        bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,74}\.(txt|md)", name))
        and name.split(".")[0].upper() not in RESERVED
    )


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def text_root(folder):
    root = Path(folder).absolute()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    before = root.lstat()
    if linked(before) or not stat.S_ISDIR(before.st_mode):
        raise ValueError("Çalışma alanı gerçek bir klasör olmalı.")
    root = root.resolve(strict=True)

    def path(name):
        if not text_name(name):
            raise SourceError("FILE_DENIED")
        try:
            current = root.lstat()
            if linked(current) or not os.path.samestat(before, current):
                raise SourceError("FILE_DENIED")
        except OSError:
            raise SourceError("FILE_UNAVAILABLE") from None
        return root / name

    return path, f"{root}:{before.st_dev}:{before.st_ino}"


def revision(info):
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
        info.st_mode,
    )


@dataclass(frozen=True)
class Snapshot:
    text: str = field(repr=False)
    raw: bytes = field(repr=False)
    version: tuple


def snapshot(file):
    try:
        info = file.lstat()
        if linked(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise SourceError("FILE_DENIED")
        flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_BINARY", 0)
        )
        with os.fdopen(os.open(file, flags), "rb") as handle:
            actual = os.fstat(handle.fileno())
            if (
                not os.path.samestat(info, actual)
                or actual.st_nlink != 1
                or not stat.S_ISREG(actual.st_mode)
            ):
                raise SourceError("FILE_DENIED")
            raw = handle.read(TEXT_LIMIT + 1)
            current = file.lstat()
            if (
                linked(current)
                or current.st_nlink != 1
                or not os.path.samestat(actual, current)
                or revision(info) != revision(current)
            ):
                raise SourceError("FILE_CHANGED")
        if len(raw) > TEXT_LIMIT or b"\0" in raw:
            raise SourceError("FILE_INVALID")
        return Snapshot(raw.decode("utf-8-sig"), raw, revision(current))
    except UnicodeError:
        raise SourceError("FILE_INVALID") from None
    except OSError:
        raise SourceError("FILE_UNAVAILABLE") from None


def text_reader(folder):
    path, scope = text_root(folder)

    def read(name):
        saved = snapshot(path(name))
        return {"text": saved.text, "bytes": len(saved.raw)}

    return Tool(
        "files.read",
        "Metin dosyasını oku",
        Control(
            "MONITOR", "FILE_READ", "Atanmış dosyaya erişim izleniyor.", 35, "MEDIUM"
        ),
        text_name,
        read,
        f"utf8-v1:{scope}",
        hint="notlar.txt",
        classification="read_untrusted",
        root_dir=str(Path(folder).resolve()),
    )


def proposed_text(arguments):
    text = arguments.get("text")
    if set(arguments) != {"text"} or not isinstance(text, str) or not text.strip():
        raise SourceError("WRITE_INPUT")
    # Keep the reviewer's preview literal, with no hidden direction controls.
    if re.search(
        r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ufeff]", text
    ):
        raise SourceError("WRITE_INPUT")
    if len(text.encode("utf-8")) > TEXT_LIMIT:
        raise SourceError("FILE_INVALID")
    return text


def verify_previous(file, proposal):
    try:
        if snapshot(file) == proposal.previous:
            return
    except SourceError:
        pass
    raise SourceError("FILE_CHANGED")


def publish_text(path, name, proposal, *, update=False):
    file = path(name)
    staged = None
    raw = proposal.payload
    if update:
        verify_previous(file, proposal)
    try:
        with tempfile.NamedTemporaryFile(
            dir=file.parent, prefix=".agentgate-", delete=False
        ) as handle:
            staged = Path(handle.name)
            handle.write(raw)
            handle.flush()
            if update and os.name == "posix":
                os.fchmod(handle.fileno(), proposal.previous.version[-1] & 0o777)
            os.fsync(handle.fileno())
        destination = path(name)
        if update:
            # AgentGate writers share the database lock. Re-read after staging too.
            verify_previous(destination, proposal)
            os.replace(staged, destination)
            staged = None
        else:
            # Hard-link publication is exclusive even if a target appeared after review.
            os.link(staged, destination)
    except FileExistsError:
        raise SourceError("FILE_EXISTS") from None
    except OSError:
        raise SourceError("WRITE_FAILED") from None
    finally:
        if staged is not None:
            with suppress(OSError, SourceError):
                path(name)
                staged.unlink()
    verb = "güncellendi" if update else "oluşturuldu"
    return {"text": f"{name} {verb}.", "bytes": len(raw)}


def text_creator(folder):
    from .versions import FileChange, VersionArchive, VersionedTool

    path, scope = text_root(folder)
    archive = VersionArchive(path, scope)

    def prepare(name, arguments):
        text = proposed_text(arguments)
        try:
            path(name).lstat()
        except FileNotFoundError:
            return FileChange(text, archive, name)
        except OSError:
            raise SourceError("FILE_UNAVAILABLE") from None
        raise SourceError("FILE_EXISTS")

    return VersionedTool(
        "files.create",
        "Metin dosyası oluştur",
        Control(
            "APPROVAL",
            "FILE_CREATE",
            "Yeni dosya ve içeriği için onay gerekli.",
            75,
            "HIGH",
        ),
        text_name,
        lambda name, proposal: publish_text(path, name, proposal),
        f"create-v1:{scope}",
        hint="yeni-not.txt",
        prepare=prepare,
        archive=archive,
        classification="write",
        root_dir=str(Path(folder).resolve()),
    )


def text_updater(folder):
    from .versions import FileChange, VersionArchive, VersionedTool

    path, scope = text_root(folder)
    archive = VersionArchive(path, scope)

    def prepare(name, arguments):
        text = proposed_text(arguments)
        original = snapshot(path(name))
        if not original.version[-1] & stat.S_IWUSR:
            raise SourceError("FILE_DENIED")
        if original.text == text:
            raise SourceError("FILE_UNCHANGED")
        proposal = FileChange(text, archive, name, original)
        if len(proposal.payload) > TEXT_LIMIT:
            raise SourceError("FILE_INVALID")
        return proposal

    return VersionedTool(
        "files.update",
        "Metin dosyasını değiştir",
        Control(
            "APPROVAL",
            "FILE_UPDATE",
            "Mevcut metnin değiştirilmesi için onay gerekli.",
            75,
            "HIGH",
        ),
        text_name,
        lambda name, proposal: publish_text(path, name, proposal, update=True),
        f"replace-v1:{scope}",
        hint="notlar.txt",
        prepare=prepare,
        archive=archive,
        verify=lambda name, proposal: verify_previous(path(name), proposal),
        classification="write",
        root_dir=str(Path(folder).resolve()),
    )


# These recipes are part of the server installation. The client supplies no
# executable, command line, environment, stdin, or working directory.
COMMANDS = MappingProxyType(
    {
        "python.version": ("-I", "-S", "--version"),
        "python.platform": ("-I", "-S", "-c", "import sys; print(sys.platform)"),
    }
)


def command_tool():
    executable = Path(sys.executable).absolute()

    def run(name):
        if name not in COMMANDS:
            raise SourceError("PROCESS_DENIED")
        env = {"SystemRoot": os.environ["SystemRoot"]} if os.name == "nt" else {}
        try:
            process = run_process(
                [str(executable), *COMMANDS[name]],
                cwd=executable.parent,
                env=env,
                shell=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=4,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if len(process.stdout) > 1024:
                raise SourceError("PROCESS_FAILED")
            return {"text": process.stdout.decode("ascii").strip()}
        except (OSError, subprocess.SubprocessError, UnicodeError):
            raise SourceError("PROCESS_FAILED") from None

    return Tool(
        "process.run",
        "Tanımlı komutu çalıştır",
        Control(
            "APPROVAL",
            "PROCESS_REVIEW",
            "Komutu çalıştırmak için ikinci bir kişinin onayı gerekli.",
            75,
            "HIGH",
        ),
        COMMANDS.__contains__,
        run,
        json.dumps(["process-v1", str(executable), dict(COMMANDS)], sort_keys=True),
        options=tuple(COMMANDS),
        classification="exec",
    )


def local_tools(directory):
    from .quarantine import delete_tool

    fresh = not directory.exists()
    reader = text_reader(directory)
    if fresh:
        with (directory / "ornek.txt").open("x", encoding="utf-8") as sample:
            sample.write(
                "AgentGate deneme dosyası. Bu metni okumak için bir araç yetkisi verildi."
            )
    return (
        reader,
        text_creator(directory),
        text_updater(directory),
        delete_tool(directory),
        command_tool(),
    )
