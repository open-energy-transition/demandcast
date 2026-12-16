"""
License: AGPL-3.0.

Description:

    Tests for the retrieval of electricity demand data from Ruggles et
    al.
"""

import pandas as pd
import pytest

import utils.data_sources
from retrievals.electricity_demand_data_sources import ruggles_et_al


@pytest.fixture
def serve(fake_downloads, tmp_path):
    """
    Get a function that serves the file of a balancing authority.

    Returns
    -------
    Callable
        A function that takes the balancing authority and, for each
        hour, its reported demand, category and cleaned demand.
    """

    def serve_file(
        balancing_authority: str, hours: dict[str, tuple[str, str, float]]
    ) -> None:
        """Write a synthetic file in the format of the source."""
        file_path = tmp_path / f"{balancing_authority}.csv"
        pd.DataFrame(
            [(time, *values, "EMPTY") for time, values in hours.items()],
            columns=[
                "date_time",
                "raw demand (MW)",
                "category",
                "cleaned demand (MW)",
                "forecast demand (MW)",
            ],
        ).to_csv(file_path, index=False)
        fake_downloads.serve(
            ruggles_et_al.get_url(balancing_authority), file_path
        )

    return serve_file


def test_download_and_extract_data(fake_downloads, assert_demand):
    """
    Test that the demand is the sum of the balancing authorities.

    The modelled values are kept, with their share of the demand. An
    anomalous value counts as modelled also when the value that replaces
    it is the same, as that of the first hour.
    """
    fake_downloads.serve(
        ruggles_et_al.get_url("SOCO"), "ruggles_et_al_soco.csv"
    )
    fake_downloads.serve(ruggles_et_al.get_url("AEC"), "ruggles_et_al_aec.csv")

    dataset = ruggles_et_al.download_and_extract_data_for_request(
        None, "USA_SE"
    )

    # The times of the files are the ends of the hours in UTC.
    assert_demand(
        dataset["Load (MW)"],
        "UTC",
        {
            "2016-01-01 00:00": 1000,
            "2016-01-01 01:00": 1000,
            "2016-01-01 02:00": 1000,
            "2016-01-01 03:00": 1000,
        },
    )
    assert dataset["Modelled share"].tolist() == [0.05, 0.9, 1, 0]


def test_hour_without_a_balancing_authority(serve):
    """Test that the sum of a part of the region is not its demand."""
    serve(
        "SOCO",
        {
            "2016-01-01 00:00:00": ("950", "OKAY", 950),
            "2016-01-01 01:00:00": ("940", "OKAY", 940),
        },
    )
    serve("AEC", {"2016-01-01 00:00:00": ("50", "OKAY", 50)})

    demand = ruggles_et_al.download_and_extract_data_for_request(
        None, "USA_SE"
    )["Load (MW)"]

    assert demand.iloc[0] == 1000
    assert demand.isna().tolist() == [False, True]


def test_late_times_of_ciso(serve, assert_demand, monkeypatch):
    """Test that the times of CISO are an hour earlier until the gap."""
    monkeypatch.setitem(
        ruggles_et_al.BALANCING_AUTHORITIES, "CAL", ["CISO", "BANC"]
    )
    serve(
        "CISO",
        {
            "2016-09-12 20:00:00": ("2000", "OKAY", 2000),
            "2016-09-12 21:00:00": ("2100", "OKAY", 2100),
            "2016-09-12 22:00:00": ("EMPTY", "MISSING", 2300),
            "2016-09-12 23:00:00": ("2400", "OKAY", 2400),
        },
    )
    serve(
        "BANC",
        {
            "2016-09-12 20:00:00": ("100", "OKAY", 100),
            "2016-09-12 21:00:00": ("100", "OKAY", 100),
            "2016-09-12 22:00:00": ("100", "OKAY", 100),
            "2016-09-12 23:00:00": ("100", "OKAY", 100),
        },
    )

    dataset = ruggles_et_al.download_and_extract_data_for_request(
        None, "USA_CAL"
    ).dropna()

    # The hour before the gap has no value of CISO any more.
    assert_demand(
        dataset["Load (MW)"],
        "UTC",
        {
            "2016-09-12 20:00": 2200,
            "2016-09-12 22:00": 2400,
            "2016-09-12 23:00": 2500,
        },
    )
    assert dataset["Modelled share"].tolist() == [0, 2300 / 2400, 0]


def test_regions_match_the_entities():
    """Test that the regions are the entities of the YAML file."""
    codes = utils.data_sources.read_codes_in(data_source="ruggles_et_al")

    assert sorted(codes) == sorted(
        f"USA_{region}" for region in ruggles_et_al.BALANCING_AUTHORITIES
    )
