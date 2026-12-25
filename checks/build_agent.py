"""Build only the bundled C# example. The result is run via the Windows broker."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / ".local" / "external" / "FileAgent.exe"


def compiler():
    return (
        Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    )


def build(destination):
    if os.name != "nt" or not compiler().is_file():
        raise OSError("64 bit Windows için .NET Framework C# derleyicisi bulunamadı.")
    with tempfile.TemporaryDirectory(prefix="ag-native-build-") as temporary:
        binary = Path(temporary) / "FileAgent.exe"
        subprocess.run(
            [
                str(compiler()),
                "/nologo",
                "/noconfig",
                "/platform:x64",
                "/r:System.dll",
                "/r:System.Runtime.Serialization.dll",
                "/r:System.Xml.dll",
                "/out:" + str(binary),
                str(ROOT / "external" / "FileAgent.cs"),
            ],
            check=True,
            cwd=temporary,
            timeout=45,
        )
        destination.parent.mkdir(exist_ok=True, parents=True)
        with binary.open("rb") as source, destination.open("xb") as output:
            shutil.copyfileobj(source, output)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if (
            hasattr(stream, "reconfigure")
            and (stream.encoding or "").lower().replace("-", "") != "utf8"
        ):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        build(EXAMPLE)
    except FileExistsError:
        raise SystemExit("FileAgent.exe zaten var. Mevcut dosya korundu.") from None
    except (OSError, subprocess.SubprocessError):
        raise SystemExit(
            "Derleme başarısız. Windows .NET Framework derleyicisini kontrol edin."
        ) from None
    print("Örnek ajan hazır.", EXAMPLE)
