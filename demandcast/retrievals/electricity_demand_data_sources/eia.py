"""
License: AGPL-3.0.

Description:

    This module retrieves the electricity demand data from the website
    of the US Energy Information Administration (EIA). The data is
    retrieved in six-month intervals.

    The API gives the hourly demand of each region in MW at the end of
    each hour in UTC. From 2022-06-16 to 2025-12-02, the times of the
    balancing authority of CAISO (CISO), which is most of the region of
    California (CAL), are one hour late: its values match the files of
    CAISO and its OASIS API an hour earlier.

    In 2020, the demand of the region of the Northwest (NW) is about 9%
    below that of the IEA and the sum of its balancing authorities in
    the dataset of Ruggles et al., which agree within 1%, and from 2021
    it is that of the IEA. The YAML file leaves out 2020 for this
    region, whose demand comes from the IEA.

    The demand of the regions leaves out the solar behind the meters.
    For New England, isone.py gives the gross demand, with the estimate
    of ISO New England of this solar added.

    The EIA republishes the data of the balancing authorities, so it
    is compiled in its YAML file: the combined demand of a code takes
    the data of its system operator first (see cleaning/combining.py).

    Source: https://www.eia.gov/opendata/browser/electricity/rto/region-data
"""

import datetime as dt
import logging

import pandas as pd

import utils.config
import utils.fetcher
import utils.time_series

# The period in which the times of CISO are one hour late in the data of
# the EIA, from its first day to the day after its last one, in UTC.
CISO_LATE_PERIOD = (
    pd.Timestamp("2022-06-16", tz="UTC"),
    pd.Timestamp("2025-12-03", tz="UTC"),
)


def get_available_requests(
    code: str, start_date: dt.date, end_date: dt.date
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """
    Get the available requests.

    Parameters
    ----------
    code : str
        The code of the subdivision.
    start_date : datetime.date
        The first day of the data.
    end_date : datetime.date
        The last day of the data.

    Returns
    -------
    list[tuple[pandas.Timestamp, pandas.Timestamp]]
        The six-month periods of the data, from their first day to the
        first day after them.

    Notes
    -----
    The requests are six-month periods, because the API gives at most
    5000 values per request. The end of a request is the start of its
    last hour, so the last request ends at the day after the last day
    of the data.
    """
    return utils.time_series.split_period(
        start_date, end_date + dt.timedelta(days=1), "6MS"
    )


def get_url(
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
    code: str,
) -> str:
    """
    Get the URL of the electricity demand data on the EIA website.

    Parameters
    ----------
    start_date : pandas.Timestamp
        The start of the period.
    end_date : pandas.Timestamp
        The end of the period.
    code : str
        The code of the region or of the balancing authority.

    Returns
    -------
    str
        The URL of the electricity demand data.

    Raises
    ------
    ValueError
        If the number of time points is greater than 5000, or if the
        EIA API key is not set.
    """
    if (end_date - start_date).days * 24 >= 5000:
        raise ValueError("The number of time points is greater than 5000.")

    api_key = utils.config.read_api_key("EIA_API_KEY", "EIA")

    start = start_date.strftime("%Y-%m-%dT%H")
    end = end_date.strftime("%Y-%m-%dT%H")

    subdivision_code = code.split("_")[1]

    return (
        "https://api.eia.gov/v2/electricity/rto/region-data/data/?"
        f"api_key={api_key}&facets[type][]=D&"
        f"facets[respondent][]={subdivision_code}&"
        f"start={start}&end={end}&frequency=hourly&data[0]=value&"
        "sort[0][column]=period&sort[0][direction]=asc&offset=0&length=5000"
    )


def download_and_extract_data_for_request(
    period: tuple[pd.Timestamp, pd.Timestamp], code: str
) -> pd.Series:
    """
    Download and extract electricity demand data.

    Parameters
    ----------
    period : tuple[pandas.Timestamp, pandas.Timestamp]
        The start and end of the period.
    code : str
        The code of the subdivision.

    Returns
    -------
    electricity_demand_time_series : pandas.Series
        The electricity demand time series in MW.

    Notes
    -----
    In the period in which the times of CISO are one hour late, its
    values in the demand of California are replaced with the ones of an
    hour later, which belong to the times.
    """
    start_date, end_date = period

    logging.info(
        "Retrieving electricity demand data from "
        f"{start_date.date()} to {end_date.date()}."
    )

    electricity_demand_time_series = _download(start_date, end_date, code)

    # Correct the times of CISO in the demand of California.
    late_start, late_end = CISO_LATE_PERIOD
    if (
        code == "USA_CAL"
        and start_date.tz_localize("UTC") < late_end
        and end_date.tz_localize("UTC") >= late_start
    ):
        ciso = _download(
            start_date, end_date + pd.Timedelta(hours=1), "USA_CISO"
        )
        electricity_demand_time_series = electricity_demand_time_series.astype(
            float
        )
        times = electricity_demand_time_series.index
        late = (times >= late_start) & (times < late_end)
        correction = ciso.shift(-1, freq="h").reindex(times) - ciso.reindex(
            times
        )
        electricity_demand_time_series[late] += correction[late]

    return electricity_demand_time_series.dropna()


def _download(
    start_date: pd.Timestamp, end_date: pd.Timestamp, code: str
) -> pd.Series:
    """
    Download the hourly demand of a region or balancing authority.

    Parameters
    ----------
    start_date : pandas.Timestamp
        The start of the period.
    end_date : pandas.Timestamp
        The end of the period.
    code : str
        The code of the region or of the balancing authority, such as
        USA_CAL or USA_CISO.

    Returns
    -------
    pandas.Series
        The electricity demand time series in MW, at times in UTC.

    Notes
    -----
    The API gives the values as text.
    """
    dataset = utils.fetcher.fetch_dataframe(
        get_url(start_date, end_date, code),
        "html",
        read_with="requests.get",
        read_as="json",
        json_keys=["response", "data"],
    )

    return pd.Series(
        pd.to_numeric(dataset["value"]).to_numpy(),
        index=pd.to_datetime(dataset["period"]),
    ).tz_localize("UTC")
