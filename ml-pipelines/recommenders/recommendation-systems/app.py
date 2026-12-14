"""Recommendation Studio: the notebook pipelines behind a small browser app.

Movies: TMDB 5000 metadata + credits, CountVectorizer over overview/genres/
keywords/cast/crew, cosine similarity (the movie notebook's pipeline).

Books: Book-Crossing Books.csv + Ratings.csv, users with >200 ratings, books
with >=20 ratings (the notebook uses >=50; relaxed so titles like Dune remain),
item-item cosine similarity over the ratings pivot (the book notebook's
collaborative-filtering pipeline).

The CSVs are not committed. Fetch them with:

    python scripts/download_data.py

Then run:

    uvicorn app:app --reload
"""

from __future__ import annotations

import ast
import html
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.metrics.pairwise import cosine_similarity

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
FRONTEND_DIR = BASE_DIR / "frontend"

COLORS = ["#ff4d00", "#6c4cf1", "#b9e62e", "#ffc700", "#ff7ab8", "#2dd4bf"]


def _require(name: str) -> Path:
    path = DATA_DIR / name
    if not path.exists():
        raise RuntimeError(
            f"Missing {path}. Run `python scripts/download_data.py` first."
        )
    return path


def _names(value: object, limit: int | None = None) -> list[str]:
    try:
        items = ast.literal_eval(str(value))
    except (ValueError, SyntaxError):
        return []
    names = [
        str(item.get("name", "")).strip()
        for item in items
        if isinstance(item, dict) and item.get("name")
    ]
    if limit is not None:
        names = names[:limit]
    return names


def _directors(value: object) -> list[str]:
    try:
        items = ast.literal_eval(str(value))
    except (ValueError, SyntaxError):
        return []
    return [
        str(item.get("name", "")).strip()
        for item in items
        if isinstance(item, dict) and item.get("job") == "Director"
    ]


def _collapse(values: list[str]) -> list[str]:
    return [value.replace(" ", "") for value in values if value]


def _color(key: str) -> str:
    return COLORS[sum(ord(char) for char in key) % len(COLORS)]


def _year(value: object) -> str:
    text = str(value)
    return text[:4] if len(text) >= 4 and text[:4].isdigit() else "—"


# ---------------------------------------------------------------- movies

def _load_movies():
    movies = pd.read_csv(_require("tmdb_5000_movies.csv"))
    credits = pd.read_csv(_require("tmdb_5000_credits.csv"))
    movies = movies.merge(credits, on="title")
    movies = movies[
        [
            "movie_id", "title", "overview", "genres", "keywords", "cast",
            "crew", "popularity", "vote_average", "vote_count", "release_date",
        ]
    ].dropna()
    movies = movies.drop_duplicates("title").reset_index(drop=True)

    movies["genre_list"] = movies["genres"].apply(_names)
    movies["keyword_list"] = movies["keywords"].apply(_names)
    movies["cast_list"] = movies["cast"].apply(lambda value: _names(value, 3))
    movies["director_list"] = movies["crew"].apply(_directors)
    movies["tag_text"] = movies.apply(
        lambda row: " ".join(
            str(row["overview"]).split()
            + _collapse(row["genre_list"])
            + _collapse(row["keyword_list"])
            + _collapse(row["cast_list"])
            + _collapse(row["director_list"])
        ),
        axis=1,
    )

    vectorizer = CountVectorizer(max_features=5000, stop_words="english")
    matrix = vectorizer.fit_transform(movies["tag_text"])
    similarity = cosine_similarity(matrix).astype("float32")

    by_id = {str(row["movie_id"]): index for index, row in movies.iterrows()}
    return movies, similarity, by_id


# ---------------------------------------------------------------- books

def _load_books():
    books = pd.read_csv(
        _require("books.csv"),
        encoding="latin-1",
        on_bad_lines="skip",
        low_memory=False,
    )
    ratings = pd.read_csv(
        _require("ratings.csv"),
        encoding="latin-1",
        on_bad_lines="skip",
        low_memory=False,
    )
    merged = ratings.merge(books, on="ISBN")

    # The notebook uses >200 ratings per user and >=50 per book. Keep the user
    # threshold and relax the book threshold so more than 700 titles (and Dune)
    # remain searchable.
    user_counts = merged.groupby("User-ID").count()["Book-Rating"]
    active_users = user_counts[user_counts > 200].index
    filtered = merged[merged["User-ID"].isin(active_users)]

    book_counts = filtered.groupby("Book-Title").count()["Book-Rating"]
    famous_books = book_counts[book_counts >= 20].index
    final = filtered[filtered["Book-Title"].isin(famous_books)]

    pivot = final.pivot_table(
        index="Book-Title", columns="User-ID", values="Book-Rating"
    ).fillna(0)
    similarity = cosine_similarity(pivot.values).astype("float32")

    # Explicit ratings only (Book-Rating > 0) for the displayed average/count;
    # implicit zero entries still stay in the collaborative matrix.
    explicit = final[final["Book-Rating"] > 0]
    stats = explicit.groupby("Book-Title")["Book-Rating"].agg(["count", "mean"])
    stats = stats.reindex(pivot.index).fillna(0)
    meta = (
        final.drop_duplicates("Book-Title")
        .set_index("Book-Title")[["Book-Author"]]
    )
    titles = list(pivot.index)
    by_index = {str(index): title for index, title in enumerate(titles)}
    index_by_title = {}
    for index, title in enumerate(titles):
        raw = str(title).casefold()
        pretty = html.unescape(str(title)).casefold()
        index_by_title[raw] = index
        index_by_title[pretty] = index
    return titles, similarity, stats, meta, by_index, index_by_title


print("Loading TMDB 5000 and Book-Crossing data ...")
MOVIES, MOVIE_SIM, MOVIE_INDEX = _load_movies()
BOOK_TITLES, BOOK_SIM, BOOK_STATS, BOOK_META, BOOK_BY_ID, BOOK_INDEX = _load_books()
print(
    f"Ready: {len(MOVIES):,} movies · {len(BOOK_TITLES):,} rated books"
)


# ---------------------------------------------------------------- cards

def _movie_card(index: int) -> dict:
    movie = MOVIES.iloc[index]
    genres = movie["genre_list"][:3]
    title = html.unescape(str(movie["title"]))
    return {
        "id": str(movie["movie_id"]),
        "title": title,
        "meta": f"{_year(movie['release_date'])} · {float(movie['vote_average']):.1f}★",
        "tags": genres,
        "initial": title[0].upper(),
        "color": _color(str(movie["movie_id"])),
    }


def _movie_selected(index: int) -> dict:
    movie = MOVIES.iloc[index]
    card = _movie_card(index)
    card["description"] = html.unescape(str(movie["overview"]))
    card["custom"] = False
    return card


def _book_card(index: int) -> dict:
    title = html.unescape(str(BOOK_TITLES[index]))
    stats = BOOK_STATS.loc[BOOK_TITLES[index]]
    author = html.unescape(str(BOOK_META.loc[BOOK_TITLES[index], "Book-Author"]))
    return {
        "id": str(index),
        "title": title,
        "meta": f"{author} · {float(stats['mean']):.1f}★ ({int(stats['count'])})",
        "tags": [f"{int(stats['count']):,} ratings", "book-crossing"],
        "initial": title[0].upper(),
        "color": _color(str(index)),
    }


def _book_selected(index: int) -> dict:
    raw_title = BOOK_TITLES[index]
    stats = BOOK_STATS.loc[raw_title]
    title = html.unescape(str(raw_title))
    author = html.unescape(str(BOOK_META.loc[raw_title, "Book-Author"]))
    card = _book_card(index)
    card["description"] = (
        f"By {author}. {float(stats['mean']):.1f}★ from "
        f"{int(stats['count']):,} Book-Crossing ratings. Recommendations use "
        "item-item collaborative filtering over the ratings matrix."
    )
    card["custom"] = False
    return card


def _movie_title_index(title: str) -> int | None:
    exact = MOVIES.index[MOVIES["title"].str.casefold() == title.casefold()]
    return int(exact[0]) if len(exact) else None


def _movie_recommendations(index: int) -> list[dict]:
    scores = MOVIE_SIM[index]
    order = np.argsort(-scores)
    candidates = [int(i) for i in order if int(i) != index][:6]
    top = float(scores[candidates[0]]) or 1.0
    results = []
    for candidate in candidates:
        score = float(scores[candidate])
        card = _movie_card(candidate)
        card["score"] = round(score, 5)
        card["match"] = round(62 + 37 * (score / top))
        card["reason"] = "similar themes" if score >= 0.15 else "popular pick"
        results.append(card)
    return results


def _book_recommendations(index: int) -> list[dict]:
    scores = BOOK_SIM[index]
    order = np.argsort(-scores)
    candidates = [int(i) for i in order if int(i) != index][:6]
    top = float(scores[candidates[0]]) or 1.0
    results = []
    for candidate in candidates:
        score = float(scores[candidate])
        card = _book_card(candidate)
        card["score"] = round(score, 5)
        card["match"] = round(62 + 37 * (score / top))
        card["reason"] = "readers also liked" if score >= 0.05 else "popular with readers"
        results.append(card)
    return results


def _popular_movies() -> list[dict]:
    ordered = MOVIES.sort_values("vote_count", ascending=False).head(6)
    top = float(ordered.iloc[0]["vote_count"]) or 1.0
    results = []
    for index, movie in ordered.iterrows():
        card = _movie_card(int(index))
        card["match"] = round(64 + 33 * (float(movie["vote_count"]) / top))
        card["score"] = round(float(movie["vote_count"]) / top, 4)
        card["reason"] = "popular pick"
        results.append(card)
    return results


def _popular_books() -> list[dict]:
    ordered = BOOK_STATS.sort_values("count", ascending=False).head(6)
    top = float(ordered.iloc[0]["count"]) or 1.0
    results = []
    for title, stats in ordered.iterrows():
        index = BOOK_INDEX[str(title).casefold()]
        card = _book_card(index)
        card["match"] = round(64 + 33 * (float(stats["count"]) / top))
        card["score"] = round(float(stats["count"]) / top, 4)
        card["reason"] = "popular with readers"
        results.append(card)
    return results


def _custom_card(kind: str, title: str) -> dict:
    noun = "movie" if kind == "movies" else "book"
    return {
        "id": "custom",
        "title": title,
        "meta": "custom title · real dataset",
        "tags": ["fallback picks"],
        "initial": title[0].upper(),
        "color": _color(title),
        "custom": True,
        "description": (
            f"“{title}” is not in the loaded {noun} catalog, so there is no "
            "metadata to score. These are the most popular catalog titles; "
            "add the item to the dataset for a true content/collaborative match."
        ),
    }


# ---------------------------------------------------------------- app

app = FastAPI(
    title="Recommendation Studio",
    description="TMDB 5000 content-based movies and Book-Crossing collaborative books.",
    version="0.2.0",
)

META = {
    "mode": "real",
    "movies": {"name": "TMDB 5000", "count": int(len(MOVIES))},
    "books": {"name": "Book-Crossing", "count": int(len(BOOK_TITLES))},
}


@app.get("/api/meta")
def meta() -> dict:
    return META


@app.get("/api/catalog/{kind}")
def catalog(kind: str, q: str = "", limit: int = 40) -> dict:
    limit = max(1, min(100, limit))
    query = q.strip()
    if kind == "movies":
        if query:
            mask = MOVIES["title"].str.contains(query, case=False, regex=False, na=False)
            subset = MOVIES[mask].sort_values("vote_count", ascending=False).head(limit)
        else:
            subset = MOVIES.sort_values("vote_count", ascending=False).head(limit)
        items = [_movie_card(int(index)) for index in subset.index]
        return {
            "kind": kind,
            "dataset": META["movies"],
            "total": int(len(MOVIES)),
            "items": items,
        }

    if kind == "books":
        if query:
            needle = query.casefold()
            matches = [
                title
                for title in BOOK_TITLES
                if needle in html.unescape(str(title)).casefold()
            ]
            matches.sort(
                key=lambda title: (
                    int(BOOK_STATS.loc[title, "count"]),
                    float(BOOK_STATS.loc[title, "mean"]),
                ),
                reverse=True,
            )
            titles = matches[:limit]
        else:
            titles = list(BOOK_STATS.sort_values("count", ascending=False).head(limit).index)
        items = [_book_card(BOOK_INDEX[str(title).casefold()]) for title in titles]
        return {
            "kind": kind,
            "dataset": META["books"],
            "total": int(len(BOOK_TITLES)),
            "items": items,
        }

    raise HTTPException(status_code=404, detail="kind must be movies or books")


@app.get("/api/custom/{kind}")
def custom_recommend(kind: str, title: str) -> dict:
    title = title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="title cannot be empty")
    if len(title) > 100:
        raise HTTPException(status_code=400, detail="title is too long")

    if kind == "movies":
        index = _movie_title_index(title)
        if index is not None:
            return recommend("movies", str(MOVIES.iloc[index]["movie_id"]))
        return {
            "kind": kind,
            "custom": True,
            "selected": _custom_card(kind, title),
            "recommendations": _popular_movies(),
        }
    if kind == "books":
        index = BOOK_INDEX.get(title.casefold())
        if index is not None:
            return recommend("books", str(index))
        return {
            "kind": kind,
            "custom": True,
            "selected": _custom_card(kind, title),
            "recommendations": _popular_books(),
        }
    raise HTTPException(status_code=404, detail="kind must be movies or books")


@app.get("/api/recommend/{kind}/{item_id}")
def recommend(kind: str, item_id: str) -> dict:
    if kind == "movies":
        index = MOVIE_INDEX.get(str(item_id))
        if index is None:
            raise HTTPException(status_code=404, detail="movie not found")
        return {
            "kind": kind,
            "selected": _movie_selected(index),
            "recommendations": _movie_recommendations(index),
        }
    if kind == "books":
        try:
            index = int(item_id)
        except ValueError:
            index = BOOK_INDEX.get(item_id.casefold())
        if index is None or not 0 <= int(index) < len(BOOK_TITLES):
            raise HTTPException(status_code=404, detail="book not found")
        index = int(index)
        return {
            "kind": kind,
            "selected": _book_selected(index),
            "recommendations": _book_recommendations(index),
        }
    raise HTTPException(status_code=404, detail="kind must be movies or books")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="static")
