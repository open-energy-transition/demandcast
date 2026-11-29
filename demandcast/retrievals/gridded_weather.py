"""
License: AGPL-3.0.

Description:

    This module downloads the gridded weather, of the ERA5 reanalysis
    or of the projections of the climate models, and saves the grid of
    each country and subdivision of interest into NetCDF files. The
    reanalysis comes from one of two sources of the same ERA5 data:

    - cds: the Copernicus Climate Data Store (CDS), which prepares each
      request, of a year of the globe or of a country, in a queue, from
      minutes to hours, and gives the data until about a week ago. The
      projections of the climate models come only from the CDS.
    - arco: the analysis-ready ERA5 of Google Research on Google Cloud
      Storage (ARCO-ERA5), read without an account and without a queue,
      one global map an hour, with the same values as the CDS to its
      rounding (0.001 K) and the preliminary data until about a week
      ago. Google gives no commitment to keep it up to date.

    The grid of each country and subdivision records the bounds of the
    shape that it was cut with, and is extracted or downloaded again
    when they change (see retrievals/gridded.py). A grid downloaded
    before the bounds were recorded is kept, and one extracted from the
    global data is extracted again. The files of the reanalysis also
    record the time at which their data was retrieved, which tells,
    wherever a file is copied, whether its year was complete and its
    data final (see is_outdated).

    The temperature of the most populous cells (see
    retrievals/temperature.py) can also come from the time series of
    single points of the CDS (see retrievals/era5_points.py).

    Source: https://cds.climate.copernicus.eu/
    Source: https://github.com/google-research/arco-era5
"""

import logging
import os
import shutil
import zipfile
from collections.abc import Callable

import cdsapi
import netCDF4
import pandas as pd
import xarray
from tqdm import tqdm

import retrievals.gridded
import retrievals.runs
import utils.availability
import utils.catalogue
import utils.config
import utils.files
import utils.geospatial
import utils.paths
import utils.scenarios

# The sources of the gridded reanalysis data.
SOURCES = ("cds", "arco")

# The API of the CDS.
CDS_URL = "https://cds.climate.copernicus.eu/api"

# The store of ARCO-ERA5, the names of its variables and of the
# variables of the files of the CDS, and the hours read at once.
ARCO_ERA5_URL = (
    "gs://gcp-public-data-arco-era5/ar/full_37-1h-0p25deg-chunk-1.zarr-v3"
)
ARCO_VARIABLES = {"temperature": ("2m_temperature", "t2m")}
ARCO_HOURS_PER_READ = 7 * 24
ARCO_READ_THREADS = 16

# The time after the end of a year until its reanalysis data is
# complete: ERA5 is published about five days after real time, and
# updated every day until then. Its preliminary data (ERA5T) is
# replaced by the final data two to three months later, so the data of
# a year is final by REANALYSIS_FINAL_DELAY after its end.
REANALYSIS_DELAY = pd.Timedelta(days=7)
REANALYSIS_FINAL_DELAY = pd.Timedelta(days=120)
REANALYSIS_UPDATE = pd.Timedelta(days=1)

# The margin, in degrees, around the bounds of a code in the requests
# of its projections. It is more than half a cell of the coarsest
# climate models, of about 2.8 degrees, so the area has the cell
# nearest to each point inside the bounds.
PROJECTION_MARGIN = 1.5

# The attribute of the files of reanalysis data, and of the files made
# from them, with the time in UTC at which their data was retrieved.
RETRIEVED_KEY = "demandcast_retrieved"

# The names of the weather variables in the reanalysis and in the
# projections of the Climate Data Store.
CDS_VARIABLES = {
    "temperature": {
        "reanalysis": "2m_temperature",
        "projections": "near_surface_air_temperature",
    }
}


def get_cds_client(**kwargs: bool) -> cdsapi.Client:
    """
    Get a client of the API of the Copernicus Climate Data Store.

    Parameters
    ----------
    **kwargs : bool
        Other options of the client, such as quiet.

    Returns
    -------
    cdsapi.Client
        The client, with the key in CDS_API_KEY.
    """
    return cdsapi.Client(
        url=CDS_URL,
        key=utils.config.read_api_key(
            "CDS_API_KEY", "the Copernicus Climate Data Store"
        ),
        **kwargs,
    )


def _open_arco_year(variable: str, year: int) -> xarray.DataArray:
    """
    Open the hours of a year of a variable of ARCO-ERA5.

    Parameters
    ----------
    variable : str
        The weather variable.
    year : int
        The year.

    Returns
    -------
    xarray.DataArray
        The variable, lazily, with harmonized coordinates (see
        utils.geospatial.harmonize_coords), until the last day with
        data: the store has the times until 2050.
    """
    dataset = xarray.open_zarr(
        ARCO_ERA5_URL, chunks={}, storage_options={"token": "anon"}
    )
    last_day = dataset.attrs.get(
        "valid_time_stop_era5t", dataset.attrs.get("valid_time_stop")
    )
    end = f"{year}-12-31T23"
    if last_day:
        end = min(end, f"{last_day}T23")
    data = dataset[ARCO_VARIABLES[variable][0]].sel(
        time=slice(f"{year}-01-01", end)
    )
    return utils.geospatial.harmonize_coords(data)


def _extract_from_arco(
    variable: str,
    year: int,
    bounds: dict[str, list[float]],
    file_paths: dict[str, str],
) -> None:
    """
    Extract the gridded data of a year of ARCO-ERA5 for some codes.

    The hours are read a week at a time, for all the codes at once, and
    the files have the variables and coordinates of those of the CDS,
    the bounds of each code (see retrievals.gridded.record_bounds) and
    the time at which the store was opened (see RETRIEVED_KEY).

    Parameters
    ----------
    variable : str
        The weather variable.
    year : int
        The year.
    bounds : dict[str, list[float]]
        The bounds of each code (West, South, East, North).
    file_paths : dict[str, str]
        The NetCDF file of each code.
    """
    retrieved = _get_now().isoformat()
    data = _open_arco_year(variable, year)
    parts: dict[str, list[xarray.DataArray]] = {code: [] for code in bounds}
    for start in tqdm(
        range(0, data.sizes["time"], ARCO_HOURS_PER_READ),
        desc=f"Weeks of {year}",
    ):
        hours = data.isel(
            time=slice(start, start + ARCO_HOURS_PER_READ)
        ).compute(num_workers=ARCO_READ_THREADS)
        for code, code_bounds in bounds.items():
            parts[code].append(
                retrievals.gridded.select_bounds(hours, code_bounds)
            )

    name = ARCO_VARIABLES[variable][1]
    for code, file_path in file_paths.items():
        dataset = retrievals.gridded.record_bounds(
            xarray.concat(parts.pop(code), dim="time")
            .rename(time="valid_time")
            .to_dataset(name=name)
            .assign_attrs({RETRIEVED_KEY: retrieved}),
            bounds[code],
        )
        with utils.files.writing(file_path) as temporary_path:
            dataset.to_netcdf(
                temporary_path,
                encoding={name: {"zlib": True, "complevel": 1}},
            )
    logging.info(
        f"Gridded {variable} data of ARCO-ERA5 for year {year} has been "
        f"extracted for {len(file_paths)} codes."
    )


def get_file_name(
    variable: str,
    year: int,
    model: str | None,
    scenario: str | None,
    code: str | None = None,
) -> str:
    """
    Get the name of a file of weather data, without extension.

    Parameters
    ----------
    variable : str
        The weather variable.
    year : int
        The year of the weather data.
    model : str | None
        The model of the weather data, None for reanalysis data.
    scenario : str | None
        The scenario of the weather data, None for reanalysis data.
    code : str | None, optional
        The code of the country or subdivision, None for global data.

    Returns
    -------
    str
        The name of the file, such as DEU_temperature_2024 or
        temperature_2030_CESM2_SSP2_4_5.
    """
    name = f"{variable}_{year}"
    if model and scenario:
        name += f"_{model}_" + scenario.replace("-", "_").replace(".", "_")
    return f"{code}_{name}" if code else name


def _get_last_time(file_path: str) -> pd.Timestamp:
    """
    Get the last time of a file of reanalysis data.

    Parameters
    ----------
    file_path : str
        The path of the file.

    Returns
    -------
    pandas.Timestamp
        The last time of the data, or the earliest time if the file has
        no time, such as when it is broken.
    """
    try:
        with xarray.open_dataset(file_path) as dataset:
            for name in ("valid_time", "time"):
                if name in dataset.coords and dataset.sizes.get(name, 1):
                    return pd.Timestamp(dataset[name].to_numpy().max())
    except (OSError, ValueError) as error:
        logging.warning(
            f"The weather file {file_path} cannot be read, so it is "
            f"retrieved again: {error}"
        )
    return pd.Timestamp.min


def _get_now() -> pd.Timestamp:
    """
    Get the current time in UTC.

    Returns
    -------
    pandas.Timestamp
        The current time in UTC, without time zone, as the times of the
        data and of the files are.
    """
    return pd.Timestamp.now(tz="UTC").tz_localize(None)


def _record_retrieval_time(file_path: str) -> None:
    """
    Record the current time in a NetCDF file, as that of its retrieval.

    Parameters
    ----------
    file_path : str
        The path of the NetCDF file, which gets the attribute
        RETRIEVED_KEY.

    Notes
    -----
    The attribute is added to the file in place, without writing its
    data again, which takes long for the global data of a year.
    """
    with netCDF4.Dataset(file_path, "a") as dataset:
        dataset.setncattr(RETRIEVED_KEY, _get_now().isoformat())


def get_retrieval_time(file_path: str) -> pd.Timestamp:
    """
    Get the time at which the data of a file was retrieved.

    Parameters
    ----------
    file_path : str
        The path of a NetCDF or Parquet file, which exists.

    Returns
    -------
    pandas.Timestamp
        The time in UTC, without time zone, recorded in the attribute
        RETRIEVED_KEY of the file, or else the time of its last
        modification, such as for a file written without the attribute
        or that cannot be read.

    Notes
    -----
    The time of a file copied from elsewhere, such as from a bucket, is
    that of its copy, while the recorded time stays that of its data.
    """
    recorded = None
    try:
        if file_path.endswith(".parquet"):
            # The attributes are read without the columns.
            recorded = pd.read_parquet(file_path, columns=[]).attrs.get(
                RETRIEVED_KEY
            )
        elif file_path.endswith(".nc"):
            with xarray.open_dataset(file_path) as dataset:
                recorded = dataset.attrs.get(RETRIEVED_KEY)
    except (OSError, ValueError) as error:
        logging.debug(
            f"The retrieval time of {file_path} cannot be read ({error}), "
            "so the time of its last modification is used."
        )
    if recorded:
        return pd.Timestamp(recorded)
    return pd.Timestamp(os.path.getmtime(file_path), unit="s")


def is_outdated(
    file_path: str,
    year: int,
    model: str | None,
    scenario: str | None,
    code: str | None = None,
) -> bool:
    """
    Check whether a file of weather data must be retrieved again.

    Parameters
    ----------
    file_path : str
        The path of the file.
    year : int
        The year of the weather data.
    model : str | None
        The model of the weather data, None for reanalysis data.
    scenario : str | None
        The scenario of the weather data, None for reanalysis data.
    code : str | None, optional
        The code of the country or subdivision of a NetCDF file of its
        grid, None for other files.

    Returns
    -------
    bool
        Whether the file does not exist, records other bounds than
        those of the current shape of the code, or has reanalysis data
        retrieved more than a day ago, when the data may have been
        updated since, and either retrieved before the data of its year
        was complete, retrieved before it was final while it now is, or
        ending before the last hour of a past year.

    Notes
    -----
    This completes a year retrieved while it was in progress, and
    replaces the preliminary data (ERA5T) of the last months of a year
    retrieved in the first months of the next one with the final data,
    once, after REANALYSIS_FINAL_DELAY. The time of the retrieval is
    read from the file (see get_retrieval_time), since the time of a
    file copied from elsewhere, such as from a bucket, is that of its
    copy; the end of the data of a NetCDF file of the grid is read from
    the file too. The temperature of a local year, a Parquet file,
    ends before the last hour of the year in UTC east of UTC, so it is
    checked by the time of its retrieval only. The times of the files
    and of the data are in UTC, so the current time is too. A grid that
    records no bounds is kept, since it would be downloaded again; the
    extraction from the global data, which needs no download, redoes
    it (see retrievals.gridded.extract_entity_grids).
    """
    if not os.path.exists(file_path):
        return True
    if code is not None and not retrievals.gridded.has_current_bounds(
        file_path, code, unrecorded=True
    ):
        return True
    if model is not None or scenario is not None:
        return False
    now = _get_now()
    retrieved = get_retrieval_time(file_path)
    if retrieved >= now - REANALYSIS_UPDATE:
        return False
    end_of_year = pd.Timestamp(year + 1, 1, 1)
    return (
        retrieved < end_of_year + REANALYSIS_DELAY
        or retrieved < end_of_year + REANALYSIS_FINAL_DELAY <= now
        or (
            file_path.endswith(".nc")
            and year < now.year
            and _get_last_time(file_path) < pd.Timestamp(year, 12, 31, 23)
        )
    )


def _get_request(
    variable: str,
    years: list[int],
    model: str | None,
    scenario: str | None,
    bounds: list[float] | None = None,
) -> dict[str, str | list[str] | list[float]]:
    """
    Get the request to download weather data from the Copernicus CDS.

    Parameters
    ----------
    variable : str
        The weather variable of interest.
    years : list[int]
        The years of the data retrieval.
    model : str | None
        The climate model of interest.
    scenario : str | None
        The scenario of interest.
    bounds : list[float], optional
        The lateral bounds of the area of interest
        (West, South, East, North).

    Returns
    -------
    request : dict[str, str | list[str] | list[float]]
        The request for the data retrieval.

    Raises
    ------
    ValueError
        If only one of model or scenario is provided.
    """
    request: dict[str, str | list[str] | list[float]] = {
        "year": [str(year) for year in years],
        "month": [f"{mm:02d}" for mm in range(1, 13)],
        "day": [f"{dd:02d}" for dd in range(1, 32)],
    }

    if model is None and scenario is None:
        request["product_type"] = ["reanalysis"]
        request["variable"] = [variable]
        request["data_format"] = "netcdf"
        request["download_format"] = "unarchived"
        request["time"] = [f"{tt:02d}:00" for tt in range(24)]
    else:
        if model is None or scenario is None:
            raise ValueError(
                "Both model and scenario must be provided for climate "
                "projections."
            )
        request["temporal_resolution"] = "daily"
        request["variable"] = variable
        request["model"] = model.lower().replace("-", "_")
        request["experiment"] = (
            scenario.lower().replace("-", "_").replace(".", "_")
        )

    if bounds is not None:
        request["area"] = [
            bounds[3],
            bounds[0],
            bounds[1],
            bounds[2],
        ]  # North, West, South, East

    return request


def _download_data(
    file_path: str,
    years: list[int],
    variable: str,
    dataset: str,
    model: str | None,
    scenario: str | None,
    bounds: list[float] | None = None,
) -> None:
    """
    Download the weather data from the Copernicus CDS.

    Parameters
    ----------
    file_path : str
        The full file path without the file extension where the
        downloaded data will be saved.
    years : list[int]
        The years of the data retrieval.
    variable : str
        The weather variable of interest.
    dataset : str
        The dataset to be used for the retrieval of the data.
        Supported datasets are "reanalysis-era5-single-levels" and
        "projections-cmip6".
    model : str | None
        The climate model of interest.
    scenario : str | None
        The scenario of interest.
    bounds : list[float] | None, optional
        The lateral bounds of the area of interest
        (West, South, East, North).

    Raises
    ------
    ValueError
        If the dataset is not supported, if only one of model or
        scenario is provided, or if the zip file of the projections
        does not contain one .nc file.

    Notes
    -----
    The file of the reanalysis records the time of its retrieval (see
    RETRIEVED_KEY). The .nc file of the zip file of the projections
    replaces the file of the same name, if any.
    """
    logging.info(
        f"Downloading gridded {variable} data for the "
        + (
            f"years {years[0]} to {years[-1]}"
            if len(years) > 1
            else f"year {years[0]}"
        )
        + (
            f", model {model}, and scenario {scenario}."
            if model and scenario
            else "."
        )
    )

    client = get_cds_client()

    if dataset in {"reanalysis-era5-single-levels", "reanalysis"}:
        dataset = "reanalysis-era5-single-levels"
        file_path += ".nc"
    elif dataset in {"projections-cmip6", "projections"}:
        dataset = "projections-cmip6"
        file_path += ".zip"
    else:
        raise ValueError(f"Dataset {dataset} is not supported.")

    request = _get_request(variable, years, model, scenario, bounds)
    if dataset == "projections-cmip6":
        client.retrieve(dataset, request, file_path)
    else:
        with utils.files.writing(file_path) as temporary_path:
            client.retrieve(dataset, request, temporary_path)
            _record_retrieval_time(temporary_path)

    if dataset == "projections-cmip6":
        with zipfile.ZipFile(file_path, "r") as archive:
            netcdf_files = [
                name for name in archive.namelist() if name.endswith(".nc")
            ]
            if len(netcdf_files) != 1:
                raise ValueError(
                    f"The zip file contains {len(netcdf_files)} .nc files "
                    "instead of one."
                )
            with (
                archive.open(netcdf_files[0]) as source,
                utils.files.writing(
                    file_path.removesuffix(".zip") + ".nc"
                ) as temporary_path,
                open(temporary_path, "wb") as target,
            ):
                shutil.copyfileobj(source, target)

        os.remove(file_path)

        logging.info(
            f"Gridded {variable} data for the "
            + (
                f"years {years[0]} to {years[-1]}"
                if len(years) > 1
                else f"year {years[0]}"
            )
            + (
                f", model {model}, and scenario {scenario} has "
                "been successfully downloaded."
                if model and scenario
                else " has been successfully downloaded."
            )
        )


def run_data_retrieval(
    code: str | None,
    file: str | None,
    year: int | None,
    start_year: int | None,
    end_year: int | None,
    variable: str,
    model: str | None,
    scenario: str | None,
    source: str = "cds",
) -> None:
    """
    Download and extract gridded weather data.

    The data comes from the Copernicus Climate Data Store (CDS) or from
    ARCO-ERA5, and is saved into NetCDF files.

    Parameters
    ----------
    code : str | None
        The code of the country or subdivision of interest.
    file : str | None
        The file path containing the codes of the countries or
        subdivisions of interest.
    year : int | None
        The year of the weather data to be retrieved.
    start_year : int | None
        The start year of the range of weather data to be retrieved.
    end_year : int | None
        The end year of the range of weather data to be retrieved.
    variable : str
        The variable of the weather data to be downloaded.
    model : str | None
        The model of the weather data to be retrieved.
    scenario : str | None
        The scenario of the weather data to be retrieved.
    source : str, optional
        The source of the reanalysis data, "cds" or "arco" (see the
        description of the module). The projections come from the CDS.

    Raises
    ------
    ValueError
        If the variable or the source is not supported.
    """
    if source not in SOURCES:
        raise ValueError(
            f"Source {source} is not supported. Supported sources are: "
            f"{', '.join(SOURCES)}."
        )

    result_directory = utils.paths.get_gridded_folder("weather", "processed")
    os.makedirs(result_directory, exist_ok=True)

    codes = utils.availability.check_and_get_codes_with(
        "historical_data", code=code, file_path=file
    )

    if variable not in CDS_VARIABLES:
        raise ValueError(
            f"Variable {variable} is not implemented yet. "
            f"Supported variables are: {', '.join(CDS_VARIABLES)}."
        )

    year_model_scenario_list = (
        utils.scenarios.get_year_model_and_scenario_combinations(
            year,
            start_year,
            end_year,
            utils.catalogue.get_reanalysis_years(),
            utils.catalogue.get_climate_projection_years(),
            model,
            scenario,
            {
                climate_model: list(scenarios)
                for climate_model, scenarios in (
                    utils.catalogue.CLIMATE_MODEL_SCENARIOS.items()
                )
            },
        )
    )

    if source == "arco":
        year_model_scenario_list = _retrieve_from_arco(
            variable, codes, year_model_scenario_list
        )
        if not year_model_scenario_list:
            return

    # If there are many codes, download the global data and then extract
    # the data for each country and subdivision.
    if len(codes) > 5:
        _retrieve_global_data(variable, codes, year_model_scenario_list)
    else:
        _retrieve_data_of_each_code(variable, codes, year_model_scenario_list)


def _download(
    file_path: str,
    variable: str,
    year: int,
    model: str | None,
    scenario: str | None,
    bounds: list[float] | None = None,
) -> None:
    """
    Download the weather data of a year, model and scenario.

    Parameters
    ----------
    file_path : str
        The path of the file, without its extension.
    variable : str
        The weather variable.
    year : int
        The year.
    model : str | None
        The climate model, None for the reanalysis.
    scenario : str | None
        The scenario, None for the reanalysis.
    bounds : list[float] | None, optional
        The bounds of the area, west, south, east and north, None for
        the whole world.
    """
    dataset = "projections" if model and scenario else "reanalysis"
    _download_data(
        file_path,
        [year],
        CDS_VARIABLES[variable][dataset],
        dataset,
        model,
        scenario,
        bounds=bounds,
    )


def _get_entity_file_path_function(
    variable: str, year: int, model: str | None, scenario: str | None
) -> Callable[[str], str]:
    """
    Get the function that gives the processed file of a code.

    Parameters
    ----------
    variable : str
        The weather variable.
    year : int
        The year.
    model : str | None
        The climate model, None for the reanalysis.
    scenario : str | None
        The scenario, None for the reanalysis.

    Returns
    -------
    Callable[[str], str]
        The function that gives the path of the file of a code.
    """
    processed_directory = utils.paths.get_gridded_folder(
        "weather", "processed"
    )
    return lambda code: os.path.join(
        processed_directory,
        get_file_name(variable, year, model, scenario, code) + ".nc",
    )


def _get_is_newer_function(global_file_path: str) -> Callable[[str], bool]:
    """
    Get the function that tells whether a file is up to date.

    Parameters
    ----------
    global_file_path : str
        The path of the global data.

    Returns
    -------
    Callable[[str], bool]
        The function that tells whether a file exists and is not older
        than the global data, from which it was extracted.
    """
    return lambda file_path: (
        os.path.exists(file_path)
        and (os.path.getmtime(file_path) >= os.path.getmtime(global_file_path))
    )


def _retrieve_global_data(
    variable: str,
    codes: list[str],
    year_model_scenario_list: list[tuple[int, str | None, str | None]],
) -> None:
    """
    Download the global weather data and extract each code from it.

    The global data of each year, model and scenario is downloaded
    once, in the raw folder, and the data of a country or subdivision
    is extracted again when the global data is newer, or when it does
    not record the bounds of the current shape of the code (see
    retrievals.gridded.extract_entity_grids).

    Parameters
    ----------
    variable : str
        The weather variable.
    codes : list[str]
        The codes of the countries and subdivisions.
    year_model_scenario_list : list[tuple[int, str | None, str | None]]
        The years, climate models and scenarios.
    """
    raw_directory = utils.paths.get_gridded_folder("weather", "raw")
    os.makedirs(raw_directory, exist_ok=True)

    for selected_year, selected_model, selected_scenario in tqdm(
        year_model_scenario_list, desc="Years, models, and scenarios"
    ):
        description = f"{variable} data of {selected_year}" + (
            f", model {selected_model}, and scenario {selected_scenario}"
            if selected_model and selected_scenario
            else ""
        )
        logging.info(f"Processing the gridded {description}.")

        global_file_path_without_ext = os.path.join(
            raw_directory,
            get_file_name(
                variable, selected_year, selected_model, selected_scenario
            ),
        )
        global_file_path = global_file_path_without_ext + ".nc"
        if is_outdated(
            global_file_path, selected_year, selected_model, selected_scenario
        ):
            _download(
                global_file_path_without_ext,
                variable,
                selected_year,
                selected_model,
                selected_scenario,
            )

        with xarray.open_dataset(global_file_path) as global_data:
            retrievals.gridded.extract_entity_grids(
                utils.geospatial.harmonize_coords(global_data),
                codes,
                _get_entity_file_path_function(
                    variable, selected_year, selected_model, selected_scenario
                ),
                description,
                is_up_to_date=_get_is_newer_function(global_file_path),
            )

        logging.info(f"The gridded {description} has been processed.")


def _add_margin(bounds: list[float], margin: float) -> list[float]:
    """
    Widen bounds by a margin on each side.

    Parameters
    ----------
    bounds : list[float]
        The bounds, west, south, east and north, in degrees.
    margin : float
        The margin, in degrees.

    Returns
    -------
    list[float]
        The bounds, the margin further out, within the longitudes from
        -180 to 180 and the latitudes from -90 to 90 degrees.
    """
    west, south, east, north = bounds
    return [
        max(west - margin, -180.0),
        max(south - margin, -90.0),
        min(east + margin, 180.0),
        min(north + margin, 90.0),
    ]


def _record_bounds_in_file(file_path: str, bounds: list[float]) -> None:
    """
    Record the bounds of the shape of a code in the file of its grid.

    Parameters
    ----------
    file_path : str
        The path of the NetCDF file of the grid, as downloaded.
    bounds : list[float]
        The bounds of the shape of the code (West, South, East, North).
    """
    with xarray.open_dataset(file_path) as dataset:
        grid = retrievals.gridded.record_bounds(dataset.load(), bounds)
    with utils.files.writing(file_path) as temporary_path:
        grid.to_netcdf(temporary_path)


def _retrieve_data_of_each_code(
    variable: str,
    codes: list[str],
    year_model_scenario_list: list[tuple[int, str | None, str | None]],
) -> None:
    """
    Download the weather data of each code on its own.

    The data of a country or subdivision is downloaded within its
    bounds, straight into the processed folder, and is downloaded again
    when they change (see is_outdated). The projections are downloaded
    within the bounds and PROJECTION_MARGIN around them, so that the
    cells of a coarse climate model nearest to the shape are in the
    file, even when none is inside the bounds.

    Parameters
    ----------
    variable : str
        The weather variable.
    codes : list[str]
        The codes of the countries and subdivisions.
    year_model_scenario_list : list[tuple[int, str | None, str | None]]
        The years, climate models and scenarios.
    """
    processed_directory = utils.paths.get_gridded_folder(
        "weather", "processed"
    )
    os.makedirs(processed_directory, exist_ok=True)

    def retrieve(entity_code: str) -> None:
        """
        Download and save the gridded weather of a code, in each year.

        Parameters
        ----------
        entity_code : str
            The code of the country or subdivision.
        """
        logging.info(f"Retrieving gridded {variable} data for {entity_code}.")

        # West, South, East, North
        entity_bounds = list(retrievals.gridded.get_bounds(entity_code))

        for (
            selected_year,
            selected_model,
            selected_scenario,
        ) in year_model_scenario_list:
            entity_file_path_without_ext = os.path.join(
                processed_directory,
                get_file_name(
                    variable,
                    selected_year,
                    selected_model,
                    selected_scenario,
                    entity_code,
                ),
            )

            if is_outdated(
                entity_file_path_without_ext + ".nc",
                selected_year,
                selected_model,
                selected_scenario,
                entity_code,
            ):
                _download(
                    entity_file_path_without_ext,
                    variable,
                    selected_year,
                    selected_model,
                    selected_scenario,
                    bounds=(
                        _add_margin(entity_bounds, PROJECTION_MARGIN)
                        if selected_model
                        else entity_bounds
                    ),
                )
                _record_bounds_in_file(
                    entity_file_path_without_ext + ".nc", entity_bounds
                )

        logging.info(
            f"Gridded {variable} data for {entity_code} has been retrieved "
            "and saved."
        )

    retrievals.runs.run_for_each_code(codes, retrieve, f"gridded {variable}")


def retrieve_reanalysis(
    code: str, year: int, variable: str, source: str = "cds"
) -> None:
    """
    Retrieve the reanalysis of a year for a country or subdivision.

    The year can be any year with data, such as the current one, whose
    first hours end the local year before it west of UTC.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    year : int
        The year.
    variable : str
        The weather variable.
    source : str, optional
        The source of the reanalysis data, "cds" or "arco".
    """
    if source == "arco":
        _retrieve_from_arco(variable, [code], [(year, None, None)])
    else:
        _retrieve_data_of_each_code(variable, [code], [(year, None, None)])


def _retrieve_from_arco(
    variable: str,
    codes: list[str],
    year_model_scenario_list: list[tuple[int, str | None, str | None]],
) -> list[tuple[int, str | None, str | None]]:
    """
    Extract the reanalysis data of the codes from ARCO-ERA5.

    Parameters
    ----------
    variable : str
        The weather variable.
    codes : list[str]
        The codes of the countries and subdivisions.
    year_model_scenario_list : list[tuple[int, str | None, str | None]]
        The years, climate models and scenarios.

    Returns
    -------
    list[tuple[int, str | None, str | None]]
        The years, climate models and scenarios of the projections,
        which come from the CDS.
    """
    os.makedirs(
        utils.paths.get_gridded_folder("weather", "processed"), exist_ok=True
    )
    for year, model, scenario in tqdm(year_model_scenario_list, desc="Years"):
        if model or scenario:
            continue
        get_file_path = _get_entity_file_path_function(
            variable, year, None, None
        )
        outdated = {
            code: get_file_path(code)
            for code in codes
            if is_outdated(get_file_path(code), year, None, None, code)
        }
        if outdated:
            _extract_from_arco(
                variable,
                year,
                {
                    code: list(retrievals.gridded.get_bounds(code))
                    for code in outdated
                },
                outdated,
            )
    return [
        combination
        for combination in year_model_scenario_list
        if combination[1] or combination[2]
    ]
