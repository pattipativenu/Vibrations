"""The real cache guard (Task 9 fix a): no test may change the real cache/loopback/index.json."""
import json

import pytest

import cache_guard as G


def test_fingerprint_stable_when_nothing_changes(tmp_path):
    (tmp_path / "index.json").write_text(json.dumps({"a": 1}))
    assert G.fingerprint(tmp_path) == G.fingerprint(tmp_path)


def test_fingerprint_changes_when_index_changes(tmp_path):
    p = tmp_path / "index.json"
    p.write_text(json.dumps({"a": 1}))
    before = G.fingerprint(tmp_path)
    p.write_text(json.dumps({"a": 1, "b": 2}))
    assert G.fingerprint(tmp_path) != before


def test_fingerprint_changes_when_a_file_is_added(tmp_path):
    (tmp_path / "index.json").write_text("{}")
    before = G.fingerprint(tmp_path)
    (tmp_path / "played_x.wav").write_bytes(b"x")
    assert G.fingerprint(tmp_path) != before


def test_fingerprint_of_missing_dir_is_stable(tmp_path):
    assert G.fingerprint(tmp_path / "absent") == G.fingerprint(tmp_path / "absent")


def test_check_unchanged_fails_on_change(tmp_path):
    (tmp_path / "index.json").write_text("{}")
    before = G.fingerprint(tmp_path)
    (tmp_path / "index.json").write_text('{"c": 1}')
    with pytest.raises(pytest.fail.Exception, match="real cache"):
        G.check_unchanged(before, G.fingerprint(tmp_path), "some_test")


def test_check_unchanged_passes_when_same(tmp_path):
    (tmp_path / "index.json").write_text("{}")
    f = G.fingerprint(tmp_path)
    G.check_unchanged(f, f, "some_test")


def test_guard_points_at_the_real_cache():
    assert G.REAL_CACHE.name == "loopback" and G.REAL_CACHE.parent.name == "cache"
