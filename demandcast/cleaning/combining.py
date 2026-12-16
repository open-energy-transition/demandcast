"""
License: AGPL-3.0.

Description:

    This module combines the cleaned electricity demand of all the data
    sources of a country or subdivision into one hourly series, with the
    data source of each hour, and saves it with a table of the sources
    and of what was done with each of them, and with its flags (see
    cleaning/flags.py).

    The sources are ranked, from the best:

    1. Those whose data covers the area of the shape of the code before
       those that cover only part of it (same_area false in the yaml
       file of the data source).
    2. The data of the system operators before the data that a source
       republishes (compiled in the yaml file of the data source, such
       as the EIA), and that before the data that a source republishes
       from such sources (republishes in the yaml file, such as the
       IEA): a copy cannot count more than the original, even when its
       definition is less known, as for the CCEI, whose definition
       differs by province.
    3. By the definition of their demand, on average over their hours:
       the gross demand (with the embedded generation included or
       added) before the one that counts only part of it, before the
       one whose embedded generation is unknown, before the net demand.
       The seasons flagged with a midday dip that the reviews find to be
       net demand count as net.
    4. The longer data before the shorter.

    The ranking is of whole sources, not hour by hour: a source keeps
    its rank in all its hours, so that the series does not switch
    between sources at each change of their definitions. The hours of
    the seasons whose flags the reviews find to be errors of the source
    or of its reading are taken out of their source, and come after all
    the sources: they fill only the hours that no source gives.

    The best source gives all its hours. Each of the others, in order,
    fills only the hours outside the range of the hours already combined
    and the gaps of at least a day in it, so that the series does not
    switch between sources at each missing hour. A source fills them
    only if it gives the same quantity as the hours already combined:
    over its common hours with them, the median of its ratio to them
    must be within 2% of 1, and 90% of the ratios within 5% of 1. With
    less than 7 days of common hours, such as for a source that ends
    before the other starts, the ratios cannot show whether it gives the
    same quantity: it fills the hours, as unverified, and the step
    between them shows in the flags of the annual change of the combined
    series. Even then, with at least a day of common hours, a source
    whose median ratio is more than 10% from 1 gives another quantity,
    such as twice the demand, and does not fill them.

    The combined series keeps all its hours, and tells whether each can
    be used to train the models ("Eligible"), and why not ("Exclusion"):
    the hours of the errors of their source are not, so that the
    training data has no error that a review has found, and neither are
    those of the seasons that the reviews find to be net demand, whose
    profile leaves out the demand that the embedded generation supplies
    and would teach the models the wrong shape of the gross demand. The
    same holds for the reviews of the flags of the combined series
    itself (data source "combined" in the reviews), which exclude its
    hours in the seasons that they find to be errors or net demand.
    The periods of the definitions and the days of the flags are local
    days, so the hours are matched to them by the local day of their
    start.

    The combined series also tells what the demand of each hour counts
    of the embedded generation ("Definition"), from the definition of
    its source on its local day. The hours of a demand declared as net,
    or whose embedded generation is unknown or counted in part, can be
    used for training: most system operators measure the demand on
    their transmission network, and the embedded generation of most
    countries is too small to change the shape of the demand. Where it
    does, the profile shows a midday dip that the flags find, and the
    review of the flag makes the season net demand. A dip shows only
    when the embedded generation grows, against the earlier years of
    the series: the generation that a series already leaves out in its
    first years, as in California, is not found, and its hours are
    known only by their declared definition, which the reports of the
    errors of the models give (see ml_models.reporting).

    The combined series tells how much of the demand of each hour its
    source modelled ("Modelled share"), such as to fill the values that
    a system operator did not report, if the source tells it. The mark
    changes neither the combination nor whether the hour can be used for
    training.

    A combined series records the fingerprint of what decided it: the
    code of the rules of the cleaning, of the flags, of their reviews
    and of the combination (RULE_FILES), the reviews of the flags, and
    the YAML files and the flags of its data sources. A series without
    it, with another one, or older than the cleaned data of one of its
    data sources is not current, and the assembly of the training data
    combines it again from the cleaned data (see
    ensure_current_combination), so that the training data follows the
    current rules of the combination and the current reviews. Before
    that, the data sources cleaned with other rules of the cleaning or
    of the flags are cleaned and flagged again from their processed
    data (see cleaning.electricity_demand.is_current). The code counts
    as whole files, so that any change to them, even to a docstring,
    combines the series again.
"""

import hashlib
import logging
import os

import numpy as np
import pandas as pd

import cleaning.electricity_demand
import cleaning.flags
import cleaning.reviews
import utils.columns
import utils.data_sources
import utils.files
import utils.paths
import utils.time_zones

# The rank of the definitions of the embedded generation.
EMBEDDED_GENERATION_RANKS = {
    "included": 0,
    "added": 0,
    "partial": 1,
    "unknown": 2,
    "excluded": 3,
}

# The rank of the hours of the seasons that the reviews of the flags
# find to be net demand, or errors.
NET_DEMAND_RANK = 3
ERROR_RANK = 4
ERROR_VERDICTS = ("source_error", "reading_error")

# The shortest gap that another source fills.
SHORTEST_GAP = pd.Timedelta(hours=24)

# The common hours needed to compare two sources, and the largest
# differences of their ratio from 1, for its median and for 90% of it.
SHORTEST_OVERLAP_HOURS = 7 * 24
LARGEST_MEDIAN_DIFFERENCE = 0.02
LARGEST_SPREAD = 0.05

# The common hours that show a different quantity, and the largest
# difference of the median of the ratio from 1 below the shortest
# overlap.
SHORTEST_CHECKED_OVERLAP_HOURS = 24
LARGEST_UNVERIFIED_MEDIAN_DIFFERENCE = 0.10

# The files of the code of the rules that decide a combined series:
# the cleaning, the flags, their reviews and the combination.
RULE_FILES = tuple(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.py")
    for name in ("combining", "electricity_demand", "flags", "reviews")
)

# The key of the attributes of a combined series with its fingerprint.
FINGERPRINT_KEY = "demandcast_combination"

# The columns of the table of the sources.
SOURCE_COLUMNS = [
    "data_source",
    "rank",
    "hours",
    "first",
    "last",
    "common_hours",
    "median_ratio",
    "low_ratio",
    "high_ratio",
    "used_hours",
    "decision",
]


def _read_cleaned_data(code: str) -> dict[str, pd.Series]:
    """
    Read the cleaned electricity demand of all the sources of a code.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    dict[str, pandas.Series]
        The hourly electricity demand in MW, at the ends of the hours in
        UTC, of each data source that has cleaned data of the code.
    """
    cleaned = {}
    for data_source in utils.data_sources.get_data_sources_of(code):
        file_path = utils.paths.get_electricity_demand_file(
            "cleaned", code, data_source
        )
        if os.path.exists(file_path):
            values = pd.read_parquet(file_path)["Load (MW)"].sort_index()
            if not values.empty:
                cleaned[data_source] = values
    return cleaned


def _read_modelled_shares(code: str) -> dict[str, pd.Series]:
    """
    Read how much of the demand of a code its data sources modelled.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    dict[str, pandas.Series]
        The share of the cleaned electricity demand of each hour that
        the data source modelled, of each data source that tells it.
    """
    shares = {}
    for data_source in utils.data_sources.get_data_sources_of(code):
        file_path = utils.paths.get_electricity_demand_file(
            "cleaned", code, data_source
        )
        if os.path.exists(file_path):
            cleaned = pd.read_parquet(file_path)
            if utils.columns.MODELLED_SHARE in cleaned:
                shares[data_source] = cleaned[utils.columns.MODELLED_SHARE]
    return shares


def _get_definitions(
    code: str, data_source: str, times: pd.DatetimeIndex
) -> np.ndarray:
    """
    Get the definition of the demand of a source, by hour.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    data_source : str
        The data source.
    times : pandas.DatetimeIndex
        The hours of its data, by their ends in UTC.

    Returns
    -------
    numpy.ndarray
        What the demand of each hour counts of the embedded generation
        (see utils.data_sources), from the period of its definition
        that its local day is in, or the first period before it starts.
    """
    periods = utils.data_sources.read_definition(data_source)
    definitions = np.full(
        len(times), periods[0].embedded_generation, dtype=object
    )
    days = utils.time_zones.get_local_days(code, times)
    for period in periods:
        definitions[days >= pd.Timestamp(period.start_date)] = (
            period.embedded_generation
        )
    return definitions


def _get_definition_ranks(
    code: str, data_source: str, times: pd.DatetimeIndex
) -> np.ndarray:
    """
    Get the rank of the definition of the demand of a source, by hour.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    data_source : str
        The data source.
    times : pandas.DatetimeIndex
        The hours of its data, by their ends in UTC.

    Returns
    -------
    numpy.ndarray
        The rank of each hour: 0 for the gross demand, 1 for the
        embedded generation counted in part, 2 for unknown embedded
        generation, 3 for the net demand and 4 for the errors.
    """
    ranks = np.array(
        [
            EMBEDDED_GENERATION_RANKS[definition]
            for definition in _get_definitions(code, data_source, times)
        ],
        dtype=int,
    )

    # The seasons of the flags that the reviews find to be net demand,
    # or errors.
    verdicts = _get_reviewed_verdicts(code, data_source, times)
    ranks[verdicts == "net_demand"] = np.maximum(
        ranks[verdicts == "net_demand"], NET_DEMAND_RANK
    )
    ranks[verdicts == "error"] = ERROR_RANK

    return ranks


def _get_reviewed_verdicts(
    code: str, data_source: str, times: pd.DatetimeIndex
) -> np.ndarray:
    """
    Get the verdict of the reviews of the flags of a source, by hour.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    data_source : str
        The data source, or "combined" (cleaning.reviews.COMBINED) for
        the combined electricity demand.
    times : pandas.DatetimeIndex
        The hours of its data, by their ends in UTC.

    Returns
    -------
    numpy.ndarray
        For each hour, "error" if the review of a flag whose days have
        its local day finds an error of the source or of its reading,
        else "net_demand" if one finds net demand, else an empty string.
    """
    verdicts = np.full(len(times), "", dtype=object)
    if data_source == cleaning.reviews.COMBINED:
        flags_path = utils.paths.get_electricity_demand_file(
            "combined", code, table="flags"
        )
    else:
        flags_path = utils.paths.get_electricity_demand_file(
            "cleaned", code, data_source, table="flags"
        )
    if not os.path.exists(flags_path):
        return verdicts
    days = utils.time_zones.get_local_days(code, times)
    reviews = cleaning.reviews.read_reviews()
    flags = pd.read_parquet(flags_path)
    for start, end, flag, period in zip(
        flags["start"].tolist(),
        flags["end"].tolist(),
        flags["flag"].tolist(),
        flags["period"].tolist(),
        strict=True,
    ):
        review = next(
            (
                review
                for review in reviews
                if review.matches(data_source, code, str(flag), str(period))
            ),
            None,
        )
        if review is None:
            continue
        flagged = (days >= pd.Timestamp(start)) & (days <= pd.Timestamp(end))
        if review.verdict in ERROR_VERDICTS:
            verdicts[flagged] = "error"
        elif review.verdict == "net_demand":
            verdicts[flagged & (verdicts != "error")] = "net_demand"
    return verdicts


def _rank_data_sources(
    code: str, cleaned: dict[str, pd.Series], ranks: dict[str, np.ndarray]
) -> list[str]:
    """
    Rank the data sources of a code, from the best.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    cleaned : dict[str, pandas.Series]
        The cleaned electricity demand of each data source.
    ranks : dict[str, numpy.ndarray]
        The rank of the definition of each hour of each data source.

    Returns
    -------
    list[str]
        The data sources, from the best.
    """

    def key(data_source: str) -> tuple[bool, int, float, int]:
        """
        Get the key that sorts a data source, from the best.

        Parameters
        ----------
        data_source : str
            The data source.

        Returns
        -------
        tuple[bool, int, float, int]
            Whether it covers only part of the area, its compilation
            level, the mean rank of the definition of its hours, and
            minus its number of hours.
        """
        entity = next(
            entity
            for entity in utils.data_sources.read_entities(data_source)
            if entity.code == code
        )
        return (
            not entity.same_area,
            utils.data_sources.read_compilation_level(data_source),
            float(ranks[data_source].mean()),
            -len(cleaned[data_source]),
        )

    return sorted(cleaned, key=key)


def _compare(values: pd.Series, combined: pd.Series) -> dict[str, float]:
    """
    Compare the values of a source with those already combined.

    Parameters
    ----------
    values : pandas.Series
        The values of the source.
    combined : pandas.Series
        The values already combined.

    Returns
    -------
    dict[str, float]
        The common hours ("common_hours"), and the median and the 5th
        and 95th percentiles of the ratio of the values of the source to
        the combined ones in them ("median_ratio", "low_ratio" and
        "high_ratio"), not numbers without common hours.
    """
    common = values.index.intersection(combined.index)
    ratios = values[common] / combined[common]
    if ratios.empty:
        return {
            "common_hours": 0,
            "median_ratio": np.nan,
            "low_ratio": np.nan,
            "high_ratio": np.nan,
        }
    return {
        "common_hours": len(common),
        "median_ratio": float(ratios.median()),
        "low_ratio": float(ratios.quantile(0.05)),
        "high_ratio": float(ratios.quantile(0.95)),
    }


def _is_same_quantity(comparison: dict[str, float]) -> bool:
    """
    Check whether a source gives the same quantity as the combined data.

    Parameters
    ----------
    comparison : dict[str, float]
        The comparison of the source with the combined data.

    Returns
    -------
    bool
        Whether the ratios of the common hours are close to 1.
    """
    return (
        abs(comparison["median_ratio"] - 1) <= LARGEST_MEDIAN_DIFFERENCE
        and comparison["low_ratio"] >= 1 - LARGEST_SPREAD
        and comparison["high_ratio"] <= 1 + LARGEST_SPREAD
    )


def _is_other_quantity(comparison: dict[str, float]) -> bool:
    """
    Check whether a source gives another quantity than the combined one.

    Parameters
    ----------
    comparison : dict[str, float]
        The comparison of the source with the combined data.

    Returns
    -------
    bool
        Whether the ratios of enough common hours are not close to 1,
        or, with fewer common hours, their median is far from 1.
    """
    if comparison["common_hours"] >= SHORTEST_OVERLAP_HOURS:
        return not _is_same_quantity(comparison)
    return (
        comparison["common_hours"] >= SHORTEST_CHECKED_OVERLAP_HOURS
        and abs(comparison["median_ratio"] - 1)
        > LARGEST_UNVERIFIED_MEDIAN_DIFFERENCE
    )


def _get_hours_to_fill(
    combined: pd.Series, hours: pd.DatetimeIndex
) -> pd.DatetimeIndex:
    """
    Get the hours that another source can fill.

    Parameters
    ----------
    combined : pandas.Series
        The values already combined.
    hours : pandas.DatetimeIndex
        The hours of the other source.

    Returns
    -------
    pandas.DatetimeIndex
        The hours of the other source outside the range of the combined
        values, or in their gaps of at least a day.
    """
    missing = hours.difference(pd.DatetimeIndex(combined.index))
    if missing.empty or combined.empty:
        return missing
    inside = (missing > combined.index[0]) & (missing < combined.index[-1])

    # The gap of each missing hour inside the range: the combined hours
    # before and after it.
    positions = combined.index.searchsorted(missing[inside])
    gaps = combined.index[positions] - combined.index[positions - 1]
    long_gap = np.zeros(len(missing), dtype=bool)
    long_gap[inside] = gaps > SHORTEST_GAP
    return missing[~inside | long_gap]


def _combine(
    cleaned: dict[str, pd.Series],
    ranked: list[str],
    errors: dict[str, pd.Series] | None = None,
    net_demand: dict[str, pd.DatetimeIndex] | None = None,
    definitions: dict[str, pd.Series] | None = None,
    modelled_shares: dict[str, pd.Series] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Combine the electricity demand of the ranked data sources.

    Parameters
    ----------
    cleaned : dict[str, pandas.Series]
        The cleaned electricity demand of each data source.
    ranked : list[str]
        The data sources, from the best.
    errors : dict[str, pandas.Series] | None, optional
        The hours of each data source that the reviews of its flags find
        to be errors, taken out of its cleaned demand.
    net_demand : dict[str, pandas.DatetimeIndex] | None, optional
        The hours of each data source that the reviews of its flags find
        to be net demand, which are combined but cannot be used for
        training.
    definitions : dict[str, pandas.Series] | None, optional
        What the demand of each hour of each data source counts of the
        embedded generation, by hour.
    modelled_shares : dict[str, pandas.Series] | None, optional
        The share of the demand of each hour that each data source
        modelled, of the data sources that tell it.

    Returns
    -------
    tuple[pandas.DataFrame, pandas.DataFrame]
        The combined electricity demand ("Load (MW)"), the data source
        of each hour ("Source"), what its demand counts of the embedded
        generation ("Definition", empty if not given), the share of it
        that the data source modelled ("Modelled share", missing if not
        given), whether it can be used for training ("Eligible") and why
        not ("Exclusion": "reviewed error" or "net demand", empty if it
        can), and the table of the sources.
    """
    # The data sources from the best, and then their errors.
    entries = [
        (data_source, cleaned[data_source], False) for data_source in ranked
    ]
    entries += [
        (data_source, values, True)
        for data_source, values in (errors or {}).items()
        if not values.empty
    ]

    combined = pd.Series(dtype="float64")
    sources = pd.Series(dtype="string")
    hour_definitions = pd.Series(dtype="string")
    hour_modelled_shares = pd.Series(dtype="float64")
    exclusions = pd.Series(dtype="string")
    rows = []
    for rank, (data_source, values, are_errors) in enumerate(entries, start=1):
        comparison = _compare(values, combined)
        if combined.empty:
            used, decision = pd.DatetimeIndex(values.index), "best"
        elif not are_errors and _is_other_quantity(comparison):
            used, decision = pd.DatetimeIndex([]), "different quantity"
        else:
            used = _get_hours_to_fill(combined, pd.DatetimeIndex(values.index))
            decision = (
                "not needed"
                if used.empty
                else "fills"
                if comparison["common_hours"] >= SHORTEST_OVERLAP_HOURS
                else "fills unverified"
            )
        if are_errors:
            decision = "reviewed errors"
        if len(used):
            combined = pd.concat([combined, values[used]]).sort_index()
            sources = pd.concat(
                [sources, pd.Series(data_source, index=used, dtype="string")]
            ).sort_index()
            hour_definitions = pd.concat(
                [
                    hour_definitions,
                    (
                        (definitions or {})
                        .get(data_source, pd.Series(dtype="string"))
                        .reindex(used)
                        .fillna("")
                        .astype("string")
                    ),
                ]
            ).sort_index()
            hour_modelled_shares = pd.concat(
                [
                    hour_modelled_shares,
                    (modelled_shares or {})
                    .get(data_source, pd.Series(dtype="float64"))
                    .reindex(used),
                ]
            ).sort_index()
            exclusion = pd.Series("", index=used, dtype="string")
            if are_errors:
                exclusion[:] = "reviewed error"
            else:
                exclusion[
                    used.isin((net_demand or {}).get(data_source, []))
                ] = "net demand"
            exclusions = pd.concat([exclusions, exclusion]).sort_index()
        rows.append(
            {
                "data_source": data_source,
                "rank": rank,
                "hours": len(values),
                "first": values.index[0],
                "last": values.index[-1],
                **comparison,
                "used_hours": len(used),
                "decision": decision,
            }
        )

    combined_data = pd.DataFrame(
        {
            "Load (MW)": combined,
            "Source": sources,
            "Definition": hour_definitions,
            utils.columns.MODELLED_SHARE: hour_modelled_shares,
            "Eligible": exclusions == "",
            "Exclusion": exclusions,
        }
    )
    combined_data.index.name = entries[0][1].index.name
    return combined_data, pd.DataFrame(rows, columns=SOURCE_COLUMNS)


def _exclude_reviewed_hours(code: str, combined: pd.DataFrame) -> pd.DataFrame:
    """
    Exclude the hours of the reviewed flags of a combined series.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.
    combined : pandas.DataFrame
        The combined electricity demand, with the columns "Eligible"
        and "Exclusion".

    Returns
    -------
    pandas.DataFrame
        The combined electricity demand, whose eligible hours in the
        seasons that the reviews of its own flags find to be errors or
        net demand are no longer eligible ("reviewed error" or "net
        demand").

    Notes
    -----
    A flag of the combined series that its main source does not have
    comes from the combination, such as a change of profile from one
    source to the next, and has its own review, with the data source
    "combined" (see cleaning.reviews). No other source replaces its
    hours.
    """
    verdicts = _get_reviewed_verdicts(
        code, cleaning.reviews.COMBINED, pd.DatetimeIndex(combined.index)
    )
    eligible = combined["Eligible"].to_numpy(dtype=bool)
    exclusions = combined["Exclusion"].copy()
    exclusions[eligible & (verdicts == "error")] = "reviewed error"
    exclusions[eligible & (verdicts == "net_demand")] = "net demand"
    return combined.assign(Eligible=exclusions == "", Exclusion=exclusions)


def get_fingerprint(code: str) -> str:
    """
    Get the fingerprint of what decides the combined series of a code.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    str
        The SHA-256 checksum of the code of the rules (RULE_FILES), of
        the reviews of the flags, of the YAML files of the data sources
        of the code and of the flags of their cleaned data.
    """
    data_sources = sorted(utils.data_sources.get_data_sources_of(code))
    text_paths = [
        *RULE_FILES,
        utils.paths.get_reviews_file(),
        *(
            os.path.join(utils.paths.DATA_SOURCES_FOLDER, f"{source}.yaml")
            for source in data_sources
        ),
    ]
    checksum = hashlib.sha256()
    for file_path in text_paths:
        checksum.update(
            hashlib.sha256(
                utils.files.read_with_unix_line_endings(file_path)
            ).digest()
        )
    for data_source in data_sources:
        flags_path = utils.paths.get_electricity_demand_file(
            "cleaned", code, data_source, table="flags"
        )
        if os.path.exists(flags_path):
            checksum.update(data_source.encode())
            with open(flags_path, "rb") as file:
                checksum.update(hashlib.sha256(file.read()).digest())
    return checksum.hexdigest()


def is_current(code: str) -> bool:
    """
    Check whether the combined series of a code is current.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    bool
        Whether the combined series exists, has the column "Eligible"
        and the current fingerprint, and is not older than the cleaned
        data of its data sources.
    """
    file_path = utils.paths.get_electricity_demand_file("combined", code)
    if not os.path.exists(file_path):
        return False
    combined = pd.read_parquet(file_path)
    if "Eligible" not in combined.columns or combined.attrs.get(
        FINGERPRINT_KEY
    ) != get_fingerprint(code):
        return False
    written = os.path.getmtime(file_path)
    return all(
        os.path.getmtime(cleaned_path) <= written
        for data_source in (utils.data_sources.get_data_sources_of(code))
        if os.path.exists(
            cleaned_path := utils.paths.get_electricity_demand_file(
                "cleaned", code, data_source
            )
        )
    )


def _clean_again(code: str) -> None:
    """
    Clean and flag again the data sources cleaned with other rules.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Notes
    -----
    A data source without processed data, such as one whose cleaned
    data alone was copied from a bucket, cannot be cleaned again, and
    its cleaned data is kept, with a warning.
    """
    for data_source in utils.data_sources.get_data_sources_of(code):
        if cleaning.electricity_demand.is_current(code, data_source):
            continue
        processed_exists = os.path.exists(
            utils.paths.get_electricity_demand_file(
                "processed", code, data_source
            )
        )
        cleaned_exists = os.path.exists(
            utils.paths.get_electricity_demand_file(
                "cleaned", code, data_source
            )
        )
        if processed_exists:
            logging.info(
                f"The cleaned electricity demand of {code} from "
                f"{data_source} does not follow the current rules of the "
                "cleaning and of the flags, so it is cleaned and flagged "
                "again from the processed data."
            )
            cleaning.electricity_demand.clean_data(code, data_source)
            cleaning.flags.flag_data(code, data_source)
        elif cleaned_exists:
            logging.warning(
                f"The cleaned electricity demand of {code} from "
                f"{data_source} does not follow the current rules of the "
                "cleaning and of the flags, and has no processed data to "
                "clean again, so it is used as it is. Retrieve the "
                f"electricity demand of {data_source} again to clean it "
                "with the current rules."
            )


def ensure_current_combination(code: str) -> None:
    """
    Combine the electricity demand of a code again if it is not current.

    The data sources cleaned with other rules are first cleaned and
    flagged again from their processed data.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Notes
    -----
    A combined series that is not current and cannot be combined again,
    because no data source has cleaned data of the code, such as when
    only the combined series was copied from a bucket, is used as it is,
    with a warning, since it can be the only data of the code.
    """
    _clean_again(code)
    if is_current(code):
        return
    logging.info(
        f"The combined electricity demand of {code} is not current, such "
        "as after a change of the rules, of the reviews of the flags or "
        "of the data sources, so it is combined again from the cleaned "
        "data."
    )
    if combine_data(code) is None and os.path.exists(
        utils.paths.get_electricity_demand_file("combined", code)
    ):
        logging.warning(
            f"The combined electricity demand of {code} does not follow "
            "the current rules of the combination, reviews of the flags "
            "or data sources, and cannot be combined again because no "
            "data source has cleaned data of it, so it is used as it is. "
            "Retrieve its electricity demand to combine it again."
        )


def combine_data(code: str) -> pd.DataFrame | None:
    """
    Combine and save the cleaned electricity demand of a code.

    Parameters
    ----------
    code : str
        The code of the country or subdivision.

    Returns
    -------
    pandas.DataFrame | None
        The hourly electricity demand in MW ("Load (MW)"), its data
        source ("Source"), what its demand counts of the embedded
        generation ("Definition"), the share of it that its source
        modelled ("Modelled share"), whether it can be used for training
        ("Eligible") and why not ("Exclusion"), at the ends of the hours
        in UTC, or None if no data source has cleaned data of the code.

    Notes
    -----
    The flags of the combined series are found in its saved demand, so
    the series is saved, flagged, and saved again with the hours that
    the reviews of its own flags exclude.
    """
    cleaned = _read_cleaned_data(code)
    if not cleaned:
        logging.warning(f"No data source has cleaned data of {code}.")
        return None

    # Take the hours of the seasons reviewed as errors out of their
    # source.
    ranks = {
        data_source: _get_definition_ranks(
            code, data_source, pd.DatetimeIndex(values.index)
        )
        for data_source, values in cleaned.items()
    }
    errors = {
        data_source: values[ranks[data_source] == ERROR_RANK]
        for data_source, values in cleaned.items()
    }
    sound = {
        data_source: values[ranks[data_source] != ERROR_RANK]
        for data_source, values in cleaned.items()
    }
    sound_ranks = {
        data_source: ranks[data_source][ranks[data_source] != ERROR_RANK]
        for data_source in cleaned
    }
    ranked = _rank_data_sources(
        code,
        {source: values for source, values in sound.items() if len(values)},
        sound_ranks,
    )
    net_demand = {
        data_source: pd.DatetimeIndex(values.index)[
            _get_reviewed_verdicts(
                code, data_source, pd.DatetimeIndex(values.index)
            )
            == "net_demand"
        ]
        for data_source, values in sound.items()
    }
    definitions = {
        data_source: pd.Series(
            _get_definitions(
                code, data_source, pd.DatetimeIndex(values.index)
            ),
            index=values.index,
        )
        for data_source, values in cleaned.items()
    }
    combined, sources = _combine(
        sound,
        ranked,
        errors,
        net_demand,
        definitions,
        _read_modelled_shares(code),
    )

    file_path = utils.paths.get_electricity_demand_file("combined", code)
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with utils.files.writing(file_path) as temporary_path:
        combined.to_parquet(temporary_path)
    with utils.files.writing(
        utils.paths.get_electricity_demand_file(
            "combined", code, table="sources"
        )
    ) as temporary_path:
        sources.to_parquet(temporary_path)
    cleaning.flags.flag_data(code)
    combined = _exclude_reviewed_hours(code, combined)
    combined.attrs[FINGERPRINT_KEY] = get_fingerprint(code)
    with utils.files.writing(file_path) as temporary_path:
        combined.to_parquet(temporary_path)
    for row in sources.itertuples():
        logging.info(
            f"Combined electricity demand of {code}: {row.data_source} "
            f"({row.decision}, {row.used_hours} of {row.hours} hours)."
        )

    return combined


def combine_all_data() -> list[str]:
    """
    Combine the cleaned electricity demand of all the codes.

    Returns
    -------
    list[str]
        The codes whose electricity demand was combined.
    """
    codes = utils.data_sources.read_all_codes()
    combined = [code for code in codes if combine_data(code) is not None]
    logging.info(f"Combined the electricity demand of {len(combined)} codes.")
    return combined
