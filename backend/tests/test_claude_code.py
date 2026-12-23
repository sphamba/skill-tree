import asyncio
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from openai import OpenAIError
from pydantic import BaseModel

from api.config import ConfigurationError, get_settings
from api.services import claude_code, llm
from api.services.calls import InvalidAnswerError, call_limit
from api.services.claude_code import StoppedError, UsageLimitError

pytestmark = pytest.mark.anyio

PROGRAM = """\
#!{python}
import json, os, signal, sys, time
from pathlib import Path

folder = Path({folder!r})
number = len(list(folder.glob("call-*")))
call = dict(
    arguments=sys.argv[1:], input=sys.stdin.read(), environment=dict(os.environ),
    files=os.listdir(), pid=os.getpid()
)
outputs = json.loads((folder / "outputs").read_text())
output = outputs[min(number, len(outputs) - 1)]
sys.stderr.write("x" * 200_000)
if output["ignores_stop"]:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
(folder / "call.tmp").write_text(json.dumps(call))
(folder / "call.tmp").rename(folder / f"call-{{number}}")
for event in output["events"]:
    print(json.dumps(event), flush=True)
time.sleep(output["sleep"])
sys.exit(output["code"])
"""

MESSAGES: list[Any] = [
    {"role": "system", "content": "Rules"},
    {
        "role": "user",
        "content": [
            {"type": "text", "text": "Before"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}},
            {"type": "text", "text": "After"},
        ],
    },
]
CONTENT = [
    {"type": "text", "text": "Before"},
    {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"},
    },
    {"type": "text", "text": "After"},
]


class Answer(BaseModel):
    text: str


class FakeProgram:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        program = folder / "claude"
        program.write_text(PROGRAM.format(python=sys.executable, folder=str(folder)))
        program.chmod(0o755)

    def returns(
        self,
        *outputs: list[dict[str, Any]],
        code: int = 0,
        sleep: int = 0,
        ignores_stop: bool = False,
    ) -> None:
        options = {"code": code, "sleep": sleep, "ignores_stop": ignores_stop}
        values = [{"events": item, **options} for item in outputs]
        (self.folder / "outputs").write_text(json.dumps(values))

    @property
    def calls(self) -> list[dict[str, Any]]:
        files = sorted(self.folder.glob("call-*"))
        return [json.loads(file.read_text()) for file in files]


def result(**values: Any) -> dict[str, Any]:
    usage = {"input_tokens": 2, "cache_read_input_tokens": 30, "output_tokens": 4}
    return {"type": "result", "subtype": "success", "is_error": False} | {
        "usage": usage,
        **values,
    }


def failure(category: str, status: int | None = None) -> list[dict[str, Any]]:
    return [
        {"type": "assistant", "error": category},
        result(is_error=True, api_error_status=status, result="private text"),
    ]


def limit_event(status: str) -> dict[str, Any]:
    windows = {"five_hour": {"utilization": 0.25}}
    info = {"status": status, "resetsAt": 1_800_000_000, "unifiedWindows": windows}
    return {"type": "rate_limit_event", "rate_limit_info": info}


@pytest.fixture
def program(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeProgram:
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    monkeypatch.setenv("WRITER_PROVIDER", "claude-code")
    monkeypatch.setenv("WRITER_MODEL", "test-model")
    get_settings.cache_clear()
    return FakeProgram(tmp_path)


async def ask(accept: Callable[[Answer], str] = lambda answer: answer.text) -> str:
    return await llm.ask(MESSAGES, Answer, accept, role="writer")


def option(call: dict[str, Any], name: str) -> str:
    return call["arguments"][call["arguments"].index(name) + 1]


async def test_schema_image_and_long_line(
    program: FakeProgram,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("WRITER_EFFORT", "low")
    text = "é" * 1_000_000
    program.returns([limit_event("allowed"), result(structured_output={"text": text})])
    with caplog.at_level("INFO"):
        assert await ask() == text

    [call] = program.calls
    assert json.loads(call["input"]) == {
        "type": "user",
        "message": {"role": "user", "content": CONTENT},
    }
    assert option(call, "--system-prompt").startswith("Rules\n")
    assert json.loads(option(call, "--json-schema")) == Answer.model_json_schema()
    assert option(call, "--model") == "test-model"
    assert option(call, "--effort") == "low"
    assert option(call, "--tools") == option(call, "--setting-sources") == ""
    assert {"--strict-mcp-config", "--no-session-persistence"} < {*call["arguments"]}
    assert call["files"] == []
    assert "32 input (30 from the cache) and 4 output tokens" in caplog.text
    assert "five_hour 25%" in caplog.text


async def test_environment(
    program: FakeProgram, monkeypatch: pytest.MonkeyPatch
) -> None:
    removed = "ANTHROPIC_API_KEY ANTHROPIC_BASE_URL ANTHROPIC_AUTH_TOKEN CLAUDECODE"
    removed += " CLAUDE_CODE_USE_BEDROCK CLAUDE_EFFORT LLM_API_KEY POSTGRES_PASSWORD"
    kept = ["CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "HOME"]
    values = get_settings()
    for name in [*removed.split(), *kept]:
        monkeypatch.setenv(name, "value")
    monkeypatch.setattr(llm, "get_settings", lambda: values)
    program.returns([result(structured_output={"text": "A"})])
    await ask()
    environment = program.calls[0]["environment"]
    assert not {*removed.split()} & environment.keys()
    assert {environment[name] for name in kept} == {"value"}
    assert environment["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "32000"
    assert environment["CLAUDE_CODE_DISABLE_ATTACHMENTS"] == "1"


async def test_correction_is_in_the_same_message(program: FakeProgram) -> None:
    def accept(answer: Answer) -> str:
        if answer.text == "Bad":
            raise ValueError("Write Good.")
        return answer.text

    program.returns(
        [result(structured_output={"text": "Bad"})],
        [result(structured_output={"text": "Good"})],
    )
    assert await ask(accept) == "Good"
    content = json.loads(program.calls[1]["input"])["message"]["content"]
    assert content[:3] == CONTENT
    assert '{"text": "Bad"}' in content[3]["text"]
    assert "Write Good." in content[4]["text"]


@pytest.mark.parametrize(
    ("general", "own", "missing"),
    [
        ("openai", {"PROVIDER": "claude-code"}, "WRITER_MODEL"),
        ("claude-code", {"PROVIDER": "openai"}, "WRITER_ENDPOINT"),
        ("claude-code", {"PROVIDER": "openai", "ENDPOINT": "http://own"}, "WRITER_MOD"),
    ],
)
async def test_other_provider_does_not_inherit(
    program: FakeProgram,
    monkeypatch: pytest.MonkeyPatch,
    general: str,
    own: dict[str, str],
    missing: str,
) -> None:
    monkeypatch.setenv("WRITER_MODEL", "")
    values = {"PROVIDER": general, "ENDPOINT": "http://llm", "MODEL": "m"}
    for name, value in (values | {"EFFORT": "low"}).items():
        monkeypatch.setenv(f"LLM_{name}", value)
    for name, value in own.items():
        monkeypatch.setenv(f"WRITER_{name}", value)
    with pytest.raises(ConfigurationError, match=missing):
        await ask()
    assert program.calls == []


async def test_same_provider_inherits(
    program: FakeProgram, monkeypatch: pytest.MonkeyPatch
) -> None:
    program.returns([result(structured_output={"text": "A"})])
    monkeypatch.setenv("LLM_EFFORT", "none")
    await ask()
    assert "--effort" not in program.calls[0]["arguments"]

    get_settings.cache_clear()
    for name in ("WRITER_PROVIDER", "WRITER_MODEL"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("LLM_PROVIDER", "claude-code")
    monkeypatch.setenv("LLM_MODEL", "general-model")
    monkeypatch.setenv("LLM_EFFORT", "max")
    await ask()
    assert option(program.calls[1], "--model") == "general-model"
    assert option(program.calls[1], "--effort") == "max"


async def test_unknown_effort_is_refused(
    program: FakeProgram, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WRITER_EFFORT", "none")
    with pytest.raises(ConfigurationError, match=r'"none".*WRITER_EFFORT.*xhigh'):
        await ask()
    assert program.calls == []


@pytest.mark.parametrize(
    ("events", "error", "message", "calls"),
    [
        (
            [limit_event("rejected"), *failure("rate_limit", 429)],
            UsageLimitError,
            r"resets on 2027-01-1\d at \d\d:\d\d \S+\.",
            1,
        ),
        (failure("rate_limit", 429), OpenAIError, "status 429", 1),
        (failure("server_error", 529), OpenAIError, "server_error", 1),
        (failure("authentication_failed"), ConfigurationError, "log in", 1),
        (failure("model_not_found", 404), ConfigurationError, "test-model", 1),
        (failure("invalid_request", 400), InvalidAnswerError, "refused", 1),
        ([result(stop_reason="refusal")], InvalidAnswerError, "refused", 1),
        ([result(result="Text")], InvalidAnswerError, "no structured", 3),
        ([], StoppedError, "exit code 1", 3),
    ],
)
async def test_errors(
    program: FakeProgram,
    events: list[dict[str, Any]],
    error: type[Exception],
    message: str,
    calls: int,
) -> None:
    program.returns(events, code=1)
    with pytest.raises(error, match=message) as raised:
        await ask()
    assert "private" not in str(raised.value)
    assert len(program.calls) == calls


async def test_missing_program(
    program: FakeProgram, monkeypatch: pytest.MonkeyPatch
) -> None:
    (program.folder / "claude").unlink()
    monkeypatch.setenv("PATH", str(program.folder))
    with pytest.raises(ConfigurationError, match="Install Claude Code"):
        await ask()
    assert call_limit().free == get_settings().parallel_calls


@pytest.mark.parametrize("ignores_stop", [True, False])
@pytest.mark.parametrize("is_timeout", [True, False])
async def test_process_stops(
    program: FakeProgram,
    monkeypatch: pytest.MonkeyPatch,
    is_timeout: bool,
    ignores_stop: bool,
) -> None:
    monkeypatch.setattr(claude_code, "STOP_TIMEOUT", 0.2)
    if is_timeout:
        monkeypatch.setattr(llm, "PROCESS_TIMEOUT", 1)
    # The output is larger than the buffer of the pipe.
    events = [result(result="x" * 5_000_000)]
    program.returns(events, sleep=60, ignores_stop=ignores_stop)
    task = asyncio.create_task(ask())
    async with asyncio.timeout(10):
        while not program.calls:  # noqa: ASYNC110
            await asyncio.sleep(0.05)
        assert call_limit().free == get_settings().parallel_calls - 1
        if not is_timeout:
            task.cancel()
        with pytest.raises(OpenAIError if is_timeout else asyncio.CancelledError):
            await task
    with pytest.raises(ProcessLookupError):
        os.kill(program.calls[0]["pid"], 0)
    assert call_limit().free == get_settings().parallel_calls
