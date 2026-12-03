"""
License: AGPL-3.0.

Description:

    This script updates the data of the example, in example/data, from
    the data folder (see utils/paths.py). It is for the maintainers of
    DemandCast: the users of the example need only run.py.

    With --retrieve, it first retrieves the data of the five regions of
    the example with the retrieve_*.yaml files of this folder, which
    needs the API keys of Ember (EMBER_API_KEY) and of the Copernicus
    Climate Data Store (CDS_API_KEY), and stops at the first retrieval
    that fails.

    It then cleans the electricity demand of AEMO again if its rules
    have changed (see cleaning.combining.ensure_current_combination),
    and copies into example/data, compressed:

    - the cleaned electricity demand of AEMO and its flags, from which
      assemble.py combines the demand of each region;
    - the temperature of each local year from 2019 to 2024;
    - the population, the GDP PPP per capita and the annual electricity
      demand per capita.

    The demand and the annual values keep only the hours of the local
    years 2019 to 2024. The other data source of the regions, the IEA,
    is left out, since its terms do not allow sharing its data.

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
import utils.files
import utils.paths
from example import run

# The data source of the electricity demand of the example.
DATA_SOURCE = "aemo_nem"

# The first and last local years of the example.
FIRST_YEAR = 2019
LAST_YEAR = 2024

# The times, in UTC, that cover the local years of the example in the
# time zones of the regions, from UTC+9:30 to UTC+11.
START_TIME = pd.Timestamp(f"{FIRST_YEAR - 1}-12-31")
END_TIME = pd.Timestamp(f"{LAST_YEAR + 1}-01-01")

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
    run.Step(
        "electricity demand (AEMO)",
        "retrieve.py",
        "retrieve_electricity_demand.yaml",
    ),
)


def get_codes() -> list[str]:
    """
    Get the codes of the regions of the example.

    Returns
    -------
    list[str]
        The codes of example/codes.yaml.
    """
    return utils.availability.check_and_get_codes_with(
        "electricity_demand_data",
        data_source=DATA_SOURCE,
        file_path=os.path.join(run.EXAMPLE_FOLDER, "codes.yaml"),
    )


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
    """Copy the data of the regions into the data of the example."""
    for file_path in glob.glob(
        os.path.join(run.EXAMPLE_DATA, "**", "*.parquet"), recursive=True
    ):
        os.remove(file_path)
    for code in get_codes():
        cleaning.combining.ensure_current_combination(code)
        for table in (None, "flags"):
            _copy(
                utils.paths.get_electricity_demand_file(
                    "cleaned", code, DATA_SOURCE, table=table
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
