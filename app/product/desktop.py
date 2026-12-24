"""Narrow local tools. No client-provided host paths or system credentials."""

import os
import re
import stat
from pathlib import Path

from app.services.decisions import Control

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


def text_reader(folder):
    root = Path(folder).absolute()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    before = root.lstat()
    if linked(before) or not stat.S_ISDIR(before.st_mode):
        raise ValueError("Çalışma alanı gerçek bir klasör olmalı.")
    root = root.resolve(strict=True)

    def read(name):
        if not text_name(name):
            raise SourceError("FILE_DENIED")
        file = root / name
        try:
            current = root.lstat()
            if linked(current) or not os.path.samestat(before, current):
                raise SourceError("FILE_DENIED")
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
            if len(raw) > TEXT_LIMIT or b"\0" in raw:
                raise SourceError("FILE_INVALID")
            return {"text": raw.decode("utf-8-sig"), "bytes": len(raw)}
        except UnicodeError:
            raise SourceError("FILE_INVALID") from None
        except OSError:
            raise SourceError("FILE_UNAVAILABLE") from None

    return Tool(
        "files.read",
        "Metin dosyasını oku",
        Control(
            "MONITOR", "FILE_READ", "Atanmış dosyaya erişim izleniyor.", 35, "MEDIUM"
        ),
        text_name,
        read,
        f"utf8-v1:{root}:{before.st_dev}:{before.st_ino}",
        hint="notlar.txt",
    )


def local_tools(directory):
    fresh = not directory.exists()
    reader = text_reader(directory)
    if fresh:
        with (directory / "ornek.txt").open("x", encoding="utf-8") as sample:
            sample.write(
                "AgentGate deneme dosyası. Bu metni okumak için bir araç yetkisi verildi."
            )
    return (reader,)
