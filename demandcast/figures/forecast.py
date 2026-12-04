"""
License: AGPL-3.0.

Description:

    This module plots the latest forecast of a country or subdivision
    next to the data that the model learned from. The left column shows
    the last year of its training data, the right column the year of the
    forecast: the hourly demand and the temperature, as the mean and the
    range of each day, then, below them, the hourly demand of the weeks
    of the hottest and of the coldest day of the forecast. A table lists
    the annual values of the two years, and, if the actual demand of the
    forecast year is in the data of the model, the two errors of the
    forecast: that of its hourly profile, the WAPE of validate.py, and
    that of its yearly demand.

    The forecast is the latest of forecast.py, by the time in its name;
    its manifest gives its model and data, and that of the model its
    training data and the years of its sets.
"""

import glob
import os
from typing import Any, cast

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.layout_engine import ConstrainedLayoutEngine
from matplotlib.patches import Patch

import ml_models.files
import utils.codes
import utils.columns
import utils.figures
import utils.manifest
import utils.paths
import utils.time_zones

# The colors of the actual demand, of the forecast, of the temperature
# and of the grid.
ACTUAL_COLOR = "#333333"
FORECAST_COLOR = "#257de0"
TEMPERATURE_COLOR = "#f47230"
GRID_COLOR = "#e6e6e6"

# The temperature of the most populous cell of the code (see
# retrievals/temperature.py).
TEMPERATURE = "Temperature - Top 1 (K)"

# The annual values of the table: their column, their label and the
# factor that converts them to their unit.
ANNUAL_VALUES = (
    ("Population", "Population (millions)", 1e-6),
    (
        "GDP PPP per capita (2021 international $)",
        "GDP PPP per capita (thousand 2021 international $)",
        1e-3,
    ),
    (
        "Annual electricity demand per capita (kWh)",
        "Electricity demand per capita (MWh)",
        1e-3,
    ),
)

TEXT_SIZE = 11


def _read_manifest(file_path: str) -> dict[str, Any]:
    """
    Read the manifest of a file, which must have one.

    Parameters
    ----------
    file_path : str
        The path of the file.

    Returns
    -------
    dict[str, Any]
        The manifest.

    Raises
    ------
    ValueError
        If the file has no manifest.
    """
    manifest = utils.manifest.read_manifest(file_path)
    if manifest is None:
        raise ValueError(
            f"{file_path} has no manifest, which the figure of the forecast "
            "needs to find its model and its data."
        )
    return manifest


def _to_local_time(rows: pd.DataFrame, code: str) -> pd.DataFrame:
    """
    Index the hours by the local time of their start.

    Parameters
    ----------
    rows : pandas.DataFrame
        The hours of a code, with their end in UTC ("Time (UTC)").

    code : str
        The code of the country or subdivision.

    Returns
    -------
    pandas.DataFrame
        The hours, indexed by the local time of their start, without
        time zone.
    """
    times = pd.DatetimeIndex(rows[utils.columns.TIME]) - pd.Timedelta(hours=1)
    return rows.set_index(
        times.tz_localize("UTC")
        .tz_convert(utils.time_zones.get_time_zone(code))
        .tz_localize(None)
    ).sort_index()


def _plot_daily(
    ax: plt.Axes, values: pd.Series, color: str, label: str
) -> None:
    """
    Plot the mean and the range of each day of hourly values.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        The panel.
    values : pandas.Series
        The hourly values, indexed by their local time.
    color : str
        The color of the line of the means and, lighter, of the ranges.
    label : str
        The label of the line in the legend.
    """
    days = values.groupby(pd.DatetimeIndex(values.index).normalize())
    middle = pd.DatetimeIndex(days.mean().index) + pd.Timedelta(hours=12)
    ax.fill_between(
        middle,
        days.min().to_numpy(),
        days.max().to_numpy(),
        color=color,
        alpha=0.2,
        linewidth=0,
    )
    ax.plot(
        middle, days.mean().to_numpy(), color=color, linewidth=1.2, label=label
    )


def _get_week(temperature: pd.Series, hottest: bool) -> pd.Timestamp:
    """
    Get the Monday of the week of the hottest or of the coldest day.

    Parameters
    ----------
    temperature : pandas.Series
        The hourly temperature, indexed by its local time.
    hottest : bool
        Whether to find the hottest day, or else the coldest.

    Returns
    -------
    pandas.Timestamp
        The Monday of the week, from Monday to Sunday, of the day with
        the highest or the lowest mean temperature, moved to start and
        end in the year of the temperature.
    """
    means = temperature.groupby(
        pd.DatetimeIndex(temperature.index).normalize()
    ).mean()
    values = means.to_numpy()
    day = pd.DatetimeIndex(means.index)[
        int(values.argmax() if hottest else values.argmin())
    ]
    monday = day - pd.Timedelta(days=day.day_of_week)
    first = pd.Timestamp(day.year, 1, 1)
    last = pd.Timestamp(day.year, 12, 25)
    return min(max(monday, first), last)


def _format_year_axis(ax: plt.Axes, year: int) -> None:
    """
    Show a local year on the horizontal axis, with every other month.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        The panel.
    year : int
        The year.
    """
    ax.set_xlim(
        mdates.date2num(pd.Timestamp(year, 1, 1)),
        mdates.date2num(pd.Timestamp(year + 1, 1, 1)),
    )
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=range(1, 13, 2)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))


def _get_errors(
    code: str,
    year: int,
    model_name: str,
    model_manifest: dict[str, Any],
    actual: pd.Series,
    forecast: pd.Series,
) -> list[str]:
    """
    Get the lines that describe the errors of the forecast.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    year : int
        The local year of the forecast.
    model_name : str
        The name of the model of the forecast.
    model_manifest : dict[str, Any]
        The manifest of the model, with the years of its sets.
    actual : pandas.Series
        The actual hourly demand in MW of the forecast year, empty if
        the data of the model does not have it.
    forecast : pandas.Series
        The forecast hourly demand in MW.

    Returns
    -------
    list[str]
        The error of the hourly profile, if the year was the testing
        set of the model and validate.py scored it, and that of the
        yearly demand, if the actual demand is known.
    """
    lines = []
    testing = model_manifest.get("splits", {}).get("testing", [])
    validation = ml_models.files.find_latest_results(
        utils.paths.get_results_folder("validation"), model_name
    )
    if [code, year] in testing and validation is not None:
        errors = ml_models.files.read_results(validation).results
        wape = errors.loc[
            errors[utils.columns.ENTITY_CODE] == code, "Testing WAPE"
        ]
        if not wape.empty:
            lines.append(
                f"Error of the hourly profile: {wape.iloc[0] * 100:.1f}%\n"
                "(the WAPE of validate.py)"
            )
    common = actual.index.intersection(forecast.index)
    if len(common):
        actual_total = actual[common].sum()
        forecast_total = forecast[common].sum()
        lines.append(
            "Error of the yearly demand: "
            f"{(forecast_total / actual_total - 1) * 100:+.0f}%\n"
            f"({forecast_total / 1e6:.1f} TWh forecast, "
            f"{actual_total / 1e6:.1f} TWh actual)"
        )
    return lines


def _add_table(
    ax: plt.Axes,
    training: pd.DataFrame,
    inputs: pd.DataFrame,
    years: tuple[int, int],
    errors: list[str],
) -> None:
    """
    Add the table of the annual values and the errors of the forecast.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        The panel, without axes.
    training : pandas.DataFrame
        The hours of the last training year.
    inputs : pandas.DataFrame
        The hours of the forecast year, with the inputs of the forecast.
    years : tuple[int, int]
        The last training year and the forecast year.
    errors : list[str]
        The lines that describe the errors of the forecast.
    """
    ax.set_axis_off()
    rows = [
        [
            label,
            f"{training[column].mean() * factor:,.1f}",
            f"{inputs[column].mean() * factor:,.1f}",
        ]
        for column, label, factor in ANNUAL_VALUES
    ]
    table = ax.table(
        cellText=rows,
        colLabels=["Annual values", str(years[0]), str(years[1])],
        colWidths=[0.40, 0.09, 0.09],
        cellLoc="right",
        loc="upper left",
        edges="horizontal",
    )
    table.auto_set_font_size(False)
    table.set_fontsize(TEXT_SIZE)
    table.scale(1, 1.5)
    for (row, column), cell in table.get_celld().items():
        cell.set_edgecolor(GRID_COLOR)
        if column == 0:
            cell.set_text_props(ha="left")
        if row == 0:
            cell.set_text_props(weight="bold")
    if errors:
        ax.text(
            0.64,
            0.97,
            "\n\n".join(errors),
            transform=ax.transAxes,
            va="top",
            fontsize=TEXT_SIZE,
            linespacing=1.4,
        )


def _find_forecast() -> tuple[
    str, ml_models.files.Results, dict[str, Any], dict[str, Any]
]:
    """
    Find the latest forecast and the manifest of its model.

    Returns
    -------
    tuple[str, Results, dict[str, Any], dict[str, Any]]
        The path of the forecast, the forecast, its manifest and that of
        its model.

    Raises
    ------
    ValueError
        If there is no forecast, if its model is missing, or if one of
        them has no manifest.
    """
    forecast_path = ml_models.files.find_latest_results(
        utils.paths.get_results_folder("forecasts"), "*"
    )
    if forecast_path is None:
        raise ValueError("There is no forecast: run forecast.py first.")
    results = ml_models.files.read_results(forecast_path)
    manifest = _read_manifest(forecast_path)
    model_name = manifest["model"]["name"]
    model_paths = [
        path
        for path in glob.glob(
            os.path.join(
                utils.paths.get_data_folder("models"), "*", f"{model_name}.*"
            )
        )
        if not path.endswith(".manifest.json")
    ]
    if not model_paths:
        raise ValueError(f"The model {model_name} of the forecast is missing.")
    return forecast_path, results, manifest, _read_manifest(model_paths[0])


def _plot_weeks(
    week_axes: list[plt.Axes],
    year_ax: plt.Axes,
    forecast: pd.Series,
    actual: pd.Series,
    temperature: pd.Series,
) -> None:
    """
    Plot the hours of the weeks of the hottest and of the coldest day.

    Parameters
    ----------
    week_axes : list[matplotlib.axes.Axes]
        The panels of the two weeks.
    year_ax : matplotlib.axes.Axes
        The panel of the year of the forecast, where the weeks are
        hatched.
    forecast : pandas.Series
        The forecast hourly demand in MW, indexed by its local time.
    actual : pandas.Series
        The actual hourly demand in MW, empty if unknown.
    temperature : pandas.Series
        The hourly temperature of the forecast year.
    """
    for ax, hottest in zip(week_axes, (True, False), strict=True):
        monday = _get_week(temperature, hottest)
        end = monday + pd.Timedelta(days=7)
        for values, color in (
            (actual, ACTUAL_COLOR),
            (forecast, FORECAST_COLOR),
        ):
            week = values[(values.index >= monday) & (values.index < end)]
            if not week.empty:
                ax.plot(week.index, week / 1e3, color=color, linewidth=1.2)
        ax.set_xlim(mdates.date2num(monday), mdates.date2num(end))
        ax.xaxis.set_major_locator(mdates.DayLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%a\n%d %b"))
        ax.set_title(
            f"Week of the {'hottest' if hottest else 'coldest'} day of "
            f"{monday.year}",
            weight="bold",
            fontsize=TEXT_SIZE + 1,
        )
        year_ax.axvspan(
            mdates.date2num(monday),
            mdates.date2num(end),
            facecolor="none",
            edgecolor="#999999",
            hatch="////",
            linewidth=0,
            zorder=0,
        )


def plot(figure_directory: str, code: str) -> str:
    """
    Plot the latest forecast of a code next to its training data.

    Parameters
    ----------
    figure_directory : str
        The folder of the figure.
    code : str
        The code of the country or subdivision.

    Returns
    -------
    str
        The path of the figure, forecast_<code>_<year>.png.

    Raises
    ------
    ValueError
        If there is no forecast, if the forecast or its model has no
        manifest, or if the code is not in the forecast or in the
        training data of the model.
    """
    forecast_path, results, manifest, model_manifest = _find_forecast()
    model_name = manifest["model"]["name"]
    forecast = results.results[
        results.results[utils.columns.ENTITY_CODE] == code
    ]
    if forecast.empty:
        raise ValueError(
            f"The latest forecast, {forecast_path}, has no {code}."
        )
    year = int(forecast[utils.columns.LOCAL_YEAR].max())
    forecast = _to_local_time(
        forecast[forecast[utils.columns.LOCAL_YEAR] == year], code
    )

    inputs = pd.read_parquet(
        utils.manifest.resolve_data_reference(manifest["dataset"]["path"])
    )
    inputs = inputs[
        (inputs[utils.columns.ENTITY_CODE] == code)
        & (inputs[utils.columns.LOCAL_YEAR] == year)
    ]
    data = pd.read_parquet(
        utils.manifest.resolve_data_reference(
            model_manifest["dataset"]["path"]
        )
    )
    data = _to_local_time(data[data[utils.columns.ENTITY_CODE] == code], code)
    training_years = [
        int(entry[1])
        for entry in model_manifest.get("splits", {}).get("training", [])
        if entry[0] == code
    ]
    if not training_years:
        raise ValueError(
            f"{code} is not in the training data of the model {model_name}."
        )
    training_year = max(training_years)
    training = data[data[utils.columns.LOCAL_YEAR] == training_year]
    actual = data.loc[data[utils.columns.LOCAL_YEAR] == year, "Load (MW)"]

    fig = plt.figure(figsize=(13, 13), layout="constrained")
    # The top of the figure is left for its title and its legend.
    cast(ConstrainedLayoutEngine, fig.get_layout_engine()).set(
        rect=(0, 0, 1, 0.95)
    )
    grid = fig.add_gridspec(4, 2, height_ratios=[1.2, 1, 1, 0.55])
    demand_axes = [fig.add_subplot(grid[0, 0])]
    demand_axes.append(fig.add_subplot(grid[0, 1], sharey=demand_axes[0]))
    temperature_axes = [fig.add_subplot(grid[1, 0])]
    temperature_axes.append(
        fig.add_subplot(grid[1, 1], sharey=temperature_axes[0])
    )
    week_axes = [fig.add_subplot(grid[2, 0])]
    week_axes.append(fig.add_subplot(grid[2, 1], sharey=week_axes[0]))

    _plot_daily(
        demand_axes[0], training["Load (MW)"] / 1e3, ACTUAL_COLOR, "Actual"
    )
    if not actual.empty:
        _plot_daily(demand_axes[1], actual / 1e3, ACTUAL_COLOR, "Actual")
    _plot_daily(
        demand_axes[1],
        forecast["Forecast load (MW)"] / 1e3,
        FORECAST_COLOR,
        "Forecast",
    )
    for ax, rows in zip(
        temperature_axes,
        (training, _to_local_time(inputs, code)),
        strict=True,
    ):
        _plot_daily(
            ax, rows[TEMPERATURE] - 273.15, TEMPERATURE_COLOR, "Temperature"
        )
    for ax, shown_year in zip(
        (*demand_axes, *temperature_axes),
        (training_year, year, training_year, year),
        strict=True,
    ):
        _format_year_axis(ax, shown_year)
    demand_axes[0].set_title(
        f"{training_year}: last year of the training data",
        weight="bold",
        fontsize=TEXT_SIZE + 1,
    )
    demand_axes[1].set_title(
        f"{year}: forecast", weight="bold", fontsize=TEXT_SIZE + 1
    )
    demand_axes[0].set_ylabel("Electricity demand (GW)", fontsize=TEXT_SIZE)
    temperature_axes[0].set_ylabel(
        "Temperature where\nmost people live (°C)", fontsize=TEXT_SIZE
    )

    _plot_weeks(
        week_axes,
        demand_axes[1],
        forecast["Forecast load (MW)"],
        actual,
        _to_local_time(inputs, code)[TEMPERATURE],
    )
    week_axes[0].set_ylabel("Electricity demand (GW)", fontsize=TEXT_SIZE)

    for ax in (*demand_axes, *temperature_axes, *week_axes):
        ax.grid(axis="y", color=GRID_COLOR, linewidth=0.8)
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=TEXT_SIZE - 1)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)

    handles = [
        plt.Line2D([], [], color=ACTUAL_COLOR, linewidth=2, label="Actual"),
        plt.Line2D(
            [], [], color=FORECAST_COLOR, linewidth=2, label="Forecast"
        ),
        Patch(facecolor="#999999", alpha=0.4, label="Range of each day"),
        Patch(
            facecolor="none",
            edgecolor="#999999",
            hatch="////",
            label="Weeks shown below",
        ),
    ]
    fig.legend(
        handles=handles,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.975),
        ncols=len(handles),
        frameon=False,
        fontsize=TEXT_SIZE,
    )
    _add_table(
        fig.add_subplot(grid[3, :]),
        training,
        inputs,
        (training_year, year),
        _get_errors(
            code,
            year,
            model_name,
            model_manifest,
            actual,
            forecast["Forecast load (MW)"],
        ),
    )
    fig.suptitle(
        f"Electricity demand of {utils.codes.get_name_from_code(code)} "
        f"({code}): training data and forecast",
        y=1.0,
        weight="bold",
        fontsize=TEXT_SIZE + 3,
    )

    figure_path = os.path.join(figure_directory, f"forecast_{code}_{year}.png")
    utils.figures.save_figure(fig, figure_path)
    plt.close(fig)
    return figure_path
