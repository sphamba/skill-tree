import json
from collections.abc import AsyncIterator, Callable
from typing import Any, get_args

import httpx2
import pytest
from openai import APIConnectionError, RateLimitError
from pydantic import BaseModel

from api.config import ConfigurationError
from api.services import llm
from api.services.embeddings import EMBEDDING_DIMENSIONS, embed
from api.services.llm import InvalidAnswerError, Role, complete
from api.services.reranker import rerank

pytestmark = pytest.mark.anyio

type MockOpenAI = Callable[[object], list[httpx2.Request]]


def mock_network(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx2.Request], httpx2.Response],
) -> None:
    async def handle(_: object, request: httpx2.Request) -> httpx2.Response:
        await request.aread()
        return handler(request)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle)


@pytest.fixture
def mock_openai(monkeypatch: pytest.MonkeyPatch) -> MockOpenAI:
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-be-used")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://must-not-be-used")

    def mock(body: object) -> list[httpx2.Request]:
        requests: list[httpx2.Request] = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            requests.append(request)
            if isinstance(body, bytes):
                return httpx2.Response(200, content=body)
            return httpx2.Response(200, json=body)

        mock_network(monkeypatch, handler)
        return requests

    return mock


def completion(*parts: str, finish_reason: str | None = "stop") -> bytes:
    """A stream that sends the text in parts."""
    choices: list[dict[str, object]] = [
        {"index": 0, "finish_reason": None, "delta": {"content": part}}
        for part in parts
    ]
    choices.append({"index": 0, "finish_reason": finish_reason, "delta": {}})
    chunks = [json.dumps({"choices": [choice]}) for choice in choices]
    return "".join(f"data: {chunk}\n\n" for chunk in [*chunks, "[DONE]"]).encode()


@pytest.mark.parametrize("effort", ["", "high"])
async def test_complete(
    monkeypatch: pytest.MonkeyPatch, mock_openai: MockOpenAI, effort: str
) -> None:
    monkeypatch.setenv("LLM_ENDPOINT", "http://llm.test/v1")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_EFFORT", effort)
    requests = mock_openai(completion("Hel", "lo"))

    messages: list[Any] = [{"role": "user", "content": "Hi"}]
    assert await complete(messages, role="reader") == "Hello"

    assert str(requests[0].url) == "http://llm.test/v1/chat/completions"
    assert requests[0].headers["Authorization"] == "Bearer not-set"
    body = json.loads(requests[0].content)
    assert body["model"] == "test-model"
    assert body.get("reasoning_effort", "") == effort


@pytest.mark.parametrize("finish_reason", ["length", None])
async def test_incomplete_answer_is_refused(
    monkeypatch: pytest.MonkeyPatch, mock_openai: MockOpenAI, finish_reason: str | None
) -> None:
    monkeypatch.setenv("LLM_ENDPOINT", "http://llm.test/v1")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    mock_openai(completion("Hel", finish_reason=finish_reason))
    with pytest.raises(InvalidAnswerError):
        await complete([{"role": "user", "content": "Hi"}], role="reader")


GENERAL = {
    "ENDPOINT": "http://llm.test/v1",
    "API_KEY": "general",
    "MODEL": "general-model",
    "EFFORT": "none",
}
OWN = {
    "ENDPOINT": "http://own.test/v1",
    "API_KEY": "own",
    "MODEL": "own-model",
    "EFFORT": "low",
}


@pytest.mark.parametrize("role", get_args(Role.__value__))
@pytest.mark.parametrize(
    ("names", "key"),
    [
        ([], "general"),
        (["MODEL"], "general"),
        (["EFFORT"], "general"),
        (["API_KEY"], "own"),
        (["ENDPOINT"], "not-set"),
        (["ENDPOINT", "API_KEY"], "own"),
        (list(OWN), "own"),
    ],
)
async def test_role_settings(
    monkeypatch: pytest.MonkeyPatch,
    mock_openai: MockOpenAI,
    role: Role,
    names: list[str],
    key: str,
) -> None:
    own = {name: OWN[name] for name in names}
    for name, value in GENERAL.items():
        monkeypatch.setenv(f"LLM_{name}", value)
    for name, value in own.items():
        monkeypatch.setenv(f"{role.upper()}_{name}", value)
    requests = mock_openai(completion("Hello"))

    await complete([{"role": "user", "content": "Hi"}], role=role)

    expected = GENERAL | own
    body = json.loads(requests[0].content)
    assert str(requests[0].url) == f"{expected['ENDPOINT']}/chat/completions"
    assert requests[0].headers["Authorization"] == f"Bearer {key}"
    assert body["model"] == expected["MODEL"]
    assert body["reasoning_effort"] == expected["EFFORT"]


def set_embedding_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_ENDPOINT", "http://embedding.test/v1")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-model")
    monkeypatch.setenv("EMBEDDING_API_KEY", "secret")


async def test_embed_keeps_input_order(
    monkeypatch: pytest.MonkeyPatch, mock_openai: MockOpenAI
) -> None:
    set_embedding_variables(monkeypatch)
    first, second = [1.0] * EMBEDDING_DIMENSIONS, [2.0] * EMBEDDING_DIMENSIONS
    requests = mock_openai(
        {"data": [{"index": 1, "embedding": second}, {"index": 0, "embedding": first}]}
    )

    assert await embed(["first", "second"]) == [first, second]

    assert str(requests[0].url) == "http://embedding.test/v1/embeddings"
    assert requests[0].headers["Authorization"] == "Bearer secret"


async def test_embed_rejects_wrong_dimensions(
    monkeypatch: pytest.MonkeyPatch, mock_openai: MockOpenAI
) -> None:
    set_embedding_variables(monkeypatch)
    mock_openai({"data": [{"index": 0, "embedding": [1.0, 2.0]}]})
    with pytest.raises(ValueError, match="returned 2 dimensions"):
        await embed(["text"])


def mock_reranker(
    monkeypatch: pytest.MonkeyPatch, response: httpx2.Response
) -> list[httpx2.Request]:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return response

    monkeypatch.setenv("RERANKER_ENDPOINT", "http://reranker.test/v1/rerank")
    monkeypatch.setenv("RERANKER_MODEL", "test-model")
    mock_network(monkeypatch, handler)
    return requests


@pytest.mark.parametrize("key", ["", "secret"])
async def test_rerank(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    monkeypatch.setenv("RERANKER_API_KEY", key)
    results = [{"index": 1, "relevance_score": 0.9}]
    requests = mock_reranker(
        monkeypatch, httpx2.Response(200, json={"results": results})
    )

    ranked = await rerank("query", ["a", "b"], top_n=1)

    assert [result.model_dump() for result in ranked] == results
    assert str(requests[0].url) == "http://reranker.test/v1/rerank"
    authorization = f"Bearer {key}" if key else None
    assert requests[0].headers.get("Authorization") == authorization
    assert json.loads(requests[0].content) == {
        "model": "test-model",
        "query": "query",
        "documents": ["a", "b"],
        "top_n": 1,
    }


async def test_rerank_raises_on_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_reranker(monkeypatch, httpx2.Response(500))
    with pytest.raises(httpx2.HTTPStatusError):
        await rerank("query", ["a"], top_n=1)


@pytest.mark.parametrize(("role", "calls"), [("reader", 5), ("scorer", 3)])
async def test_busy_llm_service(
    monkeypatch: pytest.MonkeyPatch, role: llm.Role, calls: int
) -> None:
    monkeypatch.setenv("LLM_ENDPOINT", "http://llm.test/v1")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr(llm, "MAX_RETRIES", 1)
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if len(requests) < 5:
            return httpx2.Response(429, headers={"retry-after-ms": "1"})
        return httpx2.Response(200, content=completion("Hello"))

    mock_network(monkeypatch, handler)
    if role == "scorer":
        with pytest.raises(RateLimitError):
            await complete([{"role": "user", "content": "Hi"}], role=role)
    else:
        text = await complete([{"role": "user", "content": "Hi"}], role=role)
        assert text == "Hello"
    assert len(requests) == calls


@pytest.mark.parametrize(
    ("role", "refused", "temperatures"),
    [("reader", False, [None]), ("scorer", False, [0]), ("scorer", True, [0, None])],
)
async def test_temperature(
    monkeypatch: pytest.MonkeyPatch,
    role: llm.Role,
    refused: bool,
    temperatures: list[int | None],
) -> None:
    monkeypatch.setenv("LLM_ENDPOINT", "http://llm.test/v1")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    received = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        received.append(body.get("temperature"))
        if refused and "temperature" in body:
            message = "Unsupported value: 'temperature' does not support 0."
            return httpx2.Response(400, json={"error": {"message": message}})
        return httpx2.Response(200, content=completion("Hello"))

    mock_network(monkeypatch, handler)
    assert await complete([{"role": "user", "content": "Hi"}], role=role) == "Hello"
    assert received == temperatures


@pytest.mark.parametrize("refused", [False, True])
async def test_output_limit(monkeypatch: pytest.MonkeyPatch, refused: bool) -> None:
    monkeypatch.setenv("LLM_ENDPOINT", "http://llm.test/v1")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    received = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        received.append(json.loads(request.content).get("max_completion_tokens"))
        if refused and received[-1]:
            message = "max_completion_tokens=32000 cannot be greater than 16384."
            return httpx2.Response(400, json={"error": {"message": message}})
        return httpx2.Response(200, content=completion("Hello"))

    mock_network(monkeypatch, handler)
    assert await complete([{"role": "user", "content": "Hi"}], role="writer") == "Hello"
    assert received == ([32_000, None] if refused else [32_000])


class CutStream(httpx2.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield completion("Hel").partition(b"\n\n")[0] + b"\n\n"
        raise httpx2.ReadError("The connection stopped.")


@pytest.mark.parametrize(
    "cut",
    [
        CutStream(),
        b"data: {oops\n\n",
        b"data: 1\n\n",
        completion("Hel", finish_reason="length"),
    ],
)
@pytest.mark.parametrize(
    ("role", "failures", "calls"),
    [("reader", 2, 3), ("reader", 3, 3), ("scorer", 1, 1)],
)
async def test_stream_that_stops(
    monkeypatch: pytest.MonkeyPatch,
    role: llm.Role,
    cut: bytes | CutStream,
    failures: int,
    calls: int,
) -> None:
    monkeypatch.setenv("LLM_ENDPOINT", "http://llm.test/v1")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if len(requests) > failures:
            return httpx2.Response(200, content=completion("Hello"))
        if isinstance(cut, bytes):
            return httpx2.Response(200, content=cut)
        return httpx2.Response(200, stream=cut)

    mock_network(monkeypatch, handler)
    messages: list[Any] = [{"role": "user", "content": "Hi"}]
    if failures < calls:
        assert await complete(messages, role=role) == "Hello"
    else:
        error = InvalidAnswerError if isinstance(cut, bytes) else APIConnectionError
        with pytest.raises(error):
            await complete(messages, role=role)
    assert len(requests) == calls


class TextAnswer(BaseModel):
    texts: list[str]


@pytest.mark.parametrize(
    ("text", "valid"),
    [
        ("First.\n\nnu and\ne.g. this\r\n- item $x$ and $\\nu$", True),
        ("It costs $5.\n\nIt has\ne and $x$", True),
        ("It costs $5 now.\ne.g. $6", True),
        ("$$\n\\begin{aligned}\na &= 1 \\\\\nu &= 2\n\\end{aligned}\n$$", True),
        ("$$\ne = mc^2\n$$", True),
        ("$\frac{1}{2}$", False),
        ("$\theta$", False),
        ("$\beta$", False),
        ("$\rho$", False),
        ("$\nabla f$", False),
        ("$a \neq b$", False),
        ("$a \ne b$", False),
        ("$$\nabla f = 0\n$$", False),
        ("a\0b", False),
    ],
)
async def test_damaged_latex_is_corrected(
    monkeypatch: pytest.MonkeyPatch, text: str, valid: bool
) -> None:
    answers = [json.dumps({"texts": ["", item]}) for item in (text, "Corrected")]
    prompts = []

    async def fake(messages: list[Any], **_: object) -> str:
        prompts.append(str(messages[-1:]))
        return answers.pop(0)

    monkeypatch.setattr(llm, "complete", fake)
    result = await llm.ask([], TextAnswer, lambda answer: answer.texts, role="writer")
    assert result == ["", text if valid else "Corrected"]
    if not valid:
        assert "write each backslash of LaTeX two times" in prompts[1]


@pytest.mark.parametrize(
    "latex",
    [
        r"A_\\mu \\to A_\\mu + \\partial_\\mu \\alpha",
        r"\alpha + \\beta",
        r"\\begin{pmatrix} a \\\\ b \\end{pmatrix}",
        r"\begin{aligned} \\frac{a}{b} &= c \end{aligned}",
        r"\begin{pmatrix} a \\ b \\end{pmatrix}",
    ],
)
async def test_doubled_backslash_is_corrected(
    monkeypatch: pytest.MonkeyPatch, latex: str
) -> None:
    with pytest.raises(ValueError, match="two backslashes before the command"):
        llm.check_formula(latex)
    answers = [
        json.dumps({"texts": [text]})
        for text in (f"${latex}$", f"$${latex}$$", "Corrected")
    ]
    prompts = []

    async def fake(messages: list[Any], **_: object) -> str:
        prompts.append(messages[-1:])
        return answers.pop(0)

    monkeypatch.setattr(llm, "complete", fake)
    result = await llm.ask([], TextAnswer, lambda answer: answer.texts, role="writer")
    assert result == ["Corrected"]
    for [message] in prompts[1:]:
        assert "It must have one" in message["content"]


@pytest.mark.parametrize(
    "latex",
    [
        r"\begin{pmatrix} a \\ b \end{pmatrix}",
        r"\begin{pmatrix}a\\b\\ab_{1}\\xyz\end{pmatrix}",
        r"\begin{array}{c} a \\\hline b \\\alpha \\[4pt] c \\\end{array}",
        r"\begin{cases}\frac{a}{b}\\\frac{c}{d}\end{cases}",
        r"\sum_{\substack{i<n\\jk<m}} a",
        r"a = 1 \\ bc = 2",
        r"a = 1\\b = 2",
    ],
)
async def test_line_break_is_not_a_doubled_backslash(latex: str) -> None:
    llm.check_formula(latex)
    llm.check_texts([f"${latex}$", f"$${latex}$$"])


@pytest.mark.parametrize("text", [r"$2 \notin $\{3\}$$", "$ x$", "Both $x $ and $y$"])
async def test_formula_that_does_not_show_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="starts or ends with a space"):
        llm.check_texts(text)


@pytest.mark.parametrize("text", ["The $5 fee and $x$", "From $5 to $10 and $x$ is"])
async def test_money_is_not_a_formula(text: str) -> None:
    llm.check_texts(text)


async def test_services_without_configuration() -> None:
    with pytest.raises(ConfigurationError, match="LLM_ENDPOINT"):
        await complete([{"role": "user", "content": "Hi"}], role="reader")
    with pytest.raises(ConfigurationError, match="EMBEDDING_ENDPOINT"):
        await embed(["text"])
    with pytest.raises(ConfigurationError, match="RERANKER_ENDPOINT"):
        await rerank("query", ["a"], top_n=1)
