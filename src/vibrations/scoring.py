"""Scoring and signal rules (spec loopback-pipeline, task 4).

WER with jiwer against the run's own sentence and the other sentence, raw and normalized.
The Signal_Rules are judged on the Primary_Axis only; other candidates are exploratory.
"""
from __future__ import annotations

import re

import jiwer

NORMALIZATION_RULE = ("lowercase; replace [^\\w\\s] with nothing; collapse whitespace; "
                      "applied identically to reference and transcript")
PRIMARY_AXIS = "z"
CANDIDATES = ("x", "y", "z", "pc1")
SENTENCES = {
    "A": "The green bicycle leaned against the old fence",
    "B": "Seven purple umbrellas drifted across the harbor",
}
SIGNAL = "signal observed"
NO_SIGNAL = "no signal observed"
EXPLORATORY = "exploratory only"


def norm(s: str) -> str:
    s = re.sub(r"[^\w\s]", "", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def wer(ref: str, hyp: str) -> float:
    """jiwer WER; 1.0 for an empty transcript; never capped (insertions can exceed 1.0)."""
    if not ref.strip():
        raise ValueError("reference must not be empty")
    if not hyp.strip():
        return 1.0
    return float(jiwer.wer(ref, hyp))


def score(text: str, own: str, other: str) -> dict:
    return {"own_raw": wer(own, text), "own_norm": wer(norm(own), norm(text)),
            "other_raw": wer(other, text), "other_norm": wer(norm(other), norm(text))}


def word_count(text: str) -> int:
    return len(norm(text).split())


def _other(key: str, sentences: dict) -> str:
    (o,) = [k for k in sentences if k != key]
    return o


def evaluate(runs: list[dict], candidate: str, sentences: dict = SENTENCES) -> dict:
    """Apply rules (a), (b), (c) to one candidate.

    runs: [{"label": "silent1", "ref_key": None, "texts": {cand: text}}, ...].
    (a) every silent run has 0 words; (b) own normalized WER strictly below other for
    every sentence run (a tie does not meet it); (c) own normalized WER below 1.0.
    """
    silent = [r for r in runs if r["ref_key"] is None]
    sent = [r for r in runs if r["ref_key"] is not None]
    words = {r["label"]: word_count(r["texts"][candidate]) for r in silent}
    scores = {r["label"]: score(r["texts"][candidate], sentences[r["ref_key"]],
                                sentences[_other(r["ref_key"], sentences)]) for r in sent}
    a = bool(silent) and all(v == 0 for v in words.values())
    b = bool(sent) and all(s["own_norm"] < s["other_norm"] for s in scores.values())
    c = bool(sent) and all(s["own_norm"] < 1.0 for s in scores.values())
    not_met = [name for name, ok in (("a", a), ("b", b), ("c", c)) if not ok]
    mean_own = (sum(s["own_norm"] for s in scores.values()) / len(scores)) if scores else None
    return {"candidate": candidate, "rules": {"a": a, "b": b, "c": c}, "not_met": not_met,
            "silent_words": words, "scores": scores, "mean_own_norm": mean_own}


def signal_rules(runs: list[dict], primary: str = PRIMARY_AXIS,
                 candidates: tuple = CANDIDATES, sentences: dict = SENTENCES) -> dict:
    """Result decided by `primary` only. A non-primary candidate that meets the rules or
    has a lower mean own normalized WER than the primary is listed as exploratory only."""
    per = {c: evaluate(runs, c, sentences) for c in candidates}
    p = per[primary]
    result = SIGNAL if not p["not_met"] else NO_SIGNAL
    exploratory = []
    for c, e in per.items():
        if c == primary:
            continue
        better = (e["mean_own_norm"] is not None and p["mean_own_norm"] is not None
                  and e["mean_own_norm"] < p["mean_own_norm"])
        if not e["not_met"] or better:
            exploratory.append({"candidate": c, "label": EXPLORATORY,
                                "meets_rules": not e["not_met"], "lower_mean_own_wer": better})
    return {"primary_axis": primary, "result": result, "rules": p["rules"],
            "not_met": p["not_met"], "per_candidate": per, "exploratory": exploratory,
            "normalization_rule": NORMALIZATION_RULE}


def repeat_agreement(text1: str, text2: str) -> float | None:
    """Normalized WER of run 2 against run 1 (no threshold). None if run 1 is empty."""
    r = norm(text1)
    if not r:
        return None
    return wer(r, norm(text2))
