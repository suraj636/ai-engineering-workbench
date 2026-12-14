# Recommender Systems (Books & Movies)

Two notebook pipelines plus a browser studio built on the same datasets:

- **Movies** — TMDB 5000 metadata + credits. Tags are built from the overview, genres, keywords, top-3 cast, and director, then `CountVectorizer(max_features=5000)` + cosine similarity (the movie notebook's pipeline).
- **Books** — Book-Crossing ratings. Users with >200 ratings and books with ≥20 ratings are kept (the notebook uses ≥50; relaxed here so more titles, including *Dune*, remain searchable), then item-item cosine similarity over the ratings pivot.

This is a similarity index / collaborative filter, not a trained neural model. The notebooks show the full Kaggle workflow; the app loads the same CSVs.

## Notebooks

- `Movie_Recommender_System.ipynb` — content-based movie recommendations.
- `book-recommender-system.ipynb` — popularity and collaborative-filtering book recommendations.

## Data

The CSVs are not committed. Download them once:

```bash
python scripts/download_data.py
```

That fetches ~137 MB of TMDB 5000 and Book-Crossing CSVs into `data/` (git-ignored). The dataset mirrors are listed in the script.

## Interface

The studio has two tabs and searches the full catalogs on the server:

- **Movies** — search **4,796** titles (TMDB 5000 after cleaning). Pick one or press Enter; recommendations are cosine matches from the notebook's tag pipeline.
- **Books** — search **3,068** rated titles. Recommendations are item-item collaborative matches.
- Titles not in the loaded datasets are accepted as custom titles and return clearly labeled popularity fallback picks.

The interface is a modular bento dashboard on desktop. On phones it switches between **Pick**, **Selected**, and **Picks** panels inside one viewport instead of stacking three long columns.

![Movie recommender: The Dark Knight with Batman recommendations](screenshots/movies.png)

![Book recommender: The Notebook with Nicholas Sparks recommendations](screenshots/books.png)

Run the studio:

```bash
python -m pip install -r requirements.txt
python scripts/download_data.py
uvicorn app:app --reload
```

Open <http://127.0.0.1:8000>. First startup takes roughly 15–20 seconds while the similarity matrices are built.

*The screenshots use the downloaded TMDB 5000 and Book-Crossing datasets. The notebook pipelines are the reference implementation; no neural model is trained.*
