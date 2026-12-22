"""Run Python scripts that an LLM wrote. Treat each script as hostile. See ADR 0019."""

import asyncio
import json
import os
import platform
import shutil
import signal
import struct
import sys
import sysconfig
from collections.abc import Callable
from functools import cache, lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from api.config import ConfigurationError, get_settings

TIMEOUT = 60  # seconds
PARALLEL_SCRIPTS = 2
MAX_MEMORY = 1024**3
MAX_OUTPUT = 64 * 1024
MAX_FILE_SIZE = 1024**2
MAX_OPEN_FILES = 64
MAX_TEMPORARY_FILES = 16 * 1024**2
MAX_ERROR_LENGTH = 2000

PYTHON = Path(sys.executable).resolve()
PYTHON_FOLDER = Path(sys.base_prefix).resolve()
PACKAGES = Path(sysconfig.get_path("purelib")).resolve()

# These options and the variables below isolate Python as "-I" does. "-I" itself ignores
# PYTHONHASHSEED, and the order of a set must be the same in each run.
PYTHON_COMMAND = [str(PYTHON), "-S", "-s", "-P"]
ENVIRONMENT = {
    "PYTHONPATH": str(PACKAGES),
    "PYTHONHASHSEED": "0",
    "PYTHONUTF8": "1",
    "OPENBLAS_NUM_THREADS": "1",
}

# macOS refuses a limit for the address space. Zero processes means no new processes.
START = """
import linecache, random, resource, sys
seed, cpu, memory, file_size, files = map(int, sys.argv[1:])
limits = {"CPU": cpu, "FSIZE": file_size, "NOFILE": files, "NPROC": 0, "CORE": 0}
if sys.platform != "darwin":
    limits["AS"] = memory
script = sys.stdin.read()
for name, limit in limits.items():
    resource.setrlimit(getattr(resource, "RLIMIT_" + name), (limit, limit))
linecache.cache["script.py"] = (len(script), None, script.splitlines(True), "script.py")
random.seed(seed)
sys.argv = ["script.py"]
exec(compile(script, "script.py", "exec"), {"__name__": "__main__", "SEED": seed})
"""

IMPORT_PACKAGES = "import numpy, sympy"
CHECK_SCRIPT = f"{IMPORT_PACKAGES}; print(sympy.Integer(numpy.int64(SEED)))"

# Kernel functions that a script does not need, by processor: sockets, memory that the
# limits do not count, keys, functions with frequent security errors, and new processes
# (the process limit does not apply to root).
REFUSED_CALLS = {
    # socket, socketpair, shmget, semget, msgget, mq_open, add_key, request_key, keyctl,
    # ptrace, unshare, setns, bpf, perf_event_open, userfaultfd, io_uring_setup, clone3,
    # clone, fork, vfork
    "x86_64": (
        0xC000003E,
        (41, 53, 29, 64, 68, 240, 248, 249, 250, 101, 272, 308, 321, 298, 323, 425)
        + (435, 56, 57, 58),
    ),
    "aarch64": (
        0xC00000B7,
        (198, 199, 194, 190, 186, 180, 217, 218, 219, 117, 97, 268, 280, 241, 282, 425)
        + (435, 220),
    ),
}


class ScriptError(Exception):
    """The script failed. The message can go to the LLM that wrote the script."""


async def can_run_scripts() -> bool:
    return get_settings().scripts_without_sandbox or await sandbox_problem() is None


async def sandbox_problem() -> str | None:
    """Tell why the sandbox does not work, or None. The process examines this once."""
    return await asyncio.to_thread(_examine_sandbox)


@lru_cache
def script_limit() -> asyncio.Semaphore:
    return asyncio.Semaphore(PARALLEL_SCRIPTS)


async def run_script(script: str, seed: int, seconds: int | None = None) -> str:
    """Run a script with `SEED` and a seeded `random`, and return what it prints.

    The time starts when the script gets its place."""
    problem = await sandbox_problem()
    if problem is None:
        sandbox = TOOLS[sys.platform][2]
    elif get_settings().scripts_without_sandbox:
        sandbox = _no_sandbox
    else:
        raise ConfigurationError(f"Scripts cannot run. {problem}")
    async with script_limit():
        return await _run(script, seed, sandbox, seconds or TIMEOUT)


@cache
def _examine_sandbox() -> str | None:
    if sys.platform not in TOOLS:
        return "The app has no sandbox for this operating system."
    program, package, sandbox = TOOLS[sys.platform]
    if shutil.which(program) is None:
        return f"{program} is not installed. Install {package}."
    try:
        asyncio.run(_check(sandbox))
    except (ScriptError, OSError) as error:
        return f"{program} is installed, but it does not work: {error}"
    return None


async def _check(sandbox: Sandbox) -> None:
    # The sandbox cannot write the bytecode of the packages. Without it, each script
    # needs some seconds more.
    process = await asyncio.create_subprocess_exec(
        *PYTHON_COMMAND, "-c", IMPORT_PACKAGES, env=ENVIRONMENT
    )
    await process.wait()
    await _run(CHECK_SCRIPT, 1, sandbox, TIMEOUT)


async def _run(script: str, seed: int, sandbox: Sandbox, seconds: int) -> str:
    limits = (seed, seconds + 1, MAX_MEMORY, MAX_FILE_SIZE, MAX_OPEN_FILES)
    python = [*PYTHON_COMMAND, "-B", "-c", START, *map(str, limits)]
    calls, write_end = os.pipe()
    try:
        os.write(write_end, _call_filter())
        os.close(write_end)
        with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            process = await asyncio.create_subprocess_exec(
                *sandbox(Path(folder), calls),
                *python,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=ENVIRONMENT | {"TMPDIR": folder},
                cwd=folder,
                pass_fds=[calls],
                start_new_session=True,
            )
            return await read_output(process, script, seconds)
    finally:
        os.close(calls)


async def read_output(
    process: asyncio.subprocess.Process, text: str, seconds: int
) -> str:
    """Send the text to the process and return its output. Then stop the process."""
    assert process.stdin and process.stdout and process.stderr  # noqa: S101
    try:
        process.stdin.write(text.encode(errors="replace"))
        process.stdin.close()
        async with asyncio.timeout(seconds):
            output, errors, code = await asyncio.gather(
                _read(process.stdout), _read(process.stderr), process.wait()
            )
    except TimeoutError:
        raise ScriptError(f"The script did not stop after {seconds} seconds.") from None
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await process.wait()
    if code != 0:
        message = errors.strip().replace(str(Path.home()), "~")[-MAX_ERROR_LENGTH:]
        raise ScriptError(message or f"The script stopped with the exit code {code}.")
    return output


async def _read(stream: asyncio.StreamReader) -> str:
    data = bytearray()
    while chunk := await stream.read(MAX_OUTPUT):
        data += chunk
        if len(data) > MAX_OUTPUT:
            raise ScriptError(f"The script printed more than {MAX_OUTPUT} bytes.")
    return data.decode(errors="replace")


def _call_filter() -> bytes:
    """A seccomp program: a list of (code, jump if true, jump if false, value)."""
    if platform.machine() not in REFUSED_CALLS:
        return b""
    architecture, calls = REFUSED_CALLS[platform.machine()]
    load, equal, greater_or_equal, result = 0x20, 0x15, 0x35, 0x06
    stop, refuse, permit = 0x80000000, 0x00050001, 0x7FFF0000
    program = [
        (load, 0, 0, 4),
        (equal, 1, 0, architecture),
        (result, 0, 0, stop),
        (load, 0, 0, 0),
        # The second set of call numbers of x86_64 (x32)
        (greater_or_equal, 0, 1, 0x40000000),
        (result, 0, 0, stop),
    ]
    for call in calls:
        program += [(equal, 0, 1, call), (result, 0, 0, refuse)]
    program.append((result, 0, 0, permit))
    return b"".join(struct.pack("=HBBI", *line) for line in program)


def _path(program: str) -> str:
    """Find the program here, because the environment of the script has no PATH."""
    return shutil.which(program) or program


def _no_sandbox(folder: Path, calls: int) -> list[str]:
    return []


def _bubblewrap(folder: Path, calls: int) -> list[str]:
    if platform.machine() not in REFUSED_CALLS:
        raise ScriptError(f"The processor {platform.machine()} is not supported.")
    command = [_path("bwrap"), "--unshare-all", "--unshare-user"]
    command += ["--disable-userns", "--die-with-parent", "--new-session"]
    command += ["--cap-drop", "ALL"]
    command += ["--hostname", "sandbox", "--seccomp", str(calls)]
    command += ["--size", str(MAX_TEMPORARY_FILES), "--tmpfs", "/tmp"]  # noqa: S108
    for library in (Path("/lib"), Path("/lib64")):
        if library.is_symlink():
            command += ["--symlink", str(library.readlink()), str(library)]
        else:
            command += ["--ro-bind-try", str(library), str(library)]
    for source in (Path("/usr"), PYTHON_FOLDER, PACKAGES):
        command += ["--ro-bind", str(source), str(source)]
    command += ["--remount-ro", "/", "--chdir", "/tmp"]  # noqa: S108
    return [*command, "--setenv", "TMPDIR", "/tmp", "--"]  # noqa: S108


def _sandbox_exec(folder: Path, calls: int) -> list[str]:
    def paths(kind: str, *names: str | Path) -> str:
        quoted = (json.dumps(str(name), ensure_ascii=False) for name in names)
        return " ".join(f"({kind} {name})" for name in quoted)

    folder = folder.resolve()
    python = paths("subpath", PYTHON_FOLDER, PACKAGES)
    parents = {*PYTHON_FOLDER.parents, *PACKAGES.parents, *folder.parents}
    libraries = paths(
        "subpath",
        "/usr/lib",
        "/System/Library/Frameworks",
        "/System/Library/PrivateFrameworks",
        "/System/Library/SubFrameworks",
        "/System/Cryptexes/OS",
        "/System/Volumes/Preboot/Cryptexes/OS",
    )
    devices = paths("literal", "/dev/null", "/dev/random", "/dev/urandom")
    version = "/System/Library/CoreServices/SystemVersion.plist"
    profile = f"""
(version 1)
(deny default)
(allow process-exec {paths("subpath", PYTHON_FOLDER)})
(allow sysctl-read)
(allow mach-lookup (global-name "com.apple.system.opendirectoryd.libinfo"))
(allow file-read-metadata {paths("literal", "/etc", "/tmp", "/var", *sorted(parents))})
(allow file-read* {paths("literal", "/", version)} {devices} {libraries} {python})
(allow file-map-executable {libraries} {python})
(allow file-read* file-write* {paths("subpath", folder)})
"""  # noqa: S108
    return [_path("sandbox-exec"), "-p", profile]


type Sandbox = Callable[[Path, int], list[str]]

# Program, package that contains it, and the function that makes the command
TOOLS: dict[str, tuple[str, str, Sandbox]] = {
    "linux": ("bwrap", "bubblewrap", _bubblewrap),
    "darwin": ("sandbox-exec", "sandbox-exec", _sandbox_exec),
}


def main() -> None:
    problem = _examine_sandbox()
    if problem is None:
        return
    lines = [f"WARNING: Exercise scripts cannot run in a sandbox. {problem}"]
    if get_settings().scripts_without_sandbox:
        lines += [
            "SCRIPTS_WITHOUT_SANDBOX is on. Thus, scripts from an LLM run with the "
            "rights of your user.",
            "Do this only if the app runs in your own container or virtual machine.",
        ]
    else:
        lines += [
            "The app works, but it does not run these scripts.",
            "If the app runs in your own container or virtual machine, you can permit "
            "them: set SCRIPTS_WITHOUT_SANDBOX=true in .env.",
        ]
    print("\n".join(lines), file=sys.stderr)


if __name__ == "__main__":
    main()
