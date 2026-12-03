# Data of the example

This folder holds the inputs of the example of DemandCast: four countries, Costa Rica, Singapore, Türkiye and Uruguay, for the local years 2019 to 2024. The folders are those of a DemandCast data folder. `run.py`, one folder up, copies them into `data/example/` and runs the example; the [Your first forecast](https://open-energy-transition.github.io/demandcast/getting-started/first-forecast/) page explains each step.

The data comes from the sources below, processed by DemandCast. Credit them when you reuse it.

| Folder | Content | Source | Terms |
|---|---|---|---|
| `electricity_demand/cleaned/CRI_grupoice*` | Electricity demand of Costa Rica, cleaned by DemandCast, and its flags | [Centro Nacional de Control de Energía (CENCE) of Grupo ICE](https://apps.grupoice.com/CenceWeb) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/): share what you make from this file under the same licence |
| `electricity_demand/cleaned/SGP_ema*` | Electricity demand of Singapore, cleaned by DemandCast, and its flags | [Energy Market Authority (EMA)](https://www.ema.gov.sg/resources/statistics/half-hourly-system-demand-data) | [Singapore Open Data Licence 1.0](https://www.ema.gov.sg/terms-of-use) |
| `electricity_demand/cleaned/TUR_epias*` | Electricity demand of Türkiye, cleaned by DemandCast, and its flags | [EPİAŞ Transparency Platform](https://seffaflik.epias.com.tr/) | [Use with attribution to EPİAŞ](https://seffaflik.epias.com.tr/about/about) |
| `electricity_demand/cleaned/URY_adme*` | Electricity demand of Uruguay, cleaned by DemandCast, and its flags | [Administración del Mercado Eléctrico (ADME)](https://adme.com.uy/controlpanel.php) | [Licencia de Datos Abiertos - Uruguay](https://www.gub.uy/agencia-gobierno-electronico-sociedad-informacion-conocimiento/sites/agencia-gobierno-electronico-sociedad-informacion-conocimiento/files/documentos/publicaciones/licencia_de_datos_abiertos_0.pdf) |
| `temperature/` | Hourly temperature in the most populous cells of each country | ERA5 of the [Copernicus Climate Change Service](https://cds.climate.copernicus.eu/), in the cells of the [Gridded Population of the World v4.11](https://doi.org/10.7927/H49C6VHW) | [Licence of the Copernicus products](https://cds.climate.copernicus.eu/licences); CC BY 4.0 |
| `population/` | Population of each country | [World Bank](https://data.worldbank.org/indicator/SP.POP.TOTL) | CC BY 4.0 |
| `gdp_ppp_per_capita/` | GDP PPP per capita of each country, the mean of the two sources | [World Bank](https://data.worldbank.org/indicator/NY.GDP.PCAP.PP.KD) and [International Monetary Fund (IMF), World Economic Outlook](https://data.imf.org/) | CC BY 4.0; [terms of the IMF](https://www.imf.org/en/About/copyright-and-terms), which ask for its permission for commercial reuse |
| `annual_electricity_demand_per_capita/` | Annual electricity demand per capita of each country | [Ember](https://ember-energy.org/data/yearly-electricity-data/) | CC BY 4.0 |

The temperature contains modified Copernicus Climate Change Service information (2026). Neither the European Commission nor ECMWF is responsible for any use of it.

To update the data, from the `demandcast/` folder, with the API keys of Ember and of the Copernicus Climate Data Store, and an account of the EPİAŞ Transparency Platform:

```bash
uv run python -m example.update_data --retrieve
```
