"""
License: AGPL-3.0.

Description:

    This module retrieves the electricity demand data from the Korean
    Open Government Data (KROGD) portal in South Korea. The data is
    retrieved from the versions of the file data of the hourly national
    demand of the Korea Power Exchange (KPX), which the portal keeps and
    gives without login.

    The portal publishes a new version every year, and keeps the
    earlier ones in its history: the version that ends on 2020-12-31
    covers 2013 to 2020, and each later one its year. The module reads
    the versions from the dataset page, its history and their details,
    and downloads the latest version of each year. The dataset page
    names the current version, and the file of the current version comes
    from the request that the download button of the page makes.

    Before each download, the module makes the check of the download
    limit of the portal that the page makes. Past the limit, the portal
    asks to solve a CAPTCHA, and the module stops with an error instead
    of downloading.

    The file of a version is a CSV file, or a ZIP archive with the CSV
    file and a guide to the data. It gives the demand in MWh of each
    hour, at the generation side and provisional, by date and hour
    ending from 1 to 24 in the time of Korea, which has no daylight
    saving time. The columns of the hours are named from 1시 to 24시, or
    from 1:00 to 24:00:00.

    Source: https://www.data.go.kr/data/15065266/fileData.do
"""

import datetime as dt
import json
import logging
import re
from io import BytesIO
from zipfile import ZipFile, is_zipfile

import pandas as pd

import utils.fetcher
import utils.time_series

# The identifier of the dataset on the portal.
DATASET_ID = "15065266"

# The URL of the portal.
PORTAL_URL = "https://www.data.go.kr"


def _read_text(url: str, data: dict[str, str] | None = None) -> str:
    """
    Read a page of the portal, with a POST request if there is data.

    Parameters
    ----------
    url : str
        The URL of the page.
    data : dict[str, str] | None, optional
        The data of the POST request.

    Returns
    -------
    str
        The text of the page.
    """
    page = utils.fetcher.fetch_text(
        url,
        "POST" if data else "GET",
        post_data_params=data,
        header_params={"User-Agent": "Mozilla/5.0"},
    )
    return page


def _read_current_file_id(detail_id: str) -> str:
    """
    Read the identifier of the file of the current version.

    Parameters
    ----------
    detail_id : str
        The identifier of the current version on the portal.

    Returns
    -------
    str
        The identifier of its file.

    Raises
    ------
    ValueError
        If the portal gives no file for the current version.
    """
    answer = json.loads(
        _read_text(
            f"{PORTAL_URL}/tcs/dss/selectFileDataDownload.do",
            {
                "publicDataPk": DATASET_ID,
                "publicDataDetailPk": detail_id,
                "atchFileId": "",
                "fileDetailSn": "1",
                "publicDataTyCode": "PR0051",
            },
        )
    )
    if answer.get("status") is not True or not answer.get("atchFileId"):
        raise ValueError(
            "The portal of KROGD gives no file for the current version."
        )
    return str(answer["atchFileId"])


def _check_download_limit(file_id: str) -> None:
    """
    Check that the portal allows to download a file.

    Parameters
    ----------
    file_id : str
        The identifier of the file.

    Raises
    ------
    ConnectionError
        If the portal asks to solve a CAPTCHA, past its download limit.
    """
    answer = json.loads(
        _read_text(
            f"{PORTAL_URL}/cmm/cmm/check-limit.json",
            {"atchFileId": file_id, "fileDetailSn": "1"},
        )
    )
    if answer.get("needCaptcha"):
        raise ConnectionError(
            "The portal of KROGD asks to solve a CAPTCHA, past its download "
            "limit: retrieve the data again later."
        )


def _read_versions() -> dict[str, str]:
    """
    Read the versions of the file data on the portal.

    Returns
    -------
    dict[str, str]
        The identifier of the file of each version, by the last date of
        its data in the format YYYYMMDD.

    Raises
    ------
    ValueError
        If the dataset page has no current version.
    """
    page = _read_text(f"{PORTAL_URL}/data/{DATASET_ID}/fileData.do")
    current = re.search(r"전력수요량_(\d{8})", page)
    detail_id = re.search(
        rf"fn_fileDataDown\('{DATASET_ID}', '(uddi:[0-9a-f-]+)'", page
    )
    if current is None or detail_id is None:
        raise ValueError("The dataset page of KROGD has no current version.")
    versions = {current.group(1): _read_current_file_id(detail_id.group(1))}

    history = _read_text(
        f"{PORTAL_URL}/tcs/dss/selectHistAndCsvData.do",
        {"publicDataPk": DATASET_ID, "publicDataDetailPk": detail_id.group(1)},
    )
    for version_id, version_number, date in re.findall(
        r'data-public-pk="(uddi:[0-9a-f-]+)"\s+'
        r'data-public-detail-sn="(\d+)">\s*[^<]*?_(\d{8})',
        history,
    ):
        details = _read_text(
            f"{PORTAL_URL}/tcs/dss/selectDpkDetailInfo.do",
            {
                "publicDataDetailPk": version_id,
                "publicDataHistSn": version_number,
            },
        )
        version_file_id = re.search(
            r"'(FILE_\d+)', '\d+', '(?:csv|zip)'", details
        )
        if version_file_id is not None:
            versions[date] = version_file_id.group(1)

    return versions


def get_available_requests(
    code: str, start_date: dt.date, end_date: dt.date
) -> list[tuple[pd.Timestamp, pd.Timestamp, str]]:
    """
    Get the available requests.

    The requests are the latest version of each year between the dates,
    among the versions of the file data on the portal.

    Parameters
    ----------
    code : str
        The code of South Korea.
    start_date : datetime.date
        The first day of the data.
    end_date : datetime.date
        The last day of the data.

    Returns
    -------
    list[tuple[pandas.Timestamp, pandas.Timestamp, str]]
        The first and last day of the data of each version, and the
        identifier of its file, in chronological order. Each version
        starts the day after the previous one ends, and the first one
        at the start date.
    """
    latest_by_year: dict[str, tuple[str, str]] = {}
    for date, file_id in sorted(_read_versions().items()):
        if start_date.year <= int(date[:4]) <= end_date.year:
            latest_by_year[date[:4]] = (date, file_id)

    requests = []
    first_day = pd.Timestamp(start_date)
    for year in sorted(latest_by_year):
        date, file_id = latest_by_year[year]
        last_day = pd.Timestamp(date)
        requests.append((first_day, last_day, file_id))
        first_day = last_day + pd.Timedelta(days=1)
    return requests


def get_url(file_id: str) -> str:
    """
    Get the URL of a file of the electricity demand data on the portal.

    Parameters
    ----------
    file_id : str
        The identifier of the file.

    Returns
    -------
    str
        The URL of the file.
    """
    return (
        f"{PORTAL_URL}/cmm/cmm/fileDownload.do?atchFileId={file_id}"
        "&fileDetailSn=1&insertDataPrcus=N"
    )


def download_and_extract_data_for_request(
    version: tuple[pd.Timestamp, pd.Timestamp, str], code: str
) -> pd.Series:
    """
    Download and extract electricity demand data.

    Parameters
    ----------
    version : tuple[pandas.Timestamp, pandas.Timestamp, str]
        The first and last day of the data of the version, and the
        identifier of its file.
    code : str
        The code of South Korea.

    Returns
    -------
    electricity_demand_time_series : pandas.Series
        The electricity demand time series in MW.

    Raises
    ------
    ValueError
        If a ZIP archive does not contain exactly one CSV file.

    Notes
    -----
    The URL of a file does not say whether it is a CSV file or a ZIP
    archive, so its content is checked.
    """
    first_day, last_day, file_id = version
    logging.info(
        "Retrieving electricity demand data from "
        f"{first_day.date()} to {last_day.date()}."
    )

    _check_download_limit(file_id)
    response = utils.fetcher.fetch_response(
        get_url(file_id), timeout=utils.fetcher.FILE_TIMEOUT
    )
    content = BytesIO(response.content)
    if is_zipfile(content):
        content.seek(0)
        with ZipFile(content) as archive:
            csv_files = [
                name
                for name in archive.namelist()
                if name.lower().endswith(".csv")
            ]
            if len(csv_files) != 1:
                raise ValueError(
                    "The KROGD archive must contain exactly one CSV file."
                )
            with archive.open(csv_files[0]) as csv_file:
                dataset = pd.read_csv(csv_file, encoding="cp949")
    else:
        content.seek(0)
        dataset = pd.read_csv(content, encoding="cp949")
    dataset = dataset.dropna(subset=[dataset.columns[0]])

    # The columns after the date are the hours, named by their ends.
    dataset = dataset.melt(
        id_vars=dataset.columns[0], var_name="Hour", value_name="Value"
    )

    # The starts of the hours.
    hour_endings = (
        dataset.iloc[:, 1]
        .astype(str)
        .str.replace("시", "", regex=False)
        .str.replace(":00", "", regex=False)
        .astype(int)
    )
    index = pd.to_datetime(
        dataset.iloc[:, 0].astype(str) + " " + (hour_endings - 1).astype(str),
        format="%Y-%m-%d %H",
    )

    electricity_demand_time_series = pd.Series(
        dataset["Value"].values,
        index=index,
    )

    electricity_demand_time_series = (
        utils.time_series.localize_interval_starts(
            electricity_demand_time_series, "Asia/Seoul", pd.Timedelta(hours=1)
        )
    )

    return electricity_demand_time_series
