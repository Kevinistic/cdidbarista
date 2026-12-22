"""Fuzzy text matching tolerant to OCR noise. Pure Python (difflib only)."""
import re
from difflib import SequenceMatcher


def squash(s):
    """Lowercase and drop all whitespace, so 'Thai Tea' and 'ThaiTea' compare equal."""
    return "".join(s.lower().split())


def ratio(a, b):
    """Similarity (0..1) of two strings after squashing."""
    return SequenceMatcher(None, squash(a), squash(b)).ratio()


def contains(text, phrase, cutoff=0.75):
    """Fuzzy substring test: does any phrase-sized window of `text` match `phrase` at >= cutoff?"""
    text, phrase = squash(text), squash(phrase)
    if phrase in text:  # an exact window has ratio 1.0
        return True
    n = len(phrase)
    sm = SequenceMatcher(None)
    sm.set_seq2(phrase)  # seq2 is analysed once and reused for every window
    for i in range(max(1, len(text) - n + 1)):
        sm.set_seq1(text[i:i + n])
        # quick_ratio/real_quick_ratio are upper bounds of ratio(), so these prune without changing the result
        if (sm.real_quick_ratio() >= cutoff and sm.quick_ratio() >= cutoff
                and sm.ratio() >= cutoff):
            return True
    return False


def best_match(text, candidates, cutoff=0.7, longer_cutoff=0.75):
    """Best fuzzy match of any candidate against same-length word windows of text, or None.

    Compared with spaces removed and with windows of n-1..n+1 words, so OCR that glues or splits
    words ("ThailTea" for "Thai Tea", "Es Kopi Susu" read as "EsKopi Susu") still matches.
    A word glued to the one before it ("rasaVanilta") is split at the capital letter.
    When the best match is part of a longer candidate that also matches ("Tea" in "Thai Tea"),
    the longer one wins if it scores at least `longer_cutoff`.
    """
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).split()
    scores = {}
    sm = SequenceMatcher(None)
    for cand in candidates:
        sm.set_seq2(squash(cand))
        n = len(cand.split())
        best_score = cutoff
        for size in range(max(1, n - 1), n + 2):
            for i in range(len(words) - size + 1):
                sm.set_seq1(squash("".join(words[i:i + size])))
                if sm.real_quick_ratio() <= best_score or sm.quick_ratio() <= best_score:
                    continue  # cannot beat this candidate's best window
                score = sm.ratio()
                if score > best_score:
                    scores[cand] = best_score = score
    if not scores:
        return None
    best = max(scores, key=scores.get)
    longer = [c for c in scores if c != best and squash(best) in squash(c) and scores[c] >= longer_cutoff]
    return max(longer, key=scores.get) if longer else best


def _blur(s):
    """Merge letters Windows OCR mixes up in the game's font: "an" reads as "m", "l" as "t", "ap" as "."."""
    return squash(s).replace("an", "m").replace("ap", "").replace("l", "t")


def closest(readings, candidates, cutoff=0.55, margin=0.1):
    """The candidate most like the whole of `readings` on average, or None unless it clearly beats the runner-up.

    `readings` are OCR results of the same words, which must name exactly one candidate ("Gr.e" for "Grape").
    """
    if not readings:
        return None
    letters = ["".join(c for c in text if c.isalpha()) for text in readings]
    ranked = sorted(((sum(max(ratio(t, c), ratio(_blur(t), _blur(c))) for t in letters) / len(letters), c)
                     for c in candidates), reverse=True)
    (best_score, best), (next_score, _) = ranked[:2]
    return best if best_score >= cutoff and best_score - next_score >= margin else None
