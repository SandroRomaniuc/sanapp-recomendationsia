import csv
import io
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.request
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
MOVIELENS_DIR = DATA_DIR / "ml-latest-small"
MODEL_PATH = DATA_DIR / "movie-model.json"
DATASET_URL = "https://files.grouplens.org/datasets/movielens/ml-latest-small.zip"
COLLECTION_NAME = "movielens_movies"
QDRANT_URL = os.environ.get("QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
QDRANT_API_KEY = os.environ.get("QDRANT_API_KEY", "").strip()
LATENT_DIMENSIONS = 32
EPOCHS = 10
UPSERT_BATCH_SIZE = 200


class QdrantError(RuntimeError):
    pass


def normalize_vector(values):
    norm = math.sqrt(sum(value * value for value in values))
    if norm == 0:
        return [0.0 for _ in values]
    return [value / norm for value in values]


def combine_embedding(collaborative, content, alpha=0.7):
    if not 0 <= alpha <= 1:
        raise ValueError("alpha must be between 0 and 1")
    collaborative_weight = math.sqrt(alpha)
    content_weight = math.sqrt(1 - alpha)
    return (
        [value * collaborative_weight for value in normalize_vector(collaborative)]
        + [value * content_weight for value in normalize_vector(content)]
    )


def train_factors(ratings, user_ids, movie_ids, rank=LATENT_DIMENSIONS, epochs=EPOCHS):
    if not ratings:
        raise ValueError("The MovieLens ratings file is empty")
    if rank < 1 or epochs < 1:
        raise ValueError("rank and epochs must be positive")

    user_index = {user_id: index for index, user_id in enumerate(user_ids)}
    movie_index = {movie_id: index for index, movie_id in enumerate(movie_ids)}
    rng = random.Random(42)
    user_factors = [
        [rng.uniform(-0.05, 0.05) for _ in range(rank)]
        for _ in user_ids
    ]
    movie_factors = [
        [rng.uniform(-0.05, 0.05) for _ in range(rank)]
        for _ in movie_ids
    ]
    user_bias = [0.0 for _ in user_ids]
    movie_bias = [0.0 for _ in movie_ids]
    mean_rating = sum(rating for _, _, rating in ratings) / len(ratings)
    learning_rate = 0.015
    regularization = 0.05
    order = list(range(len(ratings)))

    for _ in range(epochs):
        rng.shuffle(order)
        for rating_index in order:
            user_id, movie_id, rating = ratings[rating_index]
            user_position = user_index[user_id]
            movie_position = movie_index[movie_id]
            user_vector = user_factors[user_position]
            movie_vector = movie_factors[movie_position]

            prediction = mean_rating + user_bias[user_position] + movie_bias[movie_position]
            prediction += sum(
                user_value * movie_value
                for user_value, movie_value in zip(user_vector, movie_vector)
            )
            error = rating - prediction
            user_bias[user_position] += learning_rate * (
                error - regularization * user_bias[user_position]
            )
            movie_bias[movie_position] += learning_rate * (
                error - regularization * movie_bias[movie_position]
            )

            for factor_index in range(rank):
                old_user_value = user_vector[factor_index]
                old_movie_value = movie_vector[factor_index]
                user_vector[factor_index] += learning_rate * (
                    error * old_movie_value - regularization * old_user_value
                )
                movie_vector[factor_index] += learning_rate * (
                    error * old_user_value - regularization * old_movie_value
                )

    return {
        "users": {
            user_id: user_factors[index]
            for index, user_id in enumerate(user_ids)
        },
        "movies": {
            movie_id: movie_factors[index]
            for index, movie_id in enumerate(movie_ids)
        },
        "meanRating": mean_rating,
        "userBias": {
            user_id: user_bias[index]
            for index, user_id in enumerate(user_ids)
        },
        "movieBias": {
            movie_id: movie_bias[index]
            for index, movie_id in enumerate(movie_ids)
        },
    }


def build_genre_profiles(ratings, movies, genre_names):
    genre_index = {genre: index for index, genre in enumerate(genre_names)}
    profiles = defaultdict(lambda: [0.0] * len(genre_names))
    watched = defaultdict(set)

    for user_id, movie_id, rating in ratings:
        watched[user_id].add(movie_id)
        if rating < 4.0:
            continue
        for genre in movies[movie_id]["genres"]:
            if genre in genre_index:
                profiles[user_id][genre_index[genre]] += rating - 3.0

    normalized_profiles = {
        user_id: normalize_vector(profile)
        for user_id, profile in profiles.items()
    }
    return normalized_profiles, dict(watched)


def qdrant_request(method, path, payload=None):
    if not QDRANT_API_KEY:
        raise QdrantError("QDRANT_API_KEY is required to connect to Qdrant.")

    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"api-key": QDRANT_API_KEY}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        f"{QDRANT_URL}{path}",
        data=data,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise QdrantError(f"Qdrant returned HTTP {error.code}: {detail}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise QdrantError(f"Cannot reach Qdrant at {QDRANT_URL}: {error}") from error


def wait_for_qdrant(timeout_seconds=45):
    if not QDRANT_API_KEY:
        raise QdrantError("QDRANT_API_KEY is required to connect to Qdrant.")

    deadline = time.monotonic() + timeout_seconds
    while True:
        try:
            qdrant_request("GET", "/")
            return
        except QdrantError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def ensure_dataset():
    required_files = ("movies.csv", "ratings.csv")
    if all((MOVIELENS_DIR / name).is_file() for name in required_files):
        return

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    print("Baixando MovieLens latest-small do GroupLens…", flush=True)
    request = urllib.request.Request(DATASET_URL, headers={"User-Agent": "CineVetores/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            archive_bytes = response.read()
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError(f"Não foi possível baixar o conjunto MovieLens: {error}") from error

    MOVIELENS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            for filename in required_files:
                member = f"ml-latest-small/{filename}"
                with archive.open(member) as source:
                    (MOVIELENS_DIR / filename).write_bytes(source.read())
    except (KeyError, zipfile.BadZipFile) as error:
        raise RuntimeError("O arquivo baixado não contém os CSVs esperados do MovieLens") from error
    print(f"Dados prontos em {MOVIELENS_DIR.relative_to(ROOT)}", flush=True)


def load_dataset():
    with (MOVIELENS_DIR / "movies.csv").open(newline="", encoding="utf-8") as file:
        movies = {}
        for row in csv.DictReader(file):
            movie_id = int(row["movieId"])
            genres = [
                genre
                for genre in row["genres"].split("|")
                if genre and genre != "(no genres listed)"
            ]
            movies[movie_id] = {
                "movieId": movie_id,
                "title": row["title"],
                "genres": genres,
            }

    with (MOVIELENS_DIR / "ratings.csv").open(newline="", encoding="utf-8") as file:
        ratings = [
            (int(row["userId"]), int(row["movieId"]), float(row["rating"]))
            for row in csv.DictReader(file)
        ]

    genre_names = sorted({
        genre
        for movie in movies.values()
        for genre in movie["genres"]
    })
    return movies, ratings, genre_names


def create_collection(vector_size):
    collections = qdrant_request("GET", "/collections")["result"]["collections"]
    if any(collection["name"] == COLLECTION_NAME for collection in collections):
        qdrant_request("DELETE", f"/collections/{COLLECTION_NAME}")
    qdrant_request(
        "PUT",
        f"/collections/{COLLECTION_NAME}",
        {"vectors": {"size": vector_size, "distance": "Cosine"}},
    )


def index_movies(movies, movie_factors, genre_names, rating_summaries):
    genre_index = {genre: index for index, genre in enumerate(genre_names)}
    vector_size = LATENT_DIMENSIONS + len(genre_names)
    create_collection(vector_size)
    movie_ids = sorted(movies)

    for offset in range(0, len(movie_ids), UPSERT_BATCH_SIZE):
        points = []
        for movie_id in movie_ids[offset:offset + UPSERT_BATCH_SIZE]:
            movie = movies[movie_id]
            content_vector = [0.0] * len(genre_names)
            for genre in movie["genres"]:
                content_vector[genre_index[genre]] = 1.0
            average_rating, rating_count = rating_summaries.get(movie_id, (0.0, 0))
            points.append({
                "id": movie_id,
                "vector": combine_embedding(movie_factors[movie_id], content_vector),
                "payload": {
                    **movie,
                    "averageRating": round(average_rating, 3),
                    "ratingCount": rating_count,
                },
            })
        qdrant_request(
            "PUT",
            f"/collections/{COLLECTION_NAME}/points?wait=true",
            {"points": points},
        )
        print(f"Indexados {min(offset + len(points), len(movie_ids))}/{len(movie_ids)} filmes", flush=True)


def main():
    ensure_dataset()
    movies, ratings, genre_names = load_dataset()
    user_ids = sorted({user_id for user_id, _, _ in ratings})
    movie_ids = sorted(movies)

    print(
        f"Treinando {LATENT_DIMENSIONS} fatores com {len(ratings)} avaliações…",
        flush=True,
    )
    factors = train_factors(ratings, user_ids, movie_ids)
    profiles, watched = build_genre_profiles(ratings, movies, genre_names)

    rating_totals = defaultdict(lambda: [0.0, 0])
    for _, movie_id, rating in ratings:
        rating_totals[movie_id][0] += rating
        rating_totals[movie_id][1] += 1
    rating_summaries = {
        movie_id: (total / count, count)
        for movie_id, (total, count) in rating_totals.items()
    }

    user_records = []
    for user_id in user_ids:
        user_records.append({
            "id": user_id,
            "ratingsCount": len(watched[user_id]),
            "embedding": combine_embedding(
                factors["users"][user_id],
                profiles.get(user_id, [0.0] * len(genre_names)),
            ),
            "watchedMovieIds": sorted(watched[user_id]),
        })

    wait_for_qdrant()
    MODEL_PATH.unlink(missing_ok=True)
    index_movies(movies, factors["movies"], genre_names, rating_summaries)
    model = {
        "source": "MovieLens latest-small",
        "trainedAt": datetime.now(timezone.utc).isoformat(),
        "latentDimensions": LATENT_DIMENSIONS,
        "genres": genre_names,
        "ratingsCount": len(ratings),
        "movieCount": len(movies),
        "users": user_records,
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_PATH.write_text(json.dumps(model, ensure_ascii=False), encoding="utf-8")
    print(
        f"Treinamento concluído: {len(user_records)} usuários, "
        f"{len(movies)} filmes e {len(ratings)} avaliações.",
        flush=True,
    )
    print(f"Modelo local salvo em {MODEL_PATH.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, QdrantError, zipfile.BadZipFile) as error:
        print(f"Falha no treinamento: {error}", file=sys.stderr)
        sys.exit(1)
