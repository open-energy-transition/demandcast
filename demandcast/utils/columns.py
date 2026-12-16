"""
License: AGPL-3.0.

Description:

    This module names the columns that the time series, the assembled
    data, the models and their results share: the end of each hour in
    UTC, the code of its country or subdivision and its local year. The
    retrievals write them, assemble.py merges the data on them, and the
    models group, order and split the data by them (see
    ml_models.data).

    It also names the share of the demand that a data source modelled,
    which the stages of the electricity demand share.
"""

# The end of each hour, or of each interval, in UTC.
TIME = "Time (UTC)"

# The code of the country or subdivision of each row.
ENTITY_CODE = "Entity code"

# The local year of the start of each hour.
LOCAL_YEAR = "Local year"

# The share of the demand, from 0 to 1, that the data source modelled
# instead of measuring it, such as to fill the missing values. It is
# missing if the data source does not tell.
MODELLED_SHARE = "Modelled share"
