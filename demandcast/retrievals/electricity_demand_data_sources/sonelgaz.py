"""
License: AGPL-3.0.

Description:

    This module reads the electricity demand data of the Société
    Nationale de l'Electricité et du Gaz (Sonelgaz) in Algeria from a
    dataset on Mendeley Data, under the CC BY 4.0 license, which has a
    single Excel file. The file is downloaded manually, since the
    website refuses automated downloads of its files.

    The file gives the hourly demand from 2008-01-01 to 2020-02-01, one
    row a day, with the hours ending from "1h" to "24h" in the time of
    Algeria, which has no daylight saving time. Its values are the
    demand in MW multiplied by 125/148: all of them are whole numbers of
    MW times 125/148, and divided by it they give the peak demand that
    Sonelgaz reported for the northern interconnected grid, 9,777 MW in
    2012, 13.6% above 2011, and 10,464 MW on 2013-08-07 at 21:00, while
    the values as they are give none of them. The module divides them by
    125/148. In 2019, the rows from 2019-02-10 come three times, with
    the same values, and the cleaning keeps one of each. The demand is
    that of the northern interconnected grid (DZA_RIN), without the
    isolated grids of the south.

    Source: https://data.mendeley.com/datasets/z5x2d3mhw7/1
    Source: https://doi.org/10.1016/j.dib.2023.109854
"""

import datetime as dt

import pandas as pd

import utils.fetcher
import utils.time_series


def get_available_requests(
    code: str, start_date: dt.date, end_date: dt.date
) -> list[None]:
    """
    Get the available requests.

    The data is read at once from the file downloaded manually, so there
    is a single request, without parameters.

    Parameters
    ----------
    code : str
        The code of Algeria.
    start_date : datetime.date
        The first day of the data.
    end_date : datetime.date
        The last day of the data.

    Returns
    -------
    list[None]
        The single request.
    """
    return [None]


def get_url() -> str:
    """
    Get the URL of the page of the dataset on Mendeley Data.

    Returns
    -------
    str
        The URL of the page, from which the file is downloaded.
    """
    return "https://data.mendeley.com/datasets/z5x2d3mhw7/1"


def download_and_extract_data_for_request(
    request: None, code: str
) -> pd.Series:
    """
    Extract electricity demand data from the file downloaded manually.

    Parameters
    ----------
    request : None
        The single request of the data, without parameters.
    code : str
        The code of Algeria.

    Returns
    -------
    electricity_demand_time_series : pandas.Series
        The electricity demand time series in MW.
    """
    dataset = utils.fetcher.read_manual_files(
        data_source_name="Sonelgaz",
        url=get_url(),
        prefix="SON",
        read_file=pd.read_excel,
    ).drop(columns="File")

    # The columns after the date are the hours ending from 1h to 24h.
    dataset = dataset.melt(
        id_vars=dataset.columns[0], var_name="Hour", value_name="Value"
    )

    # The starts of the hours.
    index = pd.to_datetime(
        dataset.iloc[:, 0].astype(str)
        + " "
        + (
            dataset.iloc[:, 1].astype(str).str.replace("h", "").astype(int) - 1
        ).astype(str),
        format="%Y-%m-%d %H",
    )

    # The values are the demand in MW multiplied by 125/148.
    electricity_demand_time_series = pd.Series(
        dataset["Value"].to_numpy(dtype="float64") * 148 / 125,
        index=index,
    )

    electricity_demand_time_series = (
        electricity_demand_time_series.sort_index()
    )

    electricity_demand_time_series = (
        utils.time_series.localize_interval_starts(
            electricity_demand_time_series,
            "Africa/Algiers",
            pd.Timedelta(hours=1),
        )
    )

    return electricity_demand_time_series
