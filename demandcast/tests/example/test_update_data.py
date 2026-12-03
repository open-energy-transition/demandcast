"""
License: AGPL-3.0.

Description:

    Tests of the update of the data of the example: the configuration
    files of its retrievals, the copy of the years of the example and
    the stop when a file or a retrieval is missing.
"""

import os
from unittest.mock import patch

import pandas as pd
import pytest
import yaml

import retrieve
import utils.paths
from example import run, update_data


@pytest.mark.parametrize(
    "step", update_data.RETRIEVAL_STEPS, ids=lambda step: step.config_file
)
def test_configuration_files(step):
    """Test that each retrieval has a valid configuration."""
    config_path = os.path.join(run.EXAMPLE_FOLDER, step.config_file)
    with open(config_path, encoding="utf-8") as file:
        config = retrieve.ConfigModel.model_validate(yaml.safe_load(file))

    assert config.file == "example/codes.yaml"


def test_get_codes():
    """Test that the codes are the five regions of the NEM."""
    assert sorted(update_data.get_codes()) == [
        "AUS_NSW",
        "AUS_QLD1",
        "AUS_SA1",
        "AUS_TAS",
        "AUS_VIC",
    ]


def _write(file_path: str, data: pd.DataFrame) -> None:
    """
    Write a Parquet file in the data folder, with its folder.

    Parameters
    ----------
    file_path : str
        The path of the file.
    data : pandas.DataFrame
        The data.
    """
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    data.to_parquet(file_path)


def test_update_data(tmp_path, monkeypatch):
    """Test that the years of the example are copied with attributes."""
    code = "AUS_VIC"
    times = pd.date_range("2018-06-01", "2025-06-01", freq="D")
    demand = pd.DataFrame({"Load (MW)": 1.0}, index=times)
    demand.attrs = {"fingerprint": "rules"}
    _write(
        utils.paths.get_electricity_demand_file("cleaned", code, "aemo_nem"),
        demand,
    )
    _write(
        utils.paths.get_electricity_demand_file(
            "cleaned", code, "aemo_nem", table="flags"
        ),
        pd.DataFrame({"Flag": ["low_value"]}),
    )
    for indicator in update_data.INDICATORS:
        _write(
            os.path.join(
                utils.paths.get_indicator_folder(indicator), f"{code}.parquet"
            ),
            pd.DataFrame({"Value": 1.0}, index=times),
        )
    for year in range(2019, 2025):
        _write(
            os.path.join(
                utils.paths.get_indicator_folder("temperature"),
                f"{code}_{year}.parquet",
            ),
            pd.DataFrame({"Temperature - Top 1 (K)": [290.0]}),
        )
    example_data = tmp_path / "example_data"
    example_data.mkdir()
    old_file = example_data / "old.parquet"
    pd.DataFrame({"x": [1]}).to_parquet(old_file)
    monkeypatch.setattr(run, "EXAMPLE_DATA", str(example_data))

    with (
        patch.object(update_data, "get_codes", return_value=[code]),
        patch.object(
            update_data.cleaning.combining, "ensure_current_combination"
        ) as ensure_current_combination,
    ):
        update_data.update_data()

    ensure_current_combination.assert_called_once_with(code)
    assert not old_file.exists()
    copied = pd.read_parquet(
        example_data
        / "electricity_demand"
        / "cleaned"
        / f"{code}_aemo_nem.parquet"
    )
    assert copied.index.min() == update_data.START_TIME
    assert copied.index.max() == update_data.END_TIME
    assert copied.attrs == {"fingerprint": "rules"}
    assert (
        len(list((example_data / "temperature").glob(f"{code}_*.parquet")))
        == 6
    )


def test_main_stops_without_data():
    """Test that a missing file of the data folder stops the update."""
    with (
        patch.object(update_data.utils.config, "set_up_logging"),
        patch.object(update_data.logging, "getLogger"),
        patch.object(
            update_data, "update_data", side_effect=FileNotFoundError("no")
        ),
    ):
        assert update_data.main([]) == 1


def test_main_retrieves_first():
    """Test that --retrieve runs the retrievals until one fails."""
    with (
        patch.object(update_data.utils.config, "set_up_logging"),
        patch.object(update_data.logging, "getLogger"),
        patch.object(update_data, "update_data") as update,
        patch.object(
            update_data.run, "_run_step", side_effect=[0, 0, 1]
        ) as run_step,
    ):
        assert update_data.main(["--retrieve"]) == 1

    assert run_step.call_count == 3
    update.assert_not_called()

    with (
        patch.object(update_data.utils.config, "set_up_logging"),
        patch.object(update_data.logging, "getLogger"),
        patch.object(update_data, "update_data") as update,
        patch.object(update_data.run, "_run_step", return_value=0),
    ):
        assert update_data.main(["--retrieve"]) == 0

    update.assert_called_once_with()


def test_copy_needs_the_file(tmp_path):
    """Test that a missing file of the data folder raises an error."""
    with pytest.raises(FileNotFoundError, match="retrieve the data"):
        update_data._copy(str(tmp_path / "missing.parquet"), trim=False)
