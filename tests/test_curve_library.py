"""Tests for natcat.vulnerability.curve_library."""

from __future__ import annotations

import gc
import logging
import textwrap
import weakref

import numpy as np
import pandas as pd
import pytest

from natcat.exposure import Coverage, Portfolio, synthetic_portfolio
from natcat.exposure.oed import MODEL_CLASSES
from natcat.hazards import TropicalCycloneHazard
from natcat.loss import LossCalculator
from natcat.vulnerability import (
    CALIBRATED_PARAMS,
    EMANUEL_CALIBRATED_PARAMS,
    Curve,
    CurveLibrary,
    EmanuelVulnerability,
    LibraryVulnerability,
    ModifierTable,
    ValueDependentVulnerability,
    WindVulnerability,
    curve_library,
)
from natcat.vulnerability.curve_library import (
    DEFAULT_LIBRARY_DIR,
    ENV_CURVES,
    FALLBACK_CURVE_ID,
)

MINIMAL_LIBRARY = textwrap.dedent(
    """
    schema_version: 1
    library_version: "test-1"
    peril: WTC
    intensity: {measure: wind_speed_1min_10m, unit: kt}
    curves:
      - id: test.building.RES
        model_class: RES
        coverage: 1
        component: building
        form: logistic
        params: {threshold: 40, v50: 100, k: 0.12, scale: 1.0}
        uncertainty: {family: beta, cv: 0.5}
        source: "unit test"
        version: "0.1-placeholder"
        notes: ""
    """
)


def write_library(directory, text: str, name: str = "curves.yaml"):
    """Write a YAML library into ``directory`` and return its path."""
    path = directory / name
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def library() -> CurveLibrary:
    """The packaged WTC library."""
    return CurveLibrary.load()


@pytest.fixture(scope="module")
def model(library: CurveLibrary) -> LibraryVulnerability:
    """Deterministic vulnerability model over the packaged library."""
    return LibraryVulnerability(library)


def res_portfolio(n: int = 2, **columns) -> Portfolio:
    """A tiny RES portfolio with optional extra OED columns."""
    data = {
        "LocNumber": np.arange(1, n + 1),
        "Latitude": np.full(n, 30.0),
        "Longitude": np.full(n, -85.0),
        "BuildingTIV": np.full(n, 1e6),
        "ContentsTIV": np.full(n, 5e5),
        "OccupancyCode": np.full(n, 1050),
    }
    data.update(columns)
    return Portfolio(pd.DataFrame(data))


# -- curve evaluation ------------------------------------------------------
def test_logistic_matches_wind_vulnerability():
    curve = Curve(
        id="c",
        model_class="RES",
        coverage=1,
        form="logistic",
        params={"threshold": 40.0, "v50": 100.0, "k": 0.12, "scale": 1.0},
    )
    winds = np.linspace(0.0, 200.0, 41)
    expected = WindVulnerability("Frame").damage_ratio(winds)
    np.testing.assert_allclose(curve.mdr(winds), expected, rtol=0, atol=0)


def test_logistic_scale_caps_the_curve():
    curve = Curve(
        id="c",
        model_class="COM",
        coverage=1,
        form="logistic",
        params={"threshold": 40.0, "v50": 125.0, "k": 0.10, "scale": 0.8},
    )
    assert float(curve.mdr(1000.0)) == pytest.approx(0.8)


def test_emanuel_form_matches_the_calibrated_model(library: CurveLibrary):
    curve = library.get_by_id(FALLBACK_CURVE_ID)
    assert curve.form == "emanuel"
    winds = np.linspace(0.0, 180.0, 37)
    tiv = np.logspace(4.0, 9.0, 37)
    expected = EmanuelVulnerability.calibrated().damage_ratio(winds, tiv=tiv)
    np.testing.assert_array_equal(curve.mdr(winds, tiv=tiv), expected)


def test_emanuel_form_is_the_cubic_sigmoid():
    """The form is evaluated through EmanuelVulnerability, value dependence included."""
    curve = Curve(
        id="c",
        model_class="UNK",
        coverage=1,
        form="emanuel",
        params={"v_thresh_kt": 45.0, "v_half_kt": 150.0, "v_half_slope": 12.0},
    )
    winds = np.linspace(0.0, 250.0, 51)
    tiv = np.logspace(4.0, 9.0, 51)
    model = EmanuelVulnerability(v_thresh_kt=45.0, v_half_kt=150.0, v_half_slope=12.0)
    np.testing.assert_array_equal(curve.mdr(winds, tiv=tiv), model.damage_ratio(winds, tiv=tiv))
    # Zero up to the threshold, saturating at one.
    assert float(curve.mdr(45.0, tiv=1e7)) == 0.0
    assert float(curve.mdr(1e5, tiv=1e7)) == pytest.approx(1.0)


def test_emanuel_params_are_the_calibrated_ones(library: CurveLibrary):
    params = library.get_by_id(FALLBACK_CURVE_ID).params
    assert {k: float(v) for k, v in params.items()} == EMANUEL_CALIBRATED_PARAMS


def test_value_logistic_matches_the_value_dependent_model():
    """The legacy form stays fully supported, on its legacy parameters."""
    curve = Curve(
        id="legacy",
        model_class="UNK",
        coverage=1,
        form="value_logistic",
        params=dict(CALIBRATED_PARAMS),
    )
    winds = np.linspace(0.0, 180.0, 37)
    tiv = np.logspace(4.0, 9.0, 37)
    expected = ValueDependentVulnerability(**CALIBRATED_PARAMS).damage_ratio(winds, tiv=tiv)
    np.testing.assert_array_equal(curve.mdr(winds, tiv=tiv), expected)


def test_table_form_interpolates_and_clamps():
    curve = Curve(
        id="c",
        model_class="IND",
        coverage=1,
        form="table",
        params={"x": [50.0, 100.0, 150.0], "y": [0.0, 0.4, 0.9]},
    )
    assert curve.mdr([25.0, 75.0, 125.0, 200.0]).tolist() == [0.0, 0.2, 0.65, 0.9]


def test_derived_form_needs_a_parent():
    curve = Curve(
        id="c", model_class="RES", coverage=3, form="derived", derived_from="p", params={"a": 1.1}
    )
    with pytest.raises(ValueError, match="needs parent_mdr"):
        curve.mdr([100.0])


def test_derived_form_is_capped():
    curve = Curve(
        id="c",
        model_class="RES",
        coverage=3,
        form="derived",
        derived_from="p",
        params={"a": 2.0, "b": 1.0, "cap": 0.8},
    )
    assert curve.mdr([0.0, 0.0], parent_mdr=[0.2, 0.9]).tolist() == [0.4, 0.8]


def test_unknown_form_raises():
    curve = Curve(id="c", model_class="RES", coverage=1, form="gaussian", params={})
    with pytest.raises(ValueError, match="unknown form"):
        curve.mdr([100.0])


def test_curve_flags_placeholder_version():
    assert Curve(
        id="c", model_class="RES", coverage=1, form="logistic", version="0.1-placeholder"
    ).is_placeholder
    assert not Curve(
        id="c", model_class="RES", coverage=1, form="logistic", version="1.0"
    ).is_placeholder


def test_curve_cv_is_none_without_uncertainty():
    assert Curve(id="c", model_class="RES", coverage=1, form="logistic").cv is None


# -- loading, validation, provenance ---------------------------------------
def test_packaged_library_loads(library: CurveLibrary):
    assert library.schema_version == 1
    assert library.intensity["unit"] == "kt"
    assert FALLBACK_CURVE_ID in library.curve_ids
    assert len(library) == len(library.curve_ids)


def test_intensity_records_the_exposure_convention(library: CurveLibrary):
    """The hazard is a best-track wind with no terrain adjustment; Hazus assumes open terrain."""
    exposure = library.intensity["exposure"]
    assert "no terrain adjustment" in exposure
    assert "open terrain" in exposure


def test_env_override_is_used(tmp_path, monkeypatch):
    write_library(tmp_path, MINIMAL_LIBRARY)
    monkeypatch.setenv(ENV_CURVES, str(tmp_path))
    loaded = CurveLibrary.load()
    assert loaded.version == "test-1"
    assert loaded.curve_ids == ("test.building.RES",)


def test_env_override_accepts_a_single_file(tmp_path, monkeypatch):
    path = write_library(tmp_path, MINIMAL_LIBRARY)
    monkeypatch.setenv(ENV_CURVES, str(path))
    assert CurveLibrary.load().version == "test-1"


def test_explicit_path_beats_the_environment(tmp_path, monkeypatch):
    write_library(tmp_path, MINIMAL_LIBRARY)
    monkeypatch.setenv(ENV_CURVES, str(tmp_path))
    assert CurveLibrary.load().version == "test-1"
    assert CurveLibrary.load(DEFAULT_LIBRARY_DIR).version != "test-1"


def test_missing_library_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="not found"):
        CurveLibrary.load(tmp_path / "nope.yaml")


def test_empty_directory_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="No \\*.yaml"):
        CurveLibrary.load(tmp_path)


def without_key(text: str, key: str) -> str:
    """Drop the line declaring ``key`` from a YAML library."""
    return "\n".join(line for line in text.splitlines() if not line.strip().startswith(f"{key}:"))


def test_missing_source_raises(tmp_path):
    write_library(tmp_path, without_key(MINIMAL_LIBRARY, "source"))
    with pytest.raises(ValueError, match="missing required key"):
        CurveLibrary.load(tmp_path)


def test_empty_notes_are_allowed_but_the_key_is_required(tmp_path):
    assert CurveLibrary.load(write_library(tmp_path, MINIMAL_LIBRARY)).curves[0].notes == ""
    write_library(tmp_path, without_key(MINIMAL_LIBRARY, "notes"), name="broken.yaml")
    with pytest.raises(ValueError, match="notes"):
        CurveLibrary.load(tmp_path / "broken.yaml")


def test_duplicate_ids_raise(tmp_path):
    curve_block = MINIMAL_LIBRARY.split("curves:\n", 1)[1]
    write_library(tmp_path, MINIMAL_LIBRARY + curve_block)
    with pytest.raises(ValueError, match="Duplicate curve id"):
        CurveLibrary.load(tmp_path / "curves.yaml")


def test_unresolved_derived_from_raises(tmp_path):
    text = MINIMAL_LIBRARY + textwrap.indent(
        textwrap.dedent(
            """
            - id: test.contents.RES
              model_class: RES
              coverage: 3
              form: derived
              derived_from: does.not.exist
              params: {a: 1.1, b: 1.0, cap: 1.0}
              source: "unit test"
              version: "0.1-placeholder"
              notes: ""
            """
        ).strip(),
        "  ",
    )
    write_library(tmp_path, text)
    with pytest.raises(ValueError, match="which is not"):
        CurveLibrary.load(tmp_path)


def test_unknown_model_class_raises(tmp_path):
    write_library(tmp_path, MINIMAL_LIBRARY.replace("model_class: RES", "model_class: CASTLE"))
    with pytest.raises(ValueError, match="unknown model_class"):
        CurveLibrary.load(tmp_path)


def test_modifier_on_a_value_logistic_curve_is_rejected(tmp_path):
    text = textwrap.dedent(
        """
        schema_version: 1
        library_version: "test-2"
        peril: WTC
        curves:
          - id: wtc.fallback.UNK
            model_class: UNK
            coverage: 1
            form: value_logistic
            params: {threshold_kt: 34.0, v50_ref: 80.0, v50_slope: 19.7, k: 0.08, scale: 0.53}
            source: "unit test"
            version: "1.0"
            notes: ""
        modifiers:
          - id: bad.mod
            applies_to: ["wtc.*"]
            key: YearBuilt
            kind: piecewise
            table: [{min: 1, max: 1994, factor: 1.25}]
            source: "unit test"
            version: "0.1-placeholder"
            notes: ""
        """
    )
    write_library(tmp_path, text)
    with pytest.raises(ValueError, match="must not apply"):
        CurveLibrary.load(tmp_path)


def test_modifier_on_an_emanuel_curve_is_rejected(tmp_path):
    """The calibrated aggregate curve carries the effect already, whatever its form."""
    text = textwrap.dedent(
        """
        schema_version: 1
        library_version: "test-2"
        peril: WTC
        curves:
          - id: wtc.fallback.UNK
            model_class: UNK
            coverage: 1
            form: emanuel
            params: {v_thresh_kt: 50.0, v_half_kt: 163.0, v_half_slope: 0.0}
            source: "unit test"
            version: "2.0"
            notes: ""
        modifiers:
          - id: bad.mod
            applies_to: ["wtc.*"]
            key: YearBuilt
            kind: piecewise
            table: [{min: 1, max: 1994, factor: 1.25}]
            source: "unit test"
            version: "0.1-placeholder"
            notes: ""
        """
    )
    write_library(tmp_path, text)
    with pytest.raises(ValueError, match="must not apply"):
        CurveLibrary.load(tmp_path)


def test_the_packaged_fallback_has_no_modifier(library: CurveLibrary):
    assert library.modifiers_for(FALLBACK_CURVE_ID) == []


def test_unknown_top_level_keys_survive_on_extra(tmp_path):
    text = MINIMAL_LIBRARY + textwrap.dedent(
        """
    datacentre:
      value_split: {other_is_mande: true, f_env: 0.55, f_me: 0.45}
    """
    )
    write_library(tmp_path, text)
    loaded = CurveLibrary.load(tmp_path)
    assert loaded.extra["datacentre"]["value_split"]["f_env"] == 0.55


def test_several_files_merge_and_join_versions(tmp_path):
    write_library(tmp_path, MINIMAL_LIBRARY, name="a_curves.yaml")
    second = (
        MINIMAL_LIBRARY.replace("test-1", "test-2")
        .replace("test.building.RES", "test.building.COM")
        .replace("model_class: RES", "model_class: COM")
    )
    write_library(tmp_path, second, name="b_curves.yaml")
    loaded = CurveLibrary.load(tmp_path)
    assert loaded.version == "test-1+test-2"
    assert set(loaded.curve_ids) == {"test.building.RES", "test.building.COM"}


def test_yml_files_are_loaded_too(tmp_path):
    """A library directory is glob-ed for both spellings; .yml used to be invisible."""
    write_library(tmp_path, MINIMAL_LIBRARY, name="a_curves.yml")
    second = (
        MINIMAL_LIBRARY.replace("test-1", "test-2")
        .replace("test.building.RES", "test.building.COM")
        .replace("model_class: RES", "model_class: COM")
    )
    write_library(tmp_path, second, name="b_curves.yaml")
    loaded = CurveLibrary.load(tmp_path)
    assert set(loaded.curve_ids) == {"test.building.RES", "test.building.COM"}
    assert loaded.version == "test-1+test-2"


def test_missing_library_version_raises(tmp_path):
    write_library(tmp_path, without_key(MINIMAL_LIBRARY, "library_version"), name="nameless.yaml")
    with pytest.raises(ValueError, match="nameless.yaml"):
        CurveLibrary.load(tmp_path)


def test_unsupported_schema_version_raises(tmp_path):
    write_library(tmp_path, MINIMAL_LIBRARY.replace("schema_version: 1", "schema_version: 7"))
    with pytest.raises(ValueError, match="schema_version 7"):
        CurveLibrary.load(tmp_path)


def test_conflicting_schema_versions_name_both_files(tmp_path, monkeypatch):
    monkeypatch.setattr(curve_library, "SUPPORTED_SCHEMA_VERSIONS", frozenset({1, 2}))
    write_library(tmp_path, MINIMAL_LIBRARY, name="a_curves.yaml")
    second = (
        MINIMAL_LIBRARY.replace("schema_version: 1", "schema_version: 2")
        .replace("test.building.RES", "test.building.COM")
        .replace("model_class: RES", "model_class: COM")
    )
    write_library(tmp_path, second, name="b_curves.yaml")
    with pytest.raises(ValueError, match="a_curves.yaml and b_curves.yaml") as error:
        CurveLibrary.load(tmp_path)
    assert "schema" in str(error.value)


def test_conflicting_intensity_blocks_name_both_files(tmp_path):
    """Curves merged from files that disagree about the hazard are not one library."""
    write_library(tmp_path, MINIMAL_LIBRARY, name="a_curves.yaml")
    second = (
        MINIMAL_LIBRARY.replace("unit: kt", "unit: mph")
        .replace("test.building.RES", "test.building.COM")
        .replace("model_class: RES", "model_class: COM")
    )
    write_library(tmp_path, second, name="b_curves.yaml")
    with pytest.raises(ValueError, match="a_curves.yaml and b_curves.yaml"):
        CurveLibrary.load(tmp_path)


def test_identical_intensity_blocks_merge_quietly(tmp_path):
    write_library(tmp_path, MINIMAL_LIBRARY, name="a_curves.yaml")
    second = MINIMAL_LIBRARY.replace("test.building.RES", "test.building.COM").replace(
        "model_class: RES", "model_class: COM"
    )
    write_library(tmp_path, second, name="b_curves.yaml")
    assert CurveLibrary.load(tmp_path).intensity["unit"] == "kt"


def test_a_duplicated_top_level_block_names_both_files(tmp_path):
    """Two `datacentre:` blocks used to merge last-one-wins, silently."""
    extra = "\ndatacentre:\n  value_split: {envelope: 0.55, mande: 0.45}\n"
    write_library(tmp_path, MINIMAL_LIBRARY + extra, name="a_curves.yaml")
    second = (
        MINIMAL_LIBRARY.replace("test.building.RES", "test.building.COM").replace(
            "model_class: RES", "model_class: COM"
        )
        + extra
    )
    write_library(tmp_path, second, name="b_curves.yaml")
    with pytest.raises(ValueError, match="a_curves.yaml and b_curves.yaml") as error:
        CurveLibrary.load(tmp_path)
    assert "datacentre" in str(error.value)


# -- per-form parameter validation -----------------------------------------
@pytest.mark.parametrize("dropped", ["threshold", "v50", "k", "scale"])
def test_a_logistic_curve_needs_all_four_parameters(tmp_path, dropped: str):
    params = {"threshold": 40, "v50": 100, "k": 0.12, "scale": 1.0}
    del params[dropped]
    text = MINIMAL_LIBRARY.replace(
        "params: {threshold: 40, v50: 100, k: 0.12, scale: 1.0}", f"params: {params}"
    )
    write_library(tmp_path, text)
    with pytest.raises(ValueError, match="test.building.RES") as error:
        CurveLibrary.load(tmp_path)
    assert dropped in str(error.value)


def test_a_value_logistic_curve_needs_its_five_parameters(tmp_path):
    text = MINIMAL_LIBRARY.replace("form: logistic", "form: value_logistic")
    write_library(tmp_path, text)
    with pytest.raises(ValueError, match="threshold_kt"):
        CurveLibrary.load(tmp_path)


@pytest.mark.parametrize("dropped", ["v_thresh_kt", "v_half_kt", "v_half_slope"])
def test_an_emanuel_curve_needs_its_three_parameters(tmp_path, dropped):
    params = {"v_thresh_kt": 50.0, "v_half_kt": 163.0, "v_half_slope": 0.0}
    params.pop(dropped)
    text = MINIMAL_LIBRARY.replace("form: logistic", "form: emanuel").replace(
        "params: {threshold: 40, v50: 100, k: 0.12, scale: 1.0}", f"params: {params}"
    )
    write_library(tmp_path, text)
    with pytest.raises(ValueError, match="test.building.RES") as error:
        CurveLibrary.load(tmp_path)
    assert dropped in str(error.value)


def derived_curve(params: str, derived_from: str = "test.building.RES") -> str:
    """MINIMAL_LIBRARY plus a derived curve with the given params block."""
    return MINIMAL_LIBRARY + textwrap.indent(
        textwrap.dedent(
            f"""
            - id: test.contents.RES
              model_class: RES
              coverage: 3
              form: derived
              derived_from: {derived_from}
              params: {params}
              source: "unit test"
              version: "0.1-placeholder"
              notes: ""
            """
        ).strip(),
        "  ",
    )


def test_a_derived_curve_needs_a_b_and_cap(tmp_path):
    write_library(tmp_path, derived_curve("{a: 1.1}"))
    with pytest.raises(ValueError, match="test.contents.RES") as error:
        CurveLibrary.load(tmp_path)
    assert "'b'" in str(error.value) and "'cap'" in str(error.value)


def test_a_derived_curve_needs_a_parent(tmp_path):
    text = derived_curve("{a: 1.1, b: 1.0, cap: 1.0}").replace(
        "derived_from: test.building.RES", "derived_from:"
    )
    write_library(tmp_path, text)
    with pytest.raises(ValueError, match="no 'derived_from'"):
        CurveLibrary.load(tmp_path)


def table_curve(params: str) -> str:
    """MINIMAL_LIBRARY with its one curve turned into a table."""
    return MINIMAL_LIBRARY.replace("form: logistic", "form: table").replace(
        "params: {threshold: 40, v50: 100, k: 0.12, scale: 1.0}", f"params: {params}"
    )


def test_a_table_curve_needs_x_and_y(tmp_path):
    write_library(tmp_path, table_curve("{x: [50, 100]}"))
    with pytest.raises(ValueError, match="test.building.RES") as error:
        CurveLibrary.load(tmp_path)
    assert "'y'" in str(error.value)


def test_a_table_curve_needs_matching_lengths(tmp_path):
    write_library(tmp_path, table_curve("{x: [50, 100, 150], y: [0.0, 0.5]}"))
    with pytest.raises(ValueError, match="same length"):
        CurveLibrary.load(tmp_path)


def test_a_table_curve_needs_at_least_two_points(tmp_path):
    write_library(tmp_path, table_curve("{x: [50], y: [0.1]}"))
    with pytest.raises(ValueError, match="at least 2"):
        CurveLibrary.load(tmp_path)


def test_placeholder_warning_lists_the_curves(tmp_path, caplog):
    write_library(tmp_path, MINIMAL_LIBRARY)
    with caplog.at_level(logging.WARNING, logger="natcat.vulnerability.curve_library"):
        CurveLibrary.load(tmp_path)
    assert "placeholder" in caplog.text
    assert "test.building.RES" in caplog.text


def test_packaged_curves_are_all_sourced():
    """WP6 replaced every placeholder *curve*; the tier modifier is the last one left."""
    frame = CurveLibrary.load().provenance()
    curves = frame[frame["kind"] == "curve"]
    assert not curves["placeholder"].any(), sorted(curves.loc[curves["placeholder"], "id"])
    assert not curves["source"].str.contains("TODO").any()
    assert frame["source"].str.len().gt(0).all()
    assert frame["notes"].str.len().gt(0).all()


def test_placeholder_warning_covers_modifiers_too(caplog):
    """A placeholder modifier scales an evidence-based curve by a made-up factor."""
    with caplog.at_level(logging.WARNING, logger="natcat.vulnerability.curve_library"):
        loaded = CurveLibrary.load()
    assert "wtc.mod.dc.tier" in caplog.text
    assert loaded.placeholder_ids == ("wtc.mod.dc.tier",)


def test_provenance_covers_curves_and_modifiers(library: CurveLibrary):
    frame = library.provenance()
    assert len(frame) == len(library.curves) + len(library.modifiers)
    assert list(frame.columns) == [
        "id",
        "kind",
        "model_class",
        "coverage",
        "component",
        "form",
        "version",
        "source",
        "notes",
        "placeholder",
    ]
    assert frame["source"].str.len().gt(0).all()
    assert not bool(frame.loc[frame["id"] == FALLBACK_CURVE_ID, "placeholder"].iloc[0])

    modifiers = frame[frame["kind"] == "modifier"]
    assert set(modifiers["id"]) == {m.id for m in library.modifiers}
    assert bool(modifiers.loc[modifiers["id"] == "wtc.mod.dc.tier", "placeholder"].iloc[0])
    # A modifier has no model class or coverage; `form` carries its kind instead.
    assert modifiers["model_class"].isna().all()
    assert set(modifiers["form"]) <= {"lookup", "piecewise"}


# -- the fallback chain ----------------------------------------------------
def evaluate(library: CurveLibrary, curve: Curve, wind: float = 120.0, tiv: float = 1e6):
    """Evaluate a curve the way the model does, resolving a derived curve's real parent."""
    if curve.form == "derived":
        parent = library.get_by_id(str(curve.derived_from))
        return curve.mdr(wind, parent_mdr=evaluate(library, parent, wind, tiv))
    return curve.mdr(wind, tiv=tiv)


@pytest.mark.parametrize("model_class", MODEL_CLASSES)
@pytest.mark.parametrize("coverage", [1, 2, 3])
def test_every_model_class_resolves(library: CurveLibrary, model_class: str, coverage: int):
    """Coverage 4 is excluded on purpose: BI is a downtime model, not a damage curve."""
    curve = library.get("WTC", model_class, coverage)
    assert isinstance(curve, Curve)
    ratios = evaluate(library, curve)
    assert np.isfinite(ratios).all()
    assert np.all((ratios >= 0.0) & (ratios <= 1.0))


@pytest.mark.parametrize("model_class", MODEL_CLASSES)
def test_coverage_four_has_no_curve(library: CurveLibrary, model_class: str):
    """The calibrated building fallback must not be charged to business interruption."""
    with pytest.raises(KeyError, match="coverage=4"):
        library.get("WTC", model_class, 4)


def test_the_data_centre_reaches_coverage_four_through_its_downtime_model(library: CurveLibrary):
    """DC business interruption comes from DataCentreModel, not from a coverage-4 curve."""
    assert library.get("WTC", "DC", 2, component="me_yard").id == "wtc.me.DC.yard"
    with pytest.raises(KeyError, match="downtime model"):
        library.get("WTC", "DC", 4, component="it")


def test_the_fallback_curve_is_only_a_building_and_other_proxy(library: CurveLibrary):
    """It is a calibrated coverage-1 relation: contents get their own UNK curve."""
    assert library.get("WTC", "RES", 2).id == FALLBACK_CURVE_ID
    assert library.get("WTC", "UNK", 1).id == FALLBACK_CURVE_ID
    assert library.get("WTC", "UNK", 3).id == "wtc.contents.UNK"


def test_unknown_contents_derive_from_the_calibrated_curve(library: CurveLibrary):
    curve = library.get_by_id("wtc.contents.UNK")
    assert (curve.model_class, curve.coverage, curve.form) == ("UNK", 3, "derived")
    assert curve.derived_from == FALLBACK_CURVE_ID
    # The research offers no relation for an unknown occupancy, so the Hazus
    # commercial one is reused as the stated assumption; the notes say so.
    commercial = library.get_by_id("wtc.contents.COM")
    assert {k: curve.params[k] for k in ("a", "b", "cap")} == {
        k: commercial.params[k] for k in ("a", "b", "cap")
    }
    assert curve.cv == commercial.cv
    assert curve.version == "0.5-low-confidence"
    assert "ASSUMPTION" in curve.source


def test_fallback_chain_prefers_the_specific_curve(library: CurveLibrary):
    assert library.get("WTC", "RES", 1).id == "wtc.building.RES"
    assert library.get("WTC", "DC", 2, component="me_yard").id == "wtc.me.DC.yard"
    assert library.get("WTC", "DC", 1, component="envelope").id == "wtc.building.DC.envelope"
    assert library.get("WTC", "DC", 3, component="it").id == "wtc.contents.DC.it"


def test_unknown_component_falls_back_to_the_coverage(library: CurveLibrary):
    assert library.get("WTC", "RES", 1, component="roof").id == "wtc.building.RES"


def test_unknown_model_class_falls_back_to_the_calibrated_curve(library: CurveLibrary):
    assert library.get("WTC", "ZZZ", 1).id == FALLBACK_CURVE_ID
    assert library.get("WTC", "ZZZ", 3).id == "wtc.contents.UNK"


def test_get_by_id_raises_for_an_unknown_id(library: CurveLibrary):
    with pytest.raises(KeyError, match="No curve"):
        library.get_by_id("wtc.not.here")


# -- modifiers -------------------------------------------------------------
def test_modifier_applies_by_glob(library: CurveLibrary):
    # One year-built table per model class: the code-era effect differs too much
    # between residential, commercial and pre-engineered metal to share a table.
    assert [m.id for m in library.modifiers_for("wtc.building.COM")] == ["wtc.mod.year_built.COM"]
    assert [m.id for m in library.modifiers_for("wtc.building.RES")] == ["wtc.mod.year_built.RES"]
    assert [m.id for m in library.modifiers_for("wtc.building.IND")] == ["wtc.mod.year_built.IND"]
    assert library.modifiers_for(FALLBACK_CURVE_ID) == []
    assert [m.id for m in library.modifiers_for("wtc.me.DC.yard")] == ["wtc.mod.dc.tier"]


def test_the_tier_modifier_is_the_only_placeholder_left(library: CurveLibrary):
    """WP6 found nothing tying Uptime tier to the wind capacity of outdoor plant."""
    assert [m.id for m in library.modifiers if m.is_placeholder] == ["wtc.mod.dc.tier"]


def test_the_data_centre_envelope_has_no_year_built_modifier(library: CurveLibrary):
    """The DC envelope curve is already conditioned on a hardened, post-2002 attribute set."""
    assert library.modifiers_for("wtc.building.DC.envelope") == []


def test_lookup_modifier_maps_values_and_ignores_missing():
    modifier = ModifierTable(
        id="m",
        applies_to=("wtc.me.DC.yard",),
        key="NatCatTier",
        kind="lookup",
        table={1: 1.15, 4: 0.85},
        source="unit test",
        version="0.1-placeholder",
        notes="",
    )
    assert modifier.factor([1, 4, 2, np.nan]).tolist() == [1.15, 0.85, 1.0, 1.0]


def test_unknown_modifier_kind_raises():
    modifier = ModifierTable(
        id="m", applies_to=("*",), key="YearBuilt", kind="spline", table={}, source="s", version="v"
    )
    with pytest.raises(ValueError, match="unknown kind"):
        modifier.factor([1990])


def test_year_built_modifier_shifts_the_damage_ratio(model: LibraryVulnerability):
    portfolio = res_portfolio(4, YearBuilt=[1980, 1998, 2010, 0])
    winds = np.full(4, 90.0)
    ratios = model.coverage_damage_ratio(winds, portfolio, Coverage.BUILDING)
    base = float(model.library.get_by_id("wtc.building.RES").mdr(90.0))
    assert ratios[0] == pytest.approx(base * 1.45)
    assert ratios[1] == pytest.approx(base * 1.00)
    assert ratios[2] == pytest.approx(base * 0.35)
    assert ratios[3] == pytest.approx(base), "YearBuilt 0 must not be modified"


def test_year_built_modifier_is_per_model_class(model: LibraryVulnerability):
    """Commercial has two code bands, residential three, and the factors differ."""
    commercial = res_portfolio(2, OccupancyCode=np.full(2, 1100), YearBuilt=[1998, 2010])
    winds = np.full(2, 90.0)
    ratios = model.coverage_damage_ratio(winds, commercial, Coverage.BUILDING)
    base = float(model.library.get_by_id("wtc.building.COM").mdr(90.0))
    assert ratios[0] == pytest.approx(base * 1.40)
    assert ratios[1] == pytest.approx(base * 0.55)

    residential = res_portfolio(1, YearBuilt=[1998])
    res_base = float(model.library.get_by_id("wtc.building.RES").mdr(90.0))
    res_ratio = model.coverage_damage_ratio(np.full(1, 90.0), residential, Coverage.BUILDING)
    assert res_ratio[0] == pytest.approx(res_base * 1.00)


def test_year_built_modifier_never_touches_the_fallback(model: LibraryVulnerability):
    legacy = synthetic_portfolio(20, seed=3)
    with_year = Portfolio.from_dataframe(legacy.assign(YearBuilt=1980))
    without = Portfolio.from_dataframe(legacy)
    winds = np.full(20, 120.0)
    np.testing.assert_array_equal(
        model.coverage_damage_ratio(winds, with_year, Coverage.BUILDING),
        model.coverage_damage_ratio(winds, without, Coverage.BUILDING),
    )


def test_missing_modifier_column_is_a_no_op(model: LibraryVulnerability):
    portfolio = res_portfolio(2)
    ratios = model.coverage_damage_ratio(np.full(2, 90.0), portfolio, Coverage.BUILDING)
    base = float(model.library.get_by_id("wtc.building.RES").mdr(90.0))
    assert ratios.tolist() == pytest.approx([base, base])


def test_tier_modifier_reads_the_extension_column(model: LibraryVulnerability):
    portfolio = Portfolio(
        pd.DataFrame(
            {
                "LocNumber": [1, 2],
                "Latitude": [30.0, 30.0],
                "Longitude": [-85.0, -85.0],
                "BuildingTIV": [1e7, 1e7],
                "OtherTIV": [5e6, 5e6],
                "OccupancyCode": [2306, 2306],
                "NatCatTier": [1.0, 4.0],
            }
        )
    )
    ratios = model.coverage_damage_ratio(
        np.full(2, 95.0), portfolio, Coverage.OTHER, component="me_yard"
    )
    base = float(model.library.get_by_id("wtc.me.DC.yard").mdr(95.0))
    assert ratios[0] == pytest.approx(base * 1.15)
    assert ratios[1] == pytest.approx(base * 0.85)


# -- LibraryVulnerability --------------------------------------------------
def test_coverage_damage_ratio_picks_a_curve_per_model_class(model: LibraryVulnerability):
    portfolio = Portfolio(
        pd.DataFrame(
            {
                "LocNumber": [1, 2, 3],
                "Latitude": [30.0] * 3,
                "Longitude": [-85.0] * 3,
                "BuildingTIV": [1e6] * 3,
                "OccupancyCode": [1050, 1100, 1150],
            }
        )
    )
    ratios = model.coverage_damage_ratio(np.full(3, 120.0), portfolio, Coverage.BUILDING)
    library = model.library
    assert ratios[0] == pytest.approx(float(library.get_by_id("wtc.building.RES").mdr(120.0)))
    assert ratios[1] == pytest.approx(float(library.get_by_id("wtc.building.COM").mdr(120.0)))
    assert ratios[2] == pytest.approx(float(library.get_by_id("wtc.building.IND").mdr(120.0)))


def test_derived_contents_follow_the_building_curve(model: LibraryVulnerability):
    portfolio = res_portfolio(3)
    winds = np.array([60.0, 110.0, 160.0])
    building = model.coverage_damage_ratio(winds, portfolio, Coverage.BUILDING)
    contents = model.coverage_damage_ratio(winds, portfolio, Coverage.CONTENTS)
    params = model.library.get_by_id("wtc.contents.RES").params
    expected = np.minimum(params["cap"], params["a"] * building ** params["b"])
    np.testing.assert_allclose(contents, expected)
    # The Hazus contents relation is convex (b > 1): contents damage lags the
    # building at light damage and overtakes it once the envelope is open, so
    # only monotonicity and the cap are universal.
    assert np.all(np.diff(contents) >= -1e-12)
    assert np.all(contents <= params["cap"] + 1e-12)
    assert contents[0] < building[0]
    assert contents[-1] > building[-1]


def test_mask_returns_zeros_outside(model: LibraryVulnerability):
    portfolio = res_portfolio(4)
    mask = np.array([True, False, True, False])
    ratios = model.coverage_damage_ratio(np.full(4, 120.0), portfolio, Coverage.BUILDING, mask=mask)
    assert np.all(ratios[~mask] == 0.0)
    assert np.all(ratios[mask] > 0.0)


def test_scalar_intensity_is_broadcast(model: LibraryVulnerability):
    portfolio = res_portfolio(3)
    ratios = model.coverage_damage_ratio(120.0, portfolio, Coverage.BUILDING)
    assert ratios.shape == (3,)
    assert len(set(ratios.tolist())) == 1


def test_wrong_length_intensity_raises(model: LibraryVulnerability):
    with pytest.raises(ValueError, match="intensity must have length 3"):
        model.coverage_damage_ratio(np.zeros(2), res_portfolio(3), Coverage.BUILDING)


def test_wrong_length_mask_raises(model: LibraryVulnerability):
    with pytest.raises(ValueError, match="mask must have length 3"):
        model.coverage_damage_ratio(np.zeros(3), res_portfolio(3), 1, mask=np.ones(2, dtype=bool))


def test_empty_portfolio_gives_an_empty_result(model: LibraryVulnerability):
    empty = Portfolio.from_records(LocNumber=[], Latitude=[], Longitude=[], BuildingTIV=[])
    assert model.coverage_damage_ratio(np.zeros(0), empty, Coverage.BUILDING).shape == (0,)


def test_curve_index_is_cached(model: LibraryVulnerability):
    fresh = LibraryVulnerability(model.library)
    portfolio = res_portfolio(3)
    fresh.coverage_damage_ratio(np.full(3, 100.0), portfolio, Coverage.BUILDING)
    assert (weakref.ref(portfolio), 1, None) in fresh._index_cache
    fresh.coverage_damage_ratio(np.full(3, 100.0), portfolio, Coverage.BUILDING)
    assert len(fresh._index_cache) == 1


def test_curve_index_cache_does_not_keep_the_portfolio_alive(model: LibraryVulnerability):
    """An event-set run resolves many portfolios; the cache must not pile them up."""
    fresh = LibraryVulnerability(model.library)
    portfolio = res_portfolio(3)
    fresh.coverage_damage_ratio(np.full(3, 100.0), portfolio, Coverage.BUILDING)
    fresh.coverage_damage_ratio(np.full(3, 100.0), portfolio, Coverage.CONTENTS)
    assert len(fresh._index_cache) == 2
    reference = weakref.ref(portfolio)

    del portfolio
    gc.collect()

    assert reference() is None, "nothing else should be holding the portfolio"
    assert fresh._index_cache == {}


def test_unknown_portfolio_matches_the_calibrated_model(model: LibraryVulnerability):
    legacy = synthetic_portfolio(100, seed=3)
    portfolio = Portfolio.from_dataframe(legacy)
    assert set(portfolio.model_class) == {"UNK"}
    winds = np.linspace(20.0, 180.0, 100)
    expected = EmanuelVulnerability.calibrated().damage_ratio(winds, tiv=legacy["tiv"].to_numpy())
    np.testing.assert_array_equal(
        model.coverage_damage_ratio(winds, portfolio, Coverage.BUILDING), expected
    )


def test_back_compat_damage_ratio_matches_the_calibrated_model(model: LibraryVulnerability):
    """Bit-for-bit: the fallback chain must agree with the calibrated aggregate model."""
    winds = np.linspace(0.0, 200.0, 61)
    tiv = np.logspace(3.0, 9.0, 61)
    expected = EmanuelVulnerability.calibrated().damage_ratio(winds, tiv=tiv)
    np.testing.assert_array_equal(model.damage_ratio(winds, None, tiv=tiv), expected)
    # Same through a fresh model with no library handed in, and with the
    # construction argument the legacy interface still accepts and ignores.
    np.testing.assert_array_equal(
        LibraryVulnerability().damage_ratio(winds, np.full(61, "Frame"), tiv=tiv), expected
    )


# -- asymptotes ------------------------------------------------------------
def test_a_modifier_cannot_push_a_curve_past_its_asymptote(model: LibraryVulnerability):
    """`scale` says how much of the value wind can destroy at all; no vintage changes that."""
    curve = model.library.get_by_id("wtc.building.RES")
    assert curve.upper == curve.params["scale"] < 1.0
    portfolio = res_portfolio(2, YearBuilt=[1980, 2010])
    # Far above v50 the unmodified curve already sits at its scale, so the 1.45
    # pre-1995 factor would take it to 1.40 without the clip.
    ratios = model.coverage_damage_ratio(np.full(2, 400.0), portfolio, Coverage.BUILDING)
    assert ratios[0] == pytest.approx(curve.upper)
    assert ratios[1] < curve.upper


def test_curve_upper_is_the_form_asymptote(library: CurveLibrary):
    assert library.get_by_id("wtc.building.COM").upper == 0.767
    assert library.get_by_id("wtc.contents.COM").upper == 0.88
    # An aggregate curve carries its own implicit ceiling and is never modified.
    assert library.get_by_id(FALLBACK_CURVE_ID).upper == 1.0
    assert Curve(id="c", model_class="RES", coverage=1, form="table", params={}).upper == 1.0


def test_inside_the_legacy_loss_calculator(tiny_processed, model: LibraryVulnerability):
    portfolio = synthetic_portfolio(50, bounds=(25.5, 27.5, -80.6, -79.6), seed=3)
    hazard = TropicalCycloneHazard(tiny_processed)
    library_losses = LossCalculator(hazard, model).compute(portfolio)
    aggregate_losses = LossCalculator(hazard, EmanuelVulnerability.calibrated()).compute(portfolio)
    assert library_losses["loss"].sum() > 0.0
    np.testing.assert_array_equal(
        library_losses["loss"].to_numpy(), aggregate_losses["loss"].to_numpy()
    )


def test_library_vulnerability_is_not_calibratable(model: LibraryVulnerability):
    assert model.params == {}
    with pytest.raises(NotImplementedError, match="not calibratable"):
        model.with_params(v50=100.0)


def test_repr_mentions_the_version(model: LibraryVulnerability):
    assert model.library.version in repr(model)
    # The count spans curves and modifiers: the tier modifier is the one left.
    assert "1 placeholder" in repr(model.library)
