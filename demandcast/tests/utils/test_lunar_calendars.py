"""
License: AGPL-3.0.

Description:

    Tests of the dates of Easter, of the tabular Islamic calendar and of
    the Hindu lunisolar and solar calendars, against published dates
    and times.
"""

import datetime as dt

import numpy as np
import pytest

import utils.lunar_calendars

NEW_DELHI = utils.lunar_calendars.Place(latitude=28.61, longitude=77.21)

# The difference between Indian Standard Time and UTC.
IST = dt.timedelta(hours=5, minutes=30)


def _to_datetime(julian_day: float) -> dt.datetime:
    """
    Get the time of a Julian day.

    Parameters
    ----------
    julian_day : float
        The time, as a Julian day.

    Returns
    -------
    datetime.datetime
        The time, in UTC without time zone.
    """
    days = julian_day - utils.lunar_calendars.JULIAN_DAY_OF_ORDINAL_0
    return dt.datetime.fromordinal(int(days)) + dt.timedelta(days=days % 1)


def _to_julian_day(time: dt.datetime) -> float:
    """
    Get the Julian day of a time.

    Parameters
    ----------
    time : datetime.datetime
        The time, in UTC without time zone.

    Returns
    -------
    float
        The time, as a Julian day.
    """
    midnight = dt.datetime.combine(time.date(), dt.time())
    return (
        time.toordinal()
        + utils.lunar_calendars.JULIAN_DAY_OF_ORDINAL_0
        + (time - midnight) / dt.timedelta(days=1)
    )


@pytest.mark.parametrize(
    ("year", "western", "orthodox"),
    [
        (2000, "2000-04-23", "2000-04-30"),
        (2024, "2024-03-31", "2024-05-05"),
        (2100, "2100-03-28", "2100-05-02"),
    ],
)
def test_easter(year, western, orthodox):
    """Test the Western and Orthodox Easter Sundays of some years."""
    assert utils.lunar_calendars.get_western_easter(year).isoformat() == (
        western
    )
    assert utils.lunar_calendars.get_orthodox_easter(year).isoformat() == (
        orthodox
    )


@pytest.mark.parametrize(
    ("islamic", "gregorian"),
    [
        # 1 Muharram 1, 16 July 622 of the Julian calendar.
        ((1, 1, 1), "0622-07-19"),
        # The example of Reingold and Dershowitz, "Calendrical
        # Calculations".
        ((1364, 12, 6), "1945-11-12"),
        # 1 Ramadan 1445 and 1 Shawwal 1445, as in Umm al-Qura.
        ((1445, 9, 1), "2024-03-11"),
        ((1445, 10, 1), "2024-04-10"),
    ],
)
def test_tabular_islamic_calendar(islamic, gregorian):
    """Test known dates of the tabular Islamic calendar both ways."""
    ordinal = dt.date.fromisoformat(gregorian).toordinal()

    assert utils.lunar_calendars.get_islamic_ordinal(*islamic) == ordinal
    assert utils.lunar_calendars.get_islamic_date(ordinal) == islamic


@pytest.mark.parametrize(
    "new_moon",
    [
        "2000-01-06 18:14",
        # The total solar eclipses of 2017 and 2024.
        "2017-08-21 18:30",
        "2024-04-08 18:21",
    ],
)
def test_new_moons(new_moon):
    """Test that the almanac finds new moons within two minutes."""
    time = dt.datetime.fromisoformat(new_moon)
    almanac = utils.lunar_calendars.get_almanac(NEW_DELHI)

    nearest = min(
        almanac.new_moons,
        key=lambda julian_day: abs(julian_day - _to_julian_day(time)),
    )

    assert abs(_to_datetime(nearest) - time) < dt.timedelta(minutes=2)


def test_tithis_around_a_full_moon():
    """
    Test that the full moon ends the 15th tithi.

    The Moon was full at 07:00 UTC on 25 March 2024, during a lunar
    eclipse.
    """
    full_moon = dt.datetime.fromisoformat("2024-03-25 07:00")
    times = [
        full_moon - dt.timedelta(minutes=10),
        full_moon + dt.timedelta(minutes=10),
    ]

    assert utils.lunar_calendars.get_tithi(
        np.array([_to_julian_day(time) for time in times])
    ).tolist() == [15, 16]


@pytest.mark.parametrize(
    ("day", "sunrise"),
    [("2024-06-01", "05:23"), ("2024-12-21", "07:10")],
)
def test_sunrise(day, sunrise):
    """Test the sunrise in New Delhi within three minutes."""
    ordinal = dt.date.fromisoformat(day).toordinal()

    rise = utils.lunar_calendars.get_sunrise(
        np.array([ordinal]), NEW_DELHI.latitude, NEW_DELHI.longitude
    )[0]

    expected = dt.datetime.fromisoformat(f"{day} {sunrise}") - IST
    assert abs(_to_datetime(rise) - expected) < dt.timedelta(minutes=3)


@pytest.mark.parametrize(
    ("sign", "sankranti"),
    [
        # Makar Sankranti and Mesha Sankranti of 2024 (Drik Panchang).
        (9, "2024-01-15 02:54"),
        (0, "2024-04-13 21:15"),
    ],
)
def test_sankrantis(sign, sankranti):
    """Test the times at which the Sun enters a sign, within 30 min."""
    time = dt.datetime.fromisoformat(sankranti) - IST
    almanac = utils.lunar_calendars.get_almanac(NEW_DELHI)

    index = np.argmin(np.abs(almanac.sankrantis - _to_julian_day(time)))

    assert almanac.sankranti_signs[index] == sign
    assert abs(_to_datetime(almanac.sankrantis[index]) - time) < dt.timedelta(
        minutes=30
    )


def test_leap_month():
    """
    Test the leap month of 2023.

    Shravana was a leap month from 18 July to 16 August 2023, before the
    month Shravana (named by Simha, sign 4) from 17 August.
    """
    almanac = utils.lunar_calendars.get_almanac(NEW_DELHI)
    days = np.array(
        [
            dt.date(2023, 8, 1).toordinal(),
            dt.date(2023, 9, 1).toordinal(),
        ]
    )

    signs, leaps, _ = almanac.describe_lunar_days(days, 0)

    assert signs.tolist() == [4, 4]
    assert leaps.tolist() == [True, False]


def test_lunar_days():
    """
    Test the day of a tithi of a lunar month.

    The full moon of Phalguna (named by Meena, sign 11) was at sunrise
    in New Delhi on 25 March 2024.
    """
    almanac = utils.lunar_calendars.get_almanac(NEW_DELHI)
    day = dt.date(2024, 3, 25).toordinal()

    signs, leaps, tithis = almanac.describe_lunar_days(np.array([day]), 0)

    assert (signs[0], leaps[0], tithis[0]) == (11, False, 15)
    assert day in almanac.find_lunar_days(11, 15, 0)


def test_solar_days():
    """
    Test the first day of a solar month.

    The Sun entered Makara (sign 9) before sunrise on 15 January 2024,
    which starts the solar month at sunrise.
    """
    almanac = utils.lunar_calendars.get_almanac(NEW_DELHI)
    day = dt.date(2024, 1, 15).toordinal()

    signs, numbers = almanac.describe_solar_days(np.array([day]), 0)

    assert (signs[0], numbers[0]) == (9, 0)
    assert day in almanac.find_solar_days(9, 0, 0)
