# Your first forecast

This tutorial runs the whole of DemandCast once, on data that comes with the code. You train a model on the hourly electricity demand of four countries, test it on a year it has not seen, and forecast that year. It needs no API key and no download, and takes about a minute. Follow [Install](install.md) first.

!!! info "Before you start"
    Run every command from the `demandcast/` folder.

## The example

The example uses four countries: Costa Rica, Singapore, Türkiye and Uruguay. Their grid operators allow anyone to share their data, so it can come with the code.

The folder `demandcast/example/` holds:

- `data/`: the inputs of the four countries from 2019 to 2024. These are the hourly electricity demand from the grid operators, already cleaned; the hourly temperature where most people live; and the population, GDP per capita and electricity demand per capita of each year. Its `README.md` lists the sources and their terms.
- one settings file for each step, such as `assemble_training.yaml`;
- `run.py`, which runs all the steps.

The steps are:

| Step | Script | What it does |
|---|---|---|
| 1 | `example/run.py` | Copies the data of the example into its own data folder, `data/example/` |
| 2 | `assemble.py` | Joins the inputs of 2019–2024 into one table, for training |
| 3 | `train.py` | Trains a model on 2019–2023 and keeps 2024 aside |
| 4 | `validate.py` | Tests the model on 2024 |
| 5 | `assemble.py` | Joins the inputs of 2024, without the demand, for forecasting |
| 6 | `forecast.py` | Forecasts the hourly demand of 2024 |
| 7 | `plot.py` | Draws the forecast of Türkiye next to the actual demand |

## Run everything at once

```bash
uv run python -m example.run
```

The results go to `data/example/`. The rest of this page runs the same steps one by one, so that you see what each script does. `--from-step` and `--to-step` run only some of the steps, such as `--from-step 3 --to-step 4`.

## Step 1: copy the data

The example works in its own [data folder](../reference/data-folder.md), `data/example/`, so it never mixes with other data. Tell the scripts to use it, for this terminal. On Linux and macOS:

```bash
export DEMANDCAST_DATA_FOLDER=data/example
```

On Windows (PowerShell):

```powershell
$env:DEMANDCAST_DATA_FOLDER = "data/example"
```

Then copy the data of the example into it:

```bash
uv run python -m example.run --to-step 1
```

## Step 2: assemble the training data

```bash
uv run assemble.py --config example/assemble_training.yaml
```

`assemble.py` joins the demand, the temperature and the yearly values into one table, with one row per hour and country. It writes `data/example/assembled/assembled_data_for_training_<time>.parquet`, where `<time>` is the date and time of the run. See [Assemble a dataset](../guides/assemble.md).

## Step 3: train a model

```bash
uv run train.py --config example/train.yaml
```

The settings file has `reserve_testing_set: true`: `train.py` keeps the last year of each country, 2024, aside to test the model, and trains XGBoost on 2019–2023. The model learns the **shape** of the demand, as the **normalised demand** of each hour: the demand of the hour divided by the mean demand of its year. It does not learn the level of the demand in MW, which comes from other inputs in step 6.

The model goes to `data/example/models/xgboost/xgboost_model_<time>.json`, with a [manifest](../concepts/glossary.md#manifest) that records the data and settings it was trained with.

## Step 4: test the model

```bash
uv run validate.py --config example/validate.yaml
```

`validate.py` predicts the hours of 2024, which the model has not seen, and compares them with the actual demand. It first scales the prediction so that the year adds up to the actual demand. The error is then only the error of the shape: the **error of the hourly profile**.

The results go to `data/example/results/validation/`. The file `all_<time>.csv` gives the error of each country as [WAPE](../concepts/glossary.md#wape). A WAPE of 4% means that the errors of all the hours, without their signs, add up to 4% of the demand of the year. You should get these values, or values very close to them on another computer:

| Country | WAPE |
|---|---|
| Costa Rica (`CRI`) | 3.6% |
| Singapore (`SGP`) | 2.2% |
| Türkiye (`TUR`) | 5.0% |
| Uruguay (`URY`) | 5.1% |

[Train and validate](../guides/train-validate.md) explains every output.

## Step 5: assemble the forecasting data

```bash
uv run assemble.py --config example/assemble_forecasting.yaml
```

This joins the inputs of 2024 again, without the demand: only what the model needs to forecast. 2024 is a past year, so the inputs are observed values. For a future year, you would choose a scenario and a climate model; see [Weather and socio-economic inputs](../concepts/inputs.md).

## Step 6: forecast

```bash
uv run forecast.py --config example/forecast.yaml
```

The model predicts the normalised demand of each hour (see [step 3](#step-3-train-a-model)). A value of 1.2 means 20% above the average hour of the year. The model never predicts MW. `forecast.py` turns the normalised demand into MW in three steps:

1. It divides each value by the number of hours of the year (8,784 in 2024). This gives the share of the yearly demand that falls in each hour.
2. It computes the **yearly demand**: the electricity demand per capita from [Ember](https://ember-energy.org/data/yearly-electricity-data/) times the population from the [World Bank](https://data.worldbank.org/indicator/SP.POP.TOTL). For Türkiye in 2024, this is 3,890 kWh × 85.5 million people = 332.6 TWh.
3. It multiplies each share by the yearly demand.

So the forecast has the shape that the model predicts, and its yearly total is the demand per capita times the population. The two inputs are in `data/example/annual_electricity_demand_per_capita/` and `data/example/population/`, and the figure of step 7 shows them in its table. `config/ml_config.yaml` lists them as `scaling_variables`.

The result goes to `data/example/results/forecasts/with_<model>/using_<data>/all_<time>.parquet`.

To look at it in Python:

```python
import glob
import pandas as pd

path = sorted(glob.glob("data/example/results/forecasts/*/*/all_*.parquet"))[
    -1
]
forecast = pd.read_parquet(path)
print(forecast[["Time (UTC)", "Entity code", "Forecast load (MW)"]].head())
```

Each row is one hour of one country: `Time (UTC)` is the end of the hour, and `Forecast load (MW)` is the mean demand during that hour.

## Step 7: plot the forecast

```bash
uv run plot.py --config example/plot.yaml
```

This draws `data/example/results/figures/forecast_TUR_2024.png`:

![The forecast of Türkiye in 2024, next to its training data](../figures/first_forecast.png)

- **Top row:** the demand of each day, as its mean (line) and its range from the lowest to the highest hour (shaded). On the left is 2023, the last year that the model learned from; on the right is 2024, with the actual demand in black and the forecast in blue.
- **Middle row:** the temperature where most people live, one of the inputs of the model.
- **Bottom row:** every hour of the weeks of the hottest and of the coldest day of 2024.
- **Table:** the yearly inputs of the two years, and the two errors of the forecast.

When you are done, close the terminal, or remove the setting of the data folder with `unset DEMANDCAST_DATA_FOLDER` (Linux and macOS) or `Remove-Item Env:DEMANDCAST_DATA_FOLDER` (Windows).

## The two errors of the forecast

In the figure, the forecast follows the ups and downs of the actual demand well: the error of the hourly profile is 5.0%. Its yearly demand is 3% below the actual one.

The two errors have different causes:

- The **shape** comes from the model. This is what the model learns, and what `validate.py` measures.
- The **yearly demand** comes from the inputs: Ember's electricity demand per capita times the World Bank's population (see [step 6](#step-6-forecast)). The model does not change it. If the inputs are wrong, the forecast is wrong by the same amount.

| Country | Error of the hourly profile | Error of the yearly demand |
|---|---|---|
| Costa Rica (`CRI`) | 3.6% | −13% |
| Singapore (`SGP`) | 2.2% | +4% |
| Türkiye (`TUR`) | 5.0% | −3% |
| Uruguay (`URY`) | 5.1% | +18% |

To find where an error of the yearly demand comes from, compare the yearly demand of the inputs with the forecast and with the actual demand:

```python
import glob
import pandas as pd

folder = "data/example"
forecast = pd.read_parquet(
    sorted(glob.glob(f"{folder}/results/forecasts/*/*/all_*.parquet"))[-1]
)
actual = pd.read_parquet(
    sorted(
        glob.glob(f"{folder}/results/validation/*/*/predictions_*.parquet")
    )[-1]
)
for code in ["CRI", "SGP", "TUR", "URY"]:
    per_capita = (
        pd.read_parquet(
            f"{folder}/annual_electricity_demand_per_capita/{code}.parquet"
        )
        .loc["2024-07-01"]
        .iloc[0, 0]
    )
    population = (
        pd.read_parquet(f"{folder}/population/{code}.parquet")
        .loc["2024-07-01"]
        .iloc[0, 0]
    )
    inputs_twh = per_capita * population / 1e9
    forecast_twh = (
        forecast.loc[
            forecast["Entity code"] == code, "Forecast load (MW)"
        ].sum()
        / 1e6
    )
    actual_twh = (
        actual.loc[actual["Entity code"] == code, "Load (MW)"].sum() / 1e6
    )
    print(
        f"{code}: {per_capita:,.0f} kWh x {population / 1e6:.2f} million"
        f" = {inputs_twh:.1f} TWh; forecast {forecast_twh:.1f} TWh;"
        f" actual {actual_twh:.1f} TWh"
    )
```

```text
CRI: 2,185 kWh x 5.13 million = 11.2 TWh; forecast 11.2 TWh; actual 12.9 TWh
SGP: 10,223 kWh x 6.04 million = 61.7 TWh; forecast 61.7 TWh; actual 59.6 TWh
TUR: 3,890 kWh x 85.52 million = 332.6 TWh; forecast 332.6 TWh; actual 342.7 TWh
URY: 4,288 kWh x 3.39 million = 14.5 TWh; forecast 14.5 TWh; actual 12.3 TWh
```

The forecast always equals the inputs. So the errors of the yearly demand are the gaps between Ember and the grid operators, not errors of the model. Some gap is normal, because the two do not measure the same thing:

- **Ember** counts all the electricity supplied in the country: generation plus imports, minus exports. This includes the losses of the networks, and the electricity produced off the networks of the grid operators, such as rooftop solar and power plants that industries build for their own use.
- **A grid operator** measures the electricity that flows through its own network. Electricity produced and used off its network is often missing.

Across the countries of DemandCast, the yearly demand of a grid operator is typically about 6% below Ember's. [Weather and socio-economic inputs](../concepts/inputs.md#annual-electricity-demand-per-capita) gives the details. In this example:

- **Singapore and Türkiye** are within 4% of the measured demand.
- **Uruguay:** Ember's value is about 18% above the demand measured by the grid operator, ADME, and it is so in every year from 2019 to 2024. A gap this steady points to a difference in what the two sources count, not to a change of the demand.
- **Costa Rica:** Ember's value of 2024 is 7% lower than that of 2023, while the measured demand grew by 4%. Ember's latest year can change when Ember revises its data.

Where Ember has no value, such as before 2000 or for about 46 countries, DemandCast uses the World Bank's value, scaled to match Ember's. A recent year that is not published yet repeats the last value. A future year grows Ember's latest value with the growth rates of a scenario. The same checks apply to those years.

For a subdivision, such as a state, the yearly demand is usually further off, because DemandCast gives it the demand per capita of its country.

If you know the yearly demand of a place from another source, scale the forecast to it. The shape stays the same:

```python
known_mwh = 12.27e6  # the yearly demand that you trust, in MWh
uruguay = forecast[forecast["Entity code"] == "URY"].copy()
uruguay["Forecast load (MW)"] *= (
    known_mwh / uruguay["Forecast load (MW)"].sum()
)
```

## Compare algorithms

The example is also a quick way to compare the [algorithms](../concepts/models.md). To try the LSTM:

1. Install it with `uv sync --extra lstm`.
2. Set `algorithm: LSTM` in `config/ml_config.yaml`.
3. Train and test it on the same data:

    ```bash
    uv run python -m example.run --from-step 3 --to-step 4
    ```

4. Compare the files `all_<time>.csv` in `data/example/results/validation/`. Each model has its own folder there.
5. Set `algorithm: XGBoost` again.

With its default settings, the LSTM trains more slowly than XGBoost, and has a WAPE of 2% to 4% on this data, a little lower than that of XGBoost.

## Where the data comes from

The data of the example was retrieved and cleaned by DemandCast. To retrieve it again, you need the API keys of Ember (`EMBER_API_KEY`) and of the Copernicus Climate Data Store (`CDS_API_KEY`), and an account of the EPİAŞ Transparency Platform for Türkiye (`EPIAS_USERNAME` and `EPIAS_PASSWORD`); see [Install](install.md#3-add-your-api-keys). Then:

```bash
uv run python -m example.update_data --retrieve
```

This retrieves the data into your usual data folder, cleans it with the current rules, and copies the years 2019–2024 into `example/data/`. Without `--retrieve`, it copies the data that is already in your data folder. It is mainly for the maintainers, who keep the data of the example up to date.

## What next

- Forecast **other places**: retrieve their data with [`retrieve.py`](../guides/retrieve.md), which needs API keys.
- Forecast a **future year**: retrieve the projections with a `scenario` and a `climate_model`, and assemble with the matching options. See [Weather and socio-economic inputs](../concepts/inputs.md).
- Forecast a **place without data**: list it in the forecasting codes file. The model needs only its inputs, not its demand.
- Estimate the error for places without data with [cross-validation](../guides/cross-validate.md).
- Understand the [models](../concepts/models.md) and how [electricity demand data](../concepts/electricity-demand.md) is cleaned.
