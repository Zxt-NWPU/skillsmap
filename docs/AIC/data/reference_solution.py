"""Reference for the synthetic recording task; not executed by the web product."""
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve().parent

if __name__ == "__main__":
    table = pd.read_csv(HERE / "grades-input.csv")
    table = table.drop_duplicates().copy()
    missing_before = int(table["score"].isna().sum())
    median_score = table["score"].median()
    table["score"] = table["score"].fillna(median_score)
    # Generated files go to the private artifacts tree, never into the dataset.
    output = HERE.parents[2] / "artifacts/reports/aic-recording-reference"
    output.mkdir(parents=True, exist_ok=True)
    table.to_csv(output / "grades-clean.csv", index=False)
    print({"rows": len(table), "missing_before": missing_before,
           "median": float(median_score), "mean": float(table["score"].mean())})
