"""
License: AGPL-3.0.

Description:

    Tests for the retrieval of electricity demand data from Oluwole et
    al.
"""

import pandas as pd

import utils.mendeley
from retrievals.electricity_demand_data_sources import oluwole_et_al

URL = (
    "https://api.mendeley.com/datasets/pxvdm26rn7/files/"
    "140d6dcc-90fb-4fa6-8e98-a91379b1ad60/file_downloaded?version=2"
)


def test_download_and_extract_data(
    fake_downloads, assert_demand, tmp_path, monkeypatch
):
    """
    Test that the unsuppressed demand is read on whole hours.

    All of it is marked as modelled.
    """
    file_path = tmp_path / "Nigeria demand.xlsx"
    with pd.ExcelWriter(file_path) as writer:
        pd.DataFrame([["Demand Timeseries"], [None], [None]]).to_excel(
            writer, sheet_name="Demand Timeseries", header=False, index=False
        )
        pd.DataFrame(
            {
                "date time": pd.to_datetime(
                    [
                        "2016-01-01 00:00:00",
                        "2016-04-09 10:59:59.999",
                        "2016-12-31 22:59:59.998",
                    ],
                    format="ISO8601",
                ),
                "Year": [2016, 2016, 2016],
                "Quarter": ["Q1", "Q2", "Q4"],
                "National Unsuppressed Demand": [4600.5, 5000.25, 5100.125],
                "National Suppressed Demand": [2500.5, 2900.25, 2925.125],
            }
        ).to_excel(
            writer, sheet_name="Demand Timeseries", startrow=3, index=False
        )
    fake_downloads.serve(URL, file_path)
    headers = {"Authorization": "Bearer test-token"}
    monkeypatch.setattr(utils.mendeley, "get_headers", lambda: headers)

    dataset = oluwole_et_al.download_and_extract_data_for_request(None, "NGA")

    assert fake_downloads.requests[0][2]["headers"] == headers
    # From April, the times of the file are 1 or 2 ms before the start
    # of the hours. They are rounded, and move one hour later to mark
    # the ends of the hours, in Lagos (UTC+1).
    assert_demand(
        dataset["Load (MW)"],
        "Africa/Lagos",
        {
            "2016-01-01 00:00": 4600.5,
            "2016-04-09 11:00": 5000.25,
            "2016-12-31 23:00": 5100.125,
        },
    )
    assert dataset["Modelled share"].tolist() == [1, 1, 1]
