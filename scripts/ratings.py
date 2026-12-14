import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from scripts.train import combine_embedding


ROOT = Path(__file__).resolve().parents[1]
RATINGS_DB_PATH = ROOT / "data" / "sanapp-ratings.sqlite3"
SANAPP_USER_ID = "sanapp"
COLLABORATIVE_WEIGHT = 0.7


class RatingsStore:
    def __init__(self, path=RATINGS_DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            with connection:
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS user_ratings (
                        user_id TEXT NOT NULL,
                        movie_id INTEGER NOT NULL,
                        rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY (user_id, movie_id)
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS user_profiles (
                        user_id TEXT PRIMARY KEY,
                        profile_json TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def list_ratings(self, user_id=SANAPP_USER_ID):
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT movie_id, rating
                FROM user_ratings
                WHERE user_id = ?
                ORDER BY movie_id
                """,
                (user_id,),
            ).fetchall()
        return [{"movieId": movie_id, "rating": rating} for movie_id, rating in rows]

    def save_rating_and_profile(self, movie_id, rating, profile, user_id=SANAPP_USER_ID):
        if isinstance(movie_id, bool) or not isinstance(movie_id, int) or movie_id < 1:
            raise ValueError("movieId must be a positive integer")
        if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
            raise ValueError("rating must be an integer from 1 to 5")

        profile_json = json.dumps(profile, ensure_ascii=False, allow_nan=False)
        updated_at = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO user_ratings (user_id, movie_id, rating, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (user_id, movie_id)
                    DO UPDATE SET rating = excluded.rating, updated_at = excluded.updated_at
                    """,
                    (user_id, movie_id, rating, updated_at),
                )
                connection.execute(
                    """
                    INSERT INTO user_profiles (user_id, profile_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT (user_id)
                    DO UPDATE SET profile_json = excluded.profile_json,
                                  updated_at = excluded.updated_at
                    """,
                    (user_id, profile_json, updated_at),
                )

    def get_profile(self, user_id=SANAPP_USER_ID):
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT profile_json FROM user_profiles WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def reset_user(self, user_id=SANAPP_USER_ID):
        with closing(self._connect()) as connection:
            with connection:
                deleted_ratings = connection.execute(
                    "DELETE FROM user_ratings WHERE user_id = ?",
                    (user_id,),
                ).rowcount
                connection.execute(
                    "DELETE FROM user_profiles WHERE user_id = ?",
                    (user_id,),
                )
        return deleted_ratings


def build_user_profile(ratings, movie_points, genre_names, latent_dimensions):
    if not ratings:
        raise ValueError("At least one movie rating is required to build a profile")

    weights = [rating["rating"] - 3 for rating in ratings]
    collaborative_weights = weights if any(weights) else [1 for _ in ratings]

    collaborative = [0.0] * latent_dimensions
    genre_index = {genre: index for index, genre in enumerate(genre_names)}
    content = [0.0] * len(genre_names)
    genre_counts = [0] * len(genre_names)

    for rating, weight, collaborative_weight in zip(ratings, weights, collaborative_weights):
        movie_id = rating["movieId"]
        point = movie_points.get(movie_id)
        if point is None:
            raise ValueError(f"Movie {movie_id} is missing from the Qdrant collection")
        vector = point.get("vector")
        if not isinstance(vector, list) or len(vector) < latent_dimensions:
            raise ValueError(f"Movie {movie_id} has an invalid Qdrant vector")

        for index, value in enumerate(vector[:latent_dimensions]):
            collaborative[index] += value * collaborative_weight
        if weight:
            for genre in point["payload"].get("genres", []):
                index = genre_index.get(genre)
                if index is not None:
                    content[index] += weight
                    genre_counts[index] += 1

    embedding = combine_embedding(collaborative, content, alpha=COLLABORATIVE_WEIGHT)
    signals = [
        {
            "genre": genre,
            "score": round(content[index] / genre_counts[index], 3),
        }
        for index, genre in enumerate(genre_names)
        if genre_counts[index]
    ]
    signals.sort(key=lambda signal: signal["score"], reverse=True)
    rating_distribution = [
        {
            "rating": value,
            "count": sum(1 for entry in ratings if entry["rating"] == value),
        }
        for value in range(1, 6)
    ]

    return {
        "embedding": embedding,
        "genreSignals": signals,
        "ratingCount": len(ratings),
        "averageRating": round(
            sum(entry["rating"] for entry in ratings) / len(ratings),
            2,
        ),
        "ratingDistribution": rating_distribution,
        "watchedMovieIds": sorted(rating["movieId"] for rating in ratings),
    }
