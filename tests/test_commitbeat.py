from commitbeat import ChangeStats, ScoredFile, classify_file, score_change, tier_policy


def test_classify_file_python_is_high_severity() -> None:
    scored = classify_file("app/main.py")
    assert scored.path == "app/main.py"
    assert scored.severity == "critical"
    assert scored.score == 20
    assert scored.rule == "Python source"


def test_classify_file_docs_is_low_severity() -> None:
    scored = classify_file("README.md")
    assert scored.path == "README.md"
    assert scored.severity == "patch"
    assert scored.score == 1
    assert scored.rule == "Markdown docs"


def test_path_weight_boosts_src_files() -> None:
    src_score = classify_file("src/main.py").score
    tests_score = classify_file("tests/main.py").score
    assert src_score > tests_score


def test_score_change_prefers_python_over_docs() -> None:
    report = score_change(
        ["app/main.py", "README.md"],
        ChangeStats(paths=2, insertions=10, deletions=2),
    )
    assert report["prefix"] == "critical"
    assert [item["path"] for item in report["files"]] == ["app/main.py", "README.md"]


def test_score_change_empty_paths_returns_chore() -> None:
    report = score_change([], ChangeStats(paths=0, insertions=0, deletions=0))
    assert report["prefix"] == "chore"
    assert report["tier"] == "touchless"


def test_tier_policy_uses_touch_count() -> None:
    assert tier_policy(ChangeStats(paths=1, insertions=0, deletions=0))[1] == "touchless"
    assert tier_policy(ChangeStats(paths=1, insertions=200, deletions=0))[1] == "touchless-high"
    assert tier_policy(ChangeStats(paths=1, insertions=50, deletions=0))[1] == "normal-volume"


def test_score_change_stats_passthrough() -> None:
    report = score_change(
        ["app/cli.py"],
        ChangeStats(paths=1, insertions=7, deletions=3),
    )
    stats = report["stats"]
    assert stats["paths"] == 1
    assert stats["insertions"] == 7
    assert stats["deletions"] == 3
    assert stats["touch_count"] == 10
