"""
License: AGPL-3.0.

Description:

    Tests for the registry of the electricity demand data sources, in
    utils/data_sources.py.
"""

import datetime as dt
import os
from unittest.mock import patch

import pandas as pd
import pytest
import yaml

import utils.data_sources
import utils.paths

# The licence, a period of the definition, a country and a subdivision,
# as in the yaml file of a data source.
LICENCE = {
    "redistribute": True,
    "terms": "CC-BY 4.0 license. Use for any purpose with attribution.",
    "url": "https://creativecommons.org/licenses/by/4.0/",
}


DEFINITION_PERIOD = {
    "start_date": dt.date(2015, 1, 1),
    "quantity": "demand",
    "embedded_generation": "unknown",
    "network_losses": "unknown",
    "storage_charging": "unknown",
    "power_plant_use": "unknown",
    "note": "Not documented.",
}


FRANCE = {
    "country_name": "France",
    "country_code": "FRA",
    "start_date": dt.date(2014, 12, 15),
    "end_date": "today",
}


TEXAS = {
    "country_name": "United States",
    "country_code": "USA",
    "subdivision_name": "Texas",
    "subdivision_code": "TEX",
    "time_zone": "America/Chicago",
    "start_date": dt.date(2020, 1, 1),
    "end_date": dt.date(2024, 12, 31),
}


@pytest.fixture
def write_data_source(monkeypatch, tmp_path):
    """
    Get a function that writes the yaml file of a data source.

    Returns
    -------
    Callable
        A function that writes its argument as the yaml file of the data
        source "test_source", in a temporary folder of data sources.
    """
    folder = tmp_path / "electricity_demand_data_sources"
    folder.mkdir()
    monkeypatch.setattr(utils.paths, "DATA_SOURCES_FOLDER", str(folder))

    def write(content: object) -> None:
        """
        Write the content as the yaml file of the data source.

        A file without a definition gets one, so that the tests check
        the other parts of the file.
        """
        if isinstance(content, dict) and "definition" not in content:
            content = {**content, "definition": [DEFINITION_PERIOD]}
        with open(folder / "test_source.yaml", "w", encoding="utf-8") as file:
            yaml.safe_dump(content, file)

    return write


def test_read_codes():
    """
    Test if the data_sources module can read codes correctly.

    The codes are read from a yaml file, from a data source, or from
    all the data sources.
    """
    entities = [
        {
            "country_name": "France",
            "country_code": "FRA",
            "start_date": dt.date(2014, 12, 15).isoformat(),
            "end_date": "today",
        },
        {
            "subdivision_name": "Texas",
            "subdivision_code": "TEX",
            "country_name": "United States",
            "country_code": "USA",
            "start_date": dt.date(2020, 1, 1).isoformat(),
            "end_date": "today",
            "time_zone": "America/Chicago",
        },
    ]

    # Read the codes from the sample yaml file and check them.
    with patch(
        "utils.data_sources.read_entities_info",
        return_value=entities,
    ):
        sample_codes = utils.data_sources.read_codes_in(file_path="dummy.yaml")
    assert sample_codes == ["FRA", "USA_TEX"]

    # Read codes belonging to a specific data source and check them
    # against the entities of its YAML file, in their order.
    entsoe_codes = utils.data_sources.read_codes_in(data_source="entsoe")
    with open(
        os.path.join(utils.paths.DATA_SOURCES_FOLDER, "entsoe.yaml"),
        encoding="utf-8",
    ) as file:
        entsoe_entities = yaml.safe_load(file)["entities"]
    assert entsoe_codes == [
        utils.data_sources.get_code_of(entity) for entity in entsoe_entities
    ]
    assert "DEU" in entsoe_codes
    assert "USA_TEX" not in entsoe_codes

    # Read all codes available in the yaml files and check them.
    all_codes = utils.data_sources.read_all_codes()
    assert "DEU" in all_codes
    assert "USA_TEX" in all_codes
    assert all_codes == sorted(set(all_codes))


def test_read_all_codes_of_several_data_sources():
    """Test that the codes of all data sources are merged and sorted."""
    codes = {"first": ["FRA", "DEU"], "second": ["USA_TEX", "DEU", "BRA"]}
    with (
        patch(
            "utils.data_sources.read_data_sources",
            return_value=["first", "second"],
        ),
        patch(
            "utils.data_sources.read_codes_in",
            side_effect=lambda data_source: codes[data_source],
        ),
    ):
        all_codes = utils.data_sources.read_all_codes()

    assert all_codes == ["BRA", "DEU", "FRA", "USA_TEX"]


def test_read_codes_errors():
    """
    Test if the read_codes_in function handles errors correctly.

    Neither or both of a file and a data source, or an invalid data
    source, raise an error.
    """
    with pytest.raises(
        ValueError, match="Either file_path or data_source must be provided"
    ):
        utils.data_sources.read_codes_in(file_path="", data_source="")
    with pytest.raises(
        ValueError,
        match="Only one of file_path or data_source must be provided",
    ):
        utils.data_sources.read_codes_in(
            file_path="INVALID_DATA_SOURCE", data_source="INVALID_DATA_SOURCE"
        )
    with pytest.raises(ValueError, match="Invalid data source"):
        utils.data_sources.read_codes_in(data_source="INVALID_DATA_SOURCE")


def test_read_codes_of_a_codes_file(tmp_path):
    """
    Test that a codes file is checked.

    Its entities can have the fields of those of the data sources, and
    a misspelt field, or no list of entities, stops with the path of
    the file.
    """
    codes_file = tmp_path / "codes.yaml"
    codes_file.write_text(
        "entities:\n"
        "  - country_name: France\n"
        "    country_code: FRA\n"
        "  - country_code: USA\n"
        "    subdivision_code: CAL\n"
        "    end_date: today\n"
    )
    assert utils.data_sources.read_codes_in(file_path=str(codes_file)) == [
        "FRA",
        "USA_CAL",
    ]

    codes_file.write_text("entities:\n  - iso_code: FRA\n")
    with pytest.raises(
        ValueError,
        match=r"(?s)codes file .*codes\.yaml is not valid.*country_code\n"
        r"  Field required.*iso_code\n  Extra inputs",
    ):
        utils.data_sources.read_codes_in(file_path=str(codes_file))

    codes_file.write_text("- country_code: FRA\n")
    with pytest.raises(ValueError, match="is not valid"):
        utils.data_sources.read_codes_in(file_path=str(codes_file))


def test_date_ranges():
    """
    Test if the date ranges are read correctly.

    The date ranges are by code, and an end date of today is five days
    before today.
    """
    entities = [
        {
            "country_name": "France",
            "country_code": "FRA",
            "start_date": dt.date(2014, 12, 15),
            "end_date": "today",
        },
        {
            "subdivision_name": "Texas",
            "subdivision_code": "TEX",
            "country_name": "United States",
            "country_code": "USA",
            "start_date": dt.date(2020, 1, 1),
            "end_date": "today",
            "time_zone": "America/Chicago",
        },
    ]

    with patch(
        "utils.data_sources.read_entities_info",
        return_value=entities,
    ):
        date_ranges = utils.data_sources.read_date_ranges("dummy_data_source")

    five_days_ago = (pd.Timestamp.now() - pd.Timedelta(days=5)).date()
    assert date_ranges == {
        "FRA": (dt.date(2014, 12, 15), five_days_ago),
        "USA_TEX": (dt.date(2020, 1, 1), five_days_ago),
    }


def test_read_all_periods():
    """
    Test that the periods of a code are the union of its data sources.

    The periods that overlap or follow each other are merged, and a
    period between them stays apart.
    """
    date_ranges = {
        "a": {
            "FRA": (dt.date(2015, 1, 1), dt.date(2016, 12, 31)),
            "DEU": (dt.date(2010, 1, 1), dt.date(2010, 12, 31)),
        },
        "b": {"FRA": (dt.date(2016, 6, 1), dt.date(2018, 12, 31))},
        "c": {"FRA": (dt.date(2019, 1, 1), dt.date(2019, 6, 30))},
        "d": {"FRA": (dt.date(2022, 1, 1), dt.date(2023, 12, 31))},
    }

    with (
        patch(
            "utils.data_sources.read_data_sources",
            return_value=list(date_ranges),
        ),
        patch(
            "utils.data_sources.read_date_ranges",
            side_effect=date_ranges.get,
        ),
    ):
        periods = utils.data_sources.read_all_periods()

    assert periods == {
        "FRA": [
            (dt.date(2015, 1, 1), dt.date(2019, 6, 30)),
            (dt.date(2022, 1, 1), dt.date(2023, 12, 31)),
        ],
        "DEU": [(dt.date(2010, 1, 1), dt.date(2010, 12, 31))],
    }


def test_date_ranges_errors():
    """
    Test if the read_date_ranges function handles errors correctly.

    A start date after the end date raises an error.
    """
    entities = [
        {
            "country_name": "France",
            "country_code": "FRA",
            "start_date": dt.date(2014, 12, 15).isoformat(),
            "end_date": dt.date(2012, 1, 1).isoformat(),
        }
    ]

    with (
        pytest.raises(ValueError, match="is after the end date"),
        patch(
            "utils.data_sources.read_entities_info",
            return_value=entities,
        ),
    ):
        utils.data_sources.read_date_ranges("dummy_data_source")


def test_read_data_source_with_dates_as_text(write_data_source):
    """Test that the dates written as text are read as dates."""
    write_data_source(
        {
            "licence": LICENCE,
            "entities": [{**FRANCE, "start_date": "2020-01-01"}],
        }
    )

    start_date, _ = utils.data_sources.read_date_ranges("test_source")["FRA"]

    assert start_date == dt.date(2020, 1, 1)


def test_read_data_source(write_data_source):
    """Test that a valid yaml file of a data source is read as is."""
    write_data_source({"licence": LICENCE, "entities": [FRANCE, TEXAS]})

    entities = utils.data_sources.read_entities_info(data_source="test_source")

    assert entities == [FRANCE, TEXAS]
    assert utils.data_sources.read_entities("test_source") == [
        utils.data_sources.DataSourceEntity.model_validate(FRANCE),
        utils.data_sources.DataSourceEntity.model_validate(TEXAS),
    ]


@pytest.mark.parametrize(
    ("entity", "code"),
    [
        (FRANCE, "FRA"),
        (FRANCE | {"subdivision_code": None}, "FRA"),
        (TEXAS, "USA_TEX"),
    ],
)
def test_codes_of_entities(write_data_source, entity, code):
    """Test the code of a country and of a subdivision."""
    write_data_source({"licence": LICENCE, "entities": [entity]})

    assert utils.data_sources.read_codes_in(data_source="test_source") == [
        code
    ]
    assert utils.data_sources.read_entities("test_source")[0].code == code


@pytest.mark.parametrize(
    ("content", "error"),
    [
        (None, "valid dictionary"),
        ({"entities": [FRANCE]}, "licence\n  Field required"),
        (
            {"licence": LICENCE, "entities": [FRANCE], "notes": "None."},
            "notes",
        ),
        (
            {"licence": LICENCE | {"redistribute": "maybe"}, "entities": []},
            "redistribute",
        ),
        (
            {
                "licence": {k: v for k, v in LICENCE.items() if k != "url"},
                "entities": [FRANCE],
            },
            "url",
        ),
        (
            {"licence": LICENCE, "entities": [FRANCE | {"start_dat": "2014"}]},
            "start_dat",
        ),
        (
            {
                "licence": LICENCE,
                "entities": [
                    {k: v for k, v in FRANCE.items() if k != "end_date"}
                ],
            },
            "end_date",
        ),
        # An unquoted subdivision code such as ON is read as a boolean.
        (
            {
                "licence": LICENCE,
                "entities": [TEXAS | {"subdivision_code": True}],
            },
            "valid string",
        ),
        (
            {"licence": LICENCE, "entities": [TEXAS | {"time_zone": None}]},
            "USA_TEX: a subdivision needs a name, a code and a time zone",
        ),
        (
            {
                "licence": LICENCE,
                "entities": [TEXAS | {"time_zone": "America/Atlantis"}],
            },
            "USA_TEX: unknown time zone America/Atlantis",
        ),
        (
            {
                "licence": LICENCE,
                "entities": [TEXAS | {"end_date": dt.date(2019, 12, 31)}],
            },
            "USA_TEX: the start date is after the end date",
        ),
        (
            {"licence": LICENCE, "entities": [FRANCE, TEXAS, FRANCE]},
            r"\['FRA'\] come more than",
        ),
    ],
)
def test_read_invalid_data_source(write_data_source, content, error):
    """Test that a yaml file of a data source with an error fails."""
    write_data_source(content)

    with pytest.raises(
        ValueError, match=f"(?s)data source test_source is not valid.*{error}"
    ):
        utils.data_sources.read_entities_info(data_source="test_source")


def test_read_licence():
    """Test that the licence tells whether the data can be shared."""
    assert utils.data_sources.read_licence("adme").redistribute
    assert not utils.data_sources.read_licence("entsoe").redistribute


def test_read_definition():
    """Test that the definition of a data source is read by period."""
    periods = utils.data_sources.read_definition("aemo_nem")

    assert [period.start_date for period in periods] == [
        dt.date(1998, 12, 7),
        dt.date(2017, 1, 1),
    ]
    assert [period.embedded_generation for period in periods] == [
        "excluded",
        "added",
    ]


@pytest.mark.parametrize(
    ("date", "embedded_generation"),
    [
        (dt.date(1990, 1, 1), "excluded"),
        (dt.date(2016, 12, 31), "excluded"),
        (dt.date(2017, 1, 1), "added"),
        (dt.date(2025, 6, 1), "added"),
    ],
)
def test_get_definition(date, embedded_generation):
    """Test that a date gets the period of the definition it is in."""
    definition = utils.data_sources.get_definition("aemo_nem", date)

    assert definition.embedded_generation == embedded_generation


def test_definition_with_periods_out_of_order():
    """Test that the periods of a definition must start in order."""
    with pytest.raises(ValueError, match="start dates in order"):
        utils.data_sources._DataSourceFile.model_validate(
            {
                "licence": LICENCE,
                "definition": [
                    DEFINITION_PERIOD,
                    DEFINITION_PERIOD | {"start_date": dt.date(2010, 1, 1)},
                ],
                "entities": [],
            }
        )


def test_compiled_data_sources_and_areas():
    """
    Test the compiled data sources and the data of part of an area.

    The EIA republishes the data of the system operators, the IEA also
    that of the EIA, and the data of CAISO covers the area of its code.
    """
    assert utils.data_sources.read_compilation_level("caiso") == 0
    assert utils.data_sources.read_compilation_level("eia") == 1
    assert utils.data_sources.read_compilation_level("iea") == 2
    caiso = utils.data_sources.read_entities("caiso")[0]
    assert caiso.code == "USA_CAISO"
    assert caiso.same_area
    assert utils.data_sources.read_entities("isone")[0].same_area


def test_republishing_data_source_is_compiled():
    """Test that a data source that republishes others is compiled."""
    with pytest.raises(ValueError, match="republishes"):
        utils.data_sources._DataSourceFile.model_validate(
            {
                "licence": LICENCE,
                "republishes": ["eia"],
                "definition": [DEFINITION_PERIOD],
                "entities": [],
            }
        )


def test_changed_yaml_file_is_read_again(write_data_source):
    """
    Test that the content of a yaml file that changes is read again.

    The content of each file is kept once it is read, until the file
    changes.
    """
    write_data_source({"licence": LICENCE, "entities": [FRANCE]})
    assert [
        entity.code
        for entity in utils.data_sources.read_entities("test_source")
    ] == ["FRA"]

    write_data_source({"licence": LICENCE, "entities": [FRANCE, TEXAS]})

    assert [
        entity.code
        for entity in utils.data_sources.read_entities("test_source")
    ] == ["FRA", "USA_TEX"]
