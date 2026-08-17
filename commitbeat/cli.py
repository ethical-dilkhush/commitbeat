from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Sequence

from commitbeat import ChangeStats, collect_paths, score_change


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


if __name__ == "__main__":
    raise SystemExit(main())
