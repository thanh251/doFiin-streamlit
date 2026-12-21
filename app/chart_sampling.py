"""Sample existing observations without inventing prices or future timestamps."""

import pandas as pd

SECOND_INTERVALS = ("1s", "3s", "10s", "30s", "60s")
MINUTE_INTERVALS = ("1min", "5min", "15min", "30min", "60min")
HISTORY_INTERVALS = ("1d", "1mo", "1q")


def sample_rows(rows, interval):
    """Keep the last actual observation of each bucket, including partial buckets.

    Sample complete rows (not each column's last non-null value), so a missing
    quote remains missing. Calendar buckets use the source trading dates.
    """
    if not rows or interval == "1d":
        return rows
    frame = pd.DataFrame(rows)
    dates = pd.to_datetime(frame["date"], utc=True)
    if interval in {"1mo", "1q"}:
        buckets = dates.dt.tz_localize(None).dt.to_period("M" if interval == "1mo" else "Q")
    else:
        buckets = dates.dt.floor(interval)
    return [rows[i] for i in frame.groupby(buckets, sort=True).tail(1).index]
