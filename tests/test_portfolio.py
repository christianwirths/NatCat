"""Tests for natcat.exposure.oed and .portfolio."""

from __future__ import annotations

import dataclasses
import logging
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from natcat.exposure import (
    Coverage,
    OEDCodes,
    Portfolio,
    synthetic_portfolio,
)
from natcat.exposure.oed import (
    construction_class,
    expand_perils,
    legacy_construction_code,
    occupancy_class,
)

DATA_DIR = Path(__file__).parent / "data"
OED_FIXTURE = DATA_DIR / "oed_loc_fixture.csv"


@pytest.fixture
def simple_frame() -> pd.DataFrame:
    """A minimal three-location OED frame."""
    return pd.DataFrame(
        {
            "LocNumber": ["1", "2", "3"],
            "Latitude": [30.0, 30.5, 31.0],
            "Longitude": [-85.0, -85.5, -86.0],
            "BuildingTIV": [1.0e6, 2.0e6, 3.0e6],
            "ContentsTIV": [5.0e5, 0.0, 1.0e6],
            "OccupancyCode": [1050, 1100, 1150],
            "ConstructionCode": [5050, 5100, 5200],
        }
    )


# -- oed code tables --------------------------------------------------------
def test_oed_codes_load_is_cached():
    assert OEDCodes.load() is OEDCodes.load()


def test_oed_codes_load_explicit_path_is_fresh(tmp_path):
    from natcat.exposure.oed import DEFAULT_CODES_PATH

    copy = tmp_path / "codes.yaml"
    copy.write_text(DEFAULT_CODES_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    codes = OEDCodes.load(copy)
    assert codes is not OEDCodes.load()
    assert codes.occupancy_map == OEDCodes.load().occupancy_map


def test_oed_codes_load_missing_path_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        OEDCodes.load(tmp_path / "nope.yaml")


def test_coverage_columns():
    codes = OEDCodes.load()
    assert codes.coverages[int(Coverage.BUILDING)].tiv == "BuildingTIV"
    assert codes.coverages[int(Coverage.ALL)].tiv is None
    assert codes.coverages[int(Coverage.BI)].ded == "LocDed4BI"
    assert codes.tiv_columns == ("BuildingTIV", "OtherTIV", "ContentsTIV", "BITIV")


def test_occupancy_class_exact_range_and_unknown():
    classes = occupancy_class([1150, 2306, 1100, 1123, 9999, None, np.nan])
    assert classes.tolist() == ["IND", "IND", "COM", "COM", "UNK", "UNK", "UNK"]


def test_occupancy_class_empty():
    assert occupancy_class([]).size == 0


def test_construction_class_map():
    classes = construction_class([5050, 5100, 5150, 5200, 5000, 5175, 9999])
    assert classes.tolist() == ["WOOD", "MASONRY", "RC", "STEEL", "UNK", "RC", "UNK"]


def test_expand_perils_groups_and_lists():
    assert expand_perils("WTC;WSS") == frozenset({"WTC", "WSS"})
    assert "WTC" in expand_perils("WW1")
    assert "WTC" in expand_perils("AA1")
    assert expand_perils("WSS") == frozenset({"WSS"})
    assert expand_perils(None) == frozenset()


def test_legacy_construction_code_is_case_insensitive():
    codes = legacy_construction_code(["Frame", "masonry", "STEEL"])
    assert codes.tolist() == [5050, 5100, 5200]
    assert codes.dtype == np.int64


def test_legacy_construction_code_warns_once(caplog):
    with caplog.at_level(logging.WARNING, logger="natcat.exposure.oed"):
        codes = legacy_construction_code(["Frame", "Adobe", "Straw", "Adobe", None])
    assert codes.tolist() == [5050, 5000, 5000, 5000, 5000]
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "Adobe" in warnings[0].getMessage()
    assert "Straw" in warnings[0].getMessage()


# -- portfolio construction and defaults ------------------------------------
def test_defaults_are_filled(simple_frame):
    portfolio = Portfolio(simple_frame)
    frame = portfolio.to_frame()
    assert (frame["BIPOI"] == 365.0).all()
    assert (frame["LocPerilsCovered"] == "WTC").all()
    assert (frame["PortNumber"] == "1").all()
    assert (frame["LocDed1Building"] == 0.0).all()
    assert (frame["LocLimitType6All"] == 0).all()
    assert frame["LocDedType1Building"].dtype == np.int64


def test_missing_tiv_is_zero_filled():
    portfolio = Portfolio.from_records(
        LocNumber=[1, 2],
        Latitude=[30.0, 31.0],
        Longitude=[-85.0, -85.0],
        BuildingTIV=[1.0e6, np.nan],
    )
    assert portfolio.tiv(Coverage.BUILDING).tolist() == [1.0e6, 0.0]
    # A coverage with no column at all reads as zero.
    assert portfolio.tiv(Coverage.BI).tolist() == [0.0, 0.0]


def test_model_and_construction_classes(simple_frame):
    portfolio = Portfolio(simple_frame)
    assert portfolio.model_class.tolist() == ["RES", "COM", "IND"]
    assert portfolio.construction_class.tolist() == ["WOOD", "MASONRY", "STEEL"]


def test_blank_financial_cells_take_the_documented_default(simple_frame):
    simple_frame["LocDed1Building"] = [1000.0, np.nan, ""]
    simple_frame["LocDedType1Building"] = ["2", "", np.nan]
    simple_frame["LocLimit1Building"] = ["", np.nan, "2500"]
    portfolio = Portfolio(simple_frame)
    amount, type_code = portfolio.deductible(Coverage.BUILDING)
    assert amount.tolist() == [1000.0, 0.0, 0.0]
    assert type_code.tolist() == [2, 0, 0]
    assert portfolio.limit(Coverage.BUILDING)[0].tolist() == [0.0, 0.0, 2500.0]


@pytest.mark.parametrize("bad", ["PC", "flat"])
def test_non_numeric_deductible_type_raises(simple_frame, bad):
    simple_frame["LocDedType1Building"] = [0, bad, 0]
    with pytest.raises(ValueError, match="LocDedType1Building.*non-numeric"):
        Portfolio(simple_frame)
    # The old behaviour silently made this 0 (flat).


def test_non_integer_deductible_type_raises(simple_frame):
    simple_frame["LocDedType1Building"] = [0.0, 2.9, 0.0]
    with pytest.raises(ValueError, match="LocDedType1Building.*non-integer"):
        Portfolio(simple_frame)


def test_non_numeric_limit_type_raises(simple_frame):
    simple_frame["LocLimitType6All"] = ["0", "PC", "0"]
    with pytest.raises(ValueError, match="LocLimitType6All.*non-numeric"):
        Portfolio(simple_frame)


def test_non_numeric_deductible_amount_raises(simple_frame):
    simple_frame["LocDed1Building"] = ["1000", "5%", "0"]
    with pytest.raises(ValueError, match=r"LocDed1Building.*non-numeric.*5%"):
        Portfolio(simple_frame)


def test_non_numeric_occupancy_code_raises(simple_frame):
    simple_frame["OccupancyCode"] = [1050, "RES", 1150]
    with pytest.raises(ValueError, match="OccupancyCode.*non-numeric.*RES"):
        Portfolio(simple_frame)


def test_non_numeric_construction_code_raises(simple_frame):
    simple_frame["ConstructionCode"] = ["5050", "wood", "5200"]
    with pytest.raises(ValueError, match="ConstructionCode.*non-numeric"):
        Portfolio(simple_frame)


def test_blank_occupancy_and_construction_take_defaults(simple_frame):
    simple_frame["OccupancyCode"] = [1050, "", np.nan]
    simple_frame["ConstructionCode"] = ["", np.nan, 5200]
    portfolio = Portfolio(simple_frame)
    assert portfolio.column("OccupancyCode").tolist() == [1050, 1000, 1000]
    assert portfolio.column("ConstructionCode").tolist() == [5000, 5000, 5200]
    assert portfolio.model_class.tolist() == ["RES", "UNK", "UNK"]


def test_blank_perils_covered_falls_back_to_the_default(simple_frame):
    simple_frame["LocPerilsCovered"] = ["WSS", "", np.nan]
    portfolio = Portfolio(simple_frame)
    # A blank cell means "the default cover", not "covered for nothing".
    assert portfolio.covers("WTC").tolist() == [False, True, True]
    assert portfolio.to_frame()["LocPerilsCovered"].tolist() == ["WSS", "WTC", "WTC"]


def test_pandas_na_perils_covered_is_not_the_literal_na_string(simple_frame):
    simple_frame["LocPerilsCovered"] = pd.array(["WTC", pd.NA, pd.NA], dtype="string")
    portfolio = Portfolio(simple_frame)
    assert portfolio.to_frame()["LocPerilsCovered"].tolist() == ["WTC", "WTC", "WTC"]
    assert portfolio.covers("WTC").all()


def test_pandas_na_identifier_becomes_blank_not_na_string(simple_frame):
    simple_frame["AccNumber"] = pd.array(["A1", pd.NA, "A3"], dtype="string")
    portfolio = Portfolio(simple_frame)
    assert portfolio.column("AccNumber").tolist() == ["A1", "", "A3"]


def test_unknown_peril_code_warns_once_and_does_not_raise(simple_frame, caplog):
    simple_frame["LocPerilsCovered"] = ["WTC;ZZZ", "QQQ", "ZZZ"]
    with caplog.at_level(logging.WARNING, logger="natcat.exposure.portfolio"):
        portfolio = Portfolio(simple_frame)
    messages = [r.getMessage() for r in caplog.records if "LocPerilsCovered" in r.getMessage()]
    assert len(messages) == 1
    assert "ZZZ" in messages[0] and "QQQ" in messages[0]
    # Unknown codes still count as not covering the modelled peril.
    assert portfolio.covers("WTC").tolist() == [True, False, False]


def test_known_peril_groups_do_not_warn(simple_frame, caplog):
    simple_frame["LocPerilsCovered"] = ["AA1", "WW1", "WTC;WSS"]
    with caplog.at_level(logging.WARNING, logger="natcat.exposure.portfolio"):
        Portfolio(simple_frame)
    assert not [r for r in caplog.records if "LocPerilsCovered" in r.getMessage()]


def test_mixed_currency_warns_once(simple_frame, caplog):
    simple_frame["LocCurrency"] = ["USD", "EUR", "usd"]
    with caplog.at_level(logging.WARNING, logger="natcat.exposure.portfolio"):
        Portfolio(simple_frame)
    messages = [r.getMessage() for r in caplog.records if "currencies" in r.getMessage()]
    assert len(messages) == 1
    assert "EUR" in messages[0]


def test_single_currency_does_not_warn(simple_frame, caplog):
    simple_frame["LocCurrency"] = ["USD", "USD", ""]
    with caplog.at_level(logging.WARNING, logger="natcat.exposure.portfolio"):
        Portfolio(simple_frame)
    assert not [r for r in caplog.records if "currencies" in r.getMessage()]


def test_unknown_occupancy_warns_but_does_not_raise(simple_frame, caplog):
    simple_frame.loc[0, "OccupancyCode"] = 9999
    with caplog.at_level(logging.WARNING, logger="natcat.exposure.portfolio"):
        portfolio = Portfolio(simple_frame)
    assert portfolio.model_class[0] == "UNK"
    messages = [r.getMessage() for r in caplog.records if "OccupancyCode" in r.getMessage()]
    assert len(messages) == 1
    assert "9999" in messages[0]


# -- validation -------------------------------------------------------------
def test_missing_latitude_raises(simple_frame):
    with pytest.raises(ValueError, match="Latitude"):
        Portfolio(simple_frame.drop(columns=["Latitude"]))


def test_missing_all_tiv_columns_raises(simple_frame):
    with pytest.raises(ValueError, match="no TIV column"):
        Portfolio(simple_frame.drop(columns=["BuildingTIV", "ContentsTIV"]))


def test_latitude_out_of_range_raises(simple_frame):
    simple_frame.loc[1, "Latitude"] = 95.0
    with pytest.raises(ValueError, match=r"Latitude must lie in \[-90, 90\]"):
        Portfolio(simple_frame)


def test_longitude_out_of_range_raises(simple_frame):
    simple_frame.loc[1, "Longitude"] = -200.0
    with pytest.raises(ValueError, match=r"Longitude must lie in \[-180, 180\]"):
        Portfolio(simple_frame)


def test_missing_coordinates_raise(simple_frame):
    simple_frame.loc[2, "Longitude"] = np.nan
    with pytest.raises(ValueError, match="missing coordinates"):
        Portfolio(simple_frame)


def test_duplicate_loc_number_raises(simple_frame):
    simple_frame.loc[2, "LocNumber"] = "1"
    with pytest.raises(ValueError, match="must be unique"):
        Portfolio(simple_frame)


def test_negative_tiv_raises(simple_frame):
    simple_frame.loc[0, "BuildingTIV"] = -1.0
    with pytest.raises(ValueError, match="negative"):
        Portfolio(simple_frame)


def test_infinite_tiv_raises(simple_frame):
    simple_frame.loc[1, "BuildingTIV"] = np.inf
    with pytest.raises(ValueError, match="BuildingTIV.*non-finite"):
        Portfolio(simple_frame)


def test_negative_infinite_tiv_raises(simple_frame):
    simple_frame.loc[1, "ContentsTIV"] = -np.inf
    with pytest.raises(ValueError, match="ContentsTIV"):
        Portfolio(simple_frame)


@pytest.mark.parametrize(
    ("column", "values", "message"),
    [
        ("NatCatRoofGrade", [1.0, 2.0, 7.0], "NatCatRoofGrade"),
        ("NatCatRoofType", ["gable", "dome", np.nan], "NatCatRoofType"),
        ("NatCatOpenFrac", [0.5, 1.5, np.nan], "above the maximum"),
    ],
)
def test_extension_rules_are_enforced(simple_frame, column, values, message):
    codes = dataclasses.replace(
        OEDCodes.load(),
        extensions={
            "NatCatRoofGrade": {"dtype": "float", "allowed": [1, 2, 3, 4]},
            "NatCatRoofType": {"dtype": "str", "allowed": ["gable", "hip"]},
            "NatCatOpenFrac": {"dtype": "float", "min": 0.0, "max": 1.0},
        },
    )
    simple_frame[column] = values
    with pytest.raises(ValueError, match=message):
        Portfolio(simple_frame, codes=codes)


def test_validate_false_skips_checks(simple_frame):
    simple_frame.loc[1, "Latitude"] = 95.0
    assert len(Portfolio(simple_frame, validate=False)) == 3


def test_non_dataframe_raises():
    with pytest.raises(TypeError):
        Portfolio({"LocNumber": [1]})


# -- accessors --------------------------------------------------------------
def test_accessor_shapes_and_dtypes(simple_frame):
    portfolio = Portfolio(simple_frame)
    assert portfolio.coords.shape == (3, 2)
    assert portfolio.coords.dtype == np.float64
    assert portfolio.coords[0].tolist() == [30.0, -85.0]
    assert portfolio.tiv(Coverage.BUILDING).dtype == np.float64
    assert portfolio.loc_numbers.tolist() == ["1", "2", "3"]
    assert len(portfolio) == 3
    assert "3 locations" in repr(portfolio)


def test_tiv_all_sums_coverages(simple_frame):
    portfolio = Portfolio(simple_frame)
    expected = simple_frame["BuildingTIV"] + simple_frame["ContentsTIV"]
    np.testing.assert_allclose(portfolio.tiv(Coverage.ALL), expected.to_numpy())
    np.testing.assert_allclose(portfolio.total_tiv, expected.to_numpy())


def test_unknown_coverage_raises(simple_frame):
    with pytest.raises(KeyError):
        Portfolio(simple_frame).tiv(5)


def test_deductible_and_limit(simple_frame):
    simple_frame["LocDed1Building"] = [1000.0, 0.05, 0.0]
    simple_frame["LocDedType1Building"] = [0, 2, 0]
    simple_frame["LocLimit1Building"] = [0.0, 1.0e6, 0.0]
    portfolio = Portfolio(simple_frame)
    amount, type_code = portfolio.deductible(Coverage.BUILDING)
    assert amount.tolist() == [1000.0, 0.05, 0.0]
    assert type_code.tolist() == [0, 2, 0]
    limit, limit_type = portfolio.limit(Coverage.BUILDING)
    assert limit.tolist() == [0.0, 1.0e6, 0.0]  # 0 means unlimited
    assert limit_type.tolist() == [0, 0, 0]


def test_covers_expands_groups(simple_frame):
    simple_frame["LocPerilsCovered"] = ["WTC", "WW1", "WSS"]
    portfolio = Portfolio(simple_frame)
    assert portfolio.covers("WTC").tolist() == [True, True, False]
    assert portfolio.covers("WSS").tolist() == [False, True, True]


def test_covers_aa1_group(simple_frame):
    simple_frame["LocPerilsCovered"] = "AA1"
    assert Portfolio(simple_frame).covers("WTC").all()


def test_ext_returns_default_when_absent(simple_frame):
    portfolio = Portfolio(simple_frame)
    ages = portfolio.ext("NatCatRoofAge")
    assert ages.shape == (3,)
    assert np.isnan(ages).all()
    assert portfolio.ext("NatCatHeight", 24.0).tolist() == [24.0, 24.0, 24.0]


def test_ext_returns_column_when_present(simple_frame):
    simple_frame["NatCatRoofAge"] = [1.0, 3.0, np.nan]
    portfolio = Portfolio(simple_frame)
    assert portfolio.ext("NatCatRoofAge")[1] == 3.0


def test_column_accessor(simple_frame):
    simple_frame["YearBuilt"] = [1998, 2006, 2019]
    portfolio = Portfolio(simple_frame)
    assert portfolio.column("YearBuilt").tolist() == [1998, 2006, 2019]
    assert portfolio.column("BIPOI").tolist() == [365.0] * 3
    assert portfolio.column("Nonsense", default=1.0).tolist() == [1.0] * 3
    with pytest.raises(KeyError):
        portfolio.column("Nonsense")


def test_bounds(simple_frame):
    assert Portfolio(simple_frame).bounds == (30.0, 31.0, -86.0, -85.0)


def test_bounds_on_an_empty_portfolio_raises(simple_frame):
    empty = Portfolio(simple_frame).subset([])
    assert len(empty) == 0
    with pytest.raises(ValueError, match="empty; bounds are undefined"):
        _ = empty.bounds


def test_data_returns_a_copy_so_caches_cannot_go_stale(simple_frame):
    portfolio = Portfolio(simple_frame)
    assert portfolio.model_class.tolist() == ["RES", "COM", "IND"]
    frame = portfolio.data
    frame.loc[0, "OccupancyCode"] = 1150
    assert portfolio.data["OccupancyCode"].tolist() == [1050, 1100, 1150]
    assert portfolio.model_class.tolist() == ["RES", "COM", "IND"]


def test_derived_arrays_are_cached(simple_frame):
    portfolio = Portfolio(simple_frame)
    assert portfolio.loc_numbers is portfolio.loc_numbers
    assert portfolio.coords is portfolio.coords
    assert portfolio.model_class is portfolio.model_class
    assert portfolio.covers("WTC") is portfolio.covers("wtc")
    assert portfolio.covers("WSS") is not portfolio.covers("WTC")


def test_subset(simple_frame):
    portfolio = Portfolio(simple_frame)
    subset = portfolio.subset(portfolio.model_class == "IND")
    assert len(subset) == 1
    assert subset.loc_numbers.tolist() == ["3"]
    assert subset.model_class.tolist() == ["IND"]
    assert len(portfolio.subset([0, 2])) == 2


def test_to_frame_with_derived(simple_frame):
    frame = Portfolio(simple_frame).to_frame(with_derived=True)
    assert frame["model_class"].tolist() == ["RES", "COM", "IND"]
    assert frame["construction_class"].tolist() == ["WOOD", "MASONRY", "STEEL"]


# -- legacy adapter ---------------------------------------------------------
def test_legacy_round_trip_is_exact():
    legacy = synthetic_portfolio(50, seed=7)
    back = Portfolio.from_dataframe(legacy).to_legacy_frame()
    pd.testing.assert_frame_equal(legacy, back)


def test_from_dataframe_passes_oed_frame_through(simple_frame):
    portfolio = Portfolio.from_dataframe(simple_frame)
    assert portfolio.model_class.tolist() == ["RES", "COM", "IND"]


def test_from_dataframe_without_location_id():
    legacy = synthetic_portfolio(4, seed=2).drop(columns=["location_id"])
    portfolio = Portfolio.from_dataframe(legacy)
    assert portfolio.loc_numbers.tolist() == ["1", "2", "3", "4"]


def test_from_dataframe_occupancy_and_construction_overrides():
    legacy = synthetic_portfolio(3, seed=2).drop(columns=["construction"])
    portfolio = Portfolio.from_dataframe(legacy, occupancy_code=1150, construction_code=5200)
    assert portfolio.model_class.tolist() == ["IND"] * 3
    assert portfolio.construction_class.tolist() == ["STEEL"] * 3


def test_from_dataframe_keeps_extra_columns():
    legacy = synthetic_portfolio(3, seed=2)
    legacy["region"] = ["a", "b", "c"]
    portfolio = Portfolio.from_dataframe(legacy)
    assert portfolio.column("region").tolist() == ["a", "b", "c"]


def test_to_legacy_frame_construction_names(simple_frame):
    simple_frame["ConstructionCode"] = [5050, 5150, 5000]
    legacy = Portfolio(simple_frame).to_legacy_frame()
    assert legacy["construction"].tolist()[:2] == ["Frame", "RC"]
    assert pd.isna(legacy["construction"].iloc[2])
    assert list(legacy.columns) == [
        "location_id",
        "latitude",
        "longitude",
        "tiv",
        "construction",
    ]


def test_legacy_round_trip_canonicalises_construction_synonyms():
    """``Wood`` and ``Concrete`` are aliases, and come back as the canonical name.

    ``Wood`` and ``Frame`` are both OED 5050, ``Concrete`` and ``RC`` both 5150,
    so the round trip is lossy *by design*: :meth:`Portfolio.to_legacy_frame`
    names each construction class once, using the canonical legacy name.
    """
    legacy = pd.DataFrame(
        {
            "location_id": [1, 2, 3, 4],
            "latitude": [30.0, 30.1, 30.2, 30.3],
            "longitude": [-85.0, -85.1, -85.2, -85.3],
            "tiv": [1.0e6, 2.0e6, 3.0e6, 4.0e6],
            "construction": ["Wood", "Concrete", "Frame", "RC"],
        }
    )
    portfolio = Portfolio.from_dataframe(legacy)
    assert portfolio.column("ConstructionCode").tolist() == [5050, 5150, 5050, 5150]
    assert portfolio.construction_class.tolist() == ["WOOD", "RC", "WOOD", "RC"]
    back = portfolio.to_legacy_frame()
    assert back["construction"].tolist() == ["Frame", "RC", "Frame", "RC"]


def test_from_records():
    portfolio = Portfolio.from_records(
        LocNumber=[1, 2],
        Latitude=[30.0, 30.1],
        Longitude=[-85.0, -85.1],
        BuildingTIV=[1.0e6, 2.0e6],
    )
    assert len(portfolio) == 2
    assert portfolio.loc_numbers.tolist() == ["1", "2"]


# -- OED file ---------------------------------------------------------------
def test_from_oed_reads_fixture():
    portfolio = Portfolio.from_oed(OED_FIXTURE)
    assert len(portfolio) == 5
    assert portfolio.model_class.tolist() == ["RES", "COM", "IND", "IND", "UNK"]
    assert portfolio.covers("WTC").all()
    assert portfolio.covers("WSS").tolist() == [False, True, False, True, True]
    amount, type_code = portfolio.deductible(Coverage.BUILDING)
    assert type_code.tolist() == [0, 2, 0, 0, 0]
    assert amount[1] == pytest.approx(0.05)
    np.testing.assert_allclose(portfolio.tiv(Coverage.ALL)[2], 48e6 + 72e6 + 18e6)


def test_from_oed_survives_a_bom_and_keeps_zero_padded_keys(tmp_path):
    path = tmp_path / "loc_bom.csv"
    text = (
        "PortNumber,AccNumber,LocNumber,Latitude,Longitude,BuildingTIV\n"
        "001,A01,001,30.0,-85.0,1000000\n"
        "001,A01,002,30.5,-85.5,2000000\n"
    )
    # Excel writes a UTF-8 BOM in front of the first header name.
    path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))

    portfolio = Portfolio.from_oed(path)
    assert "PortNumber" in portfolio.data.columns
    assert portfolio.loc_numbers.tolist() == ["001", "002"]
    assert portfolio.column("PortNumber").tolist() == ["001", "001"]
    assert portfolio.column("AccNumber").tolist() == ["A01", "A01"]


def test_from_oed_keeps_zero_padded_keys_with_an_explicit_separator(tmp_path):
    path = tmp_path / "loc_semicolon.csv"
    path.write_text(
        "LocNumber;Latitude;Longitude;BuildingTIV\n007;30.0;-85.0;1000000\n",
        encoding="utf-8",
    )
    portfolio = Portfolio.from_oed(path, sep=";")
    assert portfolio.loc_numbers.tolist() == ["007"]


def test_from_oed_with_account_file(tmp_path):
    accounts = tmp_path / "acc.csv"
    accounts.write_text("PortNumber,AccNumber\n1,A1\n", encoding="utf-8")
    portfolio = Portfolio.from_oed(OED_FIXTURE, account_path=accounts)
    assert portfolio.accounts is not None
    assert list(portfolio.accounts.columns) == ["PortNumber", "AccNumber"]
