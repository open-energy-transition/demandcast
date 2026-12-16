"""
License: AGPL-3.0.

Description:

    Tests for the retrieval of electricity demand data from CND, from
    a manually downloaded file.
"""

import pandas as pd
import pytest

from retrievals.electricity_demand_data_sources import cnd


def test_download_and_extract_data(manual_downloads_folder, assert_demand):
    """Test that the real load of the post-dispatch report is read."""
    file_path = manual_downloads_folder / "CND_Post-dispatch.xlsx"
    pd.DataFrame(
        {
            "Fecha Hora": pd.to_datetime(
                ["2016-01-02 00:00", "2016-01-02 01:00", "2020-07-31 23:00"]
            ),
            "Semana": [1, 1, 30],
            "Hora (sem.)": [1, 2, 168],
            "Importación": [18.5, 15.25, 0.0],
            "Exportación": [0.0, 0.0, -100.5],
            "Carga Real": [1000.5, 980.25, 1200.125],
            "Generación": [990.0, 970.5, 1300.25],
        }
    ).to_excel(file_path, sheet_name="Post-dispatch Query", index=False)

    time_series = cnd.download_and_extract_data_for_request(None, "PAN")

    # The times are the starts of the hours: the first hour of each
    # week ("Hora (sem.)") starts at 00:00. They move one hour later to
    # mark their ends, at 01:00 in Panama (UTC-5), 06:00 in UTC.
    assert_demand(
        time_series,
        "America/Panama",
        {
            "2016-01-02 06:00": 1000.5,
            "2016-01-02 07:00": 980.25,
            "2020-08-01 05:00": 1200.125,
        },
    )


@pytest.mark.usefixtures("manual_downloads_folder")
def test_download_and_extract_data_without_files():
    """Test that the error says where to put the downloaded file."""
    with pytest.raises(FileNotFoundError, match="named starting with 'CND'"):
        cnd.download_and_extract_data_for_request(None, "PAN_SIN")
