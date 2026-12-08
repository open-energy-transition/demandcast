"""
License: AGPL-3.0.

Description:

    This module downloads the historical annual electricity demand per
    capita of Ember and the World Bank, projects it with the growth
    rates of the IAMC scenarios of IIASA, and saves the values of the
    countries and subdivisions of interest into Parquet files. Where a
    subdivision has measured hourly demand and population data, its
    country's values are adjusted by the median ratio of measured
    subdivision demand per capita to the country's demand per capita.

    The two historical sources define the demand differently. The
    demand of Ember is the electricity generated and imported, less the
    exports: the electricity supplied, with the losses of the networks,
    and with the generation that is not on the networks of the system
    operators, such as rooftop solar and the plants of industries for
    their own use. The electric power consumption of the World Bank
    (EG.USE.ELEC.KH.PC, from the IEA) is the production of the power
    plants less the losses of transmission, distribution and
    transformation and the own use of the plants: the consumption of
    the consumers. Ember is 12% higher in the median country, from 1% to
    5% where the losses are small, such as in Korea or Chile, to 15% to
    21% where they are large, such as in South Africa, Pakistan or
    Algeria. The hourly demand of the system operators includes the
    losses of their networks, but not the generation that is not on
    them: in the median national series, its yearly demand is 0.94
    times that of Ember and 1.05 times that of the World Bank, and it
    gets closer to Ember as the embedded generation is added to it for
    the gross demand that DemandCast models.

    The growth rates of the scenarios are those of the final energy of
    electricity per capita (Final Energy|Electricity per capita), which
    leaves out the losses as the World Bank does, so their projections
    from the demand of Ember assume that the share of the losses stays
    the same.
"""

import logging
import os
from typing import cast

import numpy as np
import pandas as pd

import retrievals.indicators
import utils.catalogue
import utils.scenarios
import utils.time_zones
from retrievals.socio_economic_data_sources import ember, iiasa, world_bank

# The years that Ember and the World Bank both need for the ratio of a
# country.
MIN_YEARS_OF_BOTH = 3

# Match assembly's coverage thresholds so estimates represent each part
# of the year.
MIN_REGIONAL_YEAR_COVERAGE = 0.9
MIN_REGIONAL_MONTH_COVERAGE = 0.5
REGIONAL_ADJUSTMENT_YEARS = 5


def _get_regional_measurements(entity_code: str) -> pd.DataFrame | None:
    """Load eligible hourly demand and population for a subdivision.

    Returns
    -------
    pandas.DataFrame | None
        Measurements with local year and month columns, or None if
        either input is missing or has no usable data.
    """
    demand_path = utils.paths.get_electricity_demand_file(
        "combined", entity_code
    )
    population_path = os.path.join(
        utils.paths.get_indicator_folder("population"),
        f"{entity_code}.parquet",
    )
    if not os.path.exists(demand_path) or not os.path.exists(population_path):
        return None

    demand_data = pd.read_parquet(demand_path)
    population_data = pd.read_parquet(population_path)
    if not {"Load (MW)", "Eligible"}.issubset(demand_data.columns):
        return None
    if "Population" not in population_data:
        return None

    load = demand_data.loc[demand_data["Eligible"], "Load (MW)"].dropna()
    population = population_data["Population"].dropna()
    if load.empty or population.empty:
        return None

    # Assembly uses hourly means at interval ends.
    load = load.resample("1h", label="right", closed="right").mean()
    population = population.resample(
        "1h", label="right", closed="right"
    ).mean()
    measured = pd.concat(
        {"load": load, "population": population}, axis=1
    ).dropna()
    if measured.empty:
        return None

    time_zone = utils.time_zones.get_time_zone(entity_code)
    times = pd.DatetimeIndex(measured.index)
    if times.tz is None:
        times = times.tz_localize("UTC")
    local_interval_starts = (times - pd.Timedelta(hours=1)).tz_convert(
        time_zone
    )
    measured = measured.assign(
        _year=local_interval_starts.year,
        _month=local_interval_starts.month,
    )
    return measured


def _get_annual_regional_ratio(
    year: int,
    yearly_data: pd.DataFrame,
    country_demand_per_capita: float,
) -> float | None:
    """Calculate one regional-to-country ratio from annual measurements.

    Returns
    -------
    float | None
        The ratio, or None when data coverage is insufficient.
    """
    expected_hours = pd.Series(
        {
            month: pd.Timestamp(year, month, 1).days_in_month * 24
            for month in range(1, 13)
        }
    )
    hours_by_month = (
        yearly_data.groupby("_month")
        .size()
        .reindex(range(1, 13), fill_value=0)
    )
    if (
        hours_by_month.sum() / expected_hours.sum()
        < MIN_REGIONAL_YEAR_COVERAGE
        or (hours_by_month / expected_hours).min()
        < MIN_REGIONAL_MONTH_COVERAGE
    ):
        return None

    annual_hours = int(expected_hours.sum())
    estimated_annual_kwh = (
        yearly_data["load"].sum() * annual_hours / len(yearly_data) * 1000
    )
    average_population = yearly_data["population"].median()
    if average_population <= 0:
        return None

    ratio = estimated_annual_kwh / average_population
    ratio /= country_demand_per_capita
    return float(ratio) if np.isfinite(ratio) and ratio > 0 else None


def _get_regional_adjustment(
    entity_code: str, country_demand_per_capita: pd.Series
) -> float:
    """Estimate a subdivision's per-capita ratio from hourly data.

    For subdivisions with a current combined hourly demand file and a
    population file, compare the measured annual demand per capita with
    the country's annual demand per capita. The median of the latest
    overlapping years is returned. Missing inputs or insufficiently
    complete years leave the country's value unchanged.

    Returns
    -------
    float
        The adjustment to apply to the country's demand per capita.
    """
    if "_" not in entity_code:
        return 1.0

    measured = _get_regional_measurements(entity_code)
    if measured is None:
        return 1.0

    country_values = {
        int(cast(int, year)): float(value)
        for year, value in country_demand_per_capita.items()
        if pd.notna(value) and float(value) > 0
    }
    ratios: dict[int, float] = {}
    for year, yearly_data in measured.groupby("_year"):
        year_number = int(cast(int, year))
        country_value = country_values.get(year_number)
        if country_value is None:
            continue
        ratio = _get_annual_regional_ratio(
            year_number, yearly_data, country_value
        )
        if ratio is not None:
            ratios[year_number] = ratio

    recent_ratios = (
        pd.Series(ratios).sort_index().tail(REGIONAL_ADJUSTMENT_YEARS)
    )
    if recent_ratios.empty:
        return 1.0

    adjustment = float(recent_ratios.median())
    logging.info(
        f"Adjusting the annual electricity demand per capita of "
        f"{entity_code} by {adjustment:.3f}, from measured demand."
    )
    return adjustment


def get_historical_data() -> pd.DataFrame:
    """
    Get historical electricity demand per capita data.

    Returns
    -------
    pandas.DataFrame
        The historical electricity demand per capita data in kWh, by
        country code (rows) and year (columns).

    Notes
    -----
    The two sources are not averaged, since an average of their
    definitions would jump where one of them is missing. Ember, which
    counts the demand whatever supplies it, gives the value, and the
    World Bank fills the countries and years that Ember does not have
    (before 2000, and about 46 countries), times the ratio of Ember to
    the World Bank of the country: the median of the years that both
    have, or the median of the countries for a country with fewer than
    MIN_YEARS_OF_BOTH such years.
    """
    ember_electricity_demand_per_capita = (
        ember.download_electricity_demand_per_capita()
    )

    world_bank_electricity_demand_per_capita = world_bank.download(
        "electricity_demand_per_capita"
    )

    ratios = (
        ember_electricity_demand_per_capita
        / world_bank_electricity_demand_per_capita
    ).replace([np.inf, -np.inf], np.nan)
    country_ratios = ratios.median(axis=1).where(
        ratios.count(axis=1) >= MIN_YEARS_OF_BOTH
    )
    country_ratios = country_ratios.reindex(
        world_bank_electricity_demand_per_capita.index
    ).fillna(country_ratios.median())

    return ember_electricity_demand_per_capita.combine_first(
        world_bank_electricity_demand_per_capita.mul(country_ratios, axis=0)
    )


def run_data_retrieval(
    code: str | None,
    file: str | None,
    year: int | None,
    start_year: int | None,
    end_year: int | None,
    scenario: str | None,
) -> None:
    """
    Download and extract annual electricity demand per capita.

    Parameters
    ----------
    code : str | None
        The code of the country or subdivision of interest.
    file : str | None
        The file path containing the codes of the countries or
        subdivisions of interest.
    year : int | None
        The year of the electricity demand per capita data to be
        retrieved.
    start_year : int | None
        The start year of the range of electricity demand per capita
        data to be retrieved.
    end_year : int | None
        The end year of the range of electricity demand per capita
        data to be retrieved.
    scenario : str | None
        The scenario of the electricity demand per capita data to be
        retrieved.
    """
    global_historical_electricity_demand_per_capita = get_historical_data()

    global_future_electricity_demand_per_capita_growth_rates = iiasa.read(
        "annual_electricity_demand_per_capita"
    )

    def get_request(entity_code: str) -> retrievals.indicators.Request:
        """
        Get the years and scenarios of a country or subdivision.

        A subdivision starts from the data of its country, adjusted by
        its measured demand per capita when complete hourly measurements
        are available. A year without data between two years with data
        takes the value of the year before it, with a warning, and the
        last value is carried forward up to last year, as for the
        population and the GDP PPP per capita. The projections start
        after the last historical year, from its value.

        Parameters
        ----------
        entity_code : str
            The code of the country or subdivision.

        Returns
        -------
        retrievals.indicators.Request
            The request.
        """
        iso_alpha_3_code = entity_code.split("_", maxsplit=1)[0]

        with_data = cast(
            pd.Series,
            global_historical_electricity_demand_per_capita.loc[
                iso_alpha_3_code
            ],
        ).dropna()
        regional_adjustment = _get_regional_adjustment(entity_code, with_data)

        years_up_to_last_with_data = list(
            range(int(with_data.index.min()), int(with_data.index.max()) + 1)
        )
        historical_electricity_demand_per_capita = (
            with_data.reindex(
                utils.scenarios.extend_historical_years(
                    years_up_to_last_with_data
                )
            ).ffill()
            * regional_adjustment
        )
        gap_years = sorted(
            set(years_up_to_last_with_data) - set(with_data.index)
        )
        if gap_years:
            logging.warning(
                "The annual electricity demand per capita of "
                f"{iso_alpha_3_code} has no value in {gap_years}, which "
                "take the value of the year before them with data."
            )

        available_historical_years = (
            historical_electricity_demand_per_capita.index.tolist()
        )
        last_historical_year = max(available_historical_years)
        available_future_years = list(
            range(
                last_historical_year + 1,
                utils.catalogue.LAST_PROJECTION_YEAR + 1,
            )
        )

        year_model_scenario_list = (
            utils.scenarios.get_year_model_and_scenario_combinations(
                year,
                start_year,
                end_year,
                available_historical_years,
                available_future_years,
                None,
                scenario,
                list(utils.catalogue.IAMC_SCENARIOS),
            )
        )

        return retrievals.indicators.Request(
            historical_years=list(
                {
                    year
                    for year, __, scenario in year_model_scenario_list
                    if scenario is None
                }
            ),
            future_years=list(
                {
                    year
                    for year, __, scenario in year_model_scenario_list
                    if scenario is not None
                }
            ),
            scenarios=list(
                {
                    scenario
                    for _year, _model, scenario in year_model_scenario_list
                    if scenario is not None
                }
            ),
            get_historical_values=lambda: (
                historical_electricity_demand_per_capita
            ),
            get_future_values=lambda selected_scenario: iiasa.extrapolate(
                global_future_electricity_demand_per_capita_growth_rates,
                iso_alpha_3_code,
                selected_scenario,
                historical_electricity_demand_per_capita.loc[
                    last_historical_year
                ],
                last_historical_year,
                available_future_years,
            ),
        )

    retrievals.indicators.run_retrieval(
        "annual_electricity_demand_per_capita",
        "Annual electricity demand per capita (kWh)",
        "annual electricity demand per capita",
        code,
        file,
        get_request,
    )
