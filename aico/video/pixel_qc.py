"""Pixel-level QC gates (free, offline).

1. Stuck / overlong caption gate, read from the ASS events.
2. OCR brand / label text gate on source images and pre-caption frames (tesseract).
3. Caption-band vs graphic overlap and empty-frame coverage, from recorded graphic bboxes.
4. Brand CTA card layout gate (button inside its box), reusing the graphic layout audit.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any


def _ass_seconds(ts: str) -> float:
    h, m, s = ts.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def parse_ass_caption_events(ass_path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    if not ass_path or not Path(ass_path).is_file():
        return events
    for line in Path(ass_path).read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10 or parts[3].strip() not in ("Caption", "Default"):
            continue
        text = re.sub(r"\{[^}]*\}", "", parts[9]).replace("\\N", " ").replace("\\n", " ")
        text = re.sub(r"\s+", " ", text).strip()
        events.append({"start": _ass_seconds(parts[1]), "end": _ass_seconds(parts[2]), "text": text})
    return events


def _norm_caption(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def audit_caption_timing(
    ass_path: Path,
    scene_spans: list[tuple[float, float]] | None = None,
    *,
    max_event_sec: float = 2.5,
    tolerance: float = 0.06,
) -> dict[str, Any]:
    """Fail when a caption event lasts > max_event_sec, crosses a scene cut, or the same
    caption text is shown in two consecutive scenes."""
    events = parse_ass_caption_events(ass_path)
    issues: list[str] = []
    cuts = [float(e) for _, e in (scene_spans or [])[:-1]]
    for ev in events:
        dur = ev["end"] - ev["start"]
        if dur > max_event_sec + 1e-3:
            issues.append(
                f"caption '{ev['text']}' held {dur:.2f}s ({ev['start']:.2f}-{ev['end']:.2f}s) > {max_event_sec}s"
            )
        for c in cuts:
            if ev["start"] < c - tolerance and ev["end"] > c + tolerance:
                issues.append(
                    f"caption '{ev['text']}' ({ev['start']:.2f}-{ev['end']:.2f}s) spans scene cut at {c:.2f}s"
                )
                break
    if scene_spans:
        def scene_of(t: float) -> int:
            return sum(1 for c in cuts if t >= c)

        per_scene: dict[int, set[str]] = {}
        for ev in events:
            mid = (ev["start"] + ev["end"]) / 2.0
            per_scene.setdefault(scene_of(mid), set()).add(_norm_caption(ev["text"]))
        keys = sorted(per_scene)
        for a, b in zip(keys, keys[1:]):
            if b != a + 1:
                continue
            for t in sorted(x for x in per_scene[a] & per_scene[b] if x):
                issues.append(f"caption '{t}' shows in consecutive scenes {a + 1} and {b + 1}")
    return {
        "passed": not issues,
        "issues": issues,
        "events": len(events),
        "max_event_sec": round(max((e["end"] - e["start"] for e in events), default=0.0), 2),
    }


# ---------------------------------------------------------------------------
# 2. OCR brand / label text gate
# ---------------------------------------------------------------------------
_OCR_ENGINE: Any = None


def _rapid_ocr():
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR

            _OCR_ENGINE = RapidOCR()
        except Exception:
            _OCR_ENGINE = False
    return _OCR_ENGINE or None


def ocr_text_boxes(image_path: Path, *, rotations: tuple[int, ...] = (0, 90, 270)) -> list[dict[str, Any]]:
    """Return OCR lines [{"text", "conf", "height", "engine"}]. Uses RapidOCR when installed, else tesseract."""
    out: list[dict[str, Any]] = []
    try:
        from PIL import Image
    except Exception:
        return out
    try:
        im = Image.open(image_path).convert("RGB")
    except Exception:
        return out
    eng = _rapid_ocr()
    if eng is not None:
        import numpy as np

        for ang in rotations:
            r = im.rotate(ang, expand=True) if ang else im
            try:
                res, _ = eng(np.array(r))
            except Exception:
                res = None
            for item in res or []:
                box, txt, conf = item[0], str(item[1]), float(item[2])
                hs = abs(box[2][1] - box[0][1])
                ws = abs(box[1][0] - box[0][0])
                out.append({"text": txt, "conf": conf, "height": float(min(hs, ws) if ang else hs), "engine": "rapidocr"})
        return out
    try:
        import pytesseract
    except Exception:
        return out
    for ang in rotations:
        r = im.rotate(ang, expand=True) if ang else im
        try:
            d = pytesseract.image_to_data(r, config="--psm 11", output_type=pytesseract.Output.DICT)
        except Exception:
            continue
        for i in range(len(d["text"])):
            txt = d["text"][i].strip()
            if txt:
                out.append({"text": txt, "conf": float(d["conf"][i]) / 100.0, "height": float(d["height"][i]), "engine": "tesseract"})
    return out


_GENERIC_OK = {
    "the", "and", "for", "with", "from", "your", "you", "our", "new", "now", "today",
    "limited", "launch", "offer", "shop", "order",
}


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z]+", (text or "").lower()) if len(t) >= 3]


def audit_brand_text(
    image_path: Path,
    allowed_text: str,
    *,
    min_conf: float = 0.6,
    min_height_frac: float = 0.014,
    frame_height: int | None = None,
) -> dict[str, Any]:
    """Flag sizeable printed words that are not in the script or the client brand name."""
    allowed = set(_tokens(allowed_text)) | _GENERIC_OK
    try:
        from PIL import Image

        h = frame_height or Image.open(image_path).size[1]
    except Exception:
        h = frame_height or 1920
    flagged: list[dict[str, Any]] = []
    seen: set[str] = set()
    lines = ocr_text_boxes(image_path)
    for ln in lines:
        if ln["conf"] < min_conf:
            continue
        if ln["height"] < min_height_frac * h:
            continue
        for tok in _tokens(ln["text"]):
            if len(tok) < 4:
                continue
            if tok in allowed or any(tok in a or a in tok for a in allowed if len(a) >= 4):
                continue
            if tok in seen:
                continue
            seen.add(tok)
            flagged.append({"word": tok, "line": ln["text"], "conf": round(ln["conf"], 2), "height": round(ln["height"], 1)})
    return {"passed": not flagged, "flagged": flagged, "ocr_lines": len(lines), "engine": lines[0]["engine"] if lines else "none"}


# ---------------------------------------------------------------------------
# 3. Caption band vs graphic overlap, and empty-frame coverage (code-made graphics)
# 4. CTA card layout (button inside card, label inside button)
# ---------------------------------------------------------------------------
def caption_band(width: int = 1080, height: int = 1920) -> tuple[float, float]:
    """Vertical span where burned karaoke captions can appear (ASS MarginV 350, up to 2 lines)."""
    if height > width:
        return (height - 350 - 2 * 150.0, height - 350 + 20.0)
    return (height * 0.70, height * 0.98)


def _area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _union_area(rects: list[list[float]]) -> float:
    rects = [r for r in rects if _area(r) > 0]
    if not rects:
        return 0.0
    xs = sorted({r[0] for r in rects} | {r[2] for r in rects})
    total = 0.0
    for x0, x1 in zip(xs, xs[1:]):
        spans = sorted((r[1], r[3]) for r in rects if r[0] <= x0 and r[2] >= x1)
        covered = 0.0
        cur_s, cur_e = None, None
        for s, e in spans:
            if cur_s is None:
                cur_s, cur_e = s, e
            elif s <= cur_e:
                cur_e = max(cur_e, e)
            else:
                covered += cur_e - cur_s
                cur_s, cur_e = s, e
        if cur_s is not None:
            covered += cur_e - cur_s
        total += covered * (x1 - x0)
    return total


def _overlap(a, b) -> tuple[float, float]:
    return (min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1]))


def audit_label_layout(
    texts: list[dict[str, Any]],
    *,
    width: int = 1080,
    height: int = 1920,
    margin: float = 40.0,
    min_gap: float = 6.0,
) -> dict[str, Any]:
    """Label collision / clipping check for code-made graphics.

    Fails when a drawn text bbox is clipped by the canvas (or sits inside the side
    safe margin), or when two text labels of the same graphic overlap / touch."""
    issues: list[str] = []
    for t in texts:
        bb = [float(v) for v in t["bbox"]]
        if bb[0] < margin or bb[2] > width - margin or bb[1] < 0 or bb[3] > height:
            issues.append(
                f"{t.get('graphic')} label '{t.get('text')}' clipped or outside safe area: x {bb[0]:.0f}-{bb[2]:.0f}, y {bb[1]:.0f}-{bb[3]:.0f}"
            )
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            a, b = texts[i], texts[j]
            if a.get("graphic") != b.get("graphic"):
                continue
            ox, oy = _overlap([float(v) for v in a["bbox"]], [float(v) for v in b["bbox"]])
            if ox > 0 and oy > 0:
                issues.append(f"{a.get('graphic')} labels '{a.get('text')}' and '{b.get('text')}' collide")
    return {"passed": not issues, "issues": issues, "labels": len(texts)}


def audit_graphic_pixels(
    texts: list[dict[str, Any]],
    boxes: list[dict[str, Any]],
    elements: list[dict[str, Any]] | None = None,
    *,
    width: int = 1080,
    height: int = 1920,
    min_coverage: float = 0.35,
) -> dict[str, Any]:
    """Fail when a graphic element/box/text enters the caption band, or content covers < min_coverage."""
    band_top, band_bot = caption_band(width, height)
    issues: list[str] = []
    items = []
    for t in texts:
        items.append((t.get("graphic"), "text:" + str(t.get("text")), t["bbox"]))
    for b in boxes:
        items.append((b.get("graphic"), "box", b["bbox"]))
    for e in elements or []:
        items.append((e.get("graphic"), e.get("kind", "element"), e["bbox"]))
    for g, kind, bb in items:
        # The chart panel is a backdrop: captions may sit over it in the lower third.
        if kind == "panel":
            continue
        if bb[3] > band_top + 4 and bb[1] < band_bot:
            issues.append(f"{g} {kind} overlaps caption band ({band_top:.0f}-{band_bot:.0f}px): y {bb[1]:.0f}-{bb[3]:.0f}")
    # A label may sit entirely inside its own bar, but must not cross the edge of a bar.
    bars = [e for e in (elements or []) if e.get("kind") == "bar"]
    for t in texts:
        tb = [float(v) for v in t["bbox"]]
        overlaps = [e for e in bars if e.get("graphic") == t.get("graphic")
                    and _overlap(tb, [float(v) for v in e["bbox"]])[0] > 3
                    and _overlap(tb, [float(v) for v in e["bbox"]])[1] > 3]
        for e in overlaps:
            eb = [float(v) for v in e["bbox"]]
            contained = tb[0] >= eb[0] - 2 and tb[1] >= eb[1] - 2 and tb[2] <= eb[2] + 2 and tb[3] <= eb[3] + 2
            if not contained:
                issues.append(f"{t.get('graphic')} label '{t.get('text')}' crosses a chart bar")
                break
    per: dict[str, list[list[float]]] = {}
    for g, kind, bb in items:
        # axes are thin lines; count them, plus boxes/text/bars/areas
        per.setdefault(str(g), []).append([float(v) for v in bb])
    coverage = {}
    for g, rects in per.items():
        cov = _union_area(rects) / float(width * height)
        coverage[g] = round(cov, 3)
        if cov < min_coverage:
            issues.append(f"{g} content covers {cov * 100:.1f}% of frame (< {min_coverage * 100:.0f}%)")
    return {"passed": not issues, "issues": issues, "coverage": coverage, "caption_band": [band_top, band_bot]}


def audit_cta_card(texts: list[dict[str, Any]], boxes: list[dict[str, Any]]) -> dict[str, Any]:
    """Button inside its card, label inside the button."""
    issues: list[str] = []
    buttons = [b for b in boxes if b.get("role") == "button"]
    cards = [b for b in boxes if b.get("role") == "card"]
    if not buttons or not cards:
        return {"passed": True, "issues": [], "checked": False}
    card = cards[-1]["bbox"]
    btn = buttons[-1]["bbox"]
    if btn[0] < card[0] or btn[2] > card[2] or btn[1] < card[1] or btn[3] > card[3]:
        issues.append("CTA button spills outside its card")
    for t in texts:
        if t.get("role") == "button_label":
            bb = t["bbox"]
            if bb[0] < btn[0] + 8 or bb[2] > btn[2] - 8 or bb[1] < btn[1] or bb[3] > btn[3]:
                issues.append(f"CTA button label '{t.get('text')}' spills outside the button")
    return {"passed": not issues, "issues": issues, "checked": True}


def _scene_spans_from_scenes(scenes) -> list[tuple[float, float]] | None:
    if not scenes:
        return None
    spans = []
    t = 0.0
    for s in scenes:
        d = float(getattr(s, "duration", 0.0) or 0.0)
        spans.append((t, t + d))
        t += d
    return spans if t > 0 else None


def run_pixel_gates(
    video_path: Path,
    *,
    captions_path: Path | None = None,
    scenes=None,
    script_text: str = "",
) -> dict[str, Any]:
    """Run all pixel-level gates for a rendered video. Looks for work files next to the video."""
    video_path = Path(video_path)
    work = video_path.parent / f".work_{video_path.stem}"
    issues: list[str] = []
    result: dict[str, Any] = {}
    ass = Path(captions_path) if captions_path else work / "captions.ass"
    spans = _scene_spans_from_scenes(scenes)
    _vis0 = sorted(work.glob("visuals_a*"), key=lambda p: p.stat().st_mtime) if work.is_dir() else []
    if _vis0:
        try:
            import json as _j
            _cs = _j.loads((_vis0[-1] / "credits.json").read_text())["scenes"]
            spans = [(float(c["start_sec"]), float(c["end_sec"])) for c in _cs]
        except Exception:
            pass
    if ass.is_file():
        cap = audit_caption_timing(ass, spans)
        result["caption_timing"] = cap
        issues += [f"caption_timing: {i}" for i in cap["issues"]]
    # latest visuals dir
    vis = sorted(work.glob("visuals_a*"), key=lambda p: p.stat().st_mtime) if work.is_dir() else []
    allowed = script_text or ""
    promo_like = False
    for s in scenes or []:
        allowed += " " + str(getattr(s, "narration", "") or "")
        au = getattr(s, "visual_audit", None) or {}
        allowed += " " + " ".join(str(au.get(k) or "") for k in ("depicted", "source_title", "author"))
        em = au.get("editorial_meta") or {}
        if isinstance(em, dict):
            allowed += " " + str(em.get("rendered_headline") or "")
    if vis:
        vdir = vis[-1]
        ocr_fail = []
        import json as _json
        credits = {}
        try:
            credits = {int(c["scene"]): c for c in _json.loads((vdir / "credits.json").read_text())["scenes"]}
        except Exception:
            credits = {}
        srcs = " ".join(str(c.get("source") or "") for c in credits.values())
        promo_like = "brand_graphics" in srcs or "promo" in (script_text or "").lower() or any(
            w in allowed.lower() for w in ("order", "shop", "cold brew", "roastcraft", "novabrew")
        )
        try:
            pass
        except Exception:
            credits = {}
        if (vdir / "layout_log.json").is_file():
            try:
                allowed += " " + str(_json.loads((vdir / "layout_log.json").read_text()).get("brand_allowed_text") or "")
            except Exception:
                pass
        for img in sorted(vdir.glob("scene_*.jpg")):
            try:
                idx = int(img.stem.split("_")[1])
            except Exception:
                continue
            src = str((credits.get(idx) or {}).get("source") or "")
            if src.startswith("client_footage"):
                continue
            # Third-party brand/label text matters for product promos and brand cards.
            # Documentary archival maps/cards legitimately carry printed historical text.
            if not promo_like:
                continue
            r = audit_brand_text(img, allowed)
            if not r["passed"]:
                ocr_fail.append(f"S{idx} printed text not in script/brand: " + ", ".join(f["word"] for f in r["flagged"][:6]))
        result["ocr_brand"] = {"passed": not ocr_fail, "issues": ocr_fail}
        issues += [f"ocr_brand: {i}" for i in ocr_fail]
        lay = vdir / "layout_log.json"
        if lay.is_file():
            data = _json.loads(lay.read_text())
            allowed += " " + str(data.get("brand_allowed_text") or "")
            fin_scenes = {f"S{i}" for i, c in credits.items() if str(c.get("source")) == "finance_graphics"}
            texts = [t for t in data.get("finance_texts", []) if not fin_scenes or t.get("graphic") in fin_scenes]
            boxes = [b for b in data.get("finance_boxes", []) if not fin_scenes or b.get("graphic") in fin_scenes]
            elems = [e for e in data.get("finance_elements", []) if not fin_scenes or e.get("graphic") in fin_scenes]
            if texts or boxes or elems:
                g = audit_graphic_pixels(texts, boxes, elems)
                result["graphic_pixels"] = g
                issues += [f"graphic_pixels: {i}" for i in g["issues"]]
            if texts:
                ll = audit_label_layout(texts)
                result["label_layout"] = ll
                issues += [f"label_layout: {i}" for i in ll["issues"]]
            cta = audit_cta_card(data.get("brand_texts", []), data.get("brand_boxes", []))
            result["cta_layout"] = cta
            issues += [f"cta_layout: {i}" for i in cta["issues"]]
    result["issues"] = issues
    result["passed"] = not issues
    return result
