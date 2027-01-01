import pytest

from aico.video import finance_graphics as fg
from aico.video.captions import build_ass_subtitles
from aico.video.models import Scene, WordTiming
from aico.video.pixel_qc import audit_graphic_pixels, audit_label_layout, parse_ass_caption_events
from aico.video.similarity import compare_fingerprints, compute_image_fingerprint

SCRIPT = (
    "Compound interest means earning interest on your interest. "
    "Imagine you invest one hundred dollars at ten percent a year. "
    "After one year you have one hundred ten dollars. "
    "In the second year, you earn ten percent on one hundred ten, not just on the original hundred. "
    "Over many years, this snowball effect makes your money grow faster and faster."
)


@pytest.mark.parametrize("style", ["karaoke", "minimal"])
def test_scene_boundary_preserves_every_caption_word(tmp_path, style):
    texts = ["You", "earn", "ten", "percent", "on", "one", "hundred", "ten."]
    words = [WordTiming(w, i * 0.3, (i + 1) * 0.3) for i, w in enumerate(texts)]
    out = build_ass_subtitles(words, tmp_path / "captions.ass", style=style, scene_cuts=[1.5])
    events = parse_ass_caption_events(out)
    before = [e for e in events if e["start"] < 1.5]
    after = [e for e in events if e["start"] >= 1.5]
    assert before[-1]["text"].lower().endswith("on")
    assert "TEN." in after[-1]["text"]


def test_finance_charts_are_distinct_and_fill_lower_frame():
    for log in (fg.FINANCE_LAYOUT_LOG, fg.FINANCE_BOX_LOG, fg.FINANCE_ELEMENT_LOG):
        log.clear()
    series = fg.derive_growth_series(SCRIPT)
    images = []
    for idx, chart in enumerate(["line", "progress", "hbar", "bar", "stacked", "hero"]):
        scene = Scene(index=idx + 1, narration="one hundred ten, not just on the original hundred.", visual_prompt="")
        hy = 1 if idx == 2 else (2 if idx in (3, 4) else None)
        im, meta = fg.render_finance_chart_scene(scene, series, chart=chart, highlight_year=hy)
        images.append(im)
        assert not meta["rendered_headline"].startswith("One hundred ten")
    assert audit_label_layout(fg.FINANCE_LAYOUT_LOG)["passed"]
    result = audit_graphic_pixels(fg.FINANCE_LAYOUT_LOG, fg.FINANCE_BOX_LOG, fg.FINANCE_ELEMENT_LOG)
    assert result["passed"], result["issues"]
    for idx in range(1, 7):
        assert any(t["graphic"] == f"S{idx}" and t["bbox"][1] >= 1600 for t in fg.FINANCE_LAYOUT_LOG)
    fps = [compute_image_fingerprint(im, with_orb=False) for im in images]
    for i in range(len(fps)):
        for j in range(i):
            r = compare_fingerprints(fps[i], fps[j])
            assert not r.is_similar, (j + 1, i + 1, r)


def test_qc_detects_label_crossing_chart_bar():
    bar = {"graphic": "S1", "kind": "bar", "bbox": [20, 400, 1070, 1250]}
    inside = {"graphic": "S1", "text": "$100", "bbox": [120, 720, 240, 770]}
    crossing = {"graphic": "S1", "text": "$121", "bbox": [300, 380, 450, 430]}
    assert audit_graphic_pixels([inside], [], [bar])["passed"]
    result = audit_graphic_pixels([crossing], [], [bar])
    assert not result["passed"]
    assert any("crosses a chart bar" in issue for issue in result["issues"])


def test_brief_caption_extends_into_gap_but_not_across_cut():
    from aico.video.captions import _extend_brief_captions

    events = [
        r"Dialogue: 0,0:00:02.52,0:00:02.56,Caption,,0,0,0,,IMAGINE\NYOU INVEST",
        r"Dialogue: 0,0:00:03.54,0:00:04.08,Caption,,0,0,0,,ONE HUNDRED",
    ]
    out = _extend_brief_captions(events, [2.9])
    assert out[0].split(",", 9)[2] == "0:00:02.90"
    out = _extend_brief_captions(events, [])
    assert out[0].split(",", 9)[2] == "0:00:03.22"
    assert out[1].split(",", 9)[1] == "0:00:03.54"
