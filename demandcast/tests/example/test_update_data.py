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
    """
    Test that each retrieval has a valid configuration.

    Notes
    -----
    The electricity demand is retrieved for one code of the example
    per data source, and the other variables for all its codes.
    """
    config_path = os.path.join(run.EXAMPLE_FOLDER, step.config_file)
    with open(config_path, encoding="utf-8") as file:
        config = retrieve.ConfigModel.model_validate(yaml.safe_load(file))

    if config.variable == "electricity_demand":
        assert config.code in update_data.get_codes()
        assert config.electricity_data_source in (
            update_data.get_shared_data_sources(str(config.code))
        )
    else:
        assert config.file == "example/codes.yaml"


def test_retrieval_of_each_data_source():
    """Test that the shared data of each code has a retrieval."""
    retrieved = {
        step.config_file
        for step in update_data.RETRIEVAL_STEPS
        if step.config_file is not None
    }
    for code in update_data.get_codes():
        for data_source in update_data.get_shared_data_sources(code):
            assert f"retrieve_electricity_demand_{data_source}.yaml" in (
                retrieved
            )


def test_regional_adjustment_runs_after_hourly_retrievals():
    """Run the regional adjustment after hourly demand."""
    steps = update_data.RETRIEVAL_STEPS
    regional_steps = [
        (index, step)
        for index, step in enumerate(steps)
        if step.config_file
        in {
            "retrieve_annual_electricity_demand_per_capita.yaml",
            "retrieve_annual_electricity_demand_per_capita_after_hourly.yaml",
        }
    ]

    assert [step.config_file for _, step in regional_steps] == [
        "retrieve_annual_electricity_demand_per_capita.yaml",
        "retrieve_annual_electricity_demand_per_capita_after_hourly.yaml",
    ]
    demand_indices = [
        index
        for index, step in enumerate(steps)
        if step.config_file
        and step.config_file.startswith("retrieve_electricity_demand_")
    ]
    assert demand_indices
    assert max(demand_indices) < regional_steps[-1][0]


def test_get_codes():
    """Test that the codes are the four countries of the example."""
    assert sorted(update_data.get_codes()) == ["CRI", "SGP", "TUR", "URY"]


def test_get_shared_data_sources():
    """Test that the data sources that cannot be shared are left out."""
    assert update_data.get_shared_data_sources("URY") == ["adme"]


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
    """
    Test that the years of the example are copied with attributes.

    Notes
    -----
    Uruguay has two data sources: ADME, whose data can be shared, and
    the IEA, whose data cannot.
    """
    code = "URY"
    times = pd.date_range("2018-06-01", "2025-06-01", freq="D")
    demand = pd.DataFrame({"Load (MW)": 1.0}, index=times)
    demand.attrs = {"fingerprint": "rules"}
    for data_source in ("adme", "iea"):
        _write(
            utils.paths.get_electricity_demand_file(
                "cleaned", code, data_source
            ),
            demand,
        )
        _write(
            utils.paths.get_electricity_demand_file(
                "cleaned", code, data_source, table="flags"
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
    cleaned = example_data / "electricity_demand" / "cleaned"
    assert sorted(path.name for path in cleaned.iterdir()) == [
        "URY_adme.parquet",
        "URY_adme_flags.parquet",
    ]
    copied = pd.read_parquet(cleaned / "URY_adme.parquet")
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
