"""Compare LangSmith CSV exports without modifying either source file."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pandas as pd


def uuid7_timestamp(run_id: str) -> datetime:
    """Extract the UTC creation time embedded in a UUIDv7 run ID."""
    value = UUID(run_id)
    if value.version != 7:
        raise ValueError(f"{run_id} is not a UUIDv7.")
    milliseconds = value.int >> 80
    return datetime.fromtimestamp(milliseconds / 1_000, tz=UTC)


def summarise(path: Path) -> dict[str, object]:
    df = pd.read_csv(path)
    if "run_id" not in df.columns:
        raise ValueError(f"{path} does not contain a run_id column.")

    timestamps = df["run_id"].dropna().map(uuid7_timestamp)
    return {
        "file": path.name,
        "rows": len(df),
        "started": timestamps.min(),
        "finished": timestamps.max(),
        "errors": df["error"].notna().sum() if "error" in df else "n/a",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs=2, type=Path)
    args = parser.parse_args()

    summaries = sorted((summarise(path) for path in args.files), key=lambda item: item["started"])
    for summary in summaries:
        print(
            f"{summary['file']}: {summary['rows']} rows, "
            f"started {summary['started']}, last run ID {summary['finished']}, "
            f"non-null errors {summary['errors']}"
        )
    print(f"\nStarted first: {summaries[0]['file']}")


if __name__ == "__main__":
    main()
