"""
License: AGPL-3.0.

Description:

    This module retrieves the electricity demand data of the 13 regions
    of the contiguous United States from the dataset of Ruggles et al.,
    under the CC BY 4.0 license. The data is retrieved all at once, from
    one CSV file for each balancing authority of the region.

    The authors clean the hourly demand that the balancing authorities
    report to the EIA (EIA-930). Each file gives the reported demand,
    its category, and the cleaned demand, in MW, at the end of each hour
    in UTC. The category is OKAY for a reported value that the authors
    keep, and otherwise tells why they replace it: it is missing, or one
    of their screens finds it anomalous. They replace it with a modelled
    value, from a multiple imputation with the demand of the other
    balancing authorities.

    The demand of a region is the sum of the cleaned demand of its
    balancing authorities, which is that of the regional files of the
    dataset. Those files do not tell which values are modelled, so the
    module reads the files of the balancing authorities, and gives the
    share of the demand of each hour that is modelled. The modelled
    values are kept: their mean absolute error is 3.5% on average over
    the balancing authorities. They can last for months, such as those
    of SWPP, which is most of the Central region.

    Until 2016-09-12, the times of the balancing authority of CAISO
    (CISO) are one hour late: its daily profile is an hour later than in
    the same months of the later years, in summer and in winter, and
    moves an hour earlier after a gap of five hours in its reports. The
    module corrects them.

    The dataset leaves out the balancing authorities SEC (Florida) and
    OVEC (Mid-Atlantic), whose reports are not reliable. The demand of
    both regions is still within about 1% of that of the IEA. The demand
    leaves out the solar behind the meters.

    Source: https://github.com/truggles/EIA_Cleaned_Hourly_Electricity_Demand_Data
    Source: https://doi.org/10.5281/zenodo.3517196
    Source: https://doi.org/10.1038/s41597-020-0483-x
"""

import datetime as dt

import pandas as pd

import utils.columns
import utils.fetcher

# The balancing authorities of each region, by the code of its
# subdivision.
BALANCING_AUTHORITIES = {
    "CAL": ["BANC", "CISO", "IID", "LDWP", "TIDC"],
    "CAR": ["CPLE", "CPLW", "DUK", "SC", "SCEG"],
    "CENT": ["SPA", "SWPP"],
    "FLA": ["FMPP", "FPC", "FPL", "GVL", "HST", "JEA", "NSB", "TAL", "TEC"],
    "MIDA": ["PJM"],
    "MIDW": ["AECI", "LGEE", "MISO"],
    "NE": ["ISNE"],
    "NW": [
        "AVA",
        "BPAT",
        "CHPD",
        "DOPD",
        "GCPD",
        "IPCO",
        "NEVP",
        "NWMT",
        "PACE",
        "PACW",
        "PGE",
        "PSCO",
        "PSEI",
        "SCL",
        "TPWR",
        "WACM",
        "WAUW",
    ],
    "NY": ["NYIS"],
    "SE": ["AEC", "SOCO"],
    "SW": ["AZPS", "EPE", "PNM", "SRP", "TEPC", "WALC"],
    "TEN": ["TVA"],
    "TEX": ["ERCO"],
}

# The end of the period in which the times of CISO are one hour late:
# the first hour of the gap in its reports, in UTC.
CISO_LATE_END = pd.Timestamp("2016-09-12 22:00")

# The category of the reported values that the authors keep. The values
# of any other category are modelled.
REPORTED = "OKAY"


def get_available_requests(
    code: str, start_date: dt.date, end_date: dt.date
) -> list[None]:
    """
    Get the available requests.

    The data is retrieved all at once, so there is a single request,
    without parameters.

    Parameters
    ----------
    code : str
        The code of the region.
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


def get_url(balancing_authority: str) -> str:
    """
    Get the URL of the demand of a balancing authority on GitHub.

    Parameters
    ----------
    balancing_authority : str
        The code of the balancing authority, such as CISO.

    Returns
    -------
    str
        The URL of the file, in the version 1.4 of the dataset.
    """
    return (
        "https://raw.githubusercontent.com/truggles/"
        "EIA_Cleaned_Hourly_Electricity_Demand_Data/v1.4/data/"
        f"release_2020_Oct/balancing_authorities/{balancing_authority}.csv"
    )


def download_and_extract_data_for_request(
    request: None, code: str
) -> pd.DataFrame:
    """
    Download and extract electricity demand data.

    Parameters
    ----------
    request : None
        The single request of the data, without parameters.
    code : str
        The code of the region, such as USA_CAL.

    Returns
    -------
    electricity_demand_time_series : pandas.DataFrame
        The electricity demand time series in MW ("Load (MW)"), and the
        share of it that the authors modelled ("Modelled share").

    Notes
    -----
    An hour without the value of a balancing authority has no demand, as
    the sum of the others is not that of the region. Such is the last
    hour of the period in which the times of CISO are one hour late,
    which has no value once they are corrected.
    """
    demand = {}
    modelled = {}
    for balancing_authority in BALANCING_AUTHORITIES[code.split("_")[1]]:
        dataset = utils.fetcher.fetch_dataframe(
            get_url(balancing_authority),
            "csv",
            csv_kwargs={
                "usecols": ["date_time", "category", "cleaned demand (MW)"],
                "index_col": "date_time",
                "parse_dates": True,
            },
        )
        if balancing_authority == "CISO":
            times = pd.DatetimeIndex(dataset.index)
            dataset.index = times.where(
                times >= CISO_LATE_END, times - pd.Timedelta(hours=1)
            )
        values = dataset["cleaned demand (MW)"].astype("float64")
        demand[balancing_authority] = values
        modelled[balancing_authority] = values.where(
            dataset["category"] != REPORTED, 0.0
        )

    region_demand = pd.DataFrame(demand).sum(axis=1, skipna=False)
    return pd.DataFrame(
        {
            "Load (MW)": region_demand,
            utils.columns.MODELLED_SHARE: pd.DataFrame(modelled).sum(axis=1)
            / region_demand,
        }
    ).tz_localize("UTC")
