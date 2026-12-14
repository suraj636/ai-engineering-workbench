"""Download the datasets used by the recommendation notebooks.

Movies: Kaggle TMDB 5000 metadata + credits (public mirror).
Books:  Book-Crossing Books.csv + Ratings.csv (public mirror).

Run from the project root:

    python scripts/download_data.py

Files land in ./data and are git-ignored. If a download is interrupted,
rerun the script; existing files with the expected size are skipped.
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"

FILES = [
    (
        "tmdb_5000_movies.csv",
        "https://raw.githubusercontent.com/harshitcodes/tmdb_movie_data_analysis/master/tmdb-5000-movie-dataset/tmdb_5000_movies.csv",
        5_698_602,
    ),
    (
        "tmdb_5000_credits.csv",
        "https://raw.githubusercontent.com/harshitcodes/tmdb_movie_data_analysis/master/tmdb-5000-movie-dataset/tmdb_5000_credits.csv",
        40_044_293,
    ),
    (
        "books.csv",
        "https://raw.githubusercontent.com/svdexe/Book_Recommendation_System/main/Books.csv",
        73_293_635,
    ),
    (
        "ratings.csv",
        "https://raw.githubusercontent.com/svdexe/Book_Recommendation_System/main/Ratings.csv",
        22_633_892,
    ),
]


def download(name: str, url: str, expected: int) -> None:
    target = DATA_DIR / name
    if target.exists() and target.stat().st_size >= expected * 0.98:
        print(f"skip {name} ({target.stat().st_size / 1024 / 1024:.1f} MiB)")
        return
    print(f"download {name} ...")
    tmp = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(url, timeout=120) as response, tmp.open("wb") as out:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
    tmp.replace(target)
    print(f"  {target.stat().st_size / 1024 / 1024:.1f} MiB")


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, url, expected in FILES:
        download(name, url, expected)
    print("Done. Start the studio with: uvicorn app:app --reload")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
