"""
License: AGPL-3.0.

Description:

    Tests of the runner of the example: its configuration files, its
    data, the copy of the data, the order of its steps, the start and
    the end at any step and the stop at the first step that fails.
"""

import os
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest
import yaml

import assemble
import forecast
import plot
import train
import utils.availability
import utils.paths
import validate
from example import run, update_data

SCRIPTS = {
    "assemble.py": assemble,
    "train.py": train,
    "validate.py": validate,
    "forecast.py": forecast,
    "plot.py": plot,
}

# The most that the data of the example may weigh, in MB, since it is
# kept in the repository.
MAXIMUM_SIZE = 20


@pytest.mark.parametrize(
    "step",
    [step for step in run.STEPS if step.script is not None],
    ids=lambda step: step.config_file,
)
def test_configuration_files(step):
    """Test that each step has a valid configuration of its script."""
    config_path = os.path.join(run.EXAMPLE_FOLDER, step.config_file)
    with open(config_path, encoding="utf-8") as file:
        config = SCRIPTS[step.script].ConfigModel.model_validate(
            yaml.safe_load(file)
        )

    if step.script == "assemble.py":
        assert config.file == "example/codes.yaml"
        assert os.path.exists(
            os.path.join(utils.paths.CODE_FOLDER, config.file)
        )


def test_example_data():
    """Test that the data of the example has every file of each code."""
    codes = utils.availability.check_and_get_codes_with(
        "electricity_demand_data",
        file_path=os.path.join(run.EXAMPLE_FOLDER, "codes.yaml"),
    )
    expected = set()
    for code in codes:
        for data_source in update_data.get_shared_data_sources(code):
            expected |= {
                f"electricity_demand/cleaned/{code}_{data_source}{table}"
                for table in (".parquet", "_flags.parquet")
            }
        expected |= {
            f"population/{code}.parquet",
            f"gdp_ppp_per_capita/{code}.parquet",
            f"annual_electricity_demand_per_capita/{code}.parquet",
        }
        expected |= {
            f"temperature/{code}_{year}.parquet" for year in range(2019, 2025)
        }
    found = {
        os.path.relpath(os.path.join(folder, name), run.EXAMPLE_DATA).replace(
            os.sep, "/"
        )
        for folder, _, names in os.walk(run.EXAMPLE_DATA)
        for name in names
        if name.endswith(".parquet")
    }
    size = sum(
        os.path.getsize(os.path.join(run.EXAMPLE_DATA, path)) for path in found
    )

    assert found == expected
    assert size < MAXIMUM_SIZE * 1e6


def test_copy_data(tmp_path, monkeypatch):
    """Test that the Parquet files are copied with their folders."""
    example_data = tmp_path / "example_data"
    (example_data / "population").mkdir(parents=True)
    pd.DataFrame({"Population": [1.0]}).to_parquet(
        example_data / "population" / "AUS_VIC.parquet"
    )
    (example_data / "README.md").write_text("Sources", encoding="utf-8")
    monkeypatch.setattr(run, "EXAMPLE_DATA", str(example_data))

    run.copy_data()

    data_folder = utils.paths.get_data_folder()
    assert os.path.exists(
        os.path.join(data_folder, "population", "AUS_VIC.parquet")
    )
    assert not os.path.exists(os.path.join(data_folder, "README.md"))


def test_run_step():
    """Test that a step runs its script from the code folder."""
    with patch.object(
        run.subprocess, "run", return_value=SimpleNamespace(returncode=3)
    ) as run_command:
        assert run._run_step(run.STEPS[-1]) == 3

    run_command.assert_called_once_with(
        [
            sys.executable,
            "plot.py",
            "--config",
            os.path.join(run.EXAMPLE_FOLDER, "plot.yaml"),
        ],
        cwd=utils.paths.CODE_FOLDER,
        check=False,
    )

    with patch.object(run, "copy_data") as copy_data:
        assert run._run_step(run.STEPS[0]) == 0
    copy_data.assert_called_once_with()


@pytest.mark.parametrize(
    ("from_step", "to_step", "exit_codes", "expected_steps", "expected_code"),
    [
        (1, 7, {}, [1, 2, 3, 4, 5, 6, 7], 0),
        (3, 4, {}, [3, 4], 0),
        (1, 7, {3: 1}, [1, 2, 3], 1),
    ],
)
def test_run_example(
    from_step, to_step, exit_codes, expected_steps, expected_code
):
    """Test that the steps run in order until one fails."""
    numbers = {step: number for number, step in enumerate(run.STEPS, 1)}
    steps_run = []

    def run_step(step):
        """
        Record the number of the step.

        Returns
        -------
        int
            The exit code of the step.
        """
        steps_run.append(numbers[step])
        return exit_codes.get(numbers[step], 0)

    with patch.object(run, "_run_step", side_effect=run_step):
        assert run.run_example(from_step, to_step) == expected_code

    assert steps_run == expected_steps


def test_main():
    """Test that main runs the steps in the example data folder."""
    with (
        patch.object(run, "run_example", return_value=0) as run_example,
        patch.object(run.utils.config, "set_up_logging"),
        patch.object(run.logging, "getLogger"),
    ):
        assert run.main(["--from-step", "4", "--to-step", "6"]) == 0
        run_example.assert_called_once_with(4, 6)
        assert utils.paths.get_data_folder() == run.EXAMPLE_DATA_FOLDER

        with pytest.raises(SystemExit):
            run.main(["--from-step", "8"])
        with pytest.raises(SystemExit):
            run.main(["--from-step", "5", "--to-step", "4"])
