"""restore-rules-after-compaction: prints the hard rules from the steering file."""
from hook_helpers import REPO, run_hook

SCRIPT = "restore_rules.py"
STEERING = REPO / ".kiro" / "steering" / "safety-rules.md"

REQUIRED_PHRASES = [
    "playback",
    "calibrate",
    "wiener-run",
    "--i-am-hands-off",
    "tests first",
    "uv run pytest",
    "retun",
    "exploratory",
    "simulated",
    "UNVERIFIED",
    "one counted variable",
    "tech.md",
]


def test_steering_file_is_always_included_and_short():
    text = STEERING.read_text()
    assert text.startswith("---\n")
    front = text.split("---\n")[1]
    assert "inclusion: always" in front
    assert len(text) < 3000


def test_steering_file_references_tech_md_without_copying_it():
    text = STEERING.read_text()
    assert ".kiro/steering/tech.md" in text
    tech = (REPO / ".kiro" / "steering" / "tech.md").read_text()
    for line in tech.splitlines():
        if len(line) > 60:
            assert line not in text


def test_real_output_has_every_rule_and_fits():
    r = run_hook(SCRIPT, {"hook_event_name": "PostCompact"}, root=REPO)
    assert r.returncode == 0
    assert 0 < len(r.stdout) < 3000
    for phrase in REQUIRED_PHRASES:
        assert phrase in r.stdout, phrase
    assert "inclusion:" not in r.stdout


def test_long_file_is_truncated_to_3000(tmp_path):
    steering = tmp_path / ".kiro" / "steering"
    steering.mkdir(parents=True)
    (steering / "safety-rules.md").write_text("---\ninclusion: always\n---\n" + "rule line\n" * 1000)
    r = run_hook(SCRIPT, {}, root=tmp_path)
    assert r.returncode == 0
    assert len(r.stdout) <= 3000


def test_missing_file_still_prints_a_fallback(tmp_path):
    r = run_hook(SCRIPT, {}, root=tmp_path)
    assert r.returncode == 0
    assert "playback" in r.stdout
    assert len(r.stdout) < 3000


def test_unreadable_stdin_is_fine():
    r = run_hook(SCRIPT, root=REPO, raw_stdin="not json")
    assert r.returncode == 0 and r.stdout.strip()
