"""Extract headings, list items and paragraphs from an article page.

Listicle pages ("15 faceless YouTube niches") usually put the concrete items in
headings or list items, so keeping those gives the LLM the actual content
instead of navigation boilerplate.
"""

from __future__ import annotations

from html.parser import HTMLParser

_SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "aside"}
_BLOCK = {"h1", "h2", "h3", "h4", "li", "p"}


class _OutlineParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self._skip = 0
        self._stack: list[list[str]] = []
        self.blocks: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP:
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag in _BLOCK and not self._skip:
            self._stack.append([tag, ""])

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False
        if tag in _BLOCK and self._stack and self._stack[-1][0] == tag:
            kind, text = self._stack.pop()
            text = " ".join(text.split())
            if text:
                self.blocks.append((kind, text))

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
            return
        if self._skip:
            return
        for entry in self._stack:
            entry[1] += data


def extract_outline(
    html: str, *, limit: int = 1800, focus: list[str] | None = None, window: int = 2600
) -> tuple[str, str]:
    parser = _OutlineParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001
        return "", ""
    pieces: list[str] = []
    seen: set[str] = set()
    for kind, text in parser.blocks:
        if len(text) < 3 or text in seen:
            continue
        seen.add(text)
        if kind.startswith("h"):
            pieces.append(f"## {text}")
        elif kind == "li":
            if len(text) > 220:
                text = text[:220]
            pieces.append(f"- {text}")
        else:
            pieces.append(text[:300])
    outline = " ".join(pieces)
    title = " ".join(parser.title.split())
    if len(outline) <= limit or not focus:
        return title, outline[:limit]
    # Long pages: keep the start plus the section that best matches the query keywords,
    # e.g. a "Faceless YouTube Channel Ideas" list further down the page.
    lowered = outline.lower()
    best_pos, best_hits = -1, 0
    for pos in range(limit // 2, len(outline), 200):
        chunk = lowered[pos : pos + window]
        hits = sum(chunk.count(term) for term in focus)
        if hits > best_hits:
            best_pos, best_hits = pos, hits
    if best_pos < 0:
        return title, outline[:limit]
    head = outline[: max(200, limit - window)]
    return title, (head + " [...] " + outline[best_pos : best_pos + window])[: limit + 50]
