"""Independent fixture verification with stdlib only; no model or user data."""
import csv
from pathlib import Path
from statistics import mean, median

HERE = Path(__file__).resolve().parent

def read(name):
    with (HERE / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))

def main():
    original = read("grades-input.csv")
    seen = set()
    unique = []
    for row in original:
        identity = tuple(row.items())
        if identity not in seen:
            seen.add(identity)
            unique.append(row.copy())
    missing = sum(not row["score"] for row in unique)
    midpoint = median(float(row["score"]) for row in unique if row["score"])
    for row in unique:
        if not row["score"]:
            row["score"] = str(int(midpoint))
    assert unique == read("grades-expected.csv")
    assert (len(original), len(unique), missing, midpoint) == (12, 10, 3, 81)
    assert mean(float(row["score"]) for row in unique) == 80.8
    print("PASS synthetic CSV: 12 -> 10 rows, 3 -> 0 missing, median 81, mean 80.8")

if __name__ == "__main__":
    main()
