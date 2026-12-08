# Contributing to Batch Product Photo Processor

Thank you for contributing! Please follow these steps to keep code quality and tests consistent.

## Development Setup

```bash
uv sync --python 3.12
```

## Quality Checks

Run Ruff formatting, linting, and the full pytest suite before opening a pull request:

```bash
uv run ruff format .
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
```

## Guidelines

- Keep functions small, typed, and single-purpose.
- Add tests in `tests/` for all new image transformations, presets, CLI flags, or API endpoints.
- Never allow unvalidated filesystem paths; use `safe_resolve_within` for path resolution.
