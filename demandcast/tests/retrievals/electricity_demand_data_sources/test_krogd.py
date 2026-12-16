"""
License: AGPL-3.0.

Description:

    Tests for the retrieval of electricity demand data from KROGD.
"""

import datetime as dt
import logging
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd
import pytest

from retrievals.electricity_demand_data_sources import krogd

PAGE_URL = "https://www.data.go.kr/data/15065266/fileData.do"
HISTORY_URL = "https://www.data.go.kr/tcs/dss/selectHistAndCsvData.do"
DETAILS_URL = "https://www.data.go.kr/tcs/dss/selectDpkDetailInfo.do"
CURRENT_FILE_URL = "https://www.data.go.kr/tcs/dss/selectFileDataDownload.do"
LIMIT_URL = "https://www.data.go.kr/cmm/cmm/check-limit.json"

FIXTURES_FOLDER = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("extension", ["csv", "zip"])
def test_get_available_requests(extension, fake_downloads, tmp_path):
    """
    Test that the requests are the latest version of each year.

    The file of the current version comes from the request of the
    download button of the page, with the identifier of the version.
    The files of the earlier versions are CSV files or ZIP archives.
    """
    details_path = tmp_path / "details.html"
    details_path.write_text(
        (FIXTURES_FOLDER / "krogd_details_20241231.html")
        .read_text(encoding="utf-8")
        .replace("'csv'", f"'{extension}'"),
        encoding="utf-8",
    )
    fake_downloads.serve(PAGE_URL, "krogd_page.html")
    fake_downloads.serve(
        CURRENT_FILE_URL, "krogd_current_file.json", method="POST"
    )
    fake_downloads.serve(HISTORY_URL, "krogd_history.html", method="POST")
    # The fake downloads serve one file for a URL, so the details of the
    # versions are the same.
    fake_downloads.serve(DETAILS_URL, details_path, method="POST")

    requests = krogd.get_available_requests(
        "KOR", dt.date(2013, 1, 1), dt.date(2025, 12, 31)
    )

    # The version that ends in July 2024 is left out for the one that
    # ends in December, and the details are asked for each version.
    assert requests == [
        (
            pd.Timestamp("2013-01-01"),
            pd.Timestamp("2024-12-31"),
            "FILE_000000003092319",
        ),
        (
            pd.Timestamp("2025-01-01"),
            pd.Timestamp("2025-12-31"),
            "FILE_000000003601951",
        ),
    ]
    assert [
        request[2]["data"]["publicDataHistSn"]
        for request in fake_downloads.requests
        if request[1] == DETAILS_URL
    ] == ["2", "3"]
    assert [
        request[2]["data"]["publicDataDetailPk"]
        for request in fake_downloads.requests
        if request[1] == CURRENT_FILE_URL
    ] == ["uddi:6ade08d2-0014-4d22-b10c-c811e3273c70"]


def test_get_available_requests_without_current_file(fake_downloads):
    """Test that a current version without file stops the retrieval."""
    fake_downloads.serve(PAGE_URL, "krogd_page.html")
    fake_downloads.serve(
        CURRENT_FILE_URL, "krogd_no_current_file.json", method="POST"
    )

    with pytest.raises(ValueError, match="no file for the current version"):
        krogd.get_available_requests(
            "KOR", dt.date(2013, 1, 1), dt.date(2025, 12, 31)
        )


def test_download_and_extract_data_for_request(
    fake_downloads, assert_demand, caplog
):
    """
    Test that the hourly columns of the Korean files are read.

    The download limit of the portal is checked before the download.
    """
    fake_downloads.serve(LIMIT_URL, "krogd_limit.json", method="POST")
    fake_downloads.serve(
        krogd.get_url("FILE_000000003092319"), "krogd_2024.csv"
    )
    caplog.set_level(logging.INFO)

    time_series = krogd.download_and_extract_data_for_request(
        (
            pd.Timestamp("2024-01-01"),
            pd.Timestamp("2024-12-31"),
            "FILE_000000003092319",
        ),
        "KOR",
    )

    assert "from 2024-01-01 to 2024-12-31" in caplog.text
    # The times mark the end of each hour, and the empty rows at the end
    # of the file are left out.
    assert_demand(
        time_series,
        "Asia/Seoul",
        {
            "2023-12-31 16:00": 60000.5,
            "2023-12-31 17:00": 59000.25,
            "2024-01-01 15:00": 65000.75,
        },
    )


def test_download_and_extract_zipped_data_for_request(
    fake_downloads, assert_demand, tmp_path
):
    """
    Test that the CSV file in a ZIP archive of the portal is read.

    The archive also has a guide to the data, and its CSV file names the
    hours from 1:00 to 24:00:00.
    """
    fake_downloads.serve(LIMIT_URL, "krogd_limit.json", method="POST")
    archive_path = tmp_path / "krogd_2024.zip"
    _header, *rows = (
        (FIXTURES_FOLDER / "krogd_2024.csv")
        .read_text(encoding="cp949")
        .splitlines()
    )
    csv_text = "\n".join(["demand_date,1:00,2:00,24:00:00", *rows])
    with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("안내서.pdf", b"%PDF-1.4\n")
        archive.writestr("전력수요량.csv", csv_text.encode("cp949"))
    fake_downloads.serve(krogd.get_url("FILE_000000003092319"), archive_path)

    time_series = krogd.download_and_extract_data_for_request(
        (
            pd.Timestamp("2024-01-01"),
            pd.Timestamp("2024-12-31"),
            "FILE_000000003092319",
        ),
        "KOR",
    )

    assert_demand(
        time_series,
        "Asia/Seoul",
        {
            "2023-12-31 16:00": 60000.5,
            "2023-12-31 17:00": 59000.25,
            "2024-01-01 15:00": 65000.75,
        },
    )


@pytest.mark.parametrize("csv_names", [[], ["first.csv", "second.csv"]])
def test_download_of_an_archive_without_a_single_csv_file(
    csv_names, fake_downloads, tmp_path
):
    """Test that an archive without exactly one CSV file is an error."""
    fake_downloads.serve(LIMIT_URL, "krogd_limit.json", method="POST")
    archive_path = tmp_path / "krogd_2024.zip"
    with ZipFile(archive_path, "w") as archive:
        for name in ["guide.pdf", *csv_names]:
            archive.writestr(name, b"")
    fake_downloads.serve(krogd.get_url("FILE_000000003092319"), archive_path)

    with pytest.raises(ValueError, match="exactly one CSV file"):
        krogd.download_and_extract_data_for_request(
            (
                pd.Timestamp("2024-01-01"),
                pd.Timestamp("2024-12-31"),
                "FILE_000000003092319",
            ),
            "KOR",
        )


def test_download_past_the_limit(fake_downloads):
    """Test that a download stops when the portal asks for a CAPTCHA."""
    fake_downloads.serve(LIMIT_URL, "krogd_limit_captcha.json", method="POST")

    with pytest.raises(ConnectionError, match="CAPTCHA"):
        krogd.download_and_extract_data_for_request(
            (
                pd.Timestamp("2024-01-01"),
                pd.Timestamp("2024-12-31"),
                "FILE_000000003092319",
            ),
            "KOR",
        )

    # The file is not requested.
    assert [request[1] for request in fake_downloads.requests] == [LIMIT_URL]
