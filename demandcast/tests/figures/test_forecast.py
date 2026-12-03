"""
License: AGPL-3.0.

Description:

    Tests for the figure of the latest forecast of a country or
    subdivision. They save a synthetic model, its training data, its
    validation and its forecast as the scripts save them, in the data
    folder of the tests.
"""

import os

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

import ml_models.files
import utils.manifest
import utils.paths
from figures import forecast

CODE = "AUS_NSW"
MODEL_NAME = "xgboost_model_20260101_000000"


@pytest.fixture(autouse=True)
def _close_figures():
    """Close the figures that a test draws."""
    yield
    plt.close("all")


def _hours(year: int) -> pd.DataFrame:
    """
    Get synthetic hours of a local year of New South Wales.

    Parameters
    ----------
    year : int
        The local year.

    Returns
    -------
    pandas.DataFrame
        The end of each hour in UTC, the code, the local year, the
        temperature and the annual values.
    """
    times = pd.date_range(
        f"{year - 1}-12-31 14:00", f"{year}-12-31 13:00", freq="h"
    )
    hours = np.arange(len(times))
    return pd.DataFrame(
        {
            "Time (UTC)": times,
            "Entity code": CODE,
            "Local year": year,
            forecast.TEMPERATURE: 290 + 8 * np.cos(2 * np.pi * hours / 8784),
            "Population": 8.8e6 + (year - 2023) * 2e5,
            "GDP PPP per capita (2021 international $)": 61e3,
            "Annual electricity demand per capita (kWh)": 10.4e3,
        }
    )


def _load(hours: pd.DataFrame, scale: float) -> np.ndarray:
    """
    Get a synthetic hourly demand in MW with a daily cycle.

    Parameters
    ----------
    hours : pandas.DataFrame
        The hours.
    scale : float
        The mean demand in MW.

    Returns
    -------
    numpy.ndarray
        The demand of each hour.
    """
    hour = pd.DatetimeIndex(hours["Time (UTC)"]).hour.to_numpy()
    return scale * (1 + 0.2 * np.sin(2 * np.pi * hour / 24))


def _save_model_and_forecast(tested: bool, with_validation: bool) -> None:
    """
    Save a model, its data, its validation and its forecast of 2024.

    Parameters
    ----------
    tested : bool
        Whether 2024 is the testing set of the model, with its actual
        demand in the training data.
    with_validation : bool
        Whether validate.py scored the model.
    """
    assembled = utils.paths.get_assembled_folder()
    os.makedirs(assembled, exist_ok=True)
    training = pd.concat(
        [_hours(2023), _hours(2024)] if tested else [_hours(2023)]
    )
    training["Load (MW)"] = _load(training, 8000)
    training_path = os.path.join(
        assembled, "assembled_data_for_training_20260101_000000.parquet"
    )
    training.to_parquet(training_path, index=False)
    inputs = _hours(2024)
    inputs_path = os.path.join(
        assembled, "assembled_data_for_forecasting_20260101_000000.parquet"
    )
    inputs.to_parquet(inputs_path, index=False)

    models = utils.paths.get_models_folder("xgboost")
    os.makedirs(models, exist_ok=True)
    model_path = os.path.join(models, f"{MODEL_NAME}.json")
    with open(model_path, "w", encoding="utf-8") as file:
        file.write("{}")
    utils.manifest.write_manifest(
        model_path,
        "model",
        {
            "dataset": {
                "path": utils.manifest.get_data_reference(training_path)
            },
            "splits": {
                "training": [[CODE, 2023]],
                "testing": [[CODE, 2024]] if tested else [],
            },
        },
    )
    if with_validation:
        ml_models.files.save_results(
            "validation",
            pd.DataFrame({"Entity code": [CODE], "Testing WAPE": [0.037]}),
            MODEL_NAME,
            "assembled_data_for_training_20260101_000000",
            "all",
            model_path=model_path,
            data_path=training_path,
        )
    forecasts = inputs.copy()
    forecasts["Forecast load (MW)"] = _load(forecasts, 10000)
    ml_models.files.save_results(
        "forecasts",
        forecasts,
        MODEL_NAME,
        "assembled_data_for_forecasting_20260101_000000",
        "all",
        model_path=model_path,
        data_path=inputs_path,
    )


@pytest.mark.parametrize("tested", [True, False])
def test_plot(tmp_path, tested):
    """Test that the figure is saved, with or without actual demand."""
    _save_model_and_forecast(tested=tested, with_validation=tested)

    figure_path = forecast.plot(str(tmp_path), CODE)

    assert figure_path == os.path.join(tmp_path, f"forecast_{CODE}_2024.png")
    assert os.path.exists(figure_path)


def test_get_errors():
    """Test the errors of the hourly profile and of the total."""
    _save_model_and_forecast(tested=True, with_validation=True)
    model_manifest = utils.manifest.read_manifest(
        os.path.join(
            utils.paths.get_models_folder("xgboost"), f"{MODEL_NAME}.json"
        )
    )
    times = pd.date_range("2024-01-01", periods=4, freq="h")
    actual = pd.Series([100.0, 100.0, 100.0, 100.0], index=times)

    lines = forecast._get_errors(
        CODE, 2024, MODEL_NAME, model_manifest or {}, actual, actual * 1.25
    )

    assert lines[0].startswith("Error of the hourly profile: 3.7%")
    assert lines[1].startswith("Error of the yearly demand: +25%")

    # A year that was not the testing set has no WAPE, and a year
    # without actual demand no error of its total.
    assert (
        forecast._get_errors(
            CODE,
            2025,
            MODEL_NAME,
            model_manifest or {},
            actual.iloc[:0],
            actual,
        )
        == []
    )


def test_get_week():
    """Test that the week is that of the hottest or the coldest day."""
    times = pd.date_range("2024-01-01", "2024-12-31 23:00", freq="h")
    temperature = pd.Series(10.0, index=times)
    temperature["2024-02-29"] = 40.0
    temperature["2024-01-02"] = -5.0

    # 29 February 2024 is a Thursday, and the week of 2 January, which
    # starts on Monday 1 January, is the first of the year.
    assert forecast._get_week(temperature, hottest=True) == pd.Timestamp(
        "2024-02-26"
    )
    assert forecast._get_week(temperature, hottest=False) == pd.Timestamp(
        "2024-01-01"
    )


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        (None, "There is no forecast"),
        ("other code", "has no AUS_VIC"),
    ],
)
def test_plot_errors(tmp_path, setup, message):
    """Test that a missing forecast or code stops the figure."""
    if setup:
        _save_model_and_forecast(tested=True, with_validation=False)
    code = "AUS_VIC" if setup else CODE

    with pytest.raises(ValueError, match=message):
        forecast.plot(str(tmp_path), code)


def test_plot_needs_the_code_in_training(tmp_path):
    """Test that a code that the model did not see stops the figure."""
    _save_model_and_forecast(tested=True, with_validation=False)
    model_path = os.path.join(
        utils.paths.get_models_folder("xgboost"), f"{MODEL_NAME}.json"
    )
    manifest = utils.manifest.read_manifest(model_path) or {}
    utils.manifest.write_manifest(
        model_path,
        "model",
        {"dataset": manifest["dataset"], "splits": {"training": []}},
    )

    with pytest.raises(ValueError, match="not in the training data"):
        forecast.plot(str(tmp_path), CODE)
