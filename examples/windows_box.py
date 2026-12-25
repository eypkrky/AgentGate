"""Run the decision worker in a per-launch Windows low-privilege AppContainer.

Only the trusted host uses this module. No machine configuration, permanent
profiles, loopback exemptions, or edits to the project's access controls.
"""

import ctypes as ct
import json
import os
import secrets
import shutil
import socket
import stat
import subprocess
import threading
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as w
from pathlib import Path
from tempfile import TemporaryDirectory

if os.name != "nt" or ct.sizeof(ct.c_void_p) != 8:
    raise ImportError("Windows AppContainer is only available on Windows.")

import msvcrt  # noqa: E402

P = ct.c_void_p
SIZE = ct.c_size_t
DWORD = w.DWORD
HANDLE = w.HANDLE
kernel = ct.WinDLL("kernel32", use_last_error=True)
security = ct.WinDLL("advapi32", use_last_error=True)
userenv = ct.WinDLL("userenv", use_last_error=True)


def api(dll, name, result, *args):
    func = getattr(dll, name)
    func.restype = result
    func.argtypes = args
    return func


def check(result):
    if not result:
        raise ct.WinError(ct.get_last_error())
    return result


class Startup(ct.Structure):
    _fields_ = [
        ("cb", DWORD),
        ("reserved", P),
        ("desktop", P),
        ("title", P),
        ("position_size_and_fill", DWORD * 7),
        ("flags", DWORD),
        ("show", w.WORD),
        ("reserved_size", w.WORD),
        ("reserved_data", P),
        ("stdin", HANDLE),
        ("stdout", HANDLE),
        ("stderr", HANDLE),
        ("attributes", P),
    ]


class Process(ct.Structure):
    _fields_ = [("process", HANDLE), ("thread", HANDLE), ("pid", DWORD), ("tid", DWORD)]


class Capabilities(ct.Structure):
    _fields_ = [("sid", P), ("caps", P), ("count", DWORD), ("reserved", DWORD)]


class SidAttributes(ct.Structure):
    _fields_ = [("sid", P), ("attributes", DWORD)]


class TokenGroups(ct.Structure):
    _fields_ = [("count", DWORD), ("first", SidAttributes)]


class BasicLimits(ct.Structure):
    _fields_ = [
        ("process_time", ct.c_int64),
        ("job_time", ct.c_int64),
        ("flags", DWORD),
        ("min_set", SIZE),
        ("max_set", SIZE),
        ("active", DWORD),
        ("affinity", SIZE),
        ("priority", DWORD),
        ("scheduling", DWORD),
    ]


class ExtendedLimits(ct.Structure):
    _fields_ = [
        ("basic", BasicLimits),
        ("io", ct.c_uint64 * 6),
        ("process_memory", SIZE),
        ("job_memory", SIZE),
        ("peak_process", SIZE),
        ("peak_job", SIZE),
    ]


derive_caps = api(
    ct.WinDLL("kernelbase", use_last_error=True),
    "DeriveCapabilitySidsFromName",
    w.BOOL,
    w.LPCWSTR,
    P,
    P,
    P,
    P,
)
new_profile = api(
    userenv,
    "CreateAppContainerProfile",
    ct.c_long,
    w.LPCWSTR,
    w.LPCWSTR,
    w.LPCWSTR,
    P,
    DWORD,
    P,
)
delete_profile = api(userenv, "DeleteAppContainerProfile", ct.c_long, w.LPCWSTR)
duplicate = api(security, "DuplicateToken", w.BOOL, HANDLE, DWORD, P)
to_descriptor = api(
    security,
    "ConvertStringSecurityDescriptorToSecurityDescriptorW",
    w.BOOL,
    w.LPCWSTR,
    DWORD,
    P,
    P,
)
access_check = api(security, "AccessCheck", w.BOOL, P, HANDLE, DWORD, P, P, P, P, P)
free_sid = api(security, "FreeSid", P, P)
sid_text = api(security, "ConvertSidToStringSidW", w.BOOL, P, P)
free_local = api(kernel, "LocalFree", P, P)
equal_sid = api(security, "EqualSid", w.BOOL, P, P)
open_token = api(security, "OpenProcessToken", w.BOOL, HANDLE, DWORD, P)
get_info = api(security, "GetTokenInformation", w.BOOL, HANDLE, DWORD, P, DWORD, P)
create_job = api(kernel, "CreateJobObjectW", HANDLE, P, P)
set_job = api(kernel, "SetInformationJobObject", w.BOOL, HANDLE, DWORD, P, DWORD)
get_mitigation = api(
    kernel, "GetProcessMitigationPolicy", w.BOOL, HANDLE, DWORD, P, SIZE
)
in_job = api(kernel, "IsProcessInJob", w.BOOL, HANDLE, HANDLE, P)
close = api(kernel, "CloseHandle", w.BOOL, HANDLE)
init_attrs = api(
    kernel, "InitializeProcThreadAttributeList", w.BOOL, P, DWORD, DWORD, P
)
delete_attrs = api(kernel, "DeleteProcThreadAttributeList", None, P)
set_attr = api(
    kernel, "UpdateProcThreadAttribute", w.BOOL, P, DWORD, SIZE, P, SIZE, P, P
)
create = api(
    kernel,
    "CreateProcessW",
    w.BOOL,
    w.LPCWSTR,
    w.LPWSTR,
    P,
    P,
    w.BOOL,
    DWORD,
    P,
    w.LPCWSTR,
    P,
    P,
)
resume = api(kernel, "ResumeThread", DWORD, HANDLE)
wait = api(kernel, "WaitForSingleObject", DWORD, HANDLE, DWORD)
exit_code = api(kernel, "GetExitCodeProcess", w.BOOL, HANDLE, P)
terminate = api(kernel, "TerminateJobObject", w.BOOL, HANDLE, w.UINT)

# PROC_THREAD_ATTRIBUTE_* from the Windows SDK.
HANDLES = 0x20002
SECURITY_CAPABILITIES = 0x20009
JOB_LIST = 0x2000D
CHILD_PROCESS_POLICY = 0x2000E
ALL_APPLICATION_PACKAGES_POLICY = 0x2000F
TOKEN_IS_APPCONTAINER = 29
TOKEN_CAPABILITIES = 30
TOKEN_APPCONTAINER_SID = 31
_launch_lock = threading.Lock()


def _cleanup_profile(name):
    status = delete_profile(name)
    if status:
        raise OSError(
            f"Geçici profil kaldırılamadı ({name}, {status & 0xFFFFFFFF:#x})."
        )


def _identity(stack):
    name = "AgentGate.Worker." + secrets.token_hex(16)
    sid = P()
    status = new_profile(
        name, "AgentGate Worker", "AgentGate temporary worker", None, 0, ct.byref(sid)
    )
    if status:
        raise OSError(
            f"Windows ajan profili oluşturulamadı ({status & 0xFFFFFFFF:#x})."
        )
    stack.callback(_cleanup_profile, name)
    stack.callback(free_sid, sid)
    label = w.LPWSTR()
    check(sid_text(sid, ct.byref(label)))
    stack.callback(free_local, label)
    return sid, label.value


def _can_read(token, label):
    # A synthetic DACL tested in memory. World satisfies the ordinary user
    # check; the second ACE must satisfy the restricted package check.
    descriptor = P()
    acl = f"O:SYG:SYD:(A;;0x1;;;WD)(A;;0x1;;;{label})"
    check(to_descriptor(acl, 1, ct.byref(descriptor), None))
    try:
        mapping = (DWORD * 4)(1, 2, 4, 7)
        privileges = ct.create_string_buffer(1024)
        n = DWORD(ct.sizeof(privileges))
        granted = DWORD()
        status = w.BOOL()
        check(
            access_check(
                descriptor,
                token,
                1,
                mapping,
                privileges,
                ct.byref(n),
                ct.byref(granted),
                ct.byref(status),
            )
        )
        return bool(status.value)
    finally:
        free_local(descriptor)


def _check_package_rights(token, sid):
    # Test actual authorization, including on builds where TokenIsLessPrivilegedAppContainer
    # cannot be queried. No API error or unknown outcome counts as a pass.
    with ExitStack() as stack:
        client = HANDLE()
        check(duplicate(token, 2, ct.byref(client)))
        stack.callback(close, client)
        label = w.LPWSTR()
        check(sid_text(sid, ct.byref(label)))
        stack.callback(free_local, label)
        if not _can_read(client, label.value) or _can_read(client, "S-1-15-2-1"):
            raise OSError("Paket erişim sınırı doğrulanamadı.")


def _registry_reader(stack):
    # Node initializes Winsock on startup. LPAC needs access to its registry
    # catalog even though no network capability is granted.
    group = ct.POINTER(P)()
    caps = ct.POINTER(P)()
    ng = DWORD()
    nc = DWORD()
    check(
        derive_caps(
            "registryRead", ct.byref(group), ct.byref(ng), ct.byref(caps), ct.byref(nc)
        )
    )
    for array, n in ((group, ng), (caps, nc)):
        stack.callback(free_local, array)
        for i in range(n.value):
            stack.callback(free_local, array[i])
    if nc.value != 1:
        raise OSError("Kayıt defteri okuma yetkisi doğrulanamadı.")
    return SidAttributes(caps[0], 4)  # SE_GROUP_ENABLED


def _job(stack):
    job = check(create_job(None, None))
    stack.callback(close, job)
    limits = ExtendedLimits()
    # KILL_ON_JOB_CLOSE | ACTIVE_PROCESS | PROCESS_MEMORY
    limits.basic.flags = 0x2000 | 0x8 | 0x100
    limits.basic.active = 1
    limits.process_memory = 256 * 1024 * 1024
    check(set_job(job, 9, ct.byref(limits), ct.sizeof(limits)))
    return job


def _verify(process, job, sid, reader):
    membership = w.BOOL()
    check(in_job(process, job, ct.byref(membership)))
    if not membership.value:
        raise OSError("Ajan işlem grubu doğrulanamadı.")
    flags = DWORD()
    check(
        get_mitigation(process, 13, ct.byref(flags), ct.sizeof(flags))
    )  # ProcessChildProcessPolicy
    if not flags.value & 1:
        raise OSError("Alt süreç yasağı doğrulanamadı.")
    token = HANDLE()
    check(open_token(process, 0xA, ct.byref(token)))  # TOKEN_QUERY | TOKEN_DUPLICATE
    try:

        def info(kind):
            data = ct.create_string_buffer(1024)
            size = DWORD()
            check(get_info(token, kind, data, ct.sizeof(data), ct.byref(size)))
            return data

        if not DWORD.from_buffer(info(TOKEN_IS_APPCONTAINER)).value:
            raise OSError("AppContainer etkin değil.")
        _check_package_rights(token, sid)
        capabilities = TokenGroups.from_buffer(info(TOKEN_CAPABILITIES))
        if capabilities.count != 1 or not equal_sid(capabilities.first.sid, reader.sid):
            raise OSError("Beklenmeyen Windows yetkisi.")
        identity = info(TOKEN_APPCONTAINER_SID)
        if not equal_sid(P.from_buffer(identity), sid):
            raise OSError("Ajan kimliği doğrulanamadı.")
    finally:
        close(token)


@contextmanager
def _attributes(values):
    size = SIZE()
    init_attrs(None, len(values), 0, ct.byref(size))
    if not size.value:
        raise ct.WinError(ct.get_last_error())
    attrs = ct.create_string_buffer(size.value)
    check(init_attrs(attrs, len(values), 0, ct.byref(size)))
    try:
        for key, val in values.items():
            check(set_attr(attrs, 0, key, ct.byref(val), ct.sizeof(val), None, None))
        yield ct.addressof(attrs)
    finally:
        delete_attrs(attrs)


def _launch(folder, command, sid, job, handles, reader):
    process = Process()
    start = Startup()
    start.cb = ct.sizeof(start)
    start.flags = 0x100  # STARTF_USESTDHANDLES
    start.stdin, start.stdout, start.stderr = handles
    values = {
        SECURITY_CAPABILITIES: Capabilities(sid, ct.addressof(reader), 1, 0),
        ALL_APPLICATION_PACKAGES_POLICY: DWORD(1),  # OPT_OUT
        CHILD_PROCESS_POLICY: DWORD(1),  # RESTRICTED
        JOB_LIST: HANDLE(job),
        HANDLES: (HANDLE * 3)(*handles),
    }
    environment = ct.create_unicode_buffer(
        "".join(
            f"{k}={os.environ[k]}\0"
            for k in ("LOCALAPPDATA", "SystemRoot", "TEMP", "TMP")
        )
    )
    cmd = ct.create_unicode_buffer(subprocess.list2cmdline(command))
    flags = 0x8 | 0x00080000 | 0x400 | 0x4  # detached, extended, Unicode, suspended
    with _attributes(values) as attrs, _launch_lock, ExitStack() as inherit:
        start.attributes = attrs
        for handle in handles:
            os.set_handle_inheritable(handle, True)
            inherit.callback(os.set_handle_inheritable, handle, False)
        check(
            create(
                command[0],
                cmd,
                None,
                None,
                True,
                flags,
                environment,
                str(folder),
                ct.byref(start),
                ct.byref(process),
            )
        )
    return process


def _pipe(reader, writer):
    r, wfd = os.pipe()
    return (
        reader.enter_context(os.fdopen(r, "rb", buffering=0)),
        writer.enter_context(os.fdopen(wfd, "wb", buffering=0)),
    )


def _write_all(stream, data):
    view = memoryview(data)
    while view:
        written = stream.write(view)
        if not written:
            raise OSError("Ajan girdisi tamamlanamadı.")
        view = view[written:]


def _run(folder, command, sid, data, timeout, max_output):
    with ExitStack() as stack:
        job = _job(stack)
        reader = _registry_reader(stack)
        with ExitStack() as child:
            stdin, send = _pipe(child, stack)
            receive, stdout = _pipe(stack, child)
            stderr = child.enter_context(open(os.devnull, "wb"))
            handles = [
                msvcrt.get_osfhandle(f.fileno()) for f in (stdin, stdout, stderr)
            ]
            proc = _launch(folder, command, sid, job, handles, reader)
            stack.callback(close, proc.process)
            stack.callback(close, proc.thread)
        errors = []

        def feed():
            try:
                with send:
                    if data:
                        _write_all(send, data)
            except OSError as exc:
                errors.append(exc)

        sender = threading.Thread(target=feed, daemon=True)
        try:
            _verify(proc.process, job, sid, reader)
            if resume(proc.thread) == 0xFFFFFFFF:
                raise ct.WinError(ct.get_last_error())
            sender.start()
            status = wait(proc.process, int(timeout * 1000))
            if status == 258:
                raise TimeoutError("Ajan zaman aşımına uğradı.")
            if status != 0:
                raise ct.WinError(ct.get_last_error())
        finally:
            if wait(proc.process, 0) != 0:
                terminate(job, 1)
                wait(proc.process, 3000)
            if sender.ident is not None:
                sender.join(timeout=3)
        code = DWORD()
        check(exit_code(proc.process, ct.byref(code)))
        if code.value:
            raise OSError(f"Ajan işlemi durdu ({code.value:#x}).")
        if sender.is_alive() or errors:
            raise OSError("Ajan girdi kanalı kapandı.")
        # The only possible writer has exited. Drain up to the protocol limit.
        result = b""
        while len(result) <= max_output:
            part = receive.read(max_output + 1 - len(result))
            if not part:
                break
            result += part
        if len(result) > max_output:
            raise OSError("Ajan çıktı sınırını aştı.")
        return result


@contextmanager
def private_runtime():
    with ExitStack() as stack:
        sid, label = _identity(stack)
        root = Path(stack.enter_context(TemporaryDirectory(prefix="ag-lpac-")))
        utility = Path(os.environ["SystemRoot"]) / "System32" / "icacls.exe"
        subprocess.run(
            [str(utility), str(root), "/grant", f"*{label}:(OI)(CI)(RX)"],
            check=True,
            capture_output=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        yield root, sid


# Copy only runtime files from the pinned dependencies. The workspace tree,
# credentials and the guest script itself are never mounted in the sandbox.
PACKAGES = (
    "quickjs-emscripten",
    "quickjs-emscripten-core",
    "@jitl/quickjs-ffi-types",
    "@jitl/quickjs-wasmfile-debug-asyncify",
    "@jitl/quickjs-wasmfile-debug-sync",
    "@jitl/quickjs-wasmfile-release-asyncify",
    "@jitl/quickjs-wasmfile-release-sync",
)


def validate_item(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (
        not kind(info.st_mode)
        or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise OSError("Çalıştırıcı yalnızca normal dosya ve dizinleri kabul eder.")
    if not directory and info.st_nlink != 1:
        raise OSError("Çalıştırıcı dosyası bağlantı olamaz.")


def _copy_runtime(source, folder):
    def copy(file):
        validate_item(file)
        target = folder / file.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)

    validate_item(source, True)
    copy(source / "worker.cjs")
    copy(source / "boundary.cjs")
    modules = source / "node_modules"
    validate_item(modules, True)
    validate_item(modules / "@jitl", True)
    for name in PACKAGES:
        package = modules / name
        validate_item(package, True)
        copy(package / "package.json")
        dist = package / "dist"
        validate_item(dist, True)
        for file in dist.iterdir():
            if file.suffix in (".js", ".cjs", ".json", ".mjs", ".wasm"):
                copy(file)


@contextmanager
def boundary_targets():
    with (
        TemporaryDirectory(prefix="ag-boundary-") as private,
        socket.socket() as listener,
    ):
        canary = Path(private) / "boundary.txt"
        canary.write_bytes(b"AgentGate boundary")
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        yield {"canary": str(canary), "port": listener.getsockname()[1]}


def node_command(node):
    node = Path(node).resolve(strict=True)
    if node.name.lower() != "node.exe":
        raise OSError("Node çalıştırıcısı doğrulanamadı.")
    # Avoid Node realpath scans of inaccessible ancestors. Only staged files
    # with no links and read-only access for this package are used.
    return [
        str(node),
        "--no-addons",
        "--preserve-symlinks",
        "--preserve-symlinks-main",
        "--max-old-space-size=64",
    ]


def run_worker(node, runtime, message):
    with private_runtime() as (folder, sid), boundary_targets() as proof:
        _copy_runtime(runtime, folder)
        payload = json.dumps({**message, "boundary": proof}).encode()
        command = [*node_command(node), str(folder / "worker.cjs")]
        return _run(folder, command, sid, payload, timeout=6, max_output=3)
