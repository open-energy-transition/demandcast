"""
License: AGPL-3.0.

Description:

    This script runs the example of DemandCast on the data that comes
    with the code, in example/data: the electricity demand of the five
    regions of the National Electricity Market (NEM) of Australia, from
    AEMO, with their temperature, population, GDP PPP per capita and
    annual electricity demand per capita, from 2019 to 2024. It needs
    no API key and no download.

    The example has its own data folder, data/example in the code
    folder, so that it never mixes with other data. Each step runs a
    script with its configuration file in this folder, after the first,
    which copies the data of the example into the data folder of the
    example:

    1. copy the data of the example;
    2. assemble the training data, 2019-2024;
    3. train a model on 2019-2023, keeping 2024 aside;
    4. validate the model on 2024;
    5. assemble the forecasting data, 2024;
    6. forecast the hourly demand of 2024;
    7. plot the forecast of Victoria against its actual demand.

    The steps stop at the first that fails. A run can start and end at
    any step:

        uv run python -m example.run [--from-step 3] [--to-step 4]

    The progress is logged in the terminal and in the example log, in
    the logs folder of the data folder of the example, where each step
    also writes its own log.
"""

import argparse
import dataclasses
import logging
import os
import shutil
import subprocess
import sys
import time

import utils.config
import utils.paths

# The folder of the configuration files of the example.
EXAMPLE_FOLDER = os.path.dirname(os.path.abspath(__file__))

# The data of the example, with the folders of a data folder.
EXAMPLE_DATA = os.path.join(EXAMPLE_FOLDER, "data")

# The data folder where the example runs.
EXAMPLE_DATA_FOLDER = os.path.join(utils.paths.CODE_FOLDER, "data", "example")


@dataclasses.dataclass(frozen=True)
class Step:
    """
    A step of the example.

    Attributes
    ----------
    description : str
        The name of the step in the log.
    script : str | None
        The script that the step runs, in the code folder, or None for
        the copy of the data of the example.
    config_file : str | None
        The configuration file of the script, in the example folder.
    """

    description: str
    script: str | None = None
    config_file: str | None = None


STEPS = (
    Step("copy of the data of the example"),
    Step(
        "assembly of the training data",
        "assemble.py",
        "assemble_training.yaml",
    ),
    Step("training", "train.py", "train.yaml"),
    Step("validation", "validate.py", "validate.yaml"),
    Step(
        "assembly of the forecasting data",
        "assemble.py",
        "assemble_forecasting.yaml",
    ),
    Step("forecast", "forecast.py", "forecast.yaml"),
    Step("figure", "plot.py", "plot.yaml"),
)


def copy_data() -> None:
    """
    Copy the data of the example into the data folder of the example.

    The files of the example replace those of the same name; the other
    files of the folder, such as the results of earlier runs, are kept.
    """
    data_folder = utils.paths.get_data_folder()
    for folder, _, file_names in os.walk(EXAMPLE_DATA):
        target_folder = os.path.join(
            data_folder, os.path.relpath(folder, EXAMPLE_DATA)
        )
        for file_name in file_names:
            if not file_name.endswith(".parquet"):
                continue
            os.makedirs(target_folder, exist_ok=True)
            shutil.copyfile(
                os.path.join(folder, file_name),
                os.path.join(target_folder, file_name),
            )
    logging.info(f"Data of the example copied to {data_folder}.")


def _run_step(step: Step) -> int:
    """
    Run a step.

    Parameters
    ----------
    step : Step
        The step.

    Returns
    -------
    int
        The exit code of the script, or 0 after the copy of the data.
    """
    if step.script is None or step.config_file is None:
        copy_data()
        return 0
    command = [
        sys.executable,
        step.script,
        "--config",
        os.path.join(EXAMPLE_FOLDER, step.config_file),
    ]
    # The command is made of the fixed steps above, without a shell.
    return subprocess.run(  # noqa: S603
        command, cwd=utils.paths.CODE_FOLDER, check=False
    ).returncode


def run_example(from_step: int = 1, to_step: int = len(STEPS)) -> int:
    """
    Run the steps of the example, from one of them to another.

    Parameters
    ----------
    from_step : int, optional
        The number of the first step to run, from 1.
    to_step : int, optional
        The number of the last step to run, by default the last one.

    Returns
    -------
    int
        0 if all the steps succeed, 1 otherwise.
    """
    logging.info(
        f"Example: steps {from_step} to {to_step} of {len(STEPS)}, in "
        f"{utils.paths.get_data_folder()}."
    )
    for number, step in enumerate(STEPS, start=1):
        if not from_step <= number <= to_step:
            continue
        name = f"{number}/{len(STEPS)} {step.description}"
        logging.info(f"Starting step {name}.")
        start = time.monotonic()
        exit_code = _run_step(step)
        if exit_code != 0:
            logging.error(
                f"Step {name} failed with exit code {exit_code}. Its log "
                f"is in {utils.paths.get_logs_folder()}. Resume with "
                f"--from-step {number}."
            )
            return 1
        logging.info(f"Step {name} done in {time.monotonic() - start:.0f} s.")
    logging.info(
        "Example done. The results are in "
        f"{utils.paths.get_data_folder('results')}."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """
    Read the arguments and run the example in its data folder.

    Parameters
    ----------
    argv : list[str] | None, optional
        The arguments, by default those of the command line.

    Returns
    -------
    int
        The exit code: 0 if all the steps succeed, 1 otherwise.
    """
    parser = argparse.ArgumentParser(
        description="Run the example on the data that comes with the code."
    )
    steps = range(1, len(STEPS) + 1)
    parser.add_argument(
        "--from-step",
        type=int,
        default=1,
        choices=steps,
        help="The number of the first step to run (default: 1).",
    )
    parser.add_argument(
        "--to-step",
        type=int,
        default=len(STEPS),
        choices=steps,
        help=f"The number of the last step to run (default: {len(STEPS)}).",
    )
    arguments = parser.parse_args(argv)
    if arguments.from_step > arguments.to_step:
        parser.error("--from-step must not be after --to-step.")

    # The scripts of the steps read the data folder from the
    # environment, which they inherit.
    os.environ[utils.paths.DATA_FOLDER_VARIABLE] = EXAMPLE_DATA_FOLDER
    utils.config.set_up_logging("example")
    logging.getLogger().addHandler(logging.StreamHandler())
    return run_example(arguments.from_step, arguments.to_step)


if __name__ == "__main__":
    sys.exit(main())
