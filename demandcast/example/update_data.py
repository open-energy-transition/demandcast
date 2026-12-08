"""
License: AGPL-3.0.

Description:

    This script updates the data of the example, in example/data, from
    the data folder (see utils/paths.py). It is for the maintainers of
    DemandCast: the users of the example need only run.py.

    With --retrieve, it first retrieves the data of the four countries
    of the example with the retrieve_*.yaml files of this folder, and
    stops at the first retrieval that fails. This needs the API keys of
    Ember (EMBER_API_KEY) and of the Copernicus Climate Data Store
    (CDS_API_KEY), and the account of EPİAŞ (EPIAS_USERNAME and
    EPIAS_PASSWORD).

    It then cleans the electricity demand again if its rules have
    changed (see cleaning.combining.ensure_current_combination), and
    copies into example/data, compressed:

    - the cleaned electricity demand of each data source whose terms
      allow sharing its data, and its flags, from which assemble.py
      combines the demand of each country;
    - the temperature of each local year from 2019 to 2024;
    - the population, the GDP PPP per capita and the annual electricity
      demand per capita.

    The demand and the annual values keep only the hours of the local
    years 2019 to 2024. The other data source of the countries, the
    IEA, is left out, since its terms do not allow sharing its data.

        uv run python -m example.update_data [--retrieve]
"""

import argparse
import glob
import logging
import os
import sys

import pandas as pd

import cleaning.combining
import utils.availability
import utils.config
import utils.data_sources
import utils.files
import utils.paths
from example import run

# The first and last local years of the example.
FIRST_YEAR = 2019
LAST_YEAR = 2024

# The times, in UTC, that cover the local years of the example in
# every time zone, from UTC-12 to UTC+14.
START_TIME = pd.Timestamp(f"{FIRST_YEAR - 1}-12-31")
END_TIME = pd.Timestamp(f"{LAST_YEAR + 1}-01-02")

# The annual values of the example, each in its folder.
INDICATORS: tuple[utils.paths.Indicator, ...] = (
    "population",
    "gdp_ppp_per_capita",
    "annual_electricity_demand_per_capita",
)

RETRIEVAL_STEPS = (
    run.Step("population", "retrieve.py", "retrieve_population.yaml"),
    run.Step(
        "annual electricity demand per capita",
        "retrieve.py",
        "retrieve_annual_electricity_demand_per_capita.yaml",
    ),
    run.Step(
        "GDP PPP per capita", "retrieve.py", "retrieve_gdp_ppp_per_capita.yaml"
    ),
    run.Step("temperature", "retrieve.py", "retrieve_temperature.yaml"),
    *(
        run.Step(
            f"electricity demand ({data_source})",
            "retrieve.py",
            f"retrieve_electricity_demand_{data_source}.yaml",
        )
        for data_source in ("adme", "ema", "epias", "grupoice")
    ),
    run.Step(
        "annual electricity demand per capita from the combined hourly data",
        "retrieve.py",
        "retrieve_annual_electricity_demand_per_capita_after_hourly.yaml",
    ),
)


def get_codes() -> list[str]:
    """
    Get the codes of the countries of the example.

    Returns
    -------
    list[str]
        The codes of example/codes.yaml.
    """
    return utils.availability.check_and_get_codes_with(
        "electricity_demand_data",
        file_path=os.path.join(run.EXAMPLE_FOLDER, "codes.yaml"),
    )


def get_shared_data_sources(code: str) -> list[str]:
    """
    Get the data sources of a code whose data can be shared.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    list[str]
        The data sources of the electricity demand of the code whose
        terms allow sharing their data.
    """
    return [
        data_source
        for data_source in utils.data_sources.get_data_sources_of(code)
        if utils.data_sources.read_licence(data_source).redistribute
    ]


def _copy(file_path: str, trim: bool) -> None:
    """
    Copy a file of the data folder into the data of the example.

    Parameters
    ----------
    file_path : str
        The Parquet file, in the data folder.
    trim : bool
        Whether to keep only the hours of the years of the example.

    Raises
    ------
    FileNotFoundError
        If the file does not exist: retrieve its data first.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(
            f"{file_path} does not exist: retrieve the data of the example "
            "first, with --retrieve."
        )
    data = pd.read_parquet(file_path)
    if trim:
        # The attributes, such as the fingerprint of the rules of the
        # cleaning, must stay with the rows.
        attributes = dict(data.attrs)
        data = data[(data.index >= START_TIME) & (data.index <= END_TIME)]
        data.attrs = attributes
    target_path = os.path.join(
        run.EXAMPLE_DATA,
        os.path.relpath(file_path, utils.paths.get_data_folder()),
    )
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    with utils.files.writing(target_path) as temporary_path:
        data.to_parquet(
            temporary_path, compression="zstd", compression_level=19
        )


def update_data() -> None:
    """Copy the data of the countries into the data of the example."""
    for file_path in glob.glob(
        os.path.join(run.EXAMPLE_DATA, "**", "*.parquet"), recursive=True
    ):
        os.remove(file_path)
    for code in get_codes():
        cleaning.combining.ensure_current_combination(code)
        for data_source in get_shared_data_sources(code):
            for table in (None, "flags"):
                _copy(
                    utils.paths.get_electricity_demand_file(
                        "cleaned", code, data_source, table=table
                    ),
                    trim=table is None,
                )
        for indicator in INDICATORS:
            _copy(
                os.path.join(
                    utils.paths.get_indicator_folder(indicator),
                    f"{code}.parquet",
                ),
                trim=True,
            )
        for year in range(FIRST_YEAR, LAST_YEAR + 1):
            _copy(
                os.path.join(
                    utils.paths.get_indicator_folder("temperature"),
                    f"{code}_{year}.parquet",
                ),
                trim=False,
            )
        logging.info(f"Data of {code} copied to {run.EXAMPLE_DATA}.")


def main(argv: list[str] | None = None) -> int:
    """
    Read the arguments, retrieve the data if asked and update it.

    Parameters
    ----------
    argv : list[str] | None, optional
        The arguments, by default those of the command line.

    Returns
    -------
    int
        The exit code: 0 if the data is updated, 1 otherwise.
    """
    parser = argparse.ArgumentParser(
        description="Update the data of the example from the data folder."
    )
    parser.add_argument(
        "--retrieve",
        action="store_true",
        help="Retrieve the data of the example first (needs API keys).",
    )
    arguments = parser.parse_args(argv)

    utils.config.set_up_logging("example_update")
    logging.getLogger().addHandler(logging.StreamHandler())
    if arguments.retrieve:
        for step in RETRIEVAL_STEPS:
            logging.info(f"Retrieving the {step.description}.")
            if run._run_step(step) != 0:
                logging.error(
                    f"The retrieval of the {step.description} failed: see "
                    f"its log in {utils.paths.get_logs_folder()}."
                )
                return 1
    try:
        update_data()
    except FileNotFoundError:
        logging.exception("The data of the example could not be updated.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
