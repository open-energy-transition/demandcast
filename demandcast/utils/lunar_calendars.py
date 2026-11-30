"""
License: AGPL-3.0.

Description:

    This module gives the dates of three calendars whose years do not
    follow the Gregorian one, for the public holidays: Easter, the
    tabular Islamic calendar, and the Hindu lunisolar and sidereal
    solar calendars.

    Easter Sunday is that of the Western churches (Gregorian computus)
    or of the Orthodox ones (Julian computus). The tabular Islamic
    calendar has months of 30 and 29 days in turn, and 11 leap years
    in each cycle of 30 years; it is within one or two days of the
    calendars that the countries observe, which follow the sighting or
    the computed visibility of the crescent.

    The Hindu calendar comes from the positions of the Sun and the Moon
    of Meeus, "Astronomical Algorithms" (2nd edition, 1998): the
    apparent longitude of the Sun of chapter 25 (within 0.01 degrees),
    the longitude of the Moon of chapter 47 with its terms of 0.00029
    degrees or more (within about 0.01 degrees), and the times of
    sunrise at a place. Its lunar months go from new moon to new moon
    (amanta), and are named by the sign of the sidereal zodiac, with
    the Lahiri ayanamsa, that the Sun enters during them; a month in
    which the Sun enters no sign is a leap (adhika) month. Its days are
    the tithis, the 30 parts of a lunar month in which the Moon gains
    12 degrees on the Sun. Its solar months start when the Sun enters a
    sign (sankranti).
"""

import dataclasses
import datetime as dt
import functools
from collections.abc import Callable

import numpy as np

# The ordinal (datetime.date.toordinal) of 1 Muharram of the year 1 of
# the Islamic calendar, 16 July 622 of the Julian calendar.
ISLAMIC_EPOCH = 227015

# The Julian day of the ordinal 0, at midnight UTC.
JULIAN_DAY_OF_ORDINAL_0 = 1721424.5

# The Julian day of 1 January 2000 at noon (J2000.0).
J2000 = 2451545.0

# The mean motions of the elongation of the Moon and of the Sun, in
# degrees per day.
ELONGATION_RATE = 12.190749
SOLAR_RATE = 0.985647

# The terms of the longitude of the Moon (Meeus, table 47.A): the
# multiples of the mean elongation D, of the mean anomalies of the Sun
# M and of the Moon M', and of the argument of latitude F, and the
# coefficient of the sine, in millionths of a degree.
LUNAR_LONGITUDE_TERMS = np.array(
    [
        (0, 0, 1, 0, 6288774),
        (2, 0, -1, 0, 1274027),
        (2, 0, 0, 0, 658314),
        (0, 0, 2, 0, 213618),
        (0, 1, 0, 0, -185116),
        (0, 0, 0, 2, -114332),
        (2, 0, -2, 0, 58793),
        (2, -1, -1, 0, 57066),
        (2, 0, 1, 0, 53322),
        (2, -1, 0, 0, 45758),
        (0, 1, -1, 0, -40923),
        (1, 0, 0, 0, -34720),
        (0, 1, 1, 0, -30383),
        (2, 0, 0, -2, 15327),
        (0, 0, 1, 2, -12528),
        (0, 0, 1, -2, 10980),
        (4, 0, -1, 0, 10675),
        (0, 0, 3, 0, 10034),
        (4, 0, -2, 0, 8548),
        (2, 1, -1, 0, -7888),
        (2, 1, 0, 0, -6766),
        (1, 0, -1, 0, -5163),
        (1, 1, 0, 0, 4987),
        (2, -1, 1, 0, 4036),
        (2, 0, 2, 0, 3994),
        (4, 0, 0, 0, 3861),
        (2, 0, -3, 0, 3665),
        (0, 1, -2, 0, -2689),
        (2, 0, -1, 2, -2602),
        (2, -1, -2, 0, 2390),
        (1, 0, 1, 0, -2348),
        (2, -2, 0, 0, 2236),
        (0, 1, 2, 0, -2120),
        (0, 2, 0, 0, -2069),
        (2, -2, -1, 0, 2048),
        (2, 0, 1, -2, -1773),
        (2, 0, 0, 2, -1595),
        (4, -1, -1, 0, 1215),
        (0, 0, 2, 2, -1110),
        (3, 0, -1, 0, -892),
        (2, 1, 1, 0, -810),
        (4, -1, -2, 0, 759),
        (0, 2, -1, 0, -713),
        (2, 2, -1, 0, -700),
        (2, 1, -2, 0, 691),
        (2, -1, 0, -2, 596),
        (4, 0, 1, 0, 549),
        (0, 0, 4, 0, 537),
        (4, -1, 0, 0, 520),
        (1, 0, -2, 0, -487),
        (2, 1, 0, -2, -399),
        (0, 0, 2, -2, -381),
        (1, 1, 1, 0, 351),
        (3, 0, -2, 0, -340),
        (4, 0, -3, 0, 330),
        (2, -1, 2, 0, 327),
        (0, 2, 1, 0, -323),
        (1, 1, -1, 0, 299),
        (2, 0, 3, 0, 294),
    ]
)

# The altitude of the centre of the Sun at sunrise, in degrees, with
# the refraction and the radius of the Sun.
SUNRISE_ALTITUDE = -0.833

# The Lahiri ayanamsa at J2000.0 and its rate, in degrees and degrees
# per Julian century: the precession of the equinoxes since the
# sidereal zodiac of the Indian calendar coincided with the tropical
# one.
LAHIRI_AYANAMSA_J2000 = 23.857092
LAHIRI_AYANAMSA_RATE = 1.39666

# The first and last days of the almanacs, with a margin around the
# years 2000 to 2100 for the holidays that fall in the next or the
# previous year.
ALMANAC_START = dt.date(1998, 10, 1)
ALMANAC_END = dt.date(2102, 3, 31)


def get_western_easter(year: int) -> dt.date:
    """
    Get the Easter Sunday of the Western churches.

    Parameters
    ----------
    year : int
        The Gregorian year.

    Returns
    -------
    datetime.date
        Easter Sunday, by the Gregorian computus.
    """
    golden = year % 19
    century, year_of_century = divmod(year, 100)
    epact = (
        19 * golden + century - century // 4 - (8 * century + 13) // 25 + 15
    ) % 30
    weekday = (
        32
        + 2 * (century % 4)
        + 2 * (year_of_century // 4)
        - epact
        - year_of_century % 4
    ) % 7
    shift = (golden + 11 * epact + 22 * weekday) // 451
    month, day = divmod(epact + weekday - 7 * shift + 114, 31)
    return dt.date(year, month, day + 1)


def get_orthodox_easter(year: int) -> dt.date:
    """
    Get the Easter Sunday of the Orthodox churches.

    Parameters
    ----------
    year : int
        The Gregorian year.

    Returns
    -------
    datetime.date
        Easter Sunday, by the Julian computus, in the Gregorian
        calendar.
    """
    full_moon = (19 * (year % 19) + 15) % 30
    weekday = (2 * (year % 4) + 4 * (year % 7) - full_moon + 34) % 7
    month, day = divmod(full_moon + weekday + 114, 31)
    julian_shift = year // 100 - year // 400 - 2
    return dt.date(year, month, day + 1) + dt.timedelta(days=julian_shift)


def get_islamic_ordinal(year: int, month: int, day: int) -> int:
    """
    Get the ordinal of a date of the tabular Islamic calendar.

    Parameters
    ----------
    year : int
        The Islamic year.
    month : int
        The month, from 1 (Muharram) to 12 (Dhu al-Hijjah).
    day : int
        The day of the month.

    Returns
    -------
    int
        The ordinal of the date, as of datetime.date.toordinal.
    """
    return (
        ISLAMIC_EPOCH
        - 1
        + (year - 1) * 354
        + (3 + 11 * year) // 30
        + 29 * (month - 1)
        + (6 * month - 1) // 11
        + day
    )


def get_islamic_date(ordinal: int) -> tuple[int, int, int]:
    """
    Get the date of the tabular Islamic calendar of an ordinal.

    Parameters
    ----------
    ordinal : int
        The ordinal of the day, as of datetime.date.toordinal.

    Returns
    -------
    tuple[int, int, int]
        The Islamic year, month and day.
    """
    year = (30 * (ordinal - ISLAMIC_EPOCH) + 10646) // 10631
    month = (11 * (ordinal - get_islamic_ordinal(year, 1, 1)) + 330) // 325
    day = ordinal - get_islamic_ordinal(year, month, 1) + 1
    return year, month, day


def _get_julian_centuries(julian_day: np.ndarray) -> np.ndarray:
    """
    Get the Julian centuries of Terrestrial Time since J2000.0.

    Parameters
    ----------
    julian_day : numpy.ndarray
        The times, as Julian days of Universal Time.

    Returns
    -------
    numpy.ndarray
        The times, in Julian centuries of Terrestrial Time.

    Notes
    -----
    Terrestrial Time is ahead of Universal Time by the polynomial of
    Espenak and Meeus for 2005 to 2050, about 64 seconds in 2000 and
    150 seconds in 2100.
    """
    years = (julian_day - J2000) / 365.25
    delta_t = 62.92 + 0.32217 * years + 0.005589 * years**2
    return (julian_day + delta_t / 86400 - J2000) / 36525


def get_solar_longitude(julian_day: np.ndarray) -> np.ndarray:
    """
    Get the apparent longitude of the Sun.

    Parameters
    ----------
    julian_day : numpy.ndarray
        The times, as Julian days of Universal Time.

    Returns
    -------
    numpy.ndarray
        The apparent geocentric longitude of the Sun, in degrees from 0
        to 360, from the true equinox of the date (Meeus, chapter 25).
    """
    t = _get_julian_centuries(julian_day)
    mean_longitude = 280.46646 + 36000.76983 * t + 0.0003032 * t**2
    anomaly = np.radians(357.52911 + 35999.05029 * t - 0.0001537 * t**2)
    centre = (
        (1.914602 - 0.004817 * t - 0.000014 * t**2) * np.sin(anomaly)
        + (0.019993 - 0.000101 * t) * np.sin(2 * anomaly)
        + 0.000289 * np.sin(3 * anomaly)
    )
    node = np.radians(125.04 - 1934.136 * t)
    return (mean_longitude + centre - 0.00569 - 0.00478 * np.sin(node)) % 360


def get_lunar_longitude(julian_day: np.ndarray) -> np.ndarray:
    """
    Get the apparent longitude of the Moon.

    Parameters
    ----------
    julian_day : numpy.ndarray
        The times, as Julian days of Universal Time.

    Returns
    -------
    numpy.ndarray
        The geocentric longitude of the Moon, in degrees from 0 to 360,
        from the true equinox of the date (Meeus, chapter 47, with the
        nutation in longitude of its largest term).
    """
    t = _get_julian_centuries(julian_day)
    mean_longitude = (
        218.3164477
        + 481267.88123421 * t
        - 0.0015786 * t**2
        + t**3 / 538841
        - t**4 / 65194000
    )
    elongation = (
        297.8501921
        + 445267.1114034 * t
        - 0.0018819 * t**2
        + t**3 / 545868
        - t**4 / 113065000
    )
    solar_anomaly = (
        357.5291092 + 35999.0502909 * t - 0.0001536 * t**2 + t**3 / 24490000
    )
    lunar_anomaly = (
        134.9633964
        + 477198.8675055 * t
        + 0.0087414 * t**2
        + t**3 / 69699
        - t**4 / 14712000
    )
    latitude_argument = (
        93.2720950
        + 483202.0175233 * t
        - 0.0036539 * t**2
        - t**3 / 3526000
        + t**4 / 863310000
    )
    eccentricity = 1 - 0.002516 * t - 0.0000074 * t**2
    arguments = np.radians(
        np.stack([elongation, solar_anomaly, lunar_anomaly, latitude_argument])
    )
    multiples = LUNAR_LONGITUDE_TERMS[:, :4].astype(float)
    angles = np.tensordot(multiples, arguments, axes=1)
    factors = eccentricity ** np.abs(LUNAR_LONGITUDE_TERMS[:, 1])[
        :, np.newaxis
    ].astype(float)
    terms = (
        LUNAR_LONGITUDE_TERMS[:, 4, np.newaxis] * factors * np.sin(angles)
    ).sum(axis=0)
    terms += (
        3958 * np.sin(np.radians(119.75 + 131.849 * t))
        + 1962 * np.sin(np.radians(mean_longitude - latitude_argument))
        + 318 * np.sin(np.radians(53.09 + 479264.290 * t))
    )
    node = np.radians(125.04 - 1934.136 * t)
    return (mean_longitude + terms / 1e6 - 0.00478 * np.sin(node)) % 360


def get_elongation(julian_day: np.ndarray) -> np.ndarray:
    """
    Get the elongation of the Moon from the Sun.

    Parameters
    ----------
    julian_day : numpy.ndarray
        The times, as Julian days of Universal Time.

    Returns
    -------
    numpy.ndarray
        The difference of the longitudes of the Moon and the Sun, in
        degrees from 0 (new moon) to 360.
    """
    return (
        get_lunar_longitude(julian_day) - get_solar_longitude(julian_day)
    ) % 360


def get_sidereal_solar_longitude(julian_day: np.ndarray) -> np.ndarray:
    """
    Get the sidereal longitude of the Sun.

    Parameters
    ----------
    julian_day : numpy.ndarray
        The times, as Julian days of Universal Time.

    Returns
    -------
    numpy.ndarray
        The longitude of the Sun in the sidereal zodiac with the Lahiri
        ayanamsa, in degrees from 0 (start of Mesha, Aries) to 360.
    """
    ayanamsa = (
        LAHIRI_AYANAMSA_J2000
        + LAHIRI_AYANAMSA_RATE * _get_julian_centuries(julian_day)
    )
    return (get_solar_longitude(julian_day) - ayanamsa) % 360


def get_tithi(julian_day: np.ndarray) -> np.ndarray:
    """
    Get the tithi, the lunar day, at some times.

    Parameters
    ----------
    julian_day : numpy.ndarray
        The times, as Julian days of Universal Time.

    Returns
    -------
    numpy.ndarray
        The tithi, from 1 to 15 in the waxing fortnight (15 is the full
        moon, purnima) and from 16 to 30 in the waning one (30 is the
        new moon, amavasya).
    """
    return (get_elongation(julian_day) // 12).astype(int) + 1


def get_sunrise(
    days: np.ndarray, latitude: float, longitude: float
) -> np.ndarray:
    """
    Get the times of sunrise at a place.

    Parameters
    ----------
    days : numpy.ndarray
        The local days, as ordinals of datetime.date.
    latitude : float
        The latitude of the place, in degrees north.
    longitude : float
        The longitude of the place, in degrees east.

    Returns
    -------
    numpy.ndarray
        The times of sunrise, as Julian days of Universal Time, with the
        declination of the Sun and the equation of time at the time of
        a first estimate (within about one minute).
    """
    obliquity = np.radians(23.439291)
    rise = days + JULIAN_DAY_OF_ORDINAL_0 + 0.25 - longitude / 360
    for _ in range(2):
        t = _get_julian_centuries(rise)
        solar_longitude = np.radians(get_solar_longitude(rise))
        right_ascension = np.degrees(
            np.arctan2(
                np.cos(obliquity) * np.sin(solar_longitude),
                np.cos(solar_longitude),
            )
        )
        declination = np.arcsin(np.sin(obliquity) * np.sin(solar_longitude))
        mean_longitude = 280.46646 + 36000.76983 * t
        equation_of_time = (
            mean_longitude - 0.0057183 - right_ascension + 180
        ) % 360 - 180
        hour_angle = np.degrees(
            np.arccos(
                (
                    np.sin(np.radians(SUNRISE_ALTITUDE))
                    - np.sin(np.radians(latitude)) * np.sin(declination)
                )
                / (np.cos(np.radians(latitude)) * np.cos(declination))
            )
        )
        rise = (
            days
            + JULIAN_DAY_OF_ORDINAL_0
            + (180 - longitude - equation_of_time - hour_angle) / 360
        )
    return rise


def _refine(
    function: Callable[[np.ndarray], np.ndarray],
    times: np.ndarray,
    targets: np.ndarray,
    rate: float,
) -> np.ndarray:
    """
    Find the times at which an angle reaches its targets.

    Parameters
    ----------
    function : callable
        The function of the times that gives the angle, in degrees.
    times : numpy.ndarray
        The first estimates of the times, as Julian days.
    targets : numpy.ndarray
        The angles to reach, in degrees.
    rate : float
        The mean rate of the angle, in degrees per day.

    Returns
    -------
    numpy.ndarray
        The times, within a few seconds, by Newton's method with the
        mean rate.
    """
    for _ in range(5):
        error = (function(times) - targets + 180) % 360 - 180
        times = times - error / rate
    return times


@dataclasses.dataclass(frozen=True)
class Place:
    """
    A place whose sunrise starts the days of the Hindu calendar.

    Attributes
    ----------
    latitude : float
        The latitude, in degrees north.
    longitude : float
        The longitude, in degrees east.
    """

    latitude: float
    longitude: float


class Almanac:
    """
    The Hindu calendar of a place, from ALMANAC_START to ALMANAC_END.

    Parameters
    ----------
    place : Place
        The place, whose sunrise starts the days.

    Attributes
    ----------
    days : numpy.ndarray
        The days, as ordinals of datetime.date.
    sunrises : numpy.ndarray
        The times of sunrise of the days, as Julian days.
    new_moons : numpy.ndarray
        The times of the new moons, as Julian days.
    month_signs : numpy.ndarray
        The sign of the sidereal zodiac, from 0 (Mesha) to 11 (Meena),
        that names the lunar month that starts at each new moon: the
        sign that the Sun enters during the month, or for a leap month,
        that which it enters during the next one.
    leap_months : numpy.ndarray
        Whether the lunar month that starts at each new moon is a leap
        (adhika) month, during which the Sun enters no sign.
    sankrantis : numpy.ndarray
        The times at which the Sun enters a sign, as Julian days.
    sankranti_signs : numpy.ndarray
        The sign that the Sun enters at each of these times.
    """

    def __init__(self, place: Place) -> None:
        self.days = np.arange(
            ALMANAC_START.toordinal(), ALMANAC_END.toordinal() + 1
        )
        self.sunrises = get_sunrise(self.days, place.latitude, place.longitude)

        elongation = get_elongation(self.sunrises)
        wraps = np.flatnonzero(np.diff(elongation) < 0)
        self.new_moons = _refine(
            get_elongation,
            self.sunrises[wraps] + (360 - elongation[wraps]) / ELONGATION_RATE,
            np.zeros(len(wraps)),
            ELONGATION_RATE,
        )

        signs = (get_sidereal_solar_longitude(self.sunrises) // 30).astype(int)
        changes = np.flatnonzero(np.diff(signs) != 0)
        self.sankranti_signs = signs[changes + 1]
        self.sankrantis = _refine(
            get_sidereal_solar_longitude,
            self.sunrises[changes],
            self.sankranti_signs * 30.0,
            SOLAR_RATE,
        )

        signs_at_new_moons = (
            get_sidereal_solar_longitude(self.new_moons) // 30
        ).astype(int)
        # The month from each new moon to the next, except the last.
        ends = np.append(signs_at_new_moons[1:], -1)
        self.leap_months = ends == signs_at_new_moons
        self.month_signs = np.where(self.leap_months, (ends + 1) % 12, ends)
        # The last month, whose end is not known, is left out like a
        # leap month.
        self.leap_months[-1] = True

        self._lunar_days: dict[
            float, tuple[np.ndarray, np.ndarray, np.ndarray]
        ] = {}
        self._solar_months: dict[float, tuple[np.ndarray, np.ndarray]] = {}

    def _get_lunar_days(
        self, hours: float
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Get the lunar month and tithi of each day at a time.

        Parameters
        ----------
        hours : float
            The time of the day, in hours after sunrise.

        Returns
        -------
        tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]
            The index of the lunar month (in new_moons, -1 before the
            first) and the tithi at that time of each day, and a key
            that sorts the days by both, which grows with the days.
        """
        if hours not in self._lunar_days:
            times = self.sunrises + hours / 24
            months = np.searchsorted(self.new_moons, times, side="right") - 1
            tithis = get_tithi(times)
            keys = np.maximum.accumulate(months * 31 + tithis)
            self._lunar_days[hours] = months, tithis, keys
        return self._lunar_days[hours]

    def _get_solar_months(self, hours: float) -> tuple[np.ndarray, np.ndarray]:
        """
        Get the solar month of each day at a time, and its first day.

        Parameters
        ----------
        hours : float
            The time of the day, in hours after sunrise.

        Returns
        -------
        tuple[numpy.ndarray, numpy.ndarray]
            The index of the solar month (in sankrantis, -1 before the
            first) of each day, the last sankranti before that time of
            the day, and the index of the first day of each solar
            month.
        """
        if hours not in self._solar_months:
            times = self.sunrises + hours / 24
            months = np.searchsorted(self.sankrantis, times, side="right") - 1
            starts = np.searchsorted(months, np.arange(len(self.sankrantis)))
            self._solar_months[hours] = months, starts
        return self._solar_months[hours]

    def describe_lunar_days(
        self, days: np.ndarray, hours: float
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Get the lunar month and tithi of days at a time.

        Parameters
        ----------
        days : numpy.ndarray
            The days, as ordinals of datetime.date, within the almanac.
        hours : float
            The time of the day, in hours after sunrise.

        Returns
        -------
        tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]
            The sign that names the lunar month of each day at that
            time, whether the month is a leap month or not known, and
            the tithi.
        """
        months, tithis, _ = self._get_lunar_days(hours)
        indices = days - self.days[0]
        day_months = months[indices]
        known = day_months >= 0
        return (
            np.where(known, self.month_signs[day_months], -1),
            ~known | self.leap_months[day_months],
            tithis[indices],
        )

    def find_lunar_days(
        self, sign: int, tithi: int, hours: float
    ) -> np.ndarray:
        """
        Find the days of a tithi of a lunar month.

        Parameters
        ----------
        sign : int
            The sign that names the lunar month.
        tithi : int
            The tithi, from 1 to 30.
        hours : float
            The time of the day, in hours after sunrise, at which the
            tithi counts.

        Returns
        -------
        numpy.ndarray
            The days, as ordinals of datetime.date, of each month of
            that name that is not a leap month: the first day with that
            tithi at that time, or if the tithi starts and ends between
            that time of two days (kshaya), the second day.
        """
        _, _, keys = self._get_lunar_days(hours)
        months = np.flatnonzero((self.month_signs == sign) & ~self.leap_months)
        indices = np.searchsorted(keys, months * 31 + tithi)
        return self.days[indices[indices < len(self.days)]]

    def describe_solar_days(
        self, days: np.ndarray, hours: float
    ) -> tuple[np.ndarray, np.ndarray]:
        """
        Get the solar month and day of days.

        Parameters
        ----------
        days : numpy.ndarray
            The days, as ordinals of datetime.date, within the almanac.
        hours : float
            The time of the day, in hours after sunrise, after which a
            sankranti starts the solar month on the next day.

        Returns
        -------
        tuple[numpy.ndarray, numpy.ndarray]
            The sign of the solar month of each day, or -1 if its start
            is not known, and the number of days since its first day.
        """
        months, starts = self._get_solar_months(hours)
        indices = days - self.days[0]
        day_months = months[indices]
        # The first solar month may start before the almanac.
        known = day_months > 0
        return (
            np.where(known, self.sankranti_signs[day_months], -1),
            indices - starts[day_months],
        )

    def find_solar_days(self, sign: int, day: int, hours: float) -> np.ndarray:
        """
        Find the days of a day of a solar month.

        Parameters
        ----------
        sign : int
            The sign of the solar month.
        day : int
            The number of days since the first day of the month.
        hours : float
            The time of the day, in hours after sunrise, after which a
            sankranti starts the solar month on the next day.

        Returns
        -------
        numpy.ndarray
            The days, as ordinals of datetime.date, of each solar month
            of that sign whose first day is in the almanac.
        """
        _, starts = self._get_solar_months(hours)
        months = np.flatnonzero(self.sankranti_signs == sign)
        indices = starts[months[months > 0]] + day
        return self.days[indices[indices < len(self.days)]]


@functools.cache
def get_almanac(place: Place) -> Almanac:
    """
    Get the Hindu calendar of a place.

    Parameters
    ----------
    place : Place
        The place, whose sunrise starts the days.

    Returns
    -------
    Almanac
        The calendar of the place, computed once.
    """
    return Almanac(place)
