"""
License: AGPL-3.0.

Description:

    Tests that the scripts read and validate their configuration files,
    reject misspelt options, and run the step of their settings.
"""

import glob
import importlib
import logging
import os
import re
import sys
import types

import pydantic
import pytest

import check
import ml_models.registry
import plot
import retrieve
import utils.config
import utils.paths

# The folder of the cross-validation results among the arguments of a
# figure, which depends on the data folder of each test.
RESULTS_FOLDER = object()

SCRIPTS = [
    "assemble",
    "check",
    "cross_validate",
    "forecast",
    "plot",
    "retrieve",
    "train",
    "validate",
]


# The configuration files of each settings, by the module that defines
# them: a script, or a module of the machine learning models.
CONFIGURATION_FILES = {
    **{script: [f"{script}_config.yaml"] for script in SCRIPTS},
    "check": [
        "check_config.yaml",
        "check_data_sources_config.yaml",
        "check_flags_config.yaml",
    ],
    "publish": ["publish_config.yaml"],
    "sync": ["sync_config.yaml"],
    "ml_models.data": ["ml_config.yaml"],
    "ml_models.xgboost": ["xgboost_config.yaml"],
    "ml_models.lstm": ["lstm_config.yaml"],
}


def _read_markers(file_path: str) -> dict[str, str | None]:
    """
    Read whether each setting of a configuration file is required.

    Parameters
    ----------
    file_path : str
        The path of the configuration file.

    Returns
    -------
    dict[str, str | None]
        "REQUIRED" or "OPTIONAL", from the first line of the comments
        above each setting, or those of the setting above it when it
        has none, or None without a marker.
    """
    with open(file_path, encoding="utf-8") as file:
        lines = file.read().splitlines()
    markers: dict[str, str | None] = {}
    marker = None
    for number, line in enumerate(lines):
        setting = re.match(r"^([A-Za-z_]+):", line)
        if setting is None:
            continue
        comments: list[str] = []
        above = number - 1
        while above >= 0 and lines[above].startswith("#"):
            comments.insert(0, lines[above])
            above -= 1
        if comments:
            marker = next(
                (
                    word
                    for word in ("REQUIRED", "OPTIONAL")
                    if comments[0].startswith(f"# {word}")
                ),
                None,
            )
        elif above < 0 or not re.match(r"^[A-Za-z_]+:", lines[above]):
            marker = None
        markers[setting.group(1)] = marker
    return markers


@pytest.mark.parametrize("module", sorted(CONFIGURATION_FILES))
def test_settings_are_in_their_files_and_documentation(module):
    """
    Test that each setting is in a configuration file and documented.

    Each setting of a ConfigModel is in one of its configuration files,
    marked REQUIRED if it has no default and OPTIONAL if it has one, and
    named in the documentation of webpage/docs.
    """
    config_model = importlib.import_module(module).ConfigModel
    markers: dict[str, str | None] = {}
    for file_name in CONFIGURATION_FILES[module]:
        markers |= _read_markers(
            os.path.join(utils.paths.CONFIG_FOLDER, file_name)
        )
    documentation = ""
    for file_path in glob.glob(
        os.path.join(
            utils.paths.REPOSITORY_FOLDER, "webpage", "docs", "**", "*.md"
        ),
        recursive=True,
    ):
        with open(file_path, encoding="utf-8") as file:
            documentation += file.read()

    for name, field in config_model.model_fields.items():
        expected = "REQUIRED" if field.is_required() else "OPTIONAL"
        assert markers.get(name) == expected, (
            f"{name} is not marked {expected} in "
            f"{', '.join(CONFIGURATION_FILES[module])}"
        )
        assert re.search(rf"\b{name}\b", documentation), (
            f"{name} is not in the documentation"
        )


def _use_configuration(monkeypatch, tmp_path, script, content):
    """
    Pass a configuration file to a script on the command line.

    Parameters
    ----------
    monkeypatch : pytest.MonkeyPatch
        The patcher of the command line.
    tmp_path : pathlib.Path
        The folder of the file.
    script : str
        The name of the script.
    content : str
        The content of the file.
    """
    config_file_path = tmp_path / f"{script}_config.yaml"
    config_file_path.write_text(content)
    monkeypatch.setattr(
        sys, "argv", [f"{script}.py", "--config", str(config_file_path)]
    )


@pytest.mark.parametrize("script", SCRIPTS)
def test_default_configuration_is_valid(script, monkeypatch):
    """Test that the script reads its default configuration."""
    config_file_path = os.path.join(
        utils.paths.CONFIG_FOLDER,
        f"{script}_config.yaml",
    )
    monkeypatch.setattr(
        sys, "argv", [f"{script}.py", "--config", config_file_path]
    )

    config = utils.config.read_and_check_configuration(
        script, importlib.import_module(script).ConfigModel
    )

    assert config.model_dump()


@pytest.mark.parametrize(
    ("script", "message"),
    [("sync", "bucket must be given"), ("publish", "zenodo_record must be")],
)
def test_default_configuration_names_no_target(script, message, monkeypatch):
    """Test that nothing is sent to a bucket or record by default."""
    config_file_path = os.path.join(
        utils.paths.CONFIG_FOLDER, f"{script}_config.yaml"
    )
    monkeypatch.setattr(
        sys, "argv", [f"{script}.py", "--config", config_file_path]
    )

    with pytest.raises(ValueError, match=message):
        utils.config.read_and_check_configuration(
            script, importlib.import_module(script).ConfigModel
        )


@pytest.mark.parametrize(
    ("script", "content", "message"),
    [
        ("retrieve", "variable: populaton\n", "variable"),
        (
            "retrieve",
            "variable: electricity_demand\n",
            "data source must be specified",
        ),
        (
            "retrieve",
            "variable: electricity_demand\nelectricity_data_source: x\n",
            "'x' is not recognized",
        ),
        (
            "retrieve",
            "variable: gridded_weather\nweather_variable:\n",
            "weather variable must be specified",
        ),
        ("check", "check: flag\n", "check"),
        (
            "check",
            "check: flags\nmaximum_age_days: 30\n",
            "maximum_age_days applies only to the check of the data sources",
        ),
        (
            "check",
            "check: data_availability\nskipped_data_sources:\n  ons: x\n",
            "skipped_data_sources applies only",
        ),
        (
            "retrieve",
            (
                "variable: electricity_demand\nelectricity_data_source: "
                "entsoe\nyear: 2024\n"
            ),
            "option year does not apply to the electricity_demand",
        ),
        (
            "retrieve",
            "variable: population\noffline: true\n",
            "option offline does not apply to the population",
        ),
        (
            "retrieve",
            "variable: population\nclimate_model: CESM2\n",
            "option climate_model does not apply",
        ),
        ("plot", "figure: ml_results\n", "version must be provided"),
        (
            "plot",
            "figure: data_availability\ncompare_with_version: a\n",
            "only for the ml_results figure",
        ),
        (
            "plot",
            "figure: status\nmetric: MAPE\n",
            "only for the ml_results figure",
        ),
        (
            "plot",
            "figure: ml_results\nversion: a\nvalidation_results: b\n",
            "only for the status figures",
        ),
        ("plot", "figure: forecast\n", "'code' is required"),
        (
            "plot",
            "figure: data_availability\ncode: AUS_NSW\n",
            "'code' is required for the forecast figure, and only",
        ),
        ("assemble", "target_use: testing\n", "target_use"),
        (
            "retrieve",
            "variable: population\nscenario: SSP6\n",
            "'SSP6' is not available",
        ),
        (
            "retrieve",
            "variable: annual_electricity_demand_per_capita\nscenario: SSP2\n",
            "'SSP2' is not available",
        ),
        (
            "retrieve",
            (
                "variable: electricity_demand\nelectricity_data_source: "
                "entsoe\nscenario: SSP2\n"
            ),
            "electricity_demand has no scenarios",
        ),
        (
            "retrieve",
            "variable: temperature\nclimate_model: CESM3\n",
            "climate model 'CESM3' is not available",
        ),
        (
            "retrieve",
            (
                "variable: temperature\nclimate_model: CESM2\n"
                "scenario: SSP1-1.9\n"
            ),
            "'SSP1-1.9' is not available",
        ),
        (
            "retrieve",
            "variable: temperature\nscenario: SSP3-7.0\n",
            "'SSP3-7.0' is not available for every climate model",
        ),
        (
            "assemble",
            "target_use: forecasting\nscenario_for_population: SSP2-45\n",
            "'SSP2-45' is not available",
        ),
        (
            "assemble",
            "target_use: forecasting\nscenario_for_temperature: SSP2-4.5\n",
            (
                "climate_model_for_temperature and scenario_for_temperature "
                "must be given together"
            ),
        ),
        (
            "assemble",
            "target_use: forecasting\nclimate_model_for_temperature: CESM2\n",
            "must be given together",
        ),
        ("train", "", "reserve_testing_set"),
        (
            "retrieve",
            "variable: population\nstart_yr: 2020\n",
            "start_yr\n  Extra inputs are not permitted",
        ),
        (
            "sync",
            "direction: upload\nbucket: b\ndryrun: true\n",
            "dryrun\n  Extra inputs are not permitted",
        ),
        ("sync", "direction: both\nbucket: b\n", "direction"),
        ("sync", "direction: upload\nbucket:\n", "bucket must be given"),
        (
            "publish",
            "zenodo_record: latest\nversion: '1.1.0'\nfiles: [m.json]\n",
            "or 'new' to create a record",
        ),
        (
            "publish",
            "zenodo_record: 1\nversion: '1.1.0'\nfiles: []\n",
            "files of the release must be given",
        ),
    ],
)
def test_invalid_configuration(
    monkeypatch, tmp_path, script, content, message
):
    """Test that a misspelt or missing setting stops the script."""
    _use_configuration(monkeypatch, tmp_path, script, content)

    with pytest.raises(ValueError, match=message):
        utils.config.read_and_check_configuration(
            script, importlib.import_module(script).ConfigModel
        )


def test_missing_configuration_file(monkeypatch, tmp_path):
    """Test that a missing configuration file is reported."""
    monkeypatch.setattr(
        sys, "argv", ["check.py", "--config", str(tmp_path / "none.yaml")]
    )

    with pytest.raises(FileNotFoundError, match=r"none\.yaml"):
        utils.config.read_and_check_configuration("check", check.ConfigModel)


@pytest.mark.parametrize(
    ("settings", "function", "arguments"),
    [
        (
            {
                "variable": "electricity_demand",
                "electricity_data_source": "entsoe",
                "code": "FRA",
                "offline": True,
            },
            "electricity_demand",
            ("entsoe", "FRA", None),
        ),
        (
            {"variable": "population", "start_year": 2020, "end_year": 2021},
            "population",
            (None, None, None, 2020, 2021, None),
        ),
        (
            {
                "variable": "gridded_weather",
                "weather_variable": "temperature",
                "year": 2020,
                "climate_model": "CESM2",
            },
            "gridded_weather",
            (None, None, 2020, None, None, "temperature", "CESM2", None),
        ),
        (
            {"variable": "temperature", "code": "DEU", "year": 2020},
            "temperature",
            ("DEU", None, 2020, None, None, None, None),
        ),
    ],
)
def test_retrieve_dispatch(monkeypatch, settings, function, arguments):
    """Test that retrieve.py runs the retrieval of its variable."""
    calls = []
    logs: list[str] = []
    monkeypatch.setattr(retrieve.utils.config, "set_up_logging", logs.append)
    module = getattr(retrieve.retrievals, function)
    monkeypatch.setattr(
        module,
        "run_data_retrieval",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    retrieve.main(retrieve.ConfigModel(**settings))

    assert calls[0][0] == arguments
    if function == "electricity_demand":
        assert calls[0][1] == {"offline": True, "latest_requests": None}
    assert logs == [
        "retrieval_of_electricity_demand_from_entsoe"
        if function == "electricity_demand"
        else f"retrieval_of_{function}"
    ]


@pytest.mark.parametrize(
    "variable",
    [
        "annual_electricity_demand_per_capita",
        "gridded_population",
        "gdp_ppp_per_capita",
        "gridded_gdp_ppp",
    ],
)
def test_retrieve_dispatch_by_scenario(monkeypatch, variable):
    """Test the variables given by years and scenarios."""
    calls = []
    monkeypatch.setattr(
        getattr(retrieve.retrievals, variable),
        "run_data_retrieval",
        lambda *args: calls.append(args),
    )

    scenario = (
        "SSP2-45"
        if variable == "annual_electricity_demand_per_capita"
        else "SSP2"
    )

    retrieve.main(
        retrieve.ConfigModel(variable=variable, year=2030, scenario=scenario)
    )

    assert calls == [(None, None, 2030, None, None, scenario)]


@pytest.mark.parametrize(
    "name", ["data_availability", "data_sources", "flags", "related_entities"]
)
def test_check_dispatch(monkeypatch, caplog, name):
    """Test that check.py runs its check and logs its settings."""
    calls = []
    monkeypatch.setattr(
        getattr(check.checks, name),
        "run_check",
        lambda *args: calls.append(args),
    )

    with caplog.at_level(logging.INFO):
        check.main(check.ConfigModel(check=name))

    assert len(calls) == 1
    assert f" - check: {name}" in caplog.text


@pytest.mark.parametrize(
    ("settings", "module", "arguments"),
    [
        ({"figure": "data_availability"}, "data_availability", ()),
        (
            {"figure": "map_of_available_entities"},
            "map_of_available_entities",
            (),
        ),
        (
            {
                "figure": "ml_results",
                "version": "v1",
                "results": "cross_validation",
                "metric": "MAPE",
            },
            "ml_results",
            ("v1", None, RESULTS_FOLDER, "MAPE"),
        ),
        ({"figure": "forecast", "code": "AUS_NSW"}, "forecast", ("AUS_NSW",)),
        (
            {"figure": "status", "validation_results": "a.parquet"},
            "status",
            ({"validation": "a.parquet", "cross_validation": None},),
        ),
    ],
)
def test_plot_dispatch(monkeypatch, settings, module, arguments):
    """Test that plot.py draws its figure in the folder of figures."""
    calls = []
    monkeypatch.setattr(
        getattr(plot.figures, module),
        "plot",
        lambda *args, **kwargs: calls.append(args + tuple(kwargs.values())),
    )

    plot.main(plot.ConfigModel(**settings))

    arguments = tuple(
        utils.paths.get_results_folder("cross_validation")
        if argument is RESULTS_FOLDER
        else argument
        for argument in arguments
    )
    assert calls == [(utils.paths.get_results_folder("figures"), *arguments)]
    assert os.path.isdir(utils.paths.get_results_folder("figures"))


@pytest.mark.parametrize(
    ("script", "function", "settings", "arguments"),
    [
        (
            "train",
            "run_model_training",
            {"reserve_testing_set": True, "use_validation_set": False},
            (True, False, None, "ml_config", "model_config"),
        ),
        (
            "validate",
            "run_model_validation",
            {"used_validation_set": True, "model_path": "m"},
            (True, "m", None, "ml_config"),
        ),
        (
            "cross_validate",
            "run_model_cross_validation",
            {"n_jobs": 2, "holdout": "country"},
            (2, None, "ml_config", "model_config", "country"),
        ),
        (
            "forecast",
            "run_forecasting",
            {"data_path": "d"},
            (None, "d", "ml_config"),
        ),
        (
            "assemble",
            "run_data_assembly",
            {"target_use": "forecasting", "start_year": 2030},
            ("forecasting", None, 2030, None, None, None, None, None, None),
        ),
    ],
)
def test_main_of_the_scripts(
    monkeypatch, script, function, settings, arguments
):
    """Test that the main function runs the step with its settings."""
    module = importlib.import_module(script)
    calls = []
    monkeypatch.setattr(module, function, lambda *args: calls.append(args))
    if hasattr(module, "ml_models") and hasattr(module.ml_models, "data"):
        ml_config = types.SimpleNamespace(algorithm="xgboost")
        monkeypatch.setattr(
            module.ml_models.data,
            "read_and_check_ml_configuration",
            lambda: ml_config,
        )
        monkeypatch.setattr(
            ml_models.registry,
            "read_model_configuration",
            lambda algorithm: f"model_config of {algorithm}",
        )
        arguments = tuple(
            {
                "ml_config": ml_config,
                "model_config": "model_config of xgboost",
            }.get(argument, argument)
            for argument in arguments
        )

    module.main(module.ConfigModel(**settings))

    assert calls == [arguments]


def test_scenarios_are_spelt_as_in_the_catalogue():
    """Test that the scenarios and models are found in any case."""
    retrieval = retrieve.ConfigModel(
        variable="temperature", climate_model="cesm2", scenario="ssp2-4.5"
    )
    assembly = importlib.import_module("assemble").ConfigModel(
        target_use="forecasting",
        scenario_for_annual_electricity_demand_per_capita="ssp2-baseline",
        scenario_for_population="ssp3",
        climate_model_for_temperature="hadgem3-gc31-ll",
        scenario_for_temperature="ssp5-8.5",
    )

    assert (retrieval.climate_model, retrieval.scenario) == (
        "CESM2",
        "SSP2-4.5",
    )
    assert (
        assembly.scenario_for_annual_electricity_demand_per_capita
        == "SSP2-Baseline"
    )
    assert assembly.scenario_for_population == "SSP3"
    assert assembly.scenario_for_gdp_ppp_per_capita is None
    assert (
        assembly.climate_model_for_temperature,
        assembly.scenario_for_temperature,
    ) == ("HadGEM3-GC31-LL", "SSP5-8.5")


def test_retrieve_needs_at_least_one_latest_request():
    """Test that the number of latest requests is at least one."""
    with pytest.raises(pydantic.ValidationError, match="latest_requests"):
        retrieve.ConfigModel(
            variable="electricity_demand",
            electricity_data_source="entsoe",
            latest_requests=0,
        )
