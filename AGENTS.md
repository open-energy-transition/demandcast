# AGENTS.md

Instructions for AI coding agents working on DemandCast. Human contributors should read [CONTRIBUTING.md](CONTRIBUTING.md).

## Project

DemandCast retrieves hourly electricity demand, weather and socio-economic data from public sources, and trains machine learning models (XGBoost, and an optional LSTM) to forecast hourly electricity demand for countries and subdivisions. It is a Python 3.12+ project managed with [uv](https://docs.astral.sh/uv/).

## Pipeline

Each step is a script in `demandcast/`, configured by `config/<script>_config.yaml` (pass another file with `--config`):

1. `retrieve.py` downloads demand, weather and socio-economic data into `data/<variable>/`. It also cleans the electricity demand of each data source and combines the sources of each country or subdivision into one hourly series, in the stages `raw/`, `processed/`, `cleaned/` and `combined/`.
2. `assemble.py` merges the retrieved data into one dataset for training or forecasting, in `data/assembled/`. Its inputs are the rows of `DATASETS`: a new input is a new row, with its folder, columns and scenarios.
3. `train.py` trains a model; `validate.py` evaluates it on each entity's most recent year, and `cross_validate.py` on entities left out of training.
4. `forecast.py` predicts hourly demand in MW with a trained model.
5. `plot.py` draws figures. `check.py` runs one of four checks: the data availability, the data sources over the network, a report of the flags of the cleaned electricity demand, or the related entities (`checks/related_entities.py`). Related entities are countries and subdivisions whose shapes overlap; the check computes the share of the people of each that live in the shared area, and the splits of the training and the cross-validation read these shares through `utils/relations.py`.
6. `sync.py` copies the data folder to or from a private bucket of Google Cloud Storage, never overwriting or deleting files, and `publish.py` uploads a release (trained model, settings, forecasts) to Zenodo as a draft; their code is in `publishing/`.

Paths come from `utils/paths.py`; use its functions instead of hard-coding paths. Write files through `utils.files.writing`, and figures through `utils.figures.save_figure`, which give them their name only once complete, since several steps keep the files that exist. The inputs that come with the code (configuration, shapes, data source YAMLs, flag reviews) stay in the code folder, and everything the scripts write goes under the data folder: `data/`, or the folder named by `DEMANDCAST_DATA_FOLDER`. Each dataset has its own folder there, with its stages (`raw/`, `processed/`, ...), next to `assembled/`, `models/<algorithm>/`, `results/` (validation, cross-validation, forecasts, figures, check reports) and `logs/`.

The assembled datasets, the trained models and the results have a manifest next to them (`<name>.manifest.json`, see `utils/manifest.py`), with the checksums of the file and of its inputs, the version of the code and the settings; the scripts check it before they use a file.

Dependencies go one way: the scripts use `retrievals/`, `cleaning/`, `checks/`, `figures/` and `ml_models/`, which use `utils/`; `utils/` imports none of them (`tests/utils/test_dependencies.py` checks it).

The scenarios (SSP, IAMC and CMIP6), the climate models and the years of each projection and gridded dataset are listed once, in `utils/catalogue.py`; use it instead of writing them again. The names of the columns that the time series, the assembled data and the models share (`Time (UTC)`, `Entity code`, `Local year`) are in `utils/columns.py`; use its constants in the code.

## Layout

- `demandcast/`: the Python project. Run all Python commands from this folder, because modules are imported as top-level packages (`import utils.config`, not `import demandcast.utils.config`).
  - `retrievals/`: data retrieval. Each electricity demand source is a module plus a YAML file in `retrievals/electricity_demand_data_sources/`. The indicators (population, GDP PPP per capita, annual electricity demand per capita) save their years and scenarios with `retrievals/indicators.py`, and the gridded data extracts each country and subdivision with `retrievals/gridded.py`. The retrievals run each country and subdivision with `retrievals/runs.py`, which goes on after those that fail and lists them at the end.
  - `cleaning/`: the cleaning of the electricity demand of each data source (`electricity_demand.py`), its flags (`flags.py`), the reviews of the flags (`reviews.py`, which reads `checks/reviewed_flags.yaml`), and the combination of the data sources of each code into one hourly series, with the data source of each hour and whether it can be used for training (`combining.py`).
  - `checks/`: the checks of `check.py`, and the reviews of the flags (`reviewed_flags.yaml`), which tell whether flagged hours are errors of the source, real events or net demand, the summary of the data availability and the shares of the people of the related entities (`related_entities.csv`), with the codes that their check considered (`related_entities_codes.txt`: a test fails when a data source has a code missing from it, until the check is run again); `utils/paths.py` and `utils/relations.py` give their paths.
  - `config/`: the settings of each script (`<script>_config.yaml`) and of each model (`<model>_config.yaml`), the lists that the code reads (the continents of the countries, the exceptions to the related entities and the creators of the Zenodo records), and those that the tests check the data sources against (the countries of the world and the subdivisions that the data sources can have).
  - `shapes/`: the definitions of the non-standard subdivisions, which `utils/shapes.py` reads. The YAML file of a country in `shapes/subdivisions/` defines each of its non-standard subdivisions by the standard subdivisions of Natural Earth that make it up; `shapes/eia.py` writes those of the EIA regions, in `USA.yaml`.
  - `figures/` and `publishing/`: the figures of `plot.py`, and the code of `sync.py` and `publish.py`.
  - `ml_models/`: the models. `registry.py` lists them and defines the interface of their modules (`ModelModule`), `data.py` holds the settings of `config/ml_config.yaml` and prepares the data (target conversions, splits), `files.py` finds the latest model and assembled data and saves the results, and `evaluation.py` computes the errors (the MAPE and WAPE of each entity and set, and the cross-validation).
  - `utils/`: shared helpers; CI requires at least 95% test coverage. The countries and subdivisions are in `codes.py` (ISO codes, names, continents), `data_sources.py` (the YAML registry of the data sources), `time_zones.py`, `public_holidays.py` (the public holidays of each code) and `availability.py` (the codes of interest and their data).
  - `example/`: the example of the tutorial (Your first forecast) and of the comparisons of the algorithms: the data of Costa Rica, Singapore, Türkiye and Uruguay, 2019-2024 (`data/`, which the terms of its sources allow sharing), the configuration file of each step, `run.py`, which runs the steps in `data/example/` of the code folder, and `update_data.py`, which updates the data from the data folder.
  - `tests/`: the pytest suite, in folders that mirror the code: the tests of `utils/fetcher.py` are in `tests/utils/test_fetcher.py`, and those of the scripts are at the top of `tests/`.
- `webpage/`: the documentation site, built with Zensical, a separate uv project.

## Commands

```bash
cd demandcast
uv sync --extra lstm                         # install all dependencies
uv run --extra lstm pytest                   # run the tests
uv run --extra lstm mypy                     # check the types
cd ..
uvx pre-commit run --all-files               # lint, format and check everything
cd webpage && uv run zensical build --strict # build the documentation, if you changed it
```

Run the tests and the pre-commit hooks before you finish: CI runs both.

## Conventions

- Ruff formatting and linting, with lines of at most 79 characters (72 for docstrings and comments), NumPy-style docstrings and type hints, checked by mypy. Import pandas, NumPy, Matplotlib and datetime as `pd`, `np`, `plt` and `dt`.
- Docstrings follow PEP 257 and numpydoc. Each file starts with a descriptive, concise, clear and simple docstring (or comment, for files that are not Python) that states what the module does and the data behind it. The docstring of each function, class and test states what it does, with the reasons and data facts that apply only to it in a Notes section. Inline comments are only for lines a reader would otherwise misread, such as an unusual timeout or a deliberately hidden error, never to explain ordinary behaviour or to repeat a docstring. Comments, docstrings and documentation describe the current code, with no history of changes and no comparisons with other code: those belong in commit messages and pull requests.
- Each script validates its YAML settings with a pydantic `ConfigModel`, a subclass of `utils.config.StrictSettings`, which rejects the settings that it does not have. Document new options in the YAML file, marked `REQUIRED` or `OPTIONAL` as their default says, and in `webpage/docs/`: `tests/test_script_configs.py` checks both.
- Data source modules return a `pandas.Series` of demand in MW with a time-zone-aware index, or a `pandas.DataFrame` that also has the share of it that the source modelled; stored timestamps are in UTC.
- Tests must not use the network: mock downloads (the `fake_downloads` fixture replaces the downloads of `requests` and `urllib` with synthetic files) and write files to `tmp_path`. Mark the rare tests that need real downloaded data with `@pytest.mark.network`: the tests leave them out unless run with `-m network`, as the weekly live check does.
- The code must also work on Windows: build paths with `os.path.join` or `pathlib`, also in tests.
- Change dependencies in `pyproject.toml` and run `uv lock`; never edit `uv.lock` by hand.
- `README.md` is short and links to the documentation site, whose home page, `webpage/docs/index.md`, has the full text. Its numbers of the data sources, also in `webpage/docs/status/numbers.md`, follow the YAML files of the data sources: a test gives the new ones when they change, such as with a new data source; `webpage/docs/reference/architecture.md` describes the scripts, the folders and the dependency rule: update it when they change.
- Never commit data files (`data/`, `*.parquet`, `*.csv`; the small synthetic fixtures of the tests and the data of the example in `example/data/`, updated with `example/update_data.py`, are fine) or `.env` files, which hold the API keys and credentials (`CDS_API_KEY`, `EMBER_API_KEY`, `ENTSOE_API_KEY`, `EIA_API_KEY`, `EPIAS_USERNAME`, `EPIAS_PASSWORD`, `ISONE_USERNAME`, `ISONE_PASSWORD`, `ZENODO_API_KEY`, `SANDBOX_ZENODO_API_KEY`).

## pandas 3 pitfalls

- `to_numpy()` and `.values` can return read-only arrays (Copy-on-Write): create a new array instead of modifying it in place.
- Datetime resolution is inferred, often microseconds, while weather data uses nanoseconds: convert with `.as_unit("ns")` before merging or comparing timestamps from different sources.
- Text columns have the `str` dtype, so assigning numbers into them fails: replace the whole column, e.g. `df[col] = pd.to_numeric(df[col])`.
- Chained assignment such as `df[col][mask] = value` never changes `df`: use `df.loc[mask, col] = value`.

## Adding a data source or a model

The interfaces of a data source (its module and YAML file) and of a model are described once, in [CONTRIBUTING.md](CONTRIBUTING.md#adding-an-electricity-demand-data-source); follow them, and:

- keep the YAML file of a data source free of comments (a test checks it, and that each data source has a test file): explain the format of the data, its quirks and the entities left out in the docstring at the top of the module, and leave the dates of the data to the YAML file;
- use the helpers of `utils/` instead of copying their code, and follow `ons.py` or `hydroquebec.py`;
- add a test that parses a small synthetic fixture of the source's files, served by the `fake_downloads` fixture;
- make sure the source is in the Awesome Electricity Demand list, in `data/sources/<source>.yaml` with the same name, entities, years and terms of use, or say in the pull request that it needs to be added there;
- for a model, add it to `MODEL_MODULES` in `ml_models/registry.py` and to the modules that mypy checks in `tests/ml_models/test_registry.py`; the module reads no file, the scripts pass its settings.

## Pull requests

- Titles follow [Conventional Commits](https://www.conventionalcommits.org/), e.g. `fix(assemble): keep all rows when merging datasets`.
- Every commit needs a DCO `Signed-off-by` line from the human contributor. Do not add it on their behalf unless they explicitly ask you to.
- Keep pull requests focused, and say in the description which AI tools were used and for what.
