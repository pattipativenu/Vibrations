"""Tests for vibrations.scoring (loopback-pipeline task 4)."""
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vibrations import scoring as Sc

A, B = Sc.SENTENCES["A"], Sc.SENTENCES["B"]


def runs_with(z_texts, other=""):
    """Controlled-run layout; z_texts maps label -> text, other candidates get `other`."""
    plan = [("silent1", None), ("A1", "A"), ("A2", "A"), ("silent2", None), ("B", "B")]
    return [{"label": l, "ref_key": k,
             "texts": {c: (z_texts.get(l, "") if c == "z" else other) for c in Sc.CANDIDATES}}
            for l, k in plan]


def test_norm_rule():
    assert Sc.norm("  The GREEN, bicycle!  fence. ") == "the green bicycle fence"


def test_wer_cases():
    assert Sc.wer(A, A) == 0.0
    assert Sc.wer(A, "") == 1.0
    assert Sc.wer(Sc.norm(A), Sc.norm(A + ".")) == 0.0
    assert Sc.wer(A, A + ".") > 0.0          # raw counts punctuation


def test_score_against_own_and_other():
    s = Sc.score("Seven purple umbrellas drifted across the harbor.", B, A)
    assert s["own_norm"] == 0.0 and s["other_norm"] > 0.8


def test_signal_observed_on_z():
    r = Sc.signal_rules(runs_with({"A1": A, "A2": A, "B": B}))
    assert r["result"] == Sc.SIGNAL and r["not_met"] == [] and r["primary_axis"] == "z"


def test_silent_words_break_rule_a():
    r = Sc.signal_rules(runs_with({"silent2": "Thank you.", "A1": A, "A2": A, "B": B}))
    assert r["result"] == Sc.NO_SIGNAL and "a" in r["not_met"]
    assert r["per_candidate"]["z"]["silent_words"]["silent2"] == 2


def test_all_empty_is_no_signal():
    r = Sc.signal_rules(runs_with({}))
    assert r["result"] == Sc.NO_SIGNAL and set(r["not_met"]) == {"b", "c"}


def test_rule_c_needs_own_below_one():
    r = Sc.signal_rules(runs_with({"A1": "the", "A2": A, "B": B}))
    assert r["rules"]["c"] is True     # "the" against A: 7/8 < 1
    r = Sc.signal_rules(runs_with({"A1": "x y z w v u t s r", "A2": A, "B": B}))
    assert r["rules"]["c"] is False


def test_better_non_primary_is_exploratory_only():
    runs = runs_with({}, other="")
    for r in runs:
        if r["ref_key"]:
            r["texts"]["y"] = Sc.SENTENCES[r["ref_key"]]
    res = Sc.signal_rules(runs)
    assert res["result"] == Sc.NO_SIGNAL
    ex = {e["candidate"]: e for e in res["exploratory"]}
    assert ex["y"]["label"] == Sc.EXPLORATORY and ex["y"]["meets_rules"] is True


def test_repeat_agreement():
    assert Sc.repeat_agreement(A, A) == 0.0
    assert Sc.repeat_agreement("", A) is None
    assert Sc.repeat_agreement(A, "") == 1.0


# --- Property 5: WER bounds. Validates: Requirements 8.3, 8.4, 8.5 --------------------
words = st.lists(st.text(alphabet="abcdefghijklmnop", min_size=1, max_size=6),
                 min_size=1, max_size=10)


@given(ref=words)
def test_p5_identical_is_zero_and_empty_is_one(ref):
    r = " ".join(ref)
    assert Sc.wer(r, r) == 0.0 and Sc.wer(r, "") == 1.0


@given(ref=words, k=st.integers(min_value=0, max_value=30))
def test_p5_insertions_uncapped(ref, k):
    r = " ".join(ref)
    hyp = r + " " + " ".join(["qqq"] * k) if k else r
    assert Sc.wer(r, hyp) == pytest.approx(k / len(ref))
    if k > len(ref):
        assert Sc.wer(r, hyp) > 1.0


# --- Property 7: Signal rules. Validates: Requirements 11.3, 11.5, 11.8, 11.10 ---------
@settings(max_examples=60)
@given(t=st.text(alphabet="abc ", max_size=12))
def test_p7_tie_never_meets_rule_b(t):
    """Same text scored against both sentences gives own == other only when neither
    sentence word appears; equal WERs (including two empty transcripts) fail rule (b)."""
    runs = runs_with({"A1": t, "A2": t, "B": t})
    e = Sc.evaluate(runs, "z")
    for s in e["scores"].values():
        if s["own_norm"] == s["other_norm"]:
            assert e["rules"]["b"] is False


def test_p7_two_empty_transcripts_tie():
    e = Sc.evaluate(runs_with({"A1": "", "A2": A, "B": B}), "z")
    assert e["scores"]["A1"]["own_norm"] == e["scores"]["A1"]["other_norm"] == 1.0
    assert e["rules"]["b"] is False


@settings(max_examples=40)
@given(texts=st.dictionaries(st.sampled_from(["silent1", "A1", "A2", "silent2", "B"]),
                             st.sampled_from(["", A, B, "Thank you.", "the green"])),
       others=st.sampled_from(["", A, B, "Thank you."]))
def test_p7_only_primary_decides(texts, others):
    runs = runs_with(texts, other=others)
    res = Sc.signal_rules(runs)
    z = Sc.evaluate(runs, "z")
    assert (res["result"] == Sc.SIGNAL) == (z["not_met"] == [])
    assert all(e["label"] == Sc.EXPLORATORY for e in res["exploratory"])
    assert "z" not in {e["candidate"] for e in res["exploratory"]}
