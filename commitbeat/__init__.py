from dataclasses import dataclass
from fnmatch import fnmatch
import argparse
import json
import os
import subprocess
import sys
from typing import Sequence


@dataclass(frozen=True)
class ChangeStats:
    paths: int
    insertions: int
    deletions: int

    @property
    def touched(self) -> int:
        return self.insertions + self.deletions


@dataclass(frozen=True)
class ScoredFile:
    path: str
    severity: str
    score: int
    rule: str


RULE_PREFIX_MAP: dict[str, str] = {
    "feat": "feat",
    "feature": "feat",
    "fix": "fix",
    "bugfix": "fix",
    "patch": "fix",
    "refactor": "refactor",
    "perf": "perf",
    "docs": "docs",
    "test": "test",
    "chore": "chore",
    "ci": "ci",
    "style": "style",
    "revert": "revert",
}

DEFAULT_PREFIX = "chore"

SEVERITY_RULES: tuple[tuple[str, int, str], ...] = (
    ("**.py", 8, "Python source"),
    ("**.ts", 7, "TypeScript source"),
    ("**.tsx", 7, "TypeScript JSX"),
    ("**.js", 6, "JavaScript source"),
    ("**.jsx", 6, "JavaScript JSX"),
    ("**.go", 7, "Go source"),
    ("**.rs", 7, "Rust source"),
    ("**.md", 2, "Markdown docs"),
    ("**.txt", 1, "Plain text"),
    ("**.rst", 2, "reStructuredText"),
    ("**/*.test.*", 4, "Test file"),
    ("**/*.spec.*", 4, "Test file"),
    ("**/package.json", 3, "Package manifest"),
    ("**/pyproject.toml", 3, "Python project manifest"),
    ("**/*.yaml", 4, "YAML config"),
    ("**/*.yml", 4, "YAML config"),
    ("**/*.json", 3, "JSON config"),
    ("**/*.lock", 1, "Lockfile"),
    ("**/*.svg", 1, "Static image"),
    ("**/*.png", 1, "Static image"),
    ("**/*.jpg", 1, "Static image"),
    ("**/*.jpeg", 1, "Static image"),
)

SEVERITY_WEIGHTS: dict[str, int] = {
    "critical": 20,
    "major": 10,
    "minor": 4,
    "patch": 1,
}

PATH_CONFIG_WEIGHTS: dict[str, int] = {
    "src/": 3,
    "lib/": 3,
    "app/": 3,
    "internal/": 2,
    "tests/": -2,
    "test/": -2,
    "docs/": -2,
    "scripts/": -1,
    ".github/": 1,
    "bin/": -1,
    "config/": 0,
}

MINORITY_WEIGHT_HIGH = 2
MINORITY_WEIGHT_LOW = 1


def _file_base_score(path: str) -> tuple[int, str]:
    lower_path = path.lower()
    max_score = 0
    best_rule = "default"
    for pattern, score, rule in SEVERITY_RULES:
        if fnmatch(lower_path, pattern):
            if score > max_score:
                max_score = score
                best_rule = rule
    return max_score, best_rule


def _path_weight(path: str) -> int:
    weight = 0
    normalized = path.replace("\\", "/")
    for prefix, delta in PATH_CONFIG_WEIGHTS.items():
        if normalized.startswith(prefix):
            weight += delta
    return weight


def _severity_name(score: int) -> str:
    if score >= 10:
        return "critical"
    if score >= 6:
        return "major"
    if score >= 3:
        return "minor"
    return "patch"


def _format_prefix(severity: str, score: int, primary_rule: str, minority_score: int | None) -> str:
    explicit_prefix = RULE_PREFIX_MAP.get(primary_rule.lower())
    if explicit_prefix:
        return explicit_prefix
    effective_score = max(score, minority_score) if minority_score is not None else score
    return _severity_name(effective_score)


def classify_file(path: str, *, low: int = 5, high: int = 25) -> ScoredFile:
    base_score, primary_rule = _file_base_score(path)
    weight = _path_weight(path)

    is_minority = base_score > (low + high) / 2
    minority_score = base_score + MINORITY_WEIGHT_HIGH if is_minority else (base_score + MINORITY_WEIGHT_LOW if base_score else None)

    score = max(0, base_score + weight)
    if is_minority:
        score = max(score, minority_score or score)

    severity = _severity_name(score)
    severity_score = SEVERITY_WEIGHTS[severity]

    return ScoredFile(
        path=path,
        severity=severity,
        score=severity_score,
        rule=primary_rule,
    )


def tier_policy(stats: ChangeStats) -> tuple[int, str]:
    touched = stats.touched
    if touched == 0:
        return SEVERITY_WEIGHTS["patch"], "touchless"
    if touched >= 200:
        return SEVERITY_WEIGHTS["critical"], "touchless-high"
    if touched >= 80:
        return SEVERITY_WEIGHTS["major"], "high-volume"
    if touched >= 20:
        return SEVERITY_WEIGHTS["minor"], "normal-volume"
    return SEVERITY_WEIGHTS["patch"], "low-volume"


def score_change(paths: list[str], stats: ChangeStats) -> dict:
    scored_files = [classify_file(path) for path in paths]
    tier_score, tier_name = tier_policy(stats)

    if scored_files:
        primary = max(scored_files, key=lambda item: item.score)
        minority_scores = [item.score for item in scored_files if item is not primary]
        minority_score = max(minority_scores) if minority_scores else None
        prefix = _format_prefix(primary.severity, primary.score, primary.rule, minority_score)
    else:
        prefix = DEFAULT_PREFIX

    return {
        "prefix": prefix,
        "tier": tier_name,
        "tier_score": tier_score,
        "files": [
            {
                "path": scored.path,
                "severity": scored.severity,
                "score": scored.score,
                "rule": scored.rule,
            }
            for scored in scored_files
        ],
        "stats": {
            "paths": stats.paths,
            "insertions": stats.insertions,
            "deletions": stats.deletions,
            "touch_count": stats.touched,
        },
    }


def _run_git(repo: str, args: Sequence[str]) -> str:
    command = ["git", *args]
    result = subprocess.run(
        command,
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def collect_paths(repo: str) -> tuple[list[str], ChangeStats]:
    repo = os.path.abspath(repo)
    status_output = _run_git(repo, ["status", "--porcelain=v2"])
    insertions = 0
    deletions = 0
    paths: list[str] = []

    for line in status_output.splitlines():
        tokens = line.strip().split()
        if not tokens or not tokens[0].startswith("1"):
            continue
        path_token = next((token for token in tokens if "/" in token or token.count(".") > 0), None)
        if path_token is None and len(tokens) >= 2:
            path_token = tokens[-1]
        if path_token is None:
            continue
        stats_output = _run_git(repo, ["diff", "--numstat", "--", path_token])
        for summary in stats_output.splitlines():
            summary_parts = summary.strip().split()
            if len(summary_parts) != 3:
                continue
            try:
                added_count = int(summary_parts[0])
                deleted_count = int(summary_parts[1])
            except ValueError:
                continue
            insertions += added_count
            deletions += deleted_count
        paths.append(path_token)

    change_stats = ChangeStats(paths=len(paths), insertions=insertions, deletions=deletions)
    return paths, change_stats


def render_text(report: dict) -> str:
    lines = [
        f"prefix: {report['prefix']}",
        f"tier: {report['tier']}",
        "",
    ]
    stats = report["stats"]
    lines.append(
        f"changed: {stats['paths']} files | "
        f"+{stats['insertions']} -{stats['deletions']} | "
        f"touch_count={stats['touch_count']}"
    )
    if report["files"]:
        for item in report["files"][:20]:
            lines.append(f"  {item['severity']:8} {item['score']:2} {item['path']}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan repo changes and recommend a commit prefix.")
    parser.add_argument("--repo", default=".", help="Git repository root")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of human text")
    args = parser.parse_args(argv)

    try:
        paths, stats = collect_paths(args.repo)
    except subprocess.CalledProcessError as exc:
        print(f"commitbeat: git command failed: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"commitbeat: {exc}", file=sys.stderr)
        return 1

    report = score_change(paths, stats)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_text(report))
    return 0


__all__ = [
    "ChangeStats",
    "ScoredFile",
    "classify_file",
    "score_change",
    "tier_policy",
    "collect_paths",
    "render_text",
    "main",
]
