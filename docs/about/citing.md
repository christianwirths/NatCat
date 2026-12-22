# How to cite

## Citing NatCat

The citation metadata lives in
[`CITATION.cff`](https://github.com/christianwirths/NatCat/blob/main/CITATION.cff) at the
repository root. GitHub's "Cite this repository" button formats it as APA or BibTeX. Cite the
version you ran, which `python -c "import natcat; print(natcat.__version__)"` prints:

```text
Wirths, C. (2026). NatCat: an open tropical-cyclone catastrophe-modelling framework
(Version 0.2.0.dev0) [Computer software]. https://github.com/christianwirths/NatCat
```

```bibtex
@software{wirths_natcat_2026,
  author  = {Wirths, Christian},
  title   = {{NatCat}: an open tropical-cyclone catastrophe-modelling framework},
  year    = {2026},
  version = {0.2.0.dev0},
  url     = {https://github.com/christianwirths/NatCat}
}
```

When you quote a loss or an EP curve, also give the damage-curve basis and the curve-library
version (`result.library_version`), since both change the number.

## Licence

NatCat's code and documentation are released under the
[MIT licence](https://github.com/christianwirths/NatCat/blob/main/LICENSE), © 2026 Christian
Wirths. The bundled Inter typeface is under the SIL Open Font License.

## Data attributions

The input datasets have their own terms. Carry the attribution with any figure or table built on
them.

*Table: Input datasets, their licence or terms, and the attribution to show with derived results;
no units.*

| Dataset | Used for | Licence / attribution |
|---|---|---|
| NHC ATCF best tracks | Tracks, wind radii, the stochastic model | US public domain; credit NOAA National Hurricane Center |
| CLIMADA LitPop | Exposure for calibration and examples | See the CLIMADA documentation; cite Eberenz et al. (2020) |
| OpenStreetMap | Data-centre site locations | © OpenStreetMap contributors, ODbL |

The models NatCat implements should be cited too; each methodology page lists its references,
for example Emanuel (2011) for the damage function.
