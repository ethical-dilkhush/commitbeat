# commitbeat

commitbeat scans a Git working tree, weighs file changes by type and path policy, and recommends a concrete commit-prefix style plus a volume tier.

Current project-generated prefix mapping:
- code files -> `critical`/`major`/`minor` based on severity weight
- explicit rules such as docs/lockfiles do not override code severity for naming here; severity names are returned directly
- if no matching rule is found, severity defaults to `patch`

## Features

- Classify files by extension/glob with severity weighting
- Apply path-based adjustments (`src/` boosts, `tests/` reductions)
- Summarize tier policy from `+insertions -deletions` totals
- Optional JSON output for automation

## Installation

```bash
python -m pip install -e .
```

## Usage

```bash
commitbeat --repo /path/to/repo
commitbeat --repo /path/to/repo --json
```

## Project structure

```
commitbeat/
  __init__.py
  cli.py
tests/
  test_commitbeat.py
pyproject.toml
```

## Tags / keywords

commit message, git, change severity, prefix recommendation
