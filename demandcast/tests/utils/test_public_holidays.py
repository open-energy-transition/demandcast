"""
License: AGPL-3.0.

Description:

    Tests of the public holidays of the countries and subdivisions.
"""

import datetime as dt

import pandas as pd
import pytest

import utils.public_holidays


def test_holiday_indicator_in_local_time():
    """
    Test that an hour is on a holiday by its start in local time.

    In Paris (UTC+1 in winter), the hour that ends at 23:00 UTC on 24
    December starts at 23:00 local time, before Christmas; the next one
    starts at midnight, on Christmas.
    """
    times = pd.Series(
        pd.to_datetime(
            ["2025-12-24 23:00", "2025-12-25 00:00", "2025-12-26 12:00"]
        )
    )

    assert utils.public_holidays.get_holiday_indicator(
        times, "FRA"
    ).tolist() == [0, 1, 0]


def test_holidays_of_subdivisions():
    """
    Test that only official subdivisions have their own holidays.

    Ontario and New South Wales are the provinces and states of the
    same codes, while New England (USA_NE) has the code of Nebraska, and
    only has the holidays of the United States. Punjab (IND_PB) is a
    state of India, which has only selected national holidays.
    """
    subdivisions = {
        code: getattr(
            utils.public_holidays.get_holiday_calendar(code), "subdiv", "none"
        )
        for code in ("CAN_ON", "AUS_NSW", "USA_NE", "IND_PB")
    }

    assert subdivisions == {
        "CAN_ON": "ON",
        "AUS_NSW": "NSW",
        "USA_NE": None,
        "IND_PB": None,
    }


def test_selected_holidays_of_india():
    """
    Test that India and its states have only the selected holidays.

    In 2024, Republic Day (26 January) and Diwali (31 October) are
    holidays, but not Christmas, of the central list, nor the birthday
    of Guru Gobind Singh (17 January), of Punjab.
    """
    times = pd.Series(
        pd.to_datetime(
            [
                "2024-01-26 12:00",
                "2024-10-31 12:00",
                "2024-12-25 12:00",
                "2024-01-17 12:00",
            ]
        )
    )

    for code in ("IND", "IND_PB"):
        assert utils.public_holidays.get_holiday_indicator(
            times, code
        ).tolist() == [1, 1, 0, 0]


def test_names_of_holidays_in_any_language_of_the_system(monkeypatch):
    """
    Test that the holidays have the same names in any system.

    Without a language, the package names the holidays of India in the
    language of the system: "Diwali" in American English, and "Diwali
    (Deepavali)" in Indian English, which the selection would miss.
    """
    utils.public_holidays.get_holiday_calendar.cache_clear()
    monkeypatch.setenv("LANG", "C.UTF-8")
    monkeypatch.setenv("LC_ALL", "C.UTF-8")

    calendar = utils.public_holidays.get_holiday_calendar("IND")
    utils.public_holidays.get_holiday_calendar.cache_clear()

    assert calendar is not None
    assert calendar.get_list(dt.date(2024, 10, 31)) == ["Diwali"]


def test_country_without_holidays(caplog):
    """Test that a country that the package does not know has none."""
    times = pd.Series(pd.to_datetime(["2025-12-25 12:00"]))

    with caplog.at_level("WARNING"):
        indicator = utils.public_holidays.get_holiday_indicator(times, "XXX")

    assert indicator.tolist() == [0]
    assert utils.public_holidays.get_holidays("XXX", 2025) == {}
    assert "public holidays of XXX are not known" in caplog.text


def _get_named_days(code: str, year: int) -> dict[str, list[str]]:
    """
    Get the days of the holidays of a code in a year, by name.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    year : int
        The year.

    Returns
    -------
    dict[str, list[str]]
        The days of each holiday, in ISO format.
    """
    named: dict[str, list[str]] = {}
    for day, names in utils.public_holidays.get_holidays(code, year).items():
        for name in names:
            named.setdefault(name, []).append(day.isoformat())
    return named


def _is_near(day: str, expected: str, days: int) -> bool:
    """
    Tell whether a day is within some days of another.

    Parameters
    ----------
    day : str
        The day, in ISO format.
    expected : str
        The other day, in ISO format.
    days : int
        The largest difference, in days.

    Returns
    -------
    bool
        Whether the days are at most that far apart.
    """
    difference = dt.date.fromisoformat(day) - dt.date.fromisoformat(expected)
    return abs(difference.days) <= days


@pytest.mark.parametrize(
    ("year", "holi", "dussehra", "diwali"),
    [(2000, "2000-03-20", "2000-10-07", "2000-10-26")],
)
def test_hindu_holidays_of_india_before_the_tables(
    year, holi, dussehra, diwali
):
    """
    Test the Hindu holidays of India before the tables of the package.

    The package has the dates of Holi, Dussehra and Diwali from 2001:
    those of 2000 come from their rules, within a day of those of the
    Hindu almanacs (panchangs).
    """
    named = _get_named_days("IND", year)

    assert _is_near(named["Holi"][0], holi, 1)
    assert _is_near(named["Dussehra"][0], dussehra, 1)
    assert _is_near(named["Diwali"][0], diwali, 1)


def test_hindu_holidays_of_india_after_the_tables():
    """
    Test the Hindu holidays of India after the tables of the package.

    In 2040, the full moon of Phalguna ends at 15:12 UTC on 28 March, so
    Holi, the day after its evening, is on 29 March; the tenth tithi of
    Ashvina covers the afternoon of 15 October (Dussehra); and its new
    moon, the partial solar eclipse of 4 November, at 19:00 UTC, gives
    its evening to the new moon tithi (Diwali).
    """
    named = _get_named_days("IND_MH", 2040)

    assert _is_near(named["Holi"][0], "2040-03-29", 1)
    assert _is_near(named["Dussehra"][0], "2040-10-15", 1)
    assert _is_near(named["Diwali"][0], "2040-11-04", 1)
    assert set(named) == utils.public_holidays.SELECTED_HOLIDAYS["IND"]


def test_dashain_of_nepal_after_the_tables():
    """
    Test the holidays of Dashain in Nepal after the tables.

    Bijaya Dashami is on the tenth tithi of Ashvina, 15 October 2040,
    after Ghatasthapana, its first tithi, and before the Ekadashi.
    """
    named = _get_named_days("NPL", 2040)

    assert _is_near(named["Bijaya Dashami"][0], "2040-10-15", 1)
    assert named["Ghatasthapana"][0] < named["Bijaya Dashami"][0]
    assert named["Bijaya Dashami"][0] < named["Ekadashi (Dashain)"][0]


def test_islamic_holidays_after_the_tables():
    """
    Test the Islamic holidays of Saudi Arabia after the tables.

    In the tabular Islamic calendar, 1 Shawwal 1503 (Eid al-Fitr) is on
    19 July 2080 and 10 Dhu al-Hijjah (Eid al-Adha) on 25 September.
    The package gives four days of Eid al-Fitr, and the Day of Arafah
    the day before Eid al-Adha.
    """
    named = _get_named_days("SAU", 2080)
    eid_al_fitr = named["Eid al-Fitr Holiday"]
    eid_al_adha = named["Eid al-Adha Holiday"]

    assert len(eid_al_fitr) == 4
    assert _is_near(eid_al_fitr[0], "2080-07-19", 2)
    assert _is_near(eid_al_adha[0], "2080-09-25", 2)
    assert _is_near(named["Day of Arafah"][0], "2080-09-24", 2)


def test_holidays_after_the_last_year_of_a_calendar():
    """
    Test the holidays of Japan in 2100, after its calendar.

    The years with the same weekdays give its holidays on fixed dates,
    such as Culture Day on 3 November, and on a weekday of a month, such
    as Coming of Age Day on the second Monday of January.
    """
    named = _get_named_days("JPN", 2100)

    assert named["New Year's Day"] == ["2100-01-01"]
    assert named["Coming of Age Day"] == ["2100-01-11"]
    assert named["Foundation Day"] == ["2100-02-11"]
    assert named["Marine Day"] == ["2100-07-19"]
    assert named["Culture Day"] == ["2100-11-03"]
    # Respect for the Aged Day (20 September) and the equinox (23
    # September) are not two days apart, so no day between them.
    assert "National Holiday" not in named


def test_days_between_holidays():
    """
    Test the days that become holidays between two holidays in Japan.

    The rule gives the days that the package gives in 2000 to 2099:
    4 May until 2006 (except on Sunday, as in 2003) and the days
    between Respect for the Aged Day and the equinox, as in 2009.
    """
    calendar = utils.public_holidays.get_holiday_calendar("JPN")
    assert calendar is not None
    for year in range(2000, 2100):
        package = utils.public_holidays._get_package_holidays(
            calendar, year, None
        )
        others = {
            day: names
            for day, names in package.items()
            if "National Holiday" not in names
        }

        assert utils.public_holidays._get_days_between_holidays(others) == [
            day
            for day, names in package.items()
            if "National Holiday" in names
        ]


def test_days_between_holidays_outside_a_calendar(monkeypatch):
    """
    Test that a year outside a calendar gets its days between holidays.

    With holidays on Monday 20 and Wednesday 22 September 2100, Tuesday
    21 September is a National Holiday of Japan.
    """
    monkeypatch.setattr(
        utils.public_holidays,
        "_get_repeated_holidays",
        lambda *_args: (
            {
                dt.date(2100, 9, 20): ["Respect for the Aged Day"],
                dt.date(2100, 9, 22): ["Autumnal Equinox Day"],
            },
            set(),
        ),
    )
    completion = utils.public_holidays.Completion({}, {}, {})
    calendar = utils.public_holidays.get_holiday_calendar("JPN")
    assert calendar is not None

    utils.public_holidays._complete_year_outside(
        2100,
        calendar,
        (None, frozenset({"National Holiday"})),
        (set(), set()),
        completion,
    )

    assert completion.added[2100][dt.date(2100, 9, 21)] == ["National Holiday"]


def test_holidays_introduced_later_stay_out_of_earlier_years():
    """
    Test that Nepal has no Constitution Day before its calendar (2010).

    The day was introduced in 2015, so the nearest year with the same
    weekdays does not have it.
    """
    assert "Constitution Day" not in _get_named_days("NPL", 2005)


def test_holidays_before_the_first_year_of_a_calendar():
    """
    Test the holidays of Spain in 2000, before its calendar (2008).

    The years with the same weekdays give the holidays on fixed dates,
    and Easter gives Good Friday.
    """
    named = _get_named_days("ESP", 2000)

    assert named["New Year's Day"] == ["2000-01-01"]
    assert named["National Day"] == ["2000-10-12"]
    assert named["Christmas Day"] == ["2000-12-25"]
    assert named["Good Friday"] == ["2000-04-21"]


def test_holidays_of_the_lunar_calendars_outside_a_calendar():
    """
    Test the holidays of Sri Lanka after its calendar (2026).

    The full moon of Vaishakha (Vesak) is at 11:00 UTC on 20 May 2027,
    after sunrise in Colombo, and the Sinhala and Tamil New Year is on
    14 April.
    """
    named = _get_named_days("LKA", 2027)

    assert _is_near(named["Vesak Full Moon Poya Day"][0], "2027-05-20", 1)
    assert named["Sinhala and Tamil New Year"] == ["2027-04-14"]
    assert named["Christmas Day"] == ["2027-12-25"]


# The package warns that it has the holidays of India only for some
# years, which the test reads from its calendar.
@pytest.mark.filterwarnings("ignore:Requested Holidays are available only")
@pytest.mark.parametrize(
    ("code", "years"),
    [
        ("IND", range(2001, 2036)),
        ("NPL", range(2010, 2033)),
        ("SAU", range(2056, 2077)),
        ("FRA", range(2000, 2101, 10)),
        ("CAN_ON", range(2000, 2101, 25)),
    ],
)
def test_holidays_of_the_package_are_unchanged(code, years):
    """
    Test that the years in which the package has dates are unchanged.

    The holidays are those of the package, only the selected ones for
    India, in the years in which it has all of them: Nepal has some
    holidays until 2032, and others until 2035.
    """
    calendar = utils.public_holidays.get_holiday_calendar(code)
    selected = utils.public_holidays.SELECTED_HOLIDAYS.get(code)
    assert calendar is not None
    for year in years:
        calendar.get(dt.date(year, 1, 1))

    for year in years:
        package = {
            day
            for day in calendar
            if day.year == year
            and (selected is None or selected & set(calendar.get_list(day)))
        }
        assert set(utils.public_holidays.get_holidays(code, year)) == package


def test_holidays_without_dates_are_logged(caplog):
    """
    Test that the holidays that still have no dates are logged.

    No rule gives Ganesh Chaturthi of Mauritius, which the package has
    until 2035, in at least 80% of the years exactly, and the Lunar New
    Year of Mongolia has other days in the years with the same weekdays
    as 2001, before its calendar (2004).
    """
    times = pd.Series(pd.to_datetime(["2036-06-01 12:00", "2037-06-01 12:00"]))

    with caplog.at_level("WARNING"):
        utils.public_holidays.get_holiday_indicator(times, "MUS")
        utils.public_holidays.get_holiday_indicator(
            pd.Series(pd.to_datetime(["2001-06-01 12:00"])), "MNG"
        )

    assert (
        "The public holidays of MUS have no date in some years, since "
        "neither the holidays package nor a rule gives one: Ganesh "
        "Chaturthi in 2036-2037."
    ) in caplog.messages
    assert any(
        "MNG" in message and "Lunar New Year in 2001" in message
        for message in caplog.messages
    )


def test_rules_need_enough_years():
    """Test that no rule is learned from fewer than MIN_RULE_YEARS."""
    dates = {2020: [dt.date(2020, 1, 1)]}

    assert (
        utils.public_holidays.learn_rule(
            dates, [2020], utils.public_holidays.DEFAULT_HINDU_PLACE
        )
        is None
    )


def test_fixed_rule_without_29_february():
    """Test that a holiday on 29 February is not in common years."""
    rule = utils.public_holidays.FixedRule(((2, 29),))

    assert rule.get_dates(2024) == [dt.date(2024, 2, 29)]
    assert rule.get_dates(2025) == []


def test_weekend_of_the_country_in_local_time():
    """
    Test that the weekend days are those of the country, in local time.

    Saudi Arabia (UTC+3) moved its weekend from Thursday and Friday to
    Friday and Saturday in 2013, and the United Arab Emirates from
    Friday and Saturday to Saturday and Sunday in 2022. The hour that
    ends at 21:00 UTC on Wednesday 6 June 2012 starts at 23:00 in
    Riyadh, on Wednesday; the next one starts on Thursday.
    """
    # The Thursday to Sunday of a week of June of each year.
    first_days = {2012: 7, 2021: 10, 2023: 8, 2024: 6}
    times = {
        year: pd.Series(
            pd.date_range(f"{year}-06-{first_day} 12:00", periods=4, freq="D")
        )
        for year, first_day in first_days.items()
    }
    weekend = utils.public_holidays.get_weekend_indicator

    assert weekend(times[2012], "SAU").tolist() == [1, 1, 0, 0]
    assert weekend(times[2024], "SAU").tolist() == [0, 1, 1, 0]
    assert weekend(times[2021], "ARE").tolist() == [0, 1, 1, 0]
    assert weekend(times[2023], "ARE").tolist() == [0, 0, 1, 1]
    assert weekend(times[2024], "FRA").tolist() == [0, 0, 1, 1]
    assert weekend(
        pd.Series(pd.to_datetime(["2012-06-06 21:00", "2012-06-06 22:00"])),
        "SAU",
    ).tolist() == [0, 1]


@pytest.mark.parametrize(
    ("code", "thursday", "weekend"),
    [
        ("NPL", "2021-06-10", [0, 0, 1, 0]),
        ("NPL", "2022-06-02", [0, 0, 1, 1]),
        ("NPL", "2022-06-16", [0, 0, 1, 0]),
        ("NPL", "2026-06-11", [0, 0, 1, 1]),
        ("DZA_RIN", "2009-08-06", [1, 1, 0, 0]),
        ("DZA_RIN", "2009-08-20", [0, 1, 1, 0]),
        ("BHR", "2005-06-09", [1, 1, 0, 0]),
        ("BHR", "2007-06-07", [0, 1, 1, 0]),
        ("ARE", "2005-06-09", [1, 1, 0, 0]),
        ("LBY", "2005-06-09", [0, 1, 0, 0]),
        ("LBY", "2007-06-07", [0, 1, 1, 0]),
        ("SOM", "2024-06-06", [0, 1, 0, 0]),
    ],
)
def test_weekend_periods(code, thursday, weekend):
    """
    Test the weekends that replace those of the package.

    The days are a Thursday to Sunday at noon in UTC, which is the same
    local day in each country. A subdivision has the periods of its
    country.
    """
    times = pd.Series(pd.date_range(f"{thursday} 12:00", periods=4, freq="D"))

    assert (
        utils.public_holidays.get_weekend_indicator(times, code).tolist()
        == weekend
    )


def test_weekend_of_a_country_without_holidays(monkeypatch):
    """
    Test that a country that the package does not know has a weekend.

    Its weekend is Saturday and Sunday: 7 to 10 June 2024 are Friday to
    Monday.
    """
    monkeypatch.setattr(
        utils.public_holidays, "get_holiday_calendar", lambda _code: None
    )
    times = pd.Series(
        pd.to_datetime([f"2024-06-{day} 12:00" for day in range(7, 11)])
    )

    assert utils.public_holidays.get_weekend_indicator(
        times, "SAU"
    ).tolist() == [0, 1, 1, 0]
