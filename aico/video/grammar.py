"""Free, offline ($0) grammar, headline-completeness, and editorial-language checker.

Catches and repairs:
- Indefinite article errors ("a ultra potent cold" -> "an ultra-smooth cold", "an unique" -> "a unique")
- Incomplete / narrative-fragment headlines ("YET THE VESSEL", "INSIDE THE CARGO", "WHAT ACTUALLY HAPPENED")
- Stopword-stripped ungrammatical headlines ("ADD SPLASH OAT", "POUR GLASS ICE")
- Dangling function/auxiliary tail words
- Repeated checklist / benefit phrases across promo cards or matching their own scene headline
- Ungrounded hype phrases in commercial copy ("ultra potent", "magic liquid")
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from aico.video.models import Scene

# Words starting with consonant letters that take "an" (silent h / vowel-sound acronyms)
_AN_EXCEPTIONS = frozenset(
    {
        "hour", "hours", "hourly", "honest", "honestly", "honesty",
        "honor", "honour", "honorable", "honourable", "honorary",
        "heir", "heirs", "heiress", "heirloom", "herb", "herbal",
        "fbi", "fda", "html", "http", "mba", "mri", "nfl", "ngo", "nhl",
        "rsvp", "seo", "sms", "sos", "sql", "ufo", "xray", "x-ray",
    }
)

# Words starting with vowel letters that take "a" (/ju:/ or /w/ sound)
_A_EXCEPTIONS_PREFIXES = (
    "uni", "use", "usa", "usu", "ute", "uti", "eu", "ew", "ukulele",
    "uranium", "urolog", "utopi", "one", "once",
)
_A_EXCEPTIONS_EXACT = frozenset(
    {
        "one", "once", "ones", "one-time", "one-way", "one-off",
        "europe", "european", "euro", "euphoria", "eulogy", "euphemism",
        "unit", "units", "united", "unity", "union", "unique", "uniquely",
        "universe", "universal", "university", "uniform", "unify", "unilateral",
        "unisex", "unison", "user", "users", "useful", "useless", "usage",
        "usual", "usually", "utensil", "utility", "utilities", "utilize",
        "uk", "us", "usa", "url", "usb", "ux", "ui",
    }
)

_DANGLING_HEADLINE_TAILS = frozenset(
    {
        "A", "AN", "THE", "OF", "IN", "ON", "AT", "TO", "FOR", "BY", "WITH", "FROM",
        "INTO", "ONTO", "AND", "OR", "BUT", "NOR", "YET", "SO", "AS",
        "WAS", "WERE", "IS", "ARE", "BE", "BEEN", "HAS", "HAVE", "HAD",
        "HIS", "HER", "THEIR", "ITS", "OUR", "MY", "YOUR",
        "THIS", "THAT", "THESE", "THOSE", "WHO", "WHICH", "WHOSE", "WHY", "HOW",
    }
)

# Leading words that make a short card title read like a clipped narration fragment
_FRAGMENT_LEADS = frozenset(
    {
        "YET", "AND", "BUT", "SO", "OR", "NOR", "BECAUSE", "ALTHOUGH", "THOUGH",
        "HOWEVER", "WHILE", "WHILST", "WHEREAS", "UNLESS", "UNTIL", "SINCE",
        "WHETHER", "THEREFORE", "MEANWHILE", "STILL",
    }
)

# Bare prepositional / interrogative fragment openers without a complete fact
_PREP_FRAGMENT_LEADS = frozenset(
    {
        "INSIDE", "OUTSIDE", "BENEATH", "ABOVE", "BELOW", "AROUND", "THROUGH",
        "TOWARD", "TOWARDS", "ACROSS", "DURING", "WITHOUT", "WITHIN", "AMONG",
        "BETWEEN", "BEHIND", "BESIDE", "BEYOND", "AGAINST",
    }
)

_QUESTION_FRAGMENT_LEADS = frozenset({"WHAT", "WHY", "HOW", "WHEN", "WHERE", "WHO"})

# Imperative verbs + bare singular countable nouns that indicate stopword-stripped mashups
# e.g. "ADD SPLASH OAT" (missing "a" and "of"), "POUR GLASS ICE"
_IMPERATIVE_VERBS = frozenset(
    {"ADD", "POUR", "MAKE", "TAKE", "GRAB", "GET", "GIVE", "PUT", "DROP", "MIX", "STIR", "DRINK"}
)
_BARE_SINGULAR_COUNTABLES = frozenset(
    {
        "SPLASH", "DASH", "DROP", "SIP", "CUP", "GLASS", "BOTTLE", "SHOT",
        "SPOON", "SCOOP", "PINCH", "HINT", "TOUCH", "BIT", "PIECE", "SLICE",
        "HANDFUL", "MUG", "JAR", "CAN", "PACK", "BOX", "BAG",
    }
)

# Promo hype / ungrounded ad clichés
_HYPE_PATTERNS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"\bultra[-\s]+potent\b", re.IGNORECASE), "ultra potent", "intensely smooth"),
    (re.compile(r"\bmagic\s+liquid\b", re.IGNORECASE), "magic liquid", "rich concentrate"),
    (re.compile(r"\bmiracle\s+(?:cure|drink|elixir|brew|formula)\b", re.IGNORECASE), "miracle claim", "crafted blend"),
)


def _needs_an(next_word: str) -> bool | None:
    """Return True if next_word takes 'an', False if 'a', None if ambiguous (digits/symbols)."""
    w = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9-]+$", "", next_word).lower()
    if not w or not w[0].isalpha():
        return None
    base = w.split("-")[0]
    if w in _AN_EXCEPTIONS or base in _AN_EXCEPTIONS:
        return True
    if w in _A_EXCEPTIONS_EXACT or base in _A_EXCEPTIONS_EXACT:
        return False
    for pref in _A_EXCEPTIONS_PREFIXES:
        if base.startswith(pref):
            # Exceptions to 'uni-' / 'un-' rule: 'un-' negation words take 'an' (e.g. 'unsolved', 'unexplained')
            if pref == "uni" and base in {"unidentified", "uninspired", "unintended", "uninvited", "uninhabited", "uninformed"}:
                return True
            if pref == "one" and base not in {"one", "once", "ones"}:
                return True
            return False
    return base[0] in "aeiou"


def find_article_errors(text: str) -> list[str]:
    """Find indefinite article agreement errors ('a ultra', 'an unique', etc.) in text."""
    errors: list[str] = []
    # Match standalone 'a' or 'an' followed by a word (ignoring 'A.' initials or 'a-' compounds)
    for m in re.finditer(r"\b(a|an)\s+([A-Za-z][A-Za-z0-9'-]*)\b", text, re.IGNORECASE):
        art = m.group(1)
        nxt = m.group(2)
        # Skip single-letter grades/labels like "A B" or "a.m."
        if len(nxt) == 1 and nxt.lower() not in {"a", "i"}:
            continue
        req_an = _needs_an(nxt)
        if req_an is None:
            continue
        art_low = art.lower()
        if req_an and art_low == "a":
            errors.append(f"'{art} {nxt}' (should be 'an {nxt}')")
        elif (not req_an) and art_low == "an":
            errors.append(f"'{art} {nxt}' (should be 'a {nxt}')")
    return errors


def fix_indefinite_articles(text: str) -> str:
    """Automatically fix 'a' / 'an' agreement errors while preserving capitalization."""
    def _repl(m: re.Match[str]) -> str:
        art = m.group(1)
        nxt = m.group(2)
        if len(nxt) == 1 and nxt.lower() not in {"a", "i"}:
            return m.group(0)
        req_an = _needs_an(nxt)
        if req_an is None:
            return m.group(0)
        art_low = art.lower()
        if req_an and art_low == "a":
            fixed = "AN" if art.isupper() else ("An" if art[0].isupper() else "an")
            return f"{fixed} {nxt}"
        if (not req_an) and art_low == "an":
            fixed = "A" if art.isupper() else ("A" if art[0].isupper() else "a")
            return f"{fixed} {nxt}"
        return m.group(0)

    return re.sub(r"\b(a|an)\s+([A-Za-z][A-Za-z0-9'-]*)\b", _repl, text, flags=re.IGNORECASE)


def find_hype_phrases(text: str) -> list[str]:
    """Detect ungrounded hype phrases in commercial / promo copy."""
    found: list[str] = []
    for pat, label, _ in _HYPE_PATTERNS:
        if pat.search(text):
            found.append(label)
    return found


def clean_promo_copy(text: str, *, is_promo: bool = False) -> str:
    """Fix indefinite articles and (for promos) replace ungrounded hype phrases cleanly."""
    out = text
    if is_promo:
        for pat, _, replacement in _HYPE_PATTERNS:
            out = pat.sub(replacement, out)
    out = fix_indefinite_articles(out)
    # Collapse accidental doubled words ("the the")
    out = re.sub(r"\b([A-Za-z]{2,})\s+\1\b", r"\1", out, flags=re.IGNORECASE)
    return out


def check_headline_grammar(headline: str) -> list[str]:
    """Validate that a card or brand headline is a complete, grammatical, meaningful label."""
    issues: list[str] = []
    hl = re.sub(r"\s+", " ", (headline or "").strip())
    if not hl:
        return ["empty headline"]

    # 1. Article errors inside headline
    for err in find_article_errors(hl):
        issues.append(f"article error in headline '{hl}': {err}")

    tokens = [re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", t).upper() for t in hl.split()]
    tokens = [t for t in tokens if t]
    if not tokens:
        return ["empty headline"]

    # 2. Dangling tail word
    if len(tokens) >= 2 and tokens[-1] in _DANGLING_HEADLINE_TAILS:
        issues.append(f"dangling tail word in headline '{hl}'")

    # 3. Leading conjunction / clipped narrative clause ("YET THE VESSEL")
    if tokens[0] in _FRAGMENT_LEADS:
        issues.append(f"narrative fragment headline '{hl}' (starts with '{tokens[0]}')")

    # 4. Bare prepositional fragment without a number/fact ("INSIDE THE CARGO")
    if tokens[0] in _PREP_FRAGMENT_LEADS and not any(ch.isdigit() for ch in hl):
        issues.append(f"prepositional fragment headline '{hl}'")

    # 5. Question/clause fragment ("WHAT ACTUALLY HAPPENED")
    if tokens[0] in _QUESTION_FRAGMENT_LEADS and not hl.endswith("?"):
        issues.append(f"incomplete question fragment headline '{hl}'")

    # 6. Stopword-stripped imperative + bare singular countable noun ("ADD SPLASH OAT")
    if (
        len(tokens) >= 2
        and tokens[0] in _IMPERATIVE_VERBS
        and tokens[1] in _BARE_SINGULAR_COUNTABLES
    ):
        issues.append(f"ungrammatical telegraph headline '{hl}' (missing article/preposition)")

    # 7. Doubled consecutive words
    for i in range(len(tokens) - 1):
        if tokens[i] == tokens[i + 1]:
            issues.append(f"repeated word in headline '{hl}'")
            break

    return issues


def audit_editorial_language(
    scenes: list[Scene],
    *,
    captions_text: str = "",
    is_promo: bool = False,
) -> dict[str, Any]:
    """Run offline grammar, headline-completeness, hype, and checklist-repeat checks across a video."""
    article_errors: list[str] = []
    headline_issues: list[str] = []
    hype_issues: list[str] = []
    duplicate_pills: list[str] = []
    issues: list[str] = []

    seen_article_errs: set[str] = set()
    for s in scenes:
        for err in find_article_errors(s.narration):
            key = f"S{s.index}:{err}"
            if key not in seen_article_errs:
                seen_article_errs.add(key)
                article_errors.append(f"scene {s.index} narration: {err}")
        if is_promo:
            for hp in find_hype_phrases(s.narration):
                hype_issues.append(f"scene {s.index} hype phrase '{hp}'")

        audit = s.visual_audit or {}
        emeta = audit.get("editorial_meta") or {}
        bmeta = audit.get("brand_meta") or {}

        ed_hl = str(emeta.get("rendered_headline") or "").strip()
        if ed_hl:
            for hi in check_headline_grammar(ed_hl):
                headline_issues.append(f"scene {s.index} editorial card: {hi}")

        br_hl = str(bmeta.get("rendered_headline") or "").strip()
        if br_hl:
            for hi in check_headline_grammar(br_hl):
                headline_issues.append(f"scene {s.index} brand card: {hi}")

    # Also check full caption text (catches article errors even when split across ASS chunks)
    if captions_text:
        for err in find_article_errors(captions_text):
            if not any(err in existing for existing in article_errors):
                article_errors.append(f"captions: {err}")
        if is_promo:
            for hp in find_hype_phrases(captions_text):
                if not any(hp in existing for existing in hype_issues):
                    hype_issues.append(f"captions hype phrase '{hp}'")

    # Check repeated checklist / benefit pills across brand cards AND self-repeats with own headline
    seen_pills: dict[str, int] = {}
    for s in scenes:
        audit = s.visual_audit or {}
        bmeta = audit.get("brand_meta") or {}
        br_hl = re.sub(r"\s+", " ", str(bmeta.get("rendered_headline") or "").strip().upper())
        pills = bmeta.get("benefit_pills") or []
        if not isinstance(pills, list):
            continue
        for p in pills:
            p_norm = re.sub(r"\s+", " ", str(p).strip().upper())
            if not p_norm:
                continue
            for hi in check_headline_grammar(p_norm):
                headline_issues.append(f"scene {s.index} checklist item: {hi}")
            if br_hl and p_norm == br_hl:
                duplicate_pills.append(f"scene {s.index} repeats its own headline '{p_norm}' as checklist item")
            elif p_norm in seen_pills:
                duplicate_pills.append(
                    f"checklist item '{p_norm}' repeated on scenes {seen_pills[p_norm]} & {s.index}"
                )
            else:
                seen_pills[p_norm] = s.index

    score = 100
    hard_fail = False
    if article_errors:
        issues.append(f"grammar/article error(s): {'; '.join(article_errors[:3])}")
        score -= min(30, len(article_errors) * 12)
        hard_fail = True
    if headline_issues:
        issues.append(f"headline quality issue(s): {'; '.join(headline_issues[:3])}")
        score -= min(35, len(headline_issues) * 12)
        hard_fail = True
    if duplicate_pills:
        issues.append(f"repeated checklist phrase(s): {'; '.join(duplicate_pills[:3])}")
        score -= min(24, len(duplicate_pills) * 8)
        hard_fail = True
    if hype_issues:
        issues.append(f"hype ad-copy phrase(s): {'; '.join(hype_issues[:3])}")
        score -= min(12, len(hype_issues) * 6)

    score = max(0, min(100, score))
    return {
        "score": score,
        "passed": (not hard_fail) and score >= 75,
        "hard_fail": hard_fail,
        "issues": issues,
        "article_errors": article_errors,
        "headline_issues": headline_issues,
        "hype_issues": hype_issues,
        "duplicate_checklist_phrases": len(duplicate_pills),
        "repeated_pills": duplicate_pills,
    }
