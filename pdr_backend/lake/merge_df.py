from typing import List, Union
import warnings

import polars as pl
from enforce_typing import enforce_types

from pdr_backend.lake.plutil import set_col_values


@enforce_types
def merge_rawohlcv_dfs(rawohlcv_dfs: dict) -> pl.DataFrame:
    """
    @arguments
      rawohlcv_dfs -- see class docstring

    @return
      mergedohlcv_df -- see class docstring
    """
    import logging
    logger = logging.getLogger("merge_df")
    
    # preconditions
    raw_dfs = rawohlcv_dfs
    _verify_pair_strs(raw_dfs)

    # Count total feeds
    total_feeds = sum(len(raw_dfs[exch_str]) for exch_str in raw_dfs.keys())
    logger.info("Merging %d feeds into single dataframe...", total_feeds)

    # initialize merged_df with all timestamps seen
    logger.info("Collecting all timestamps...")
    all_uts_set: set = set()
    for exch_str in raw_dfs.keys():
        for raw_df in raw_dfs[exch_str].values():
            all_uts_set = all_uts_set.union(raw_df["timestamp"].to_list())
    all_uts: list = sorted(all_uts_set)
    logger.info("Found %d unique timestamps", len(all_uts))
    merged_df = pl.DataFrame({"timestamp": all_uts})

    # merge in data from each raw_df. It can handle inconsistent # rows.
    # OPTIMIZATION: Merge all columns from each feed at once instead of one column at a time
    feed_count = 0
    total_cols = sum(len([c for c in raw_df.columns if c != "timestamp"]) 
                     for exch_str in raw_dfs.keys() 
                     for raw_df in rawohlcv_dfs[exch_str].values())
    logger.info("Merging %d columns from %d feeds...", total_cols, total_feeds)
    
    for exch_str in raw_dfs.keys():
        for pair_str, raw_df in rawohlcv_dfs[exch_str].items():
            feed_count += 1
            logger.info("Merging feed %d/%d: %s %s (%d rows)", feed_count, total_feeds, exch_str, pair_str, len(raw_df))
            
            # Prepare all columns from this feed at once
            feed_df = raw_df.clone()
            if feed_df.shape[0] == 0:
                # Empty feed - create null columns for all columns that exist in other feeds
                feed_df = pl.DataFrame({"timestamp": all_uts})
                # Get column names from the original raw_df (even if empty, schema is preserved)
                for raw_col in raw_df.columns:
                    if raw_col != "timestamp":
                        feed_df = feed_df.with_columns(pl.lit(None).alias(raw_col))
            else:
                # CRITICAL: Deduplicate on timestamp before joining to prevent row explosion
                # If there are duplicate timestamps, keep the last row for each timestamp
                # This prevents Cartesian products when joining (which can create millions of rows)
                original_rows = len(feed_df)
                feed_df = feed_df.unique(subset=["timestamp"], keep="last")
                if len(feed_df) < original_rows:
                    logger.warning(
                        "Feed %s %s had %d duplicate timestamps (kept last), reduced from %d to %d rows",
                        exch_str, pair_str, original_rows - len(feed_df), original_rows, len(feed_df)
                    )
            
            # Rename all columns at once (except timestamp)
            rename_map = {}
            for raw_col in feed_df.columns:
                if raw_col == "timestamp":
                    continue
                merged_col = f"{exch_str}:{pair_str}:{raw_col}"
                rename_map[raw_col] = merged_col
            
            if rename_map:
                feed_df = feed_df.rename(rename_map)
                # Select only timestamp + renamed columns to avoid conflicts
                feed_df = feed_df.select(["timestamp"] + list(rename_map.values()))
            
            # Merge entire feed at once using left join (faster than outer join)
            # Since merged_df already has all timestamps, left join is sufficient
            # CRITICAL: feed_df is now guaranteed to have unique timestamps, so join won't create duplicates
            merged_df = merged_df.join(feed_df, on="timestamp", how="left")
    
    logger.info("Merge complete. Final dataframe: %d rows, %d columns", len(merged_df), len(merged_df.columns))

    # order the columns
    merged_df = merged_df.select(_ordered_cols(merged_df.columns))  # type: ignore
    # postconditions, return
    _verify_df_cols(merged_df)
    return merged_df


@enforce_types
def _add_df_col(
    merged_df: Union[pl.DataFrame, None],
    merged_col: str,  # eg "binance:BTC/USDT:close"
    raw_df: pl.DataFrame,
    raw_col: str,  # eg "close"
) -> pl.DataFrame:
    """
    Does polars equivalent of: merged_df[merged_col] = raw_df[raw_col].
    Tuned for this factory, by keeping "timestamp"
    """
    # if raw_df has no rows, then give it many rows with null value
    # (this is needed to avoid issues in df.join() below)
    if raw_df.shape[0] == 0:  # empty
        assert merged_df is not None
        timestamps = merged_df["timestamp"].to_list()
        d = {"timestamp": timestamps, raw_col: [None] * len(timestamps)}
        raw_df = pl.DataFrame(d)

    # newraw_df = copy of raw_df, with raw_col renamed -> merged_col, +timestamp
    newraw_df = raw_df.with_columns(
        pl.col(raw_col).alias(merged_col),
    )
    newraw_df = newraw_df.select(["timestamp", merged_col])

    # now join the cols of newraw_df into merged_df
    if merged_df is None:
        merged_df = newraw_df
    else:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            merged_df = merged_df.join(newraw_df, on="timestamp", how="outer")
        merged_df = merge_cols(merged_df, "timestamp", "timestamp_right")

    # re-order merged_df's columns
    merged_df = merged_df.select(_ordered_cols(merged_df.columns))  # type: ignore

    # postconditions, return
    _verify_df_cols(merged_df)
    return merged_df


@enforce_types
def merge_cols(df: pl.DataFrame, col1: str, col2: str) -> pl.DataFrame:
    """Keep the non-null versions of col1 & col2, in col1. Drop col2."""
    assert col1 in df
    if col2 not in df:
        return df
    n_rows = df.shape[0]
    new_vals = [df[col1][i] or df[col2][i] for i in range(n_rows)]
    df = set_col_values(df, col1, new_vals)
    df = df.drop(col2)
    return df


@enforce_types
def _ordered_cols(merged_cols: List[str]) -> List[str]:
    """Returns in order ["timestamp", item1, item2, item3, ...]"""
    assert "timestamp" in merged_cols
    assert len(set(merged_cols)) == len(merged_cols)

    ordered_cols = []
    ordered_cols += ["timestamp"]
    ordered_cols += [col for col in merged_cols if col != "timestamp"]
    return ordered_cols


@enforce_types
def _verify_df_cols(df: pl.DataFrame):
    assert "timestamp" in df.columns
    assert "datetime" not in df.columns
    for col in df.columns:
        assert "_right" not in col
        assert "_left" not in col
    assert df.columns == _ordered_cols(df.columns)


@enforce_types
def _verify_pair_strs(rawohlcv_dfs):
    for exch_str in rawohlcv_dfs.keys():
        for pair_str in rawohlcv_dfs[exch_str].keys():
            assert "/" in str(pair_str), f"pair_str={pair_str} needs '/'"
