import os
import time
import pandas as pd
from api_scraping.jobs.fetch_groups import fetch_students_for_classgroup

print(os.getcwd())
INPUT_CLASSGROUPS_CSV = "data/unique_classgroups_usable_copy.csv"
FILLED_CSV = "data/filled_classgroups.csv"
OUT_CSV = "data/GSCHB_Students.csv"
SLEEP_SECONDS = 0.65


def read_unique_ids(path: str) -> list[str]:
    df = pd.read_csv(path, dtype=str)
    col = "Classgroups" if "Classgroups" in df.columns else "Classgroup"
    ids = (
        df[col].dropna().astype(str).str.strip().unique().tolist()
    )
    return ids

def read_filled_ids(path: str) -> set[str]:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return set()
    df = pd.read_csv(path, dtype=str)
    if "Classgroup" not in df.columns:
        raise ValueError(f"{path} must have header 'Classgroup'")
    return set(df["Classgroup"].dropna().astype(str).str.strip().tolist())

def append_rows(df: pd.DataFrame, path: str):
    df.to_csv(path, mode="a", index=False, header=False)

def append_filled_id(classgroup: str, path: str):
    pd.DataFrame([{"Classgroup": classgroup}]).to_csv(
        path, mode="a", index=False, header=False
    )

def remove_ids_from_input(path: str, ids_to_remove: list[str]) -> int:
    if not ids_to_remove:
        return 0
    df = pd.read_csv(path, dtype=str)
    col = "Classgroups" if "Classgroups" in df.columns else "Classgroup"
    before = len(df)
    df[col] = df[col].astype(str).str.strip()
    df = df[~df[col].isin(set(ids_to_remove))]
    df.to_csv(path, index=False)
    return before - len(df)

def main():
    all_ids = read_unique_ids(INPUT_CLASSGROUPS_CSV)
    done = read_filled_ids(FILLED_CSV)

    to_process = [cid for cid in all_ids if cid not in done]
    if not to_process:
        print("Nothing to do. All classgroups already processed.")
        return

    print(f"Processing {len(to_process)} classgroups (skipping {len(done)} already filled).")

    BATCH_SIZE = 10
    total = len(to_process)

    saved_total = 0
    empty_total = 0
    error_total = 0

    for start in range(0, total, BATCH_SIZE):
        batch = to_process[start:start + BATCH_SIZE]
        print(f"\n=== Processing batch {start // BATCH_SIZE + 1} ({len(batch)} items) ===")

        empty_ids = []

        for i, classgroup in enumerate(batch, start=start + 1):
            try:
                df = fetch_students_for_classgroup(classgroup)
            except Exception as e:
                print(f"[{i}/{total}] ❌ Unexpected error for {classgroup}: {e}")
                error_total += 1
                print(f"   Sleeping {SLEEP_SECONDS}s before next request...")
                time.sleep(SLEEP_SECONDS)
                continue

            if df is not None and not df.empty:
                append_rows(df, OUT_CSV)
                append_filled_id(classgroup, FILLED_CSV)
                saved_total += len(df)
                print(f"[{i}/{total}] Saved {len(df)} students for {classgroup}.")
            else:
                print(f"[{i}/{total}] ⚠️ No students for {classgroup}.")
                empty_ids.append(str(classgroup))
                empty_total += 1

            print(f"   Sleeping {SLEEP_SECONDS}s before next request...")
            time.sleep(SLEEP_SECONDS)

        if empty_ids:
            removed = remove_ids_from_input(INPUT_CLASSGROUPS_CSV, empty_ids)
            print(f"Removed {removed} empty classgroups from input after batch {start // BATCH_SIZE + 1}.")
        else:
            print("No empty classgroups to remove in this batch.")

    print(f"\nAll batches completed. Summary → saved_rows={saved_total}, empty_ids={empty_total}, errors={error_total}")



if __name__ == "__main__":
    main()
