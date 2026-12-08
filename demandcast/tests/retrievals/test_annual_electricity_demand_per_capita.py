"""
License: AGPL-3.0.

Description:

    Tests for the retrieval of the annual electricity demand per capita,
    from Ember and the World Bank, with synthetic data.
"""

import io
import os
import zipfile
from datetime import UTC
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

import retrievals.annual_electricity_demand_per_capita as annual_demand
import utils.catalogue
import utils.paths
from retrievals.socio_economic_data_sources import world_bank


def test_run_data_retrieval_of_future_scenario():
    """Test that future data is saved where assemble.py reads it."""
    this_year = pd.Timestamp.now().year
    historical_data = pd.DataFrame(
        {2020: [7000.0], 2021: [7100.0]}, index=["FRA"]
    )

    with (
        patch.object(
            annual_demand, "get_historical_data", return_value=historical_data
        ),
        patch.object(annual_demand.iiasa, "read"),
        patch.object(
            annual_demand.iiasa,
            "extrapolate",
            side_effect=[
                pd.Series({this_year: 7200.0}),
                pd.Series({this_year: 7300.0}),
            ],
        ),
    ):
        # The second run replaces the year with its revised value.
        for __ in range(2):
            annual_demand.run_data_retrieval(
                code="FRA",
                file=None,
                year=this_year,
                start_year=None,
                end_year=None,
                scenario="SSP2-45",
            )

    assert sorted(
        os.listdir(
            utils.paths.get_indicator_folder(
                "annual_electricity_demand_per_capita"
            )
        )
    ) == ["FRA_SSP2_45.parquet"]
    saved = pd.read_parquet(
        os.path.join(
            utils.paths.get_indicator_folder(
                "annual_electricity_demand_per_capita"
            ),
            "FRA_SSP2_45.parquet",
        )
    )["Annual electricity demand per capita (kWh)"]
    assert set(saved) == {7300.0}
    assert (
        len(saved)
        == 24
        * (
            pd.Timestamp(this_year + 1, 1, 1) - pd.Timestamp(this_year, 1, 1)
        ).days
    )


def test_last_value_is_carried_forward_to_last_year():
    """
    Test that the historical data is extended up to last year.

    France has data up to 2021: the years after it, up to last year,
    take its value, and the projections start in the current year, from
    last year.
    """
    this_year = pd.Timestamp.now().year
    historical_data = pd.DataFrame(
        {2020: [7000.0], 2021: [7100.0]}, index=["FRA"]
    )

    with (
        patch.object(
            annual_demand, "get_historical_data", return_value=historical_data
        ),
        patch.object(annual_demand.iiasa, "read"),
        patch.object(
            annual_demand.iiasa,
            "extrapolate",
            return_value=pd.Series({this_year: 7200.0}),
        ) as extrapolate,
    ):
        annual_demand.run_data_retrieval(
            code="FRA",
            file=None,
            year=None,
            start_year=this_year - 1,
            end_year=this_year,
            scenario="SSP2-45",
        )

    folder = utils.paths.get_indicator_folder(
        "annual_electricity_demand_per_capita"
    )
    saved = pd.read_parquet(os.path.join(folder, "FRA.parquet"))[
        "Annual electricity demand per capita (kWh)"
    ]
    assert set(saved) == {7100.0}
    assert (
        len(saved)
        == 24
        * (
            pd.Timestamp(this_year, 1, 1) - pd.Timestamp(this_year - 1, 1, 1)
        ).days
    )
    assert extrapolate.call_args.args[3:] == (
        7100.0,
        this_year - 1,
        list(range(this_year, utils.catalogue.LAST_PROJECTION_YEAR + 1)),
    )


def test_download_of_world_bank(monkeypatch):
    """Test that the data of the World Bank is read from its archive."""
    csv = (
        '"Data Source","World Development Indicators",\n'
        "\n"
        '"Last Updated Date","2026-07-01",\n'
        "\n"
        '"Country Name","Country Code","Indicator Name","Indicator Code",'
        '"2020","2021",\n'
        '"France","FRA","Electric power consumption","EG.USE.ELEC.KH.PC",'
        '"6400","6500",\n'
        '"Kosovo","XK","Electric power consumption","EG.USE.ELEC.KH.PC",'
        '"3000","3100",\n'
        '"Nowhere","NWH","Electric power consumption","EG.USE.ELEC.KH.PC",'
        '"","",\n'
    )
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as files:
        files.writestr(
            "Metadata_Country_API.csv",
            '"Country Code","Region",\n"FRA","Europe & Central Asia",\n'
            '"NWH","Nowhere",\n',
        )
        files.writestr("API_EG.USE.ELEC.KH.PC.csv", csv)

    class Response:
        """A response with the archive."""

        content = archive.getvalue()

    monkeypatch.setattr(
        world_bank.utils.fetcher,
        "fetch_response",
        lambda _url, **_kwargs: Response(),
    )

    demand = world_bank.download("electricity_demand_per_capita")

    # The codes of the countries with data are kept.
    assert demand.index.tolist() == ["FRA"]
    assert demand.loc["FRA"].to_dict() == {2020: 6400.0, 2021: 6500.0}


def test_download_of_unknown_variable():
    """Test that an unknown variable of the World Bank is an error."""
    with pytest.raises(ValueError, match="variable must be"):
        world_bank.download("temperature")


def test_get_historical_data():
    """Test that Ember is completed by the World Bank scaled to it."""
    # Ember is 10% above the World Bank in France, 20% in Spain, and has
    # no data of Germany, and 2 years of Italy.
    ember_data = pd.DataFrame(
        {
            2019: [7700.0, 6000.0, np.nan, np.nan],
            2020: [7920.0, 6120.0, np.nan, 5000.0],
            2021: [np.nan, 6240.0, np.nan, 5100.0],
            2022: [8360.0, np.nan, np.nan, np.nan],
        },
        index=["FRA", "ESP", "DEU", "ITA"],
    )
    world_bank_data = pd.DataFrame(
        {
            2019: [7000.0, 5000.0, 6000.0, 4000.0],
            2020: [7200.0, 5100.0, 6100.0, 4500.0],
            2021: [7400.0, 5200.0, 6200.0, 4600.0],
            2022: [7600.0, 5300.0, 6300.0, 4700.0],
        },
        index=["FRA", "ESP", "DEU", "ITA"],
    )

    with (
        patch.object(
            annual_demand.ember,
            "download_electricity_demand_per_capita",
            return_value=ember_data,
        ),
        patch.object(
            annual_demand.world_bank, "download", return_value=world_bank_data
        ),
    ):
        demand = annual_demand.get_historical_data()

    # Ember gives the value, and the World Bank fills the years that it
    # does not have, times the ratio of the country (1.1 in France, 1.2
    # in Spain), or the median of the countries (1.15) for Germany and
    # for Italy, which has too few years of both.
    assert demand.loc["FRA"].round(2).to_dict() == {
        2019: 7700.0,
        2020: 7920.0,
        2021: 8140.0,
        2022: 8360.0,
    }
    assert demand.loc["ESP", 2022] == pytest.approx(6360.0)
    assert demand.loc["DEU"].round(2).to_dict() == {
        2019: 6900.0,
        2020: 7015.0,
        2021: 7130.0,
        2022: 7245.0,
    }
    assert demand.loc["ITA"].round(2).to_dict() == {
        2019: 4600.0,
        2020: 5000.0,
        2021: 5100.0,
        2022: 5405.0,
    }


def test_measured_regional_values_adjust_subdivision_only(monkeypatch):
    """Adjust regional data while preserving national values."""
    code = "IND_KL"
    years = pd.date_range("2021-01-01 01:00", periods=8760, freq="h")
    demand_path = utils.paths.get_electricity_demand_file("combined", code)
    os.makedirs(os.path.dirname(demand_path), exist_ok=True)
    pd.DataFrame(
        {"Load (MW)": 100.0, "Eligible": True}, index=years
    ).to_parquet(demand_path)

    population_folder = utils.paths.get_indicator_folder("population")
    os.makedirs(population_folder, exist_ok=True)
    pd.DataFrame({"Population": 87_600.0}, index=years).to_parquet(
        os.path.join(population_folder, f"{code}.parquet")
    )
    monkeypatch.setattr(
        annual_demand.utils.time_zones,
        "get_time_zone",
        lambda _code: UTC,
    )

    historical_data = pd.DataFrame(
        {2020: [7000.0], 2021: [8000.0]}, index=["IND"]
    )
    this_year = pd.Timestamp.now().year

    def extrapolate(
        _data,
        _code,
        _scenario,
        last_historical_value,
        last_year,
        future_years,
    ):
        return pd.Series(
            {
                year: last_historical_value * 1.01 ** (year - last_year)
                for year in future_years
            }
        )

    with (
        patch.object(
            annual_demand, "get_historical_data", return_value=historical_data
        ),
        patch.object(annual_demand.iiasa, "read"),
        patch.object(
            annual_demand.iiasa, "extrapolate", side_effect=extrapolate
        ) as extrapolate_mock,
    ):
        for entity_code in (code, "IND"):
            annual_demand.run_data_retrieval(
                code=entity_code,
                file=None,
                year=None,
                start_year=2020,
                end_year=2021,
                scenario=None,
            )
            annual_demand.run_data_retrieval(
                code=entity_code,
                file=None,
                year=this_year,
                start_year=None,
                end_year=None,
                scenario="SSP2-45",
            )

    historical = pd.read_parquet(
        os.path.join(
            utils.paths.get_indicator_folder(
                "annual_electricity_demand_per_capita"
            ),
            f"{code}.parquet",
        )
    )["Annual electricity demand per capita (kWh)"]
    national_historical = pd.read_parquet(
        os.path.join(
            utils.paths.get_indicator_folder(
                "annual_electricity_demand_per_capita"
            ),
            "IND.parquet",
        )
    )["Annual electricity demand per capita (kWh)"]
    # 100 MW for a year is 876 million kWh; at 87,600 residents that is
    # 10,000 kWh per capita, 1.25 times the national value for 2021.
    assert historical.iloc[0] == pytest.approx(8750.0)
    assert historical.iloc[-1] == pytest.approx(10_000.0)
    assert national_historical.iloc[0] == pytest.approx(7000.0)
    assert national_historical.iloc[-1] == pytest.approx(8000.0)

    # Both projections start from their own historical baselines.
    assert extrapolate_mock.call_args_list[0].args[3] == pytest.approx(
        10_000.0
    )
    assert extrapolate_mock.call_args_list[1].args[3] == pytest.approx(8000.0)

    assert (
        annual_demand._get_regional_adjustment(code, pd.Series({2020: 7000.0}))
        == 1.0
    )

    # A zero population cannot provide a per-capita adjustment.
    pd.DataFrame({"Population": 0.0}, index=years).to_parquet(
        os.path.join(population_folder, f"{code}.parquet")
    )
    assert (
        annual_demand._get_regional_adjustment(code, pd.Series({2021: 8000.0}))
        == 1.0
    )


def test_month_uses_local_interval_start_at_year_boundary(monkeypatch):
    """Check year and month at a local New Year boundary."""
    code = "IND_KL"
    times = pd.date_range("2021-01-01 00:00", periods=2, freq="h", tz="UTC")
    demand_path = utils.paths.get_electricity_demand_file("combined", code)
    os.makedirs(os.path.dirname(demand_path), exist_ok=True)
    pd.DataFrame(
        {"Load (MW)": 100.0, "Eligible": True}, index=times
    ).to_parquet(demand_path)

    population_folder = utils.paths.get_indicator_folder("population")
    os.makedirs(population_folder, exist_ok=True)
    pd.DataFrame({"Population": 1000.0}, index=times).to_parquet(
        os.path.join(population_folder, f"{code}.parquet")
    )
    monkeypatch.setattr(
        annual_demand.utils.time_zones,
        "get_time_zone",
        lambda _code: UTC,
    )

    measured = annual_demand._get_regional_measurements(code)

    assert measured is not None
    first_interval = pd.Timestamp("2021-01-01 00:00", tz="UTC")
    assert measured.loc[first_interval, "_year"] == 2020
    assert measured.loc[first_interval, "_month"] == 12
    assert (
        measured.loc[first_interval + pd.Timedelta(hours=1), "_year"] == 2021
    )
    assert measured.loc[first_interval + pd.Timedelta(hours=1), "_month"] == 1


def test_invalid_regional_measurements_are_ignored():
    """Skip regional data without valid fields and matching times."""
    code = "IND_KL"
    hours = pd.date_range("2021-01-01 01:00", periods=24, freq="h")
    demand_path = utils.paths.get_electricity_demand_file("combined", code)
    os.makedirs(os.path.dirname(demand_path), exist_ok=True)
    population_folder = utils.paths.get_indicator_folder("population")
    os.makedirs(population_folder, exist_ok=True)
    population_path = os.path.join(population_folder, f"{code}.parquet")

    pd.DataFrame({"Load (MW)": 100.0}, index=hours).to_parquet(demand_path)
    pd.DataFrame({"Population": 1000.0}, index=hours).to_parquet(
        population_path
    )
    assert annual_demand._get_regional_measurements(code) is None

    pd.DataFrame(
        {"Load (MW)": 100.0, "Eligible": True}, index=hours
    ).to_parquet(demand_path)
    pd.DataFrame({"Residents": 1000.0}, index=hours).to_parquet(
        population_path
    )
    assert annual_demand._get_regional_measurements(code) is None

    pd.DataFrame({"Population": 1000.0}, index=hours).to_parquet(
        population_path
    )
    pd.DataFrame(
        {"Load (MW)": 100.0, "Eligible": False}, index=hours
    ).to_parquet(demand_path)
    assert annual_demand._get_regional_measurements(code) is None

    pd.DataFrame(
        {"Load (MW)": 100.0, "Eligible": True}, index=hours
    ).to_parquet(demand_path)
    pd.DataFrame(
        {"Population": 1000.0}, index=hours + pd.DateOffset(years=1)
    ).to_parquet(population_path)
    assert annual_demand._get_regional_measurements(code) is None


def test_incomplete_regional_year_keeps_country_value(monkeypatch):
    """Ignore measured demand without enough months and hours."""
    code = "IND_KL"
    hours = pd.date_range("2021-01-01 01:00", periods=24, freq="h", tz="UTC")
    demand_path = utils.paths.get_electricity_demand_file("combined", code)
    os.makedirs(os.path.dirname(demand_path), exist_ok=True)
    pd.DataFrame(
        {"Load (MW)": 100.0, "Eligible": True}, index=hours
    ).to_parquet(demand_path)

    population_folder = utils.paths.get_indicator_folder("population")
    os.makedirs(population_folder, exist_ok=True)
    pd.DataFrame({"Population": 87_600.0}, index=hours).to_parquet(
        os.path.join(population_folder, f"{code}.parquet")
    )
    monkeypatch.setattr(
        annual_demand.utils.time_zones,
        "get_time_zone",
        lambda _code: UTC,
    )

    adjustment = annual_demand._get_regional_adjustment(
        code, pd.Series({2021: 8000.0})
    )

    assert adjustment == 1.0


@pytest.mark.parametrize("code", ["FRA", "IND_KL"])
def test_run_data_retrieval_of_historical_years(code):
    """Test that the historical data is saved hourly in local years."""
    historical_data = pd.DataFrame(
        {2020: [7000.0, 1100.0], 2021: [7100.0, 1200.0]}, index=["FRA", "IND"]
    )

    with (
        patch.object(
            annual_demand, "get_historical_data", return_value=historical_data
        ),
        patch.object(annual_demand.iiasa, "read"),
    ):
        annual_demand.run_data_retrieval(
            code=code,
            file=None,
            year=None,
            start_year=2020,
            end_year=2021,
            scenario=None,
        )

    saved = pd.read_parquet(
        os.path.join(
            utils.paths.get_indicator_folder(
                "annual_electricity_demand_per_capita"
            ),
            f"{code}.parquet",
        )
    )["Annual electricity demand per capita (kWh)"]
    # A subdivision has the demand per capita of its country, and each
    # value covers the hours of its year in local time, at their ends:
    # the last hour of 2020 ends at midnight on 2021-01-01.
    values = {"FRA": (7000.0, 7100.0), "IND_KL": (1100.0, 1200.0)}[code]
    last_hour_of_2020 = {
        "FRA": "2020-12-31 23:00",
        "IND_KL": "2020-12-31 18:30",
    }[code]
    assert saved[last_hour_of_2020] == values[0]
    assert (
        saved[pd.Timestamp(last_hour_of_2020) + pd.Timedelta(hours=1)]
        == (values[1])
    )


def test_year_without_data_takes_the_year_before(caplog):
    """
    Test that a year without data between two others is not left out.

    France has no demand per capita in 2021: the year is saved, with the
    value of 2020, and a warning.
    """
    historical_data = pd.DataFrame(
        {2020: [7000.0], 2021: [None], 2022: [7200.0]}, index=["FRA"]
    )

    with (
        patch.object(
            annual_demand, "get_historical_data", return_value=historical_data
        ),
        patch.object(annual_demand.iiasa, "read"),
    ):
        annual_demand.run_data_retrieval(
            code="FRA",
            file=None,
            year=None,
            start_year=2020,
            end_year=2022,
            scenario=None,
        )

    saved = pd.read_parquet(
        os.path.join(
            utils.paths.get_indicator_folder(
                "annual_electricity_demand_per_capita"
            ),
            "FRA.parquet",
        )
    )["Annual electricity demand per capita (kWh)"]
    # The local year of the start of each hour, in Paris.
    years = (
        (pd.DatetimeIndex(saved.index) - pd.Timedelta(hours=1))
        .tz_localize("UTC")
        .tz_convert("Europe/Paris")
        .year
    )
    assert sorted(set(years)) == [2020, 2021, 2022]
    assert set(saved[years == 2021]) == {7000.0}
    assert "FRA has no value in [2021]" in caplog.text
