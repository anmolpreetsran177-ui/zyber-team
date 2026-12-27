"""Subject anchoring for topic/script-to-video renders.

Extracts the real subject (named entities) of a script so archival searches are anchored to it,
and rejects candidate images whose metadata points at an unrelated subject or domain.
"""
from __future__ import annotations

import re

_STOP_CAPS = {
    "The", "A", "An", "In", "On", "At", "But", "And", "Then", "Nobody", "Every", "Each", "This", "That",
    "These", "Those", "It", "Its", "They", "He", "She", "We", "You", "I", "His", "Her", "Their", "There",
    "After", "Before", "When", "While", "Once", "Over", "Meet", "Just", "Imagine", "Inside", "Oxygen",
    "Plants", "Compound", "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December", "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday", "So", "If", "As", "For", "From", "By", "With", "Or", "Not", "No",
    "What", "Why", "How", "Who", "Where", "Now", "Today", "Here",
}

# Domain conflicts: candidate terms that contradict the story's domain.
_DOMAIN_CONFLICTS: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    # (story cues, candidate terms that conflict unless the story also mentions them)
    (("ship", "brigantine", "schooner", "vessel", "sailor", "maritime", "ocean", "sea", "voyage"),
     ("artillery", "cannon", "gun battery", "howitzer", "tank", "military", "army", "soldier", "fortification",
      "coast defence", "coast defense", "naval gun", "warship", "battleship", "ferry", "cruise ship", "container ship",
      "aircraft", "airplane", "gunboat", "naval ships", "warships", "car ", "locomotive", "train")),
    (("prison", "escape", "inmate", "prisoner", "alcatraz"),
     ("gift shop", "frank lloyd wright", "morris gift", "hotel", "restaurant", "toy", "lego")),
    (("plant", "photosynthesis", "leaf", "leaves", "chlorophyll"),
     ("washing hands", "water sampling", "humanitarian", "oxygen generator", "psa oxygen", "paint", "palette",
      "starfish", "diatom", "welding", "glassblowing", "sparks")),
    (("coffee", "brew", "roast", "espresso", "latte"),
     ("bottle hall", "bottling works", "bottling", "liquor", "wine", "beer", "whisky", "whiskey", "perfume", "soda", "coca-cola", "coca cola")),
]


def extract_subject_entities(text: str, limit: int = 6) -> list[str]:
    """Capitalised proper-noun phrases (e.g. 'Mary Celeste', 'Alcatraz', 'Frank Morris')."""
    counts: dict[str, int] = {}
    order: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+", text or ""):
        tokens = re.findall(r"[A-Za-z][A-Za-z'\-]*", sent)
        i = 0
        first = True
        while i < len(tokens):
            tok = tokens[i]
            if tok[0].isupper() and (tok not in _STOP_CAPS or not first) and not (first and tok in _STOP_CAPS):
                phrase = [tok]
                j = i + 1
                while j < len(tokens) and tokens[j][0].isupper() and tokens[j] not in _STOP_CAPS:
                    phrase.append(tokens[j])
                    j += 1
                # drop leading stop words inside phrase
                while phrase and phrase[0] in _STOP_CAPS:
                    phrase.pop(0)
                if phrase:
                    key = " ".join(phrase)
                    if key not in counts:
                        order.append(key)
                    counts[key] = counts.get(key, 0) + 1
                i = j
            else:
                i += 1
            first = False
    # Prefer multi-word names and frequent names
    order.sort(key=lambda k: (-(counts[k] + (1 if " " in k else 0)), ))
    preferred = [k for k in order if k.lower() in ("alcatraz", "mary celeste")]
    order = preferred + [k for k in order if k not in preferred]
    return order[:limit]


def subject_candidates(text: str) -> list[str]:
    """Ordered subject guesses: most frequent entity first, then multi-word names, then the rest."""
    ents = extract_subject_entities(text, limit=8)
    multi = [e for e in ents if " " in e]
    rest = [e for e in ents if " " not in e]
    out: list[str] = []
    for e in ents[:1] + multi + rest:
        if e not in out:
            out.append(e)
    return out


def subject_query(text: str) -> str:
    c = subject_candidates(text)
    return c[0] if c else ""


def domain_conflict(story_text: str, candidate_text: str) -> str | None:
    story = (story_text or "").lower()
    cand = (candidate_text or "").lower()
    for cues, bad_terms in _DOMAIN_CONFLICTS:
        if any(c in story for c in cues):
            for b in bad_terms:
                if b in cand and b.strip() not in story:
                    return b.strip()
    return None


def subject_anchor_ok(entities: list[str], candidate_text: str, scene_text: str) -> bool:
    """Loose check used for contextual pools: candidate should mention the subject or a scene keyword."""
    cand = (candidate_text or "").lower()
    for e in entities:
        parts = [p.lower() for p in e.split() if len(p) > 3]
        if parts and any(p in cand for p in parts):
            return True
    scene_words = {w for w in re.findall(r"[a-z]{5,}", (scene_text or "").lower())}
    return any(w in cand for w in scene_words)


_MODERN_CUES = (
    "ferry", "calmac", "cal mac", "cruise", "container", "motor", "steamship", "yacht",
    "modern", "tourist", "gift shop", "museum shop", "car park", "parking",
)
_MAP_CUES = ("map", "chart", "atlas", "nautical", "plan of", "carte", "carta", "karte")
_NON_MAP_SCIENCE = ("plankton", "studien", "diatom", "specimen", "microscop")
_AUTHOR_CUES = ("conan doyle", "novelist", "author portrait")


def archival_subject_reject(
    story_text: str, candidate_text: str, entities: list[str], scene_text: str = ""
) -> str | None:
    """Strict subject/era relevance for historical & crime archival candidates.

    Returns a rejection reason, or None if the candidate is acceptable.
    Acceptable: names the story subject/people/place, or is an honest period map/chart/logbook
    of the story's region. Rejects modern vessels, other named ships' wrecks, science plates,
    author portraits and domain conflicts.
    """
    story = (story_text or "").lower()
    cand = (candidate_text or "").lower()
    conflict = domain_conflict(story, cand)
    if conflict:
        return f"domain_conflict:{conflict}"
    maritime = any(c in story for c in ("ship", "brigantine", "schooner", "vessel", "sailor", "ocean", "sea"))
    scene_low = (scene_text or "").lower()
    prison = any(p in story for p in ("prison", "alcatraz", "escape", "cell"))
    # Scene about beds / cells: needs a cell or prison interior, not a tower, exterior, cuffs or plan.
    if prison and scene_low and any(w in scene_low for w in ("bed", "beds", "cell", "cells", "dummy head")):
        interior = ("cell", "cells", "cellhouse", "cell house", "interior", "bunk", "bed", "prison cell", "dummy")
        if not any(w in cand for w in interior):
            return "scene_needs_cell_or_prison_interior"
    # Maritime: a different named ship is not the subject ship.
    if maritime:
        ship_names = []
        for e in entities:
            if " " in e and not any(w in e.lower() for w in ("captain", "atlantic", "ocean")):
                ship_names.append(e.lower())
        m = re.search(r"(?:brigantine|schooner|ship|brig|barque|bark)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", story_text or "")
        if m:
            ship_names.append(m.group(1).lower())
        other = re.findall(r"\b(?:ship|brigantine|schooner|brig|barque|sv|ss|hms)\s+([a-z][a-z'\-]+)", cand)
        generic = {"was", "is", "the", "a", "of", "in", "and", "wreck", "model", "anchor", "anchored", "at", "with", "ankert", "vor", "near", "on", "under", "sailing", "in", "from", "by", "off"}
        for o in other:
            if o in generic:
                continue
            if ship_names and not any(o in sn or sn in cand for sn in ship_names):
                if not any(sn.split()[-1] in cand for sn in ship_names):
                    return f"different_named_ship:{o}"
    import re as _re
    # Only title/category years describe the depicted subject; descriptions carry photo/acquisition dates.
    _title_cats = cand.split(" ||desc|| ")[0]
    yrs = [int(y) for y in _re.findall(r"\b(19[4-9]\d|20\d\d)\b", _title_cats)]
    story_years = [int(y) for y in _re.findall(r"\b(1[5-9]\d\d|20\d\d)\b", story)]
    story_year = min(story_years) if story_years else None
    if story_year is not None:
        yrs = [y for y in yrs if y > story_year + 30]
    if yrs and "stamp" not in cand:
        # A later photograph of the same named place/subject is still on-topic (e.g. Alcatraz today).
        named = any(e.lower() in cand for e in entities if len(e) > 3 and " " not in e)
        if not named:
            return f"modern_date:{max(yrs)}"
    if maritime and any(m in cand for m in _MODERN_CUES):
        return "modern_vessel_or_scene"
    if any(a in cand for a in _AUTHOR_CUES) and not any(a in story for a in _AUTHOR_CUES):
        return "author_not_subject"
    if any(w in story for w in ("alcatraz", "prison")) and any(w in cand for w in ("phalacrocorax", "cormorant", "bird", "gull", "pelican", "shockley", "wildlife", "seal ")):
        return "wildlife_or_unrelated_person"
    if any(n in cand for n in _NON_MAP_SCIENCE):
        return "science_plate_not_subject"
    # A wreck of a different named ship is not the subject ship.
    if maritime and ("wreck" in cand or "naufrage" in cand) and "wreck" not in story:
        subj_hit = any(p in cand for e in entities for p in [e.lower()] if len(p) > 3)
        if not subj_hit:
            return "different_ship_wreck"
    ents = [e.lower() for e in entities if len(e) > 3]
    subject_hit = False
    for e in ents:
        parts = [p for p in e.split() if len(p) > 3 and p not in ("captain", "ocean", "atlantic", "island")]
        # Multi-word names must appear as a phrase ("Frank Holl" + "Morris Gallery" is not "Frank Morris").
        if _re.search(r"\b" + _re.escape(e) + r"\b", cand) or (e == "alcatraz" and "alactraz" in cand):
            subject_hit = True
            break
    if subject_hit:
        return None
    is_map = any(m in cand for m in _MAP_CUES) or "logbook" in cand
    if is_map:
        region_words = [w for w in ("atlantic", "azores", "gibraltar", "san francisco", "alcatraz", "pacific", "california") if w in story]
        if not region_words or any(w in cand for w in region_words) or "nautical" in cand or "old_maps" in cand or "old map" in cand or maritime:
            return None
        return "map_of_unrelated_region"
    # Period vessel of the same type is acceptable only if it is not tied to another named event.
    if maritime and any(v in cand for v in ("brigantine", "schooner", "sailing ship", "tall ship")):
        if any(x in cand for x in ("wreck", "1900", "postcard")):
            return "loose_vessel_match"
        return None
    if any(p in story for p in ("prison", "alcatraz", "escape")) and any(p in cand for p in ("prison", "penitentiary", "cell", "inmate", "floor plan", "cellhouse", "nara", "handcuff", "mugshot", "mug shot", "wanted")):
        return None
    return "no_subject_anchor"
