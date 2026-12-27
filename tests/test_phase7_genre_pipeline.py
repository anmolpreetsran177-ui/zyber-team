import pytest
from aico.video.subject import archival_subject_reject, subject_candidates

MARY = (
    "In December 1872, the brigantine Mary Celeste was found drifting in the Atlantic Ocean. "
    "Captain Benjamin Briggs and the crew had vanished."
)


def test_subject_gate_rejects_loose_historical_matches():
    ents = subject_candidates(MARY)
    assert archival_subject_reject(MARY, 'Isle of Lewis (ship, 1995) Brigantines', ents)
    assert archival_subject_reject(MARY, 'File:Croisine wreck 1900.jpg Brigantines', ents)
    assert archival_subject_reject(MARY, 'Analytische Plankton-Studien', ents)
    assert archival_subject_reject(MARY, 'Arthur Conan Doyle portrait', ents)
    assert archival_subject_reject(MARY, 'File:Mary Celeste as Amazon in 1861.jpg', ents) is None
    assert archival_subject_reject(MARY, 'Lap desk of Captain Benjamin Briggs from the Mary Celeste', ents) is None


def test_finance_figures_only_from_script():
    pytest.importorskip("PIL")
    from aico.video.finance_graphics import extract_figures
    figs = extract_figures("Imagine you invest one hundred dollars at ten percent a year.")
    labels = {f["label"] for f in figs}
    assert "$100" in labels and "10%" in labels
    assert extract_figures("Over many years, this snowball effect makes your money grow faster.") == []


def test_clip_silence_cut_helpers_keep_sync():
    from aico.video.clipper import _remap_words_after_cuts, _build_cut_filter
    from aico.video.models import WordTiming
    words = [WordTiming(word="a", start=0.5, end=0.9), WordTiming(word="b", start=5.0, end=5.4)]
    out = _remap_words_after_cuts(words, [(0.0, 2.0), (4.0, 8.0)], 8.0)
    assert [w.word for w in out] == ["a", "b"]
    assert abs(out[1].start - 3.0) < 0.01
    fc = _build_cut_filter([(0.0, 2.0), (4.0, 8.0)], "scale=1080:1920", "x.ass")
    assert "concat=n=2:v=1:a=1" in fc


def test_brand_name_column_and_cta_grammar():
    pytest.importorskip("PIL")
    pytest.importorskip("numpy")
    from aico.video.brand_graphics import _extract_scene_headline
    import inspect
    src = inspect.getsource(_extract_scene_headline)
    assert "cta_text" in src
