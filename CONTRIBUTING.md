# Contributing to `aiba`

Thank you for contributing to AI Browser Automation Agent (`aiba`).

## Development Workflow

1. Fork or branch from `main` using conventional prefixes (`feat/`, `fix/`, `test/`, `docs/`, `chore/`).
2. Keep core runtime code compatible with Python 3.10+ standard library; guard optional dependencies with availability flags.
3. Add or update unit tests under `tests/` (or `frontend/src/*.test.tsx` for UI changes).

## Quality Checks

Run before opening a pull request:

```bash
ruff check src tests
mypy src/aiba
pytest
aiba eval
```

For frontend changes:

```bash
cd frontend
npm run typecheck
npm test
```

## Pull Request Guidelines

- Use Conventional Commit PR titles (e.g., `feat(api): add workflow cancellation endpoint`).
- Keep PRs focused and small, with a clear summary of changes and verification steps.
- Never commit secrets, browser cookies, credentials, or captured personal data.
