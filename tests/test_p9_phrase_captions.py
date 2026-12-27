"""P9: captions break at phrase boundaries and never end on function or number words."""
from aico.video.captions import _phrase_chunks, _merge_list_items, _bad_end
from aico.video.models import WordTiming


def _chunks(text: str) -> list[str]:
    ws = [WordTiming(w, i * 0.3, i * 0.3 + 0.3) for i, w in enumerate(text.split())]
    chunks = _phrase_chunks(ws, max_chunk_chars=18)
    chunks = _merge_list_items(chunks, [], max_chunk_chars=18)
    return [" ".join(w.word for w in c) for c in chunks]


def test_finance_fragments_removed():
    out = _chunks(
        "Imagine you invest one hundred dollars at ten percent a year. "
        "After one year you have one hundred ten dollars. "
        "In the second year, you earn ten percent on one hundred ten, not just on the original hundred."
    )
    for bad in ("dollars at ten", "you have one", "not just", "one hundred"):
        assert bad not in [c.lower().rstrip(".") for c in out], out
    assert "one hundred dollars" in " | ".join(out).lower()


def test_crime_and_history_fragments_removed():
    out = _chunks(
        "Frank Morris and brothers John and Clarence Anglin dug through the walls of their cells with sharpened spoons. "
        "But Captain Benjamin Briggs, his wife, his daughter, and the crew had vanished."
    )
    low = [c.lower().rstrip(".") for c in out]
    assert "with sharpened" not in low, out
    assert "but captain" not in low, out
    assert "his wife," not in low, out
    assert any("sharpened spoons" in c for c in low)


def test_chunks_do_not_end_on_function_or_number_words():
    text = (
        "Compound interest means earning interest on your interest. Imagine you invest one hundred dollars "
        "at ten percent a year. After one year you have one hundred ten dollars."
    )
    out = _chunks(text)
    for c in out[:-1]:
        assert not _bad_end(c.split()[-1], None) or c.endswith((",", ".")), (c, out)
    for c in out:
        assert 1 <= len(c.split()) <= 6, (c, out)
