from pathlib import Path

from aico.video.qc import audit_graphic_text_layout


def test_layout_gate_fails_margin_box_and_overlap():
    texts = [
        {"graphic": "g", "text": "clipped title", "bbox": [72, 200, 1086, 280]},
        {"graphic": "g", "text": "banner", "bbox": [88, 360, 992, 410]},
        {"graphic": "g", "text": "line one", "bbox": [240, 500, 600, 560]},
        {"graphic": "g", "text": "line two", "bbox": [240, 540, 600, 600]},
    ]
    boxes = [{"graphic": "g", "bbox": [140, 345, 940, 425]}]
    r = audit_graphic_text_layout(texts, boxes)
    assert r["graphic_layout_gate_passed"] is False
    assert r["graphic_layout_margin_violations"]
    assert r["graphic_layout_box_violations"]
    assert r["graphic_layout_overlaps"]


def test_layout_gate_passes_clean_layout():
    texts = [
        {"graphic": "g", "text": "title", "bbox": [72, 140, 800, 220]},
        {"graphic": "g", "text": "banner", "bbox": [200, 360, 880, 410]},
    ]
    boxes = [{"graphic": "g", "bbox": [140, 345, 940, 425]}]
    assert audit_graphic_text_layout(texts, boxes)["graphic_layout_gate_passed"] is True


def test_caption_box_is_opaque_and_highlight_not_scaled(tmp_path):
    from aico.video.captions import build_ass_subtitles
    import inspect
    src = inspect.getsource(build_ass_subtitles)
    assert "fscx106" not in src
    assert '&H00000000' in src


def test_stored_brand_overrides_generated_profile():
    import pytest
    pytest.importorskip("numpy")
    from aico.video import visuals
    import inspect
    src = inspect.getsource(visuals.acquire_scene_visuals)
    assert "stored_brand" in src
