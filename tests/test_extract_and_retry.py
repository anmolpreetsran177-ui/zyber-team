from aico.retry import RetryError, retry_call
from aico.tools.extract import extract_text
from aico.tools.search import _LiteParser, _unwrap


def test_extract_text_skips_script() -> None:
    html = "<html><head><title>Hello</title><script>secret()</script></head><body><p>Visible text</p></body></html>"
    title, text = extract_text(html)
    assert title == "Hello"
    assert "Visible text" in text
    assert "secret" not in text


def test_lite_parser_reads_result_link() -> None:
    html = """
    <a rel="nofollow" href="https://example.com/niches" class='result-link'>Faceless niches</a>
    <td class='result-snippet'>A short snippet about niches.</td>
    """
    parser = _LiteParser()
    parser.feed(html)
    assert parser.results[0]["url"] == "https://example.com/niches"
    assert "snippet" in parser.results[0]["snippet"]


def test_unwrap_duckduckgo_redirect() -> None:
    href = "https://duckduckgo.com/l/?uddg=https%3A%2F%2Fen.wikipedia.org%2Fwiki%2FYouTube"
    assert _unwrap(href) == "https://en.wikipedia.org/wiki/YouTube"


def test_retry_eventually_succeeds() -> None:
    state = {"n": 0}

    def flaky() -> str:
        state["n"] += 1
        if state["n"] < 2:
            raise RuntimeError("nope")
        return "ok"

    assert retry_call(flaky, attempts=3, base_delay=0.01, what="flaky") == "ok"


def test_retry_does_not_repeat_client_errors() -> None:
    state = {"n": 0}

    class FakeResponse:
        status_code = 403

    class FakeHTTPError(RuntimeError):
        response = FakeResponse()

    def forbidden() -> None:
        state["n"] += 1
        raise FakeHTTPError("no")

    try:
        retry_call(forbidden, attempts=3, base_delay=0.01, what="forbidden")
        assert False
    except RetryError:
        pass
    assert state["n"] == 1


def test_retry_raises_after_attempts() -> None:
    def always() -> None:
        raise RuntimeError("still nope")

    try:
        retry_call(always, attempts=2, base_delay=0.01, what="always")
        assert False
    except RetryError:
        pass
