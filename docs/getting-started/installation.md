# Installation

Install NatCat as an editable package in a conda environment.

## Conda environment

```bash
git clone https://github.com/christianwirths/NatCat.git
cd NatCat
conda env create -f environment.yml
conda activate NatCat
```

## Install the package

```bash
pip install -e .
```

Editable mode picks up source changes without reinstalling. Core dependencies are numpy, pandas,
scipy, matplotlib, requests, tqdm, beautifulsoup4, scikit-learn, global-land-mask and pyyaml.
They cover tracks, hazard, vulnerability, loss, the stochastic model and financial metrics on a
synthetic portfolio.

## Optional extras

*Table: Optional pip extras, the packages they add and what needs them; no units.*

| Extra | Installs | Needed for |
|---|---|---|
| `geo` | `cartopy`, `climada` | LitPop exposure (`natcat.exposure.litpop`), basemaps (`natcat.plotting.maps`) |
| `land` | `rasterio` | Reading ESA WorldCover for the opt-in [land surface](../methodology/land-surface.md) (`natcat.hazards.roughness`) |
| `elt` | `pyarrow` | Parquet event loss tables (`ParquetELTSink`, `read_elt`) |
| `docs` | `mkdocs-material`, `mkdocstrings[python]`, `mkdocs-jupyter` | Building this site |
| `dev` | `pytest`, `ruff` | Tests and linting |
| `notebooks` | `jupyterlab`, `ipywidgets` | Running the example notebooks |

```bash
pip install -e ".[geo]"
pip install -e ".[land]"
pip install -e ".[dev,docs]"
```

!!! note "Heavy dependencies are imported lazily"
    `import natcat` never imports `climada`, `cartopy` or `rasterio`. They, and `global_land_mask`
    and `scikit-learn`, are imported inside the functions that use them:
    `load_litpop_exposure`, `natcat.plotting.maps`, `load_roughness` and the land-mask and KNN
    steps in `natcat.stochastic.genesis`. A site-coefficient grid that is already built loads and
    runs without the `land` extra.

## Verify the install

```bash
python -c "import natcat; print(natcat.__version__)"   # 0.2.0.dev0 for this documentation
```

## Data directory

NatCat stores ATCF archives and downloads in the first of:

1. the `NATCAT_DATA_DIR` environment variable;
2. `<repository root>/data`.

```bash
export NATCAT_DATA_DIR=/path/to/data
```

See [Data](data.md) for the expected layout.
