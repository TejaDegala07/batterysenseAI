"""Leakage-conscious temporal and device-grouped train/test splitters."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(slots=True)
class SplitResult:
    train: pd.DataFrame
    test: pd.DataFrame
    strategy: str
    train_groups: list[str]
    test_groups: list[str]


def split_sessions_chronologically(
    frame: pd.DataFrame,
    *,
    session_col: str = "session_id",
    time_col: str = "recorded_at_battery",
    device_col: str | None = None,
    test_fraction: float = 0.25,
) -> SplitResult:
    """Split complete sessions chronologically so adjacent rows never leak across train/test.

    When multiple devices are present and ``device_col`` is supplied, whole devices are
    held out first before falling back to chronological session splitting within each device.
    """
    if frame.empty:
        return SplitResult(frame.copy(), frame.copy(), "empty", [], [])
    if not 0.0 < test_fraction < 1.0:
        raise ValueError("test_fraction must be between 0 and 1")

    working = frame.copy()
    if time_col in working.columns:
        working["_split_time"] = pd.to_datetime(working[time_col], errors="coerce", utc=True)
    else:
        working["_split_time"] = pd.NaT

    if device_col and device_col in working.columns:
        devices = working[device_col].dropna().astype(str).unique().tolist()
        if len(devices) >= 2:
            n_test_devices = max(1, int(round(len(devices) * test_fraction)))
            n_test_devices = min(n_test_devices, len(devices) - 1)
            device_order = (
                working.dropna(subset=[device_col])
                .groupby(working[device_col].astype(str))["_split_time"]
                .min()
                .sort_values(kind="stable")
                .index.tolist()
            )
            train_devices = device_order[:-n_test_devices]
            test_devices = device_order[-n_test_devices:]
            mask = working[device_col].astype(str).isin(test_devices)
            return SplitResult(
                train=working.loc[~mask].drop(columns=["_split_time"]).reset_index(drop=True),
                test=working.loc[mask].drop(columns=["_split_time"]).reset_index(drop=True),
                strategy="device_grouped_chronological",
                train_groups=train_devices,
                test_groups=test_devices,
            )

    if session_col not in working.columns or working[session_col].isna().all():
        result = split_chronologically(working.drop(columns=["_split_time"]), time_col=time_col, test_fraction=test_fraction)
        return result

    session_order = (
        working.dropna(subset=[session_col])
        .groupby(working[session_col].astype(str))["_split_time"]
        .min()
        .sort_values(kind="stable")
        .index.tolist()
    )
    if len(session_order) < 2:
        return SplitResult(
            train=working.drop(columns=["_split_time"]).reset_index(drop=True),
            test=working.iloc[0:0].drop(columns=["_split_time"]).reset_index(drop=True),
            strategy="single_session_no_holdout",
            train_groups=session_order,
            test_groups=[],
        )

    n_test_sessions = max(1, int(round(len(session_order) * test_fraction)))
    n_test_sessions = min(n_test_sessions, len(session_order) - 1)
    train_sessions = session_order[:-n_test_sessions]
    test_sessions = session_order[-n_test_sessions:]
    test_mask = working[session_col].astype(str).isin(test_sessions)
    return SplitResult(
        train=working.loc[~test_mask].drop(columns=["_split_time"]).reset_index(drop=True),
        test=working.loc[test_mask].drop(columns=["_split_time"]).reset_index(drop=True),
        strategy="session_chronological",
        train_groups=train_sessions,
        test_groups=test_sessions,
    )


def split_chronologically(
    frame: pd.DataFrame,
    *,
    time_col: str = "recorded_at",
    test_fraction: float = 0.25,
) -> SplitResult:
    """Split rows strictly by time ordering without shuffling."""
    if frame.empty:
        return SplitResult(frame.copy(), frame.copy(), "empty", [], [])
    if not 0.0 < test_fraction < 1.0:
        raise ValueError("test_fraction must be between 0 and 1")

    working = frame.copy()
    if time_col in working.columns:
        working["_split_time"] = pd.to_datetime(working[time_col], errors="coerce", utc=True)
        working = working.sort_values("_split_time", kind="stable").drop(columns=["_split_time"])
    working = working.reset_index(drop=True)
    if len(working) < 2:
        return SplitResult(working, working.iloc[0:0].copy(), "insufficient_rows_no_holdout", [], [])
    n_test = max(1, int(round(len(working) * test_fraction)))
    n_test = min(n_test, len(working) - 1)
    split_index = len(working) - n_test
    return SplitResult(
        train=working.iloc[:split_index].reset_index(drop=True),
        test=working.iloc[split_index:].reset_index(drop=True),
        strategy="chronological_rows",
        train_groups=[f"rows_0_{split_index - 1}"],
        test_groups=[f"rows_{split_index}_{len(working) - 1}"],
    )
