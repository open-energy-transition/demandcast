"""
License: AGPL-3.0.

Description:

    This module tells which hours fall on a public holiday or on a
    weekend day of a country or subdivision, in local time, from the
    holidays package. The models use the holidays to see the days on
    which the demand drops as on a Sunday, which their hour, weekend
    and month features cannot tell. The weekend days are those of the
    country, such as Friday and Saturday in Saudi Arabia since 2013,
    or of WEEKEND_PERIODS for the few countries whose weekend the
    package gets wrong, and Saturday and Sunday in a country that the
    package does not know.

    India and its states have only the holidays in SELECTED_HOLIDAYS.
    From 2017 to 2025, the weekday demand of its states dropped by a
    median of 5 to 7% on these six days, against the same weekday one
    and two weeks around them, and by less than 3%, or not at all, on
    its other public holidays.

    The package lacks the holidays of some of the years from FIRST_YEAR
    to LAST_YEAR, which this module adds without changing those that it
    gives. The years outside the calendar of a country, such as before
    2008 in Spain or 2100 in Japan, have the holidays on the same days
    in the nearest years of the calendar with the same weekdays. The
    package has the dates of the lunar calendars only in tables, which
    in version 0.107 end in 2076 or 2077 for the Islamic holidays and
    cover 2001 to 2035 for the Hindu ones. The holidays of these
    calendars, and of Easter, come back in the other years by the rule
    that gives their dates in the package (see learn_rule): days of
    the tabular Islamic calendar, within a day of the package for 99%
    of the dates of its last 20 years, or a tithi of a lunar month or a
    day of a solar month of the Hindu calendars, kept only if it gives
    the dates of the package exactly in 80% of the years. A holiday
    without such a rule has no date in these years, and the log says
    so.
"""

import collections
import dataclasses
import datetime as dt
import functools
import logging
import unicodedata
import warnings
from calendar import isleap
from collections.abc import Iterable, Sequence

import holidays
import numpy as np
import pandas as pd
import pycountry

import utils.catalogue
import utils.codes
import utils.time_zones
from utils.lunar_calendars import (
    Place,
    get_almanac,
    get_islamic_date,
    get_islamic_ordinal,
    get_orthodox_easter,
    get_western_easter,
)

# The language of the names of the holidays. The package otherwise
# names them in the language of the system, if it has it.
LANGUAGE = "en_US"

# The weekend days of a country that the holidays package does not
# know, Saturday and Sunday, as numbers of datetime.date.weekday.
DEFAULT_WEEKEND = frozenset({5, 6})

THURSDAY, FRIDAY, SATURDAY, SUNDAY = 3, 4, 5, 6

# The weekend days of the countries whose weekend the holidays package
# gets wrong, by their ISO alpha-3 code: the periods from their first
# day, the first one from the start, as numbers of
# datetime.date.weekday. They replace the weekend of the package for
# the country and its subdivisions.
WEEKEND_PERIODS: dict[str, tuple[tuple[dt.date, frozenset[int]], ...]] = {
    # The UAE and Bahrain moved from Thursday and Friday on 1 September
    # 2006, and the UAE to Saturday and Sunday on 1 January 2022.
    "ARE": (
        (dt.date.min, frozenset({THURSDAY, FRIDAY})),
        (dt.date(2006, 9, 1), frozenset({FRIDAY, SATURDAY})),
        (dt.date(2022, 1, 1), frozenset({SATURDAY, SUNDAY})),
    ),
    "BHR": (
        (dt.date.min, frozenset({THURSDAY, FRIDAY})),
        (dt.date(2006, 9, 1), frozenset({FRIDAY, SATURDAY})),
    ),
    # Algeria moved from Thursday and Friday on 14 August 2009.
    "DZA": (
        (dt.date.min, frozenset({THURSDAY, FRIDAY})),
        (dt.date(2009, 8, 14), frozenset({FRIDAY, SATURDAY})),
    ),
    # Libya added Saturday to Friday in 2006, in a month that is not
    # known: the change is taken at the start of the year.
    "LBY": (
        (dt.date.min, frozenset({FRIDAY})),
        (dt.date(2006, 1, 1), frozenset({FRIDAY, SATURDAY})),
    ),
    # Nepal rests on Saturday, and also on Sunday from 15 May to 14
    # June 2022 and since 6 April 2026, to save fuel.
    "NPL": (
        (dt.date.min, frozenset({SATURDAY})),
        (dt.date(2022, 5, 15), frozenset({SATURDAY, SUNDAY})),
        (dt.date(2022, 6, 15), frozenset({SATURDAY})),
        (dt.date(2026, 4, 6), frozenset({SATURDAY, SUNDAY})),
    ),
    "SOM": ((dt.date.min, frozenset({FRIDAY})),),
}

# The only public holidays of some countries, by their ISO alpha-3
# code, as the holidays package names them in the national calendar,
# in LANGUAGE.
SELECTED_HOLIDAYS = {
    "IND": frozenset(
        {
            "Republic Day",
            "Independence Day",
            "Mahatma Gandhi's Birthday",
            "Holi",
            "Diwali",
            "Dussehra",
        }
    ),
}


# The years whose public holidays are completed where the package has
# no dates: those of the hours that DemandCast trains on and forecasts.
FIRST_YEAR = 2000
LAST_YEAR = utils.catalogue.LAST_PROJECTION_YEAR

# The first year of the tables of the Hindu holidays of the package
# (2001 in version 0.107). A holiday of the Hindu calendars that the
# package gives from this year on is also missing in the years before.
HINDU_TABLES_START = 2001

# The package has the dates of the holidays of the lunar calendars
# until 2030 or later (2035 for the Hindu ones and 2076 for the
# Islamic ones in version 0.107), and the holidays decided by law, none
# of which ends after 2030. A holiday that it gives until 2030 or
# later, or until the last year of its calendar, and not after, ends
# for lack of dates.
DATED_UNTIL = 2030

# The places whose sunrise starts the days of the Hindu calendars of
# some countries, by their ISO alpha-3 code: Kathmandu for Nepal and
# Colombo for Sri Lanka. The other countries have New Delhi, for which
# the package gives the dates of the Hindu holidays.
DEFAULT_HINDU_PLACE = Place(latitude=28.61, longitude=77.21)
HINDU_PLACES = {
    "NPL": Place(latitude=27.72, longitude=85.32),
    "LKA": Place(latitude=6.93, longitude=79.86),
}

# The times of the day, in hours after sunrise, at which a tithi or a
# sankranti can count for a holiday of the Hindu calendars, such as
# sunrise for most, the afternoon for Dussehra and the evening for
# Diwali.
HINDU_HOURS = tuple(range(0, 24, 2))

# The share of the years in which a rule must give the dates of a
# holiday that the package gives, exactly (within a day for the
# tabular Islamic calendar), to give its dates in the other years.
MIN_MATCH_SHARE = 0.8

# The fewest years of a holiday from which to learn its rule, and the
# share of the years of its first to its last in which it must be, as
# the rules give a holiday every year.
MIN_RULE_YEARS = 10
MIN_REGULAR_SHARE = 0.9

# The years nearest to those to fill from which to learn the rule of a
# holiday: the Islamic calendars that the package follows drift from
# the tabular one over the decades.
RULE_YEARS = 35
ISLAMIC_RULE_YEARS = 20

# The number of nearest years with the same weekdays from which to take
# the holidays of the years outside the calendar of a country.
SAME_WEEKDAY_YEARS = 3

# The holidays whose days follow from the other holidays of the year,
# by country: in Japan, a day other than a Sunday between two holidays
# is a holiday.
DERIVED_HOLIDAYS = {"JPN": frozenset({"National Holiday"})}


def _normalize(name: str) -> str:
    """
    Normalize a name to compare it, without accents and case.

    Parameters
    ----------
    name : str
        The name.

    Returns
    -------
    str
        The name in lower case, without accents.
    """
    decomposed = unicodedata.normalize("NFKD", name)
    return "".join(
        c for c in decomposed if not unicodedata.combining(c)
    ).lower()


@functools.cache
def get_holiday_calendar(code: str) -> holidays.HolidayBase | None:
    """
    Get the calendar of the public holidays of a country or subdivision.

    Parameters
    ----------
    code : str
        The code of the country or subdivision, such as "FRA" or
        "IND_PB".

    Returns
    -------
    holidays.HolidayBase | None
        The public holidays of the country, and of the subdivision if it
        is an official subdivision that the package knows and the
        country has not selected holidays, or None if the package does
        not know the country.

    Notes
    -----
    A subdivision is official if it has the code and the name of a
    subdivision of ISO 3166-2. Many subdivisions are regions of system
    operators that use the code of another subdivision, such as New
    England (USA_NE, the code of Nebraska), and have only the holidays
    of their country. A country that the package does not know is
    reported in the log.
    """
    country_code, _, subdivision_code = code.partition("_")
    try:
        alpha_2 = utils.codes.get_iso_alpha_2_code(country_code)
    except KeyError:
        alpha_2 = None
    supported = holidays.list_supported_countries()
    if alpha_2 not in supported:
        logging.warning(
            f"The public holidays of {code} are not known, so it has none."
        )
        return None

    subdivision = None
    if (
        country_code not in SELECTED_HOLIDAYS
        and subdivision_code in supported[alpha_2]
    ):
        official = pycountry.subdivisions.get(
            code=f"{alpha_2}-{subdivision_code}"
        )
        if official is not None and _normalize(official.name) == _normalize(
            utils.codes.get_name_from_code(code)
        ):
            subdivision = subdivision_code
    return holidays.country_holidays(
        alpha_2, subdiv=subdivision, language=LANGUAGE
    )


def _get_local_days(times: pd.Series, code: str) -> np.ndarray:
    """
    Get the local days of the starts of hours of a code.

    Parameters
    ----------
    times : pandas.Series
        The ends of the hours, in UTC without time zone.
    code : str
        The code of the country or subdivision.

    Returns
    -------
    numpy.ndarray
        The day, as a datetime.date, of the start of each hour in the
        local time of the code.
    """
    return (
        (pd.DatetimeIndex(times) - pd.Timedelta(hours=1))
        .tz_localize("UTC")
        .tz_convert(utils.time_zones.get_time_zone(code))
        .date
    )


@dataclasses.dataclass(frozen=True)
class FixedRule:
    """
    A holiday on the same days of the Gregorian calendar every year.

    Attributes
    ----------
    days : tuple[tuple[int, int], ...]
        The months and days of the holiday.
    """

    days: tuple[tuple[int, int], ...]

    def get_dates(self, year: int) -> list[dt.date]:
        """
        Get the dates of the holiday in a year.

        Parameters
        ----------
        year : int
            The Gregorian year.

        Returns
        -------
        list[datetime.date]
            The dates, without 29 February in a common year.
        """
        return [
            dt.date(year, month, day)
            for month, day in self.days
            if (month, day) != (2, 29) or isleap(year)
        ]


@dataclasses.dataclass(frozen=True)
class EasterRule:
    """
    A holiday some days from Easter Sunday.

    Attributes
    ----------
    orthodox : bool
        Whether Easter is that of the Orthodox churches, or else of the
        Western ones.
    offsets : tuple[int, ...]
        The days of the holiday, in days after Easter Sunday.
    """

    orthodox: bool
    offsets: tuple[int, ...]

    def get_dates(self, year: int) -> list[dt.date]:
        """
        Get the dates of the holiday in a year.

        Parameters
        ----------
        year : int
            The Gregorian year.

        Returns
        -------
        list[datetime.date]
            The dates, in the Gregorian calendar.
        """
        easter = (
            get_orthodox_easter(year)
            if self.orthodox
            else get_western_easter(year)
        )
        return [easter + dt.timedelta(days=offset) for offset in self.offsets]


@dataclasses.dataclass(frozen=True)
class IslamicRule:
    """
    A holiday on the same days of the tabular Islamic calendar.

    Attributes
    ----------
    offsets : tuple[int, ...]
        The days of the holiday, in days after 1 Muharram of the
        tabular calendar.
    """

    offsets: tuple[int, ...]

    def get_dates(self, year: int) -> list[dt.date]:
        """
        Get the dates of the holiday in a year.

        Parameters
        ----------
        year : int
            The Gregorian year.

        Returns
        -------
        list[datetime.date]
            The dates in the year of the holiday of each Islamic year,
            which can fall twice in a Gregorian year.
        """
        first = get_islamic_date(dt.date(year, 1, 1).toordinal())[0] - 1
        last = get_islamic_date(dt.date(year, 12, 31).toordinal())[0] + 1
        dates = (
            dt.date.fromordinal(
                get_islamic_ordinal(islamic_year, 1, 1) + offset
            )
            for islamic_year in range(first, last + 1)
            for offset in self.offsets
        )
        return [date for date in dates if date.year == year]


@dataclasses.dataclass(frozen=True)
class LunarRule:
    """
    A holiday on a tithi of a month of the Hindu lunisolar calendar.

    Attributes
    ----------
    place : Place
        The place whose sunrise starts the days.
    sign : int
        The sign that names the lunar month, from 0 (Mesha, the month
        Chaitra) to 11.
    tithi : int
        The tithi, from 1 to 30.
    hours : float
        The time of the day, in hours after sunrise, at which the tithi
        counts.
    shift : int
        The days from the day of the tithi to the holiday.
    """

    place: Place
    sign: int
    tithi: int
    hours: float
    shift: int

    def get_dates(self, year: int) -> list[dt.date]:
        """
        Get the dates of the holiday in a year.

        Parameters
        ----------
        year : int
            The Gregorian year, from FIRST_YEAR to LAST_YEAR.

        Returns
        -------
        list[datetime.date]
            The dates (see lunar_calendars.Almanac.find_lunar_days).
        """
        days = get_almanac(self.place).find_lunar_days(
            self.sign, self.tithi, self.hours
        )
        return _get_dates_in_year(days + self.shift, year)


@dataclasses.dataclass(frozen=True)
class SolarRule:
    """
    A holiday on a day of a month of the Hindu sidereal solar calendar.

    Attributes
    ----------
    place : Place
        The place whose sunrise starts the days.
    sign : int
        The sign of the solar month, from 0 (Mesha) to 11.
    day : int
        The number of days since the first day of the month.
    hours : float
        The time of the day, in hours after sunrise, after which a
        sankranti starts the month on the next day.
    """

    place: Place
    sign: int
    day: int
    hours: float

    def get_dates(self, year: int) -> list[dt.date]:
        """
        Get the dates of the holiday in a year.

        Parameters
        ----------
        year : int
            The Gregorian year, from FIRST_YEAR to LAST_YEAR.

        Returns
        -------
        list[datetime.date]
            The dates (see lunar_calendars.Almanac.find_solar_days).
        """
        days = get_almanac(self.place).find_solar_days(
            self.sign, self.day, self.hours
        )
        return _get_dates_in_year(days, year)


Rule = FixedRule | EasterRule | IslamicRule | LunarRule | SolarRule


def _get_dates_in_year(days: np.ndarray, year: int) -> list[dt.date]:
    """
    Get the days that fall in a year.

    Parameters
    ----------
    days : numpy.ndarray
        The days, as sorted ordinals of datetime.date.
    year : int
        The Gregorian year.

    Returns
    -------
    list[datetime.date]
        The days of the year.
    """
    first, last = np.searchsorted(
        days,
        [dt.date(year, 1, 1).toordinal(), dt.date(year + 1, 1, 1).toordinal()],
    )
    return [dt.date.fromordinal(int(day)) for day in days[first:last]]


def get_match_shares(
    rule: Rule, dates: dict[int, list[dt.date]], years: Iterable[int]
) -> tuple[float, float]:
    """
    Get the share of the years in which a rule gives the dates.

    Parameters
    ----------
    rule : Rule
        The rule of the holiday.
    dates : dict[int, list[datetime.date]]
        The dates of the holiday in each year.
    years : Iterable[int]
        The years to compare.

    Returns
    -------
    tuple[float, float]
        The share of the years in which the rule gives the same dates,
        and in which each date that it gives is within a day of one of
        the dates, and each date within a day of one that it gives.
    """
    exact = near = count = 0
    for year in years:
        expected = set(dates.get(year, []))
        found = set(rule.get_dates(year))
        count += 1
        exact += found == expected
        near += _are_within_a_day(found, expected) and _are_within_a_day(
            expected, found
        )
    return exact / count, near / count


def _are_within_a_day(dates: set[dt.date], others: set[dt.date]) -> bool:
    """
    Tell whether each date is within a day of one of other dates.

    Parameters
    ----------
    dates : set[datetime.date]
        The dates.
    others : set[datetime.date]
        The other dates.

    Returns
    -------
    bool
        Whether each date, or the day before or after it, is one of the
        other dates.
    """
    one_day = dt.timedelta(days=1)
    return all(
        {date - one_day, date, date + one_day} & others for date in dates
    )


def _get_mode[T](values: Iterable[T]) -> T:
    """
    Get the most common value, the first of those as common.

    Parameters
    ----------
    values : Iterable[T]
        The values, at least one.

    Returns
    -------
    T
        The most common value.
    """
    return collections.Counter(values).most_common(1)[0][0]


def _learn_fixed_rule(
    dates: dict[int, list[dt.date]], years: Sequence[int]
) -> FixedRule:
    """
    Learn the days of the Gregorian calendar of a holiday.

    Parameters
    ----------
    dates : dict[int, list[datetime.date]]
        The dates of the holiday in each year.
    years : Sequence[int]
        The years to learn from.

    Returns
    -------
    FixedRule
        The most common days of the holiday in a year.
    """
    return FixedRule(
        _get_mode(
            tuple(sorted((date.month, date.day) for date in dates[year]))
            for year in years
        )
    )


def _learn_easter_rule(
    dates: dict[int, list[dt.date]], years: Sequence[int]
) -> EasterRule:
    """
    Learn the days of a holiday from Easter.

    Parameters
    ----------
    dates : dict[int, list[datetime.date]]
        The dates of the holiday in each year.
    years : Sequence[int]
        The years to learn from.

    Returns
    -------
    EasterRule
        The most common days from the Western or the Orthodox Easter,
        whichever gives the dates in more years.
    """
    rules = [
        EasterRule(
            orthodox,
            _get_mode(
                tuple(
                    sorted(
                        (date - get_easter(year)).days for date in dates[year]
                    )
                )
                for year in years
            ),
        )
        for orthodox, get_easter in (
            (False, get_western_easter),
            (True, get_orthodox_easter),
        )
    ]
    return max(rules, key=lambda rule: get_match_shares(rule, dates, years)[0])


def _learn_islamic_rule(
    dates: dict[int, list[dt.date]], years: Sequence[int]
) -> IslamicRule:
    """
    Learn the days of the tabular Islamic calendar of a holiday.

    Parameters
    ----------
    dates : dict[int, list[datetime.date]]
        The dates of the holiday in each year.
    years : Sequence[int]
        The years to learn from, from the nearest to the years to fill.

    Returns
    -------
    IslamicRule
        The most common days of the holiday in the Islamic years, in
        days after their 1 Muharram.

    Notes
    -----
    A date counts in the Islamic year in which it falls five days
    later, so that a holiday on 1 Muharram that a country observes a
    day before the tabular calendar stays in its year. The first and
    last Islamic years of the years are left out, as they can have only
    some of the days of a holiday.
    """
    offsets: dict[int, list[int]] = collections.defaultdict(list)
    for year in years[:ISLAMIC_RULE_YEARS]:
        for date in dates[year]:
            islamic_year = get_islamic_date(date.toordinal() + 5)[0]
            offsets[islamic_year].append(
                date.toordinal() - get_islamic_ordinal(islamic_year, 1, 1)
            )
    return IslamicRule(
        _get_mode(
            tuple(sorted(offsets[islamic_year]))
            for islamic_year in sorted(offsets)[1:-1]
        )
    )


def _learn_hindu_rules(
    dates: dict[int, list[dt.date]], years: Sequence[int], place: Place
) -> list[LunarRule | SolarRule]:
    """
    Learn the rules of a holiday of the Hindu calendars.

    Parameters
    ----------
    dates : dict[int, list[datetime.date]]
        The dates of the holiday in each year.
    years : Sequence[int]
        The years to learn from.
    place : Place
        The place whose sunrise starts the days.

    Returns
    -------
    list[LunarRule | SolarRule]
        For each time of HINDU_HOURS, the most common day of the solar
        calendar of the dates, and for each shift of a day or none, the
        most common tithi and lunar month (not a leap month) of the
        days before the dates by the shift.
    """
    almanac = get_almanac(place)
    days = np.array(
        [date.toordinal() for year in years for date in dates[year]]
    )
    rules: list[LunarRule | SolarRule] = []
    for hours in HINDU_HOURS:
        signs, numbers = almanac.describe_solar_days(days, hours)
        sign, number = _get_mode(
            zip(signs.tolist(), numbers.tolist(), strict=True)
        )
        rules.append(SolarRule(place, sign, number, hours))
        for shift in (0, -1, 1):
            signs, leaps, tithis = almanac.describe_lunar_days(
                days - shift, hours
            )
            sign, tithi = _get_mode(
                zip(
                    signs[~leaps].tolist(),
                    tithis[~leaps].tolist(),
                    strict=True,
                )
            )
            rules.append(LunarRule(place, sign, tithi, hours, shift))
    return rules


def learn_rule(
    dates: dict[int, list[dt.date]], years: Sequence[int], place: Place
) -> tuple[Rule, float] | None:
    """
    Learn the rule that gives the dates of a holiday.

    Parameters
    ----------
    dates : dict[int, list[datetime.date]]
        The dates of the holiday in each year.
    years : Sequence[int]
        The years to learn from, from the nearest to the years to fill,
        all with dates of the holiday.
    place : Place
        The place whose sunrise starts the days of the Hindu calendars.

    Returns
    -------
    tuple[Rule, float] | None
        The rule and the share of the years in which it gives the
        dates exactly, or None if no rule gives them in MIN_MATCH_SHARE
        of the years.

    Notes
    -----
    The rules are tried from the simplest: the same days of the
    Gregorian calendar, days from Easter, and days of the tabular
    Islamic calendar, which needs to give the dates only within a day,
    learned from the ISLAMIC_RULE_YEARS nearest years. A holiday that
    none of them gives every year can follow the Hindu calendars: the
    rule that gives the dates in the most years is kept, the simplest
    of those as good.
    """
    years = years[:RULE_YEARS]
    if len(years) < MIN_RULE_YEARS:
        return None
    candidates: list[tuple[Rule, float]] = []
    for rule in (
        _learn_fixed_rule(dates, years),
        _learn_easter_rule(dates, years),
    ):
        exact = get_match_shares(rule, dates, years)[0]
        if exact == 1:
            return rule, exact
        candidates.append((rule, exact))
    islamic = _learn_islamic_rule(dates, years)
    exact, near = get_match_shares(islamic, dates, years[:ISLAMIC_RULE_YEARS])
    if near >= MIN_MATCH_SHARE:
        return islamic, exact
    candidates.extend(
        (rule, get_match_shares(rule, dates, years)[0])
        for rule in _learn_hindu_rules(dates, years, place)
    )
    best = max(candidates, key=lambda candidate: candidate[1])
    return best if best[1] >= MIN_MATCH_SHARE else None


def _strip_estimated(calendar: holidays.HolidayBase, name: str) -> str:
    """
    Remove the label of an estimated date from the name of a holiday.

    Parameters
    ----------
    calendar : holidays.HolidayBase
        The calendar of the holiday.
    name : str
        The name, such as "Eid al-Fitr (estimated)".

    Returns
    -------
    str
        The name without the label, such as "Eid al-Fitr", which the
        package adds to the dates of its tables that are not confirmed.
    """
    label = getattr(calendar, "estimated_label", None)
    if label is None:
        return name
    prefix, _, suffix = calendar.tr(label).partition("%s")
    if name.startswith(prefix) and name.endswith(suffix):
        return name[len(prefix) : len(name) - len(suffix)]
    return name


def _get_package_holidays(
    calendar: holidays.HolidayBase, year: int, selected: frozenset[str] | None
) -> dict[dt.date, list[str]]:
    """
    Get the public holidays that the package gives in a year.

    Parameters
    ----------
    calendar : holidays.HolidayBase
        The calendar of the code.
    year : int
        The year.
    selected : frozenset[str] | None
        The selected holidays of the country of the code, if it has
        them.

    Returns
    -------
    dict[datetime.date, list[str]]
        The names of the holidays of each day, without the label of the
        estimated dates, only the selected ones if any.
    """
    with warnings.catch_warnings():
        # The package warns that it has the Hindu holidays of India
        # only for the years of its tables, which this module fills.
        warnings.filterwarnings(
            "ignore", "Requested Holidays are available only", UserWarning
        )
        # The package gives the days of a range of dates, which its type
        # hints leave out.
        days = calendar[dt.date(year, 1, 1) : dt.date(year + 1, 1, 1)]  # type: ignore[index]
    holidays_of_year = {}
    for day in days:
        names = [
            _strip_estimated(calendar, name) for name in calendar.get_list(day)
        ]
        if selected is not None:
            names = [name for name in names if name in selected]
        if names:
            holidays_of_year[day] = names
    return holidays_of_year


def _get_years_to_fill(
    years: Sequence[int], calendar: holidays.HolidayBase
) -> list[tuple[list[int], list[int], bool]]:
    """
    Get the years in which a holiday lacks dates.

    Parameters
    ----------
    years : Sequence[int]
        The sorted years, from FIRST_YEAR to LAST_YEAR, in which the
        package gives the holiday.
    calendar : holidays.HolidayBase
        The calendar of the code.

    Returns
    -------
    list[tuple[list[int], list[int], bool]]
        For the years before its first year and those after its last,
        if the package lacks its dates there: the years to fill, the
        years of the holiday from the nearest to them, and whether only
        a rule of the Hindu calendars can fill them.

    Notes
    -----
    The package lacks the dates of a holiday after its last year if
    that is the last year of the calendar, or DATED_UNTIL or later. It
    lacks them before its first year if that is the first year of the
    calendar, or of the tables of the Hindu holidays if it also lacks
    them after its last year.
    """
    first, last = years[0], years[-1]
    ends_undated = min(calendar.end_year, DATED_UNTIL) - 1 <= last < LAST_YEAR
    sides = []
    if FIRST_YEAR < first <= calendar.start_year or (
        first == HINDU_TABLES_START > calendar.start_year and ends_undated
    ):
        sides.append(
            (
                list(range(FIRST_YEAR, first)),
                list(years),
                first > calendar.start_year,
            )
        )
    if ends_undated:
        sides.append(
            (list(range(last + 1, LAST_YEAR + 1)), list(years[::-1]), False)
        )
    return sides


def _get_same_weekday_years(
    year: int, calendar: holidays.HolidayBase, month: int
) -> list[int]:
    """
    Get the nearest years of a calendar with the same weekdays.

    Parameters
    ----------
    year : int
        The year outside the calendar.
    calendar : holidays.HolidayBase
        The calendar of the code.
    month : int
        1 for the weekdays of January and February, 3 for those of March
        to December.

    Returns
    -------
    list[int]
        The SAME_WEEKDAY_YEARS years of the calendar nearest to the year
        whose first day of the month is on the same weekday.
    """
    weekday = dt.date(year, month, 1).weekday()
    candidates = [
        candidate
        for candidate in range(
            max(calendar.start_year, year - 100),
            min(calendar.end_year, year + 100) + 1,
        )
        if dt.date(candidate, month, 1).weekday() == weekday
    ]
    return sorted(candidates, key=lambda candidate: abs(candidate - year))[
        :SAME_WEEKDAY_YEARS
    ]


def _count_holiday_days(
    years: list[int],
    calendar: holidays.HolidayBase,
    selected: frozenset[str] | None,
    months: range,
) -> collections.Counter[tuple[str, tuple[dt.date, ...]]]:
    """
    Count the years in which each holiday has the same days.

    Parameters
    ----------
    years : list[int]
        The years of the calendar, the nearest first.
    calendar : holidays.HolidayBase
        The calendar of the code.
    selected : frozenset[str] | None
        The selected holidays of the country of the code, if it has
        them.
    months : range
        The months whose days are counted.

    Returns
    -------
    collections.Counter[tuple[str, tuple[datetime.date, ...]]]
        The number of years of each holiday and its days in the months,
        in the year 2000, for the holidays of the first year only.
    """
    counts: collections.Counter[tuple[str, tuple[dt.date, ...]]] = (
        collections.Counter()
    )
    nearest: set[str] = set()
    for index, other_year in enumerate(years):
        days: dict[str, list[dt.date]] = collections.defaultdict(list)
        for day, names in _get_package_holidays(
            calendar, other_year, selected
        ).items():
            if day.month in months:
                for name in names:
                    days[name].append(dt.date(2000, day.month, day.day))
        if index == 0:
            nearest = set(days)
        counts.update(
            (name, tuple(sorted(name_days)))
            for name, name_days in days.items()
            if name in nearest
        )
    return counts


def _get_repeated_holidays(
    year: int,
    calendar: holidays.HolidayBase,
    selected: frozenset[str] | None,
    derived: frozenset[str] = frozenset(),
) -> tuple[dict[dt.date, list[str]], set[str]]:
    """
    Get the holidays of a year outside a calendar from years with it.

    Parameters
    ----------
    year : int
        The year outside the calendar.
    calendar : holidays.HolidayBase
        The calendar of the code.
    selected : frozenset[str] | None
        The selected holidays of the country of the code, if it has
        them.
    derived : frozenset[str], optional
        The holidays of the country in DERIVED_HOLIDAYS, left out.

    Returns
    -------
    tuple[dict[datetime.date, list[str]], set[str]]
        The holidays on the same months and days in at least two of the
        nearest years of the calendar with the same weekdays, and in the
        nearest one: those of the same weekdays of January and February
        for these months, and those of March for the others; and the
        holidays in at least two of these years and in the nearest one,
        on any days.

    Notes
    -----
    This keeps the holidays on fixed dates and on a weekday of a month,
    such as the third Monday of January, with their days off when they
    fall on a weekend, and leaves out those of the lunar calendars,
    whose days differ. A holiday must also be in the nearest of these
    years, so that one introduced or abolished between them, such as
    the Constitution Day of Nepal since 2015, does not reach the years
    before or after it.
    """
    repeated: dict[dt.date, list[str]] = {}
    seen: set[str] = set()
    for months in (range(1, 3), range(3, 13)):
        counts = _count_holiday_days(
            _get_same_weekday_years(year, calendar, months[0]),
            calendar,
            selected,
            months,
        )
        names_seen = collections.Counter(
            name for name, _ in counts.elements() if name not in derived
        )
        seen |= {name for name, count in names_seen.items() if count >= 2}
        for (name, name_days), count in counts.items():
            if count < 2 or name not in names_seen:
                continue
            for day in name_days:
                if (day.month, day.day) != (2, 29) or isleap(year):
                    repeated.setdefault(day.replace(year=year), []).append(
                        name
                    )
    return repeated, seen


@dataclasses.dataclass(frozen=True)
class Completion:
    """
    The public holidays of a code that the package lacks.

    Attributes
    ----------
    added : dict[int, dict[datetime.date, list[str]]]
        The names of the holidays added to each day, by year.
    rules : dict[str, Rule]
        The rules of the holidays that the package lacks in some years.
    missing : dict[str, list[int]]
        The years, from FIRST_YEAR to LAST_YEAR, in which a holiday that
        the package gives in the others has no date.
    """

    added: dict[int, dict[dt.date, list[str]]]
    rules: dict[str, Rule]
    missing: dict[str, list[int]]


def _get_package_dates(
    calendar: holidays.HolidayBase, selected: frozenset[str] | None
) -> dict[str, dict[int, list[dt.date]]]:
    """
    Get the dates of each public holiday that the package gives.

    Parameters
    ----------
    calendar : holidays.HolidayBase
        The calendar of the code.
    selected : frozenset[str] | None
        The selected holidays of the country of the code, if it has
        them.

    Returns
    -------
    dict[str, dict[int, list[datetime.date]]]
        The dates of each holiday in each year of the calendar from
        FIRST_YEAR to LAST_YEAR.
    """
    dates: dict[str, dict[int, list[dt.date]]] = collections.defaultdict(
        lambda: collections.defaultdict(list)
    )
    for year in range(
        max(calendar.start_year, FIRST_YEAR),
        min(calendar.end_year, LAST_YEAR) + 1,
    ):
        for day, names in _get_package_holidays(
            calendar, year, selected
        ).items():
            for name in names:
                dates[name][year].append(day)
    return dates


def _add_holidays_of_rules(
    calendar: holidays.HolidayBase,
    selected: frozenset[str] | None,
    place: Place,
    completion: Completion,
) -> set[str]:
    """
    Add the holidays that the package lacks in some years by rules.

    Parameters
    ----------
    calendar : holidays.HolidayBase
        The calendar of the code.
    selected : frozenset[str] | None
        The selected holidays of the country of the code, if it has
        them.
    place : Place
        The place whose sunrise starts the days of the Hindu calendars.
    completion : Completion
        The completion to which to add the holidays, their rules, and
        the years of the calendar of the holidays without a rule.

    Returns
    -------
    set[str]
        The holidays that the package gives in at least MIN_RULE_YEARS
        years and MIN_REGULAR_SHARE of the years from their first to
        their last, which can have a rule.

    Notes
    -----
    A holiday has a rule if it can have one and the package lacks its
    dates in other years (see _get_years_to_fill). Its rule (see
    learn_rule) gives its dates in these years, except a rule of fixed
    dates outside the calendar, whose holidays come from the years with
    the same weekdays (see _get_repeated_holidays).
    """
    regular = set()
    for name, dates in _get_package_dates(calendar, selected).items():
        years = sorted(dates)
        if len(years) < max(
            MIN_RULE_YEARS, MIN_REGULAR_SHARE * (years[-1] - years[0] + 1)
        ):
            continue
        regular.add(name)
        for years_to_fill, nearest_years, hindu_only in _get_years_to_fill(
            years, calendar
        ):
            learned = learn_rule(dates, nearest_years, place)
            if learned is None or (
                hindu_only
                and not isinstance(learned[0], LunarRule | SolarRule)
            ):
                missing = [
                    year
                    for year in years_to_fill
                    if calendar.start_year <= year <= calendar.end_year
                ]
                if missing and not hindu_only:
                    completion.missing.setdefault(name, []).extend(missing)
                continue
            rule = completion.rules[name] = learned[0]
            for year in years_to_fill:
                if isinstance(rule, FixedRule) and not (
                    calendar.start_year <= year <= calendar.end_year
                ):
                    continue
                for day in rule.get_dates(year):
                    completion.added.setdefault(year, {}).setdefault(
                        day, []
                    ).append(name)
    return regular


def _get_days_between_holidays(
    days: dict[dt.date, list[str]],
) -> list[dt.date]:
    """
    Get the days that are not holidays, between two holidays.

    Parameters
    ----------
    days : dict[datetime.date, list[str]]
        The holidays of a year, by day.

    Returns
    -------
    list[datetime.date]
        The days whose day before and day after are holidays, and that
        are neither holidays nor Sundays.
    """
    one_day = dt.timedelta(days=1)
    return sorted(
        day + one_day
        for day in days
        if day + one_day not in days
        and day + 2 * one_day in days
        and (day + one_day).weekday() != 6
    )


def _complete_year_outside(
    year: int,
    calendar: holidays.HolidayBase,
    names: tuple[frozenset[str] | None, frozenset[str]],
    learned: tuple[set[str], set[str]],
    completion: Completion,
) -> None:
    """
    Add the holidays of a year outside a calendar to a completion.

    Parameters
    ----------
    year : int
        The year outside the calendar.
    calendar : holidays.HolidayBase
        The calendar of the code.
    names : tuple[frozenset[str] | None, frozenset[str]]
        The selected holidays of the country, if it has them, and its
        holidays in DERIVED_HOLIDAYS.
    learned : tuple[set[str], set[str]]
        The holidays that can have a rule, and those with a rule other
        than fixed dates.
    completion : Completion
        The completion, whose added holidays and missing ones get those
        of the year.
    """
    selected, derived = names
    regular, lunar = learned
    repeated, seen = _get_repeated_holidays(year, calendar, selected, derived)
    added = completion.added.setdefault(year, {})
    for day, day_names in repeated.items():
        for name in set(day_names) - lunar:
            added.setdefault(day, []).append(name)
    present = {name for day_names in added.values() for name in day_names}
    for name in sorted((seen & regular) - present):
        if name not in completion.rules:
            completion.missing.setdefault(name, []).append(year)
            continue
        for day in completion.rules[name].get_dates(year):
            added.setdefault(day, []).append(name)
    for name in sorted(derived):
        for day in _get_days_between_holidays(added):
            added.setdefault(day, []).append(name)


@functools.cache
def _complete(code: str) -> Completion:
    """
    Get the public holidays of a calendar that the package lacks.

    Parameters
    ----------
    code : str
        The code of a country, or of a subdivision with its own
        calendar.

    Returns
    -------
    Completion
        The added holidays, their rules and those still missing.

    Notes
    -----
    The holidays that the package lacks in some years of its calendar
    come from their rules (see _add_holidays_of_rules). Those of the
    years outside the calendar come from the years with the same
    weekdays (see _get_repeated_holidays), and from their rules for
    those of other calendars than the Gregorian one, and for those in
    at least two of these years but on different days. A holiday that
    can have a rule is missing in a year outside the calendar if it is
    in at least two of these years, but on different days, and has no
    rule.
    """
    completion = Completion({}, {}, {})
    calendar = get_holiday_calendar(code)
    if calendar is None:
        return completion
    country = code.partition("_")[0]
    selected = SELECTED_HOLIDAYS.get(country)
    derived = DERIVED_HOLIDAYS.get(country, frozenset())
    regular = _add_holidays_of_rules(
        calendar,
        selected,
        HINDU_PLACES.get(country, DEFAULT_HINDU_PLACE),
        completion,
    )
    lunar_rules = {
        name: rule
        for name, rule in completion.rules.items()
        if not isinstance(rule, FixedRule)
    }
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        if not calendar.start_year <= year <= calendar.end_year:
            _complete_year_outside(
                year,
                calendar,
                (selected, derived),
                (regular, set(lunar_rules)),
                completion,
            )
    for name, years in completion.missing.items():
        completion.missing[name] = sorted(set(years))
    return completion


def _get_completion(code: str) -> Completion:
    """
    Get the public holidays of a code that the package lacks.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    Completion
        Those of its country, or of the subdivision if it has its own
        calendar (see get_holiday_calendar).
    """
    calendar = get_holiday_calendar(code)
    if calendar is None or calendar.subdiv is None:
        return _complete(code.partition("_")[0])
    return _complete(code)


@functools.cache
def get_holidays(code: str, year: int) -> dict[dt.date, list[str]]:
    """
    Get the public holidays of a code in a year.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    year : int
        The year.

    Returns
    -------
    dict[datetime.date, list[str]]
        The names of the holidays of each day, only the selected ones
        for a country with selected holidays: those of the package (see
        get_holiday_calendar), and in the years from FIRST_YEAR to
        LAST_YEAR, those that it lacks (see _complete).
    """
    calendar = get_holiday_calendar(code)
    selected = SELECTED_HOLIDAYS.get(code.partition("_")[0])
    holidays_of_year = (
        {}
        if calendar is None
        else _get_package_holidays(calendar, year, selected)
    )
    for day, names in _get_completion(code).added.get(year, {}).items():
        holidays_of_year.setdefault(day, []).extend(names)
    return dict(sorted(holidays_of_year.items()))


def _format_years(years: Iterable[int]) -> str:
    """
    Write years as ranges.

    Parameters
    ----------
    years : Iterable[int]
        The years.

    Returns
    -------
    str
        The sorted years, with the consecutive ones as ranges, such as
        "2000, 2036-2040".
    """
    ranges: list[list[int]] = []
    for year in sorted(years):
        if ranges and ranges[-1][1] == year - 1:
            ranges[-1][1] = year
        else:
            ranges.append([year, year])
    return ", ".join(
        str(first) if first == last else f"{first}-{last}"
        for first, last in ranges
    )


def _warn_of_missing_holidays(code: str, years: set[int]) -> None:
    """
    Log the holidays of a code that still have no dates in some years.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    years : set[int]
        The years of the hours.
    """
    missing = {
        name: sorted(years & set(missing_years))
        for name, missing_years in sorted(
            _get_completion(code).missing.items()
        )
        if years & set(missing_years)
    }
    if missing:
        logging.warning(
            f"The public holidays of {code} have no date in some years, "
            "since neither the holidays package nor a rule gives one: "
            + "; ".join(
                f"{name} in {_format_years(missing_years)}"
                for name, missing_years in missing.items()
            )
            + "."
        )


def get_holiday_indicator(times: pd.Series, code: str) -> np.ndarray:
    """
    Tell which hours are on a public holiday of a code.

    Parameters
    ----------
    times : pandas.Series
        The ends of the hours, in UTC without time zone.
    code : str
        The code of the country or subdivision.

    Returns
    -------
    numpy.ndarray
        1 for the hours that start on a public holiday in local time
        (see get_holidays), only a selected one for a country with
        selected holidays, 0 for the others.

    Notes
    -----
    A holiday that still has no date in a year of the hours is
    reported in the log.
    """
    if get_holiday_calendar(code) is None:
        return np.zeros(len(times), dtype=int)
    days = _get_local_days(times, code)
    unique_days = pd.unique(days)
    holiday_days = {
        day for day in unique_days if day in get_holidays(code, day.year)
    }
    _warn_of_missing_holidays(code, {day.year for day in unique_days})
    return np.fromiter(
        (day in holiday_days for day in days), dtype=int, count=len(days)
    )


def _is_weekend(
    day: dt.date,
    periods: tuple[tuple[dt.date, frozenset[int]], ...] | None,
    calendar: holidays.HolidayBase | None,
) -> bool:
    """
    Tell whether a day is a weekend day.

    Parameters
    ----------
    day : datetime.date
        The local day.
    periods : tuple[tuple[datetime.date, frozenset[int]], ...] | None
        The periods of the weekend of the country in WEEKEND_PERIODS,
        if it has them.
    calendar : holidays.HolidayBase | None
        The calendar of the code, used without periods, or None if the
        package does not know the country.

    Returns
    -------
    bool
        Whether the day is in the weekend of the last period that starts
        on or before it, or else of the calendar, or else in
        DEFAULT_WEEKEND.
    """
    if periods:
        weekend = [days for start, days in periods if start <= day][-1]
        return day.weekday() in weekend
    if calendar is None:
        return day.weekday() in DEFAULT_WEEKEND
    return bool(calendar.is_weekend(day))


def get_weekend_indicator(times: pd.Series, code: str) -> np.ndarray:
    """
    Tell which hours are on a weekend day of a code.

    Parameters
    ----------
    times : pandas.Series
        The ends of the hours, in UTC without time zone.
    code : str
        The code of the country or subdivision.

    Returns
    -------
    numpy.ndarray
        1 for the hours that start on a weekend day in local time, 0 for
        the others.

    Notes
    -----
    The weekend days are those of the calendar of the code (see
    get_holiday_calendar), on the date of each day, since some
    countries changed them, such as the United Arab Emirates from
    Friday and Saturday to Saturday and Sunday in 2022. A subdivision
    with its own calendar has its own weekend, such as the states of
    Malaysia whose weekend is Friday and Saturday. The countries of
    WEEKEND_PERIODS, whose weekend the package gets wrong, have the
    weekend of their periods instead, and a country that the package
    does not know has DEFAULT_WEEKEND.
    """
    periods = WEEKEND_PERIODS.get(code.partition("_")[0])
    calendar = None if periods else get_holiday_calendar(code)
    days = _get_local_days(times, code)
    weekend_days: set[dt.date] = {
        day for day in pd.unique(days) if _is_weekend(day, periods, calendar)
    }
    return np.fromiter(
        (day in weekend_days for day in days), dtype=int, count=len(days)
    )
