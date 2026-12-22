import asyncio
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest

from api.config import ROOT, ConfigurationError, Settings
from api.services import sandbox
from api.services.sandbox import ScriptError, can_run_scripts, run_script

pytestmark = pytest.mark.anyio

linux_only = pytest.mark.skipif(sys.platform != "linux", reason="Only for Linux")

FORK = "import os\nos.fork()"
SYMPY = """
import random
import sympy
x = sympy.Symbol("x")
print(sympy.integrate(x ** random.randint(2, 9), x), random.random())
print({"a", "b", "c", "d"}, hash("a"))
"""


@pytest.fixture
def new_check() -> Iterator[None]:
    sandbox._examine_sandbox.cache_clear()
    yield
    sandbox._examine_sandbox.cache_clear()


@pytest.fixture
async def works() -> None:
    """GitHub sets CI. There, a sandbox that does not work is an error."""
    if (problem := await sandbox.sandbox_problem()) and not os.environ.get("CI"):
        pytest.skip(problem)
    assert problem is None


@pytest.fixture
def no_tool(new_check: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: None)


@pytest.fixture
def permitted(no_tool: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCRIPTS_WITHOUT_SANDBOX", "true")


def is_running(seed: int) -> bool:
    """The seed is an argument of each process of a run."""
    command = ["/bin/ps", "-Aww", "-o", "args"]
    return str(seed) in subprocess.run(command, capture_output=True, text=True).stdout  # noqa: S603


async def wait_until_running(seed: int) -> None:
    async with asyncio.timeout(5):
        while not is_running(seed):  # noqa: ASYNC110
            await asyncio.sleep(0.02)


async def test_equal_seeds_give_equal_output(works: None) -> None:
    first, second, other = await asyncio.gather(
        run_script(SYMPY, 1), run_script(SYMPY, 1), run_script(SYMPY, 2)
    )
    assert "x**" in first
    assert first == second != other


async def test_numpy_uses_the_seed(works: None) -> None:
    script = "import numpy\nprint(numpy.random.default_rng(SEED).random(5))"
    assert await run_script(script, 3) == await run_script(script, 3)


async def test_an_error_shows_the_line_of_the_script(works: None) -> None:
    with pytest.raises(ScriptError, match=r"1 / zero(.|\n)*ZeroDivisionError"):
        await run_script("zero = 0\nprint(1 / zero)", 1)
    with pytest.raises(ScriptError, match="exit code 3"):
        await run_script("raise SystemExit(3)", 1)


async def test_a_script_sees_no_files_of_the_user(works: None) -> None:
    with tempfile.NamedTemporaryFile("w", dir=ROOT / "backend") as secret:
        secret.write("secret")
        secret.flush()
        paths = [secret.name, str(ROOT / ".env"), str(ROOT / "backend/api")]
        paths += [str(Path.home() / ".ssh"), str(Path.home() / ".bashrc")]
        paths += ["/etc/passwd", "/proc/self/environ"]
        script = f"""
import os
for path in {paths!r}:
    try:
        print(os.listdir(path) if os.path.isdir(path) else open(path).read())
    except OSError:
        pass
"""
        assert await run_script(script, 1) == ""


async def test_a_script_sees_no_variables_of_the_backend(
    works: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "secret-key")
    names = await run_script("import os\nprint(*os.environ)", 1)
    assert set(names.split()) <= {*sandbox.ENVIRONMENT, "TMPDIR", "PWD", "LC_CTYPE"}


async def test_a_script_has_no_network(works: None) -> None:
    port = Settings().postgres_port
    for address in (("127.0.0.1", port), ("1.1.1.1", 443)):
        script = f"import socket\nsocket.create_connection({address!r}, 1)"
        with pytest.raises(ScriptError, match="PermissionError"):
            await run_script(script, 1)


async def test_a_script_writes_only_temporary_files(works: None) -> None:
    folders = ["/", "/usr", "/dev/shm", str(sandbox.PACKAGES), str(ROOT)]  # noqa: S108
    script = f"""
import os, tempfile
for folder in {folders!r}:
    try:
        open(os.path.join(folder, "skill-tree-test"), "w")
        print(folder)
    except OSError:
        pass
with tempfile.TemporaryFile("w+") as file:
    file.write("text")
    file.seek(0)
    print(file.read())
"""
    assert await run_script(script, 1) == "text\n"


@linux_only
async def test_temporary_files_have_a_limit(works: None) -> None:
    script = """
for number in range(40):
    with open(f"/tmp/{number}", "wb") as file:
        file.write(bytes(1000 * 1000))
"""
    with pytest.raises(ScriptError, match="No space left"):
        await run_script(script, 1)
    with pytest.raises(ScriptError, match="File too large"):
        await run_script("open('/tmp/a', 'wb').write(bytes(2 * 1024 ** 2))", 1)


async def test_a_script_cannot_start_a_process(works: None) -> None:
    with pytest.raises(ScriptError, match="BlockingIOError|PermissionError"):
        await run_script(FORK, 1)


@linux_only
async def test_a_script_cannot_remove_its_limits(works: None) -> None:
    script = """
import ctypes, resource
libc = ctypes.CDLL(None, use_errno=True)
IPC_PRIVATE, CLONE_NEWUSER = 0, 0x10000000
print(libc.shmget(IPC_PRIVATE, 4096, 0o600), libc.unshare(CLONE_NEWUSER))
try:
    resource.setrlimit(resource.RLIMIT_NPROC, (10, 10))
except ValueError:
    print("refused")
"""
    assert await run_script(script, 1) == "-1 -1\nrefused\n"


@linux_only
async def test_memory_has_a_limit(works: None) -> None:
    with pytest.raises(ScriptError, match="MemoryError"):
        await run_script("bytearray(2 * 1024 ** 3)", 1)


@pytest.mark.parametrize(
    "script", ["while True: pass", "import os, time\nos.close(1)\ntime.sleep(60)"]
)
async def test_time_has_a_limit(
    works: None, monkeypatch: pytest.MonkeyPatch, script: str
) -> None:
    monkeypatch.setattr(sandbox, "TIMEOUT", 1)
    seed = uuid4().int
    with pytest.raises(ScriptError, match="did not stop"):
        await run_script(script, seed)
    assert not is_running(seed)


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
async def test_output_has_a_limit(works: None, stream: str) -> None:
    seed = uuid4().int
    script = f"import sys\nwhile True: print('text', file=sys.{stream})"
    with pytest.raises(ScriptError, match="printed more than"):
        await run_script(script, seed)
    assert not is_running(seed)


async def test_a_script_cannot_stop_other_processes(works: None) -> None:
    other = await asyncio.create_subprocess_exec("/bin/sleep", "60")
    try:
        with pytest.raises(ScriptError, match="Error"):
            await run_script(f"import os\nos.kill({other.pid}, 9)", 1)
        assert other.returncode is None
    finally:
        other.kill()
        await other.wait()


async def test_a_cancel_stops_the_script(works: None) -> None:
    seed = uuid4().int
    task = asyncio.create_task(run_script("while True: pass", seed))
    await wait_until_running(seed)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not is_running(seed)


async def test_scripts_do_not_run_without_a_sandbox(no_tool: None) -> None:
    assert not await can_run_scripts()
    with pytest.raises(ConfigurationError, match="is not installed"):
        await run_script("print(1)", 1)


async def test_two_scripts_run_at_the_same_time(
    permitted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    active: list[int] = []
    most = 0

    async def run(script: str, seed: int, *_: object) -> str:
        nonlocal most
        active.append(seed)
        most = max(most, len(active))
        await asyncio.sleep(0.01)
        active.remove(seed)
        return ""

    monkeypatch.setattr(sandbox, "_run", run)
    await asyncio.gather(*(run_script("", seed) for seed in range(5)))
    assert most == sandbox.PARALLEL_SCRIPTS


async def test_the_variable_permits_scripts_without_a_sandbox(
    permitted: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "secret-key")
    assert await can_run_scripts()
    assert await run_script(SYMPY, 1) == await run_script(SYMPY, 1)
    script = "import os\nprint(os.environ.get('LLM_API_KEY'), os.getcwd())"
    key, folder = (await run_script(script, 1)).split()
    assert key == "None"
    assert not os.path.exists(folder)  # noqa: ASYNC240
    monkeypatch.setattr(sandbox, "TIMEOUT", 1)
    with pytest.raises(ScriptError, match="did not stop"):
        await run_script("while True: pass", 1)
    if os.getuid() != 0:
        with pytest.raises(ScriptError, match="BlockingIOError"):
            await run_script(FORK, 1)


def test_no_warning_if_the_sandbox_works(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sandbox, "_examine_sandbox", lambda: None)
    sandbox.main()
    assert capfd.readouterr() == ("", "")


def test_warning_if_the_tool_is_missing(
    no_tool: None, capsys: pytest.CaptureFixture[str]
) -> None:
    sandbox.main()
    warning = capsys.readouterr().err
    assert f"Install {sandbox.TOOLS[sys.platform][1]}" in warning
    assert "container or virtual machine" in warning
    assert "SCRIPTS_WITHOUT_SANDBOX=true" in warning


def test_warning_if_the_tool_does_not_work(
    new_check: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tool = tmp_path / sandbox.TOOLS[sys.platform][0]
    tool.write_text("#!/bin/sh\necho 'uid map: Permission denied' >&2\nexit 1\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    sandbox.main()
    assert "does not work: uid map: Permission denied" in capsys.readouterr().err


def test_warning_if_scripts_run_with_the_rights_of_the_user(
    permitted: None, capsys: pytest.CaptureFixture[str]
) -> None:
    sandbox.main()
    warning = capsys.readouterr().err
    assert "rights of your user" in warning
    assert "SCRIPTS_WITHOUT_SANDBOX=true" not in warning


def test_the_variable_is_off_by_default() -> None:
    assert not Settings.model_fields["scripts_without_sandbox"].default
    assert "SCRIPTS_WITHOUT_SANDBOX=false" in (ROOT / ".env.example").read_text()
