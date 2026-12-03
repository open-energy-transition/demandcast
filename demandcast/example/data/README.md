# Data of the example

This folder holds the inputs of the example of DemandCast: the five regions of the National Electricity Market (NEM) of Australia (New South Wales, Queensland, Victoria, South Australia and Tasmania), for the local years 2019 to 2024. The folders are those of a DemandCast data folder. `run.py`, one folder up, copies them into `data/example/` and runs the example; the [Your first forecast](https://open-energy-transition.github.io/demandcast/getting-started/first-forecast/) page explains each step.

The data comes from the sources below, processed by DemandCast. Credit them when you reuse it.

| Folder | Content | Source | Terms |
|---|---|---|---|
| `electricity_demand/cleaned/` | Hourly electricity demand of each region, with the rooftop solar estimated by AEMO, cleaned by DemandCast, and its flags | [Australian Energy Market Operator (AEMO)](https://aemo.com.au/energy-systems/electricity/national-electricity-market-nem/data-nem/aggregated-data) | [Use with attribution to AEMO](https://aemo.com.au/privacy-and-legal-notices/copyright-permissions) |
| `temperature/` | Hourly temperature in the most populous cells of each region | ERA5 of the [Copernicus Climate Change Service](https://cds.climate.copernicus.eu/), in the cells of the [Gridded Population of the World v4.11](https://doi.org/10.7927/H49C6VHW) | [Licence of the Copernicus products](https://cds.climate.copernicus.eu/licences); CC BY 4.0 |
| `population/` | Population of each region: that of Australia times the share of the region | [World Bank](https://data.worldbank.org/indicator/SP.POP.TOTL), with the shares of the Gridded Population of the World v4.11 | CC BY 4.0 |
| `gdp_ppp_per_capita/` | GDP PPP per capita of Australia, the mean of the two sources | [World Bank](https://data.worldbank.org/indicator/NY.GDP.PCAP.PP.KD) and [International Monetary Fund (IMF), World Economic Outlook](https://data.imf.org/) | CC BY 4.0; [terms of the IMF](https://www.imf.org/en/About/copyright-and-terms), which ask for its permission for commercial reuse |
| `annual_electricity_demand_per_capita/` | Annual electricity demand per capita of Australia | [Ember](https://ember-energy.org/data/yearly-electricity-data/) | CC BY 4.0 |

The temperature contains modified Copernicus Climate Change Service information (2026). Neither the European Commission nor ECMWF is responsible for any use of it.

To update the data, from the `demandcast/` folder, with the API keys of Ember and of the Copernicus Climate Data Store:

```bash
uv run python -m example.update_data --retrieve
```
