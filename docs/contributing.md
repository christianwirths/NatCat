# Contributing

NatCat is a personal project under active development. Issues and pull requests are welcome on
GitHub.

## Development setup

```bash
git clone https://github.com/christianwirths/NatCat.git
cd NatCat
conda env create -f environment.yml
conda activate NatCat
pip install -e ".[dev,geo,docs]"
```

## Code standards

- Python 3.10+, type hints on all public functions.
- Numpy-style docstrings (`Parameters` / `Returns` / `Raises` / `Examples`), rendered by
  `mkdocstrings` into the [API reference](api/data.md).
- Every module has a module docstring and an explicit `__all__`; no wildcard imports.
- Pure functions: never mutate an input DataFrame; copy first.
- No `print` in library code; use `logging.getLogger(__name__)`. Long-running loops accept a
  `progress: bool` argument controlling a `tqdm` bar.
- Heavy dependencies (`climada` and `cartopy` from the `geo` extra, plus `global_land_mask` and
  `scikit-learn`) are imported inside the functions that need them, so `import natcat` stays fast
  and never requires the `geo` extra.
- Any randomness takes a `seed` or an explicit `numpy.random.Generator`; never call the global
  `numpy.random` API from library code.

## Linting

```bash
ruff check natcat tests
```

Configuration lives in `pyproject.toml`: line length 100, rule sets `E, F, I, W, UP, B, NPY`.

## Tests

```bash
pytest -q
```

Tests must pass offline. Tests that need the historical archive (`data/raw/bal142018.dat`, the
full `data/raw/bal*.dat` set) skip when it is absent; tests that need network access are marked
and skipped by default.

## Building the documentation

```bash
mkdocs serve
```

serves a live-reloading copy at `http://127.0.0.1:8000`. Before opening a PR, build it the way CI
does:

```bash
mkdocs build --strict
```

The `validation` block in `mkdocs.yml` reports broken internal links, links to missing anchors,
absolute links and pages left out of the nav as warnings, and `--strict` turns every warning into
a failure. The Docs workflow (`.github/workflows/docs.yml`) deploys with
`mkdocs gh-deploy --strict`, so a page that fails this check never reaches the published site.
`docs/agents/` holds internal notes and is excluded from the build (`exclude_docs`).

Links inside the example notebooks are not checked: `mkdocs-jupyter` renders each notebook at
`notebooks/<name>/`, so write their links as site URLs two levels up, e.g.
`../../methodology/calibration/#limitations`, and check them in the built site.

## Pull requests

- Keep changes focused; prefer several small PRs over one large one.
- Add or update tests for any behaviour change.
- Run `ruff check` and `pytest` locally before opening a PR.
- Update `docs/changelog.md` for any user-facing change.
