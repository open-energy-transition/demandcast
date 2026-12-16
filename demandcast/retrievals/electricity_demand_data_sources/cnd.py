"""
License: AGPL-3.0.

Description:

    This module reads the electricity demand data of Panama from a
    dataset on Mendeley Data with the data of the Centro Nacional de
    Despacho (CND). Its file of the daily post-dispatch reports,
    Post-dispatch.xlsx, is downloaded manually, since the website
    refuses automated downloads of its files.

    The file gives the hourly load ("Carga Real"), generation, imports
    and exports in MW, at the start of each hour in the time of Panama,
    which has no daylight saving time: the hours of each week are
    numbered from 1, at 00:00. The load is that of the National
    Interconnected System (PAN_SIN), without Darién, the Emberá-Wounaan
    and Guna Yala comarcas, the Pearl Islands, Taboga, Tortí and the
    islands of Bocas del Toro.

    Source: https://data.mendeley.com/datasets/tcmmj4t6f4/1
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
        The code of Panama.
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
    return "https://data.mendeley.com/datasets/tcmmj4t6f4/1"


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
        The code of Panama.

    Returns
    -------
    electricity_demand_time_series : pandas.Series
        The electricity demand time series in MW.
    """
    dataset = utils.fetcher.read_manual_files(
        data_source_name="CND",
        url=get_url(),
        prefix="CND",
        read_file=pd.read_excel,
        access=" (the file Post-dispatch.xlsx)",
    )

    electricity_demand_time_series = pd.Series(
        dataset["Carga Real"].values,
        index=pd.to_datetime(dataset["Fecha Hora"]),
    )

    electricity_demand_time_series = (
        utils.time_series.localize_interval_starts(
            electricity_demand_time_series,
            "America/Panama",
            pd.Timedelta(hours=1),
        )
    )

    return electricity_demand_time_series
