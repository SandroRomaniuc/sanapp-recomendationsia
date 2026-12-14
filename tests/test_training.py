import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from scripts.ratings import RatingsStore, build_user_profile
from scripts.train import (
    QdrantError,
    build_genre_profiles,
    combine_embedding,
    qdrant_request,
    train_factors,
)


class TrainingTests(unittest.TestCase):
    @patch("scripts.train.urllib.request.urlopen")
    def test_qdrant_requests_require_and_send_api_key(self, mock_urlopen):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b"{}"
        mock_urlopen.return_value = response

        with patch("scripts.train.QDRANT_API_KEY", ""):
            with self.assertRaisesRegex(QdrantError, "QDRANT_API_KEY is required"):
                qdrant_request("GET", "/")
        mock_urlopen.assert_not_called()

        with patch("scripts.train.QDRANT_API_KEY", "local-test-key"):
            qdrant_request("GET", "/")

        request = mock_urlopen.call_args.args[0]
        self.assertEqual(request.get_header("Api-key"), "local-test-key")

    def test_combine_embedding_normalizes_and_joins_both_signals(self):
        embedding = combine_embedding([3.0, 4.0], [0.0, 2.0], alpha=0.7)

        self.assertEqual(len(embedding), 4)
        self.assertTrue(all(math.isfinite(value) for value in embedding))
        self.assertAlmostEqual(sum(value * value for value in embedding), 1.0)
        self.assertNotEqual(embedding[:2], [0.0, 0.0])
        self.assertNotEqual(embedding[2:], [0.0, 0.0])

    def test_factor_training_is_deterministic_and_returns_expected_shapes(self):
        ratings = [(1, 10, 5.0), (1, 11, 1.0), (2, 10, 4.0), (2, 11, 2.0)]

        first = train_factors(ratings, [1, 2], [10, 11], rank=4, epochs=3)
        second = train_factors(ratings, [1, 2], [10, 11], rank=4, epochs=3)

        self.assertEqual(first, second)
        self.assertEqual(len(first["users"][1]), 4)
        self.assertEqual(len(first["movies"][10]), 4)
        self.assertTrue(all(math.isfinite(value) for vector in first["users"].values() for value in vector))

    def test_genre_profiles_use_positive_ratings_and_track_seen_movies(self):
        ratings = [(1, 10, 5.0), (1, 11, 2.0), (2, 11, 4.5)]
        movies = {
            10: {"genres": ["Drama"]},
            11: {"genres": ["Comedy"]},
        }

        profiles, watched = build_genre_profiles(ratings, movies, ["Comedy", "Drama"])

        self.assertGreater(profiles[1][1], profiles[1][0])
        self.assertEqual(profiles[2], [1.0, 0.0])
        self.assertEqual(watched[1], {10, 11})

    def test_user_profile_updates_from_ratings_and_returns_genre_signals(self):
        ratings = [
            {"movieId": 10, "rating": 5},
            {"movieId": 11, "rating": 1},
        ]
        points = {
            10: {"vector": [0.5, 0.0, 0.0, 0.5], "payload": {"genres": ["Drama"]}},
            11: {"vector": [0.0, 0.5, 0.5, 0.0], "payload": {"genres": ["Comedy"]}},
        }

        profile = build_user_profile(ratings, points, ["Comedy", "Drama"], 2)

        self.assertEqual(profile["ratingCount"], 2)
        self.assertEqual(profile["averageRating"], 3.0)
        self.assertEqual(profile["ratingDistribution"], [
            {"rating": 1, "count": 1},
            {"rating": 2, "count": 0},
            {"rating": 3, "count": 0},
            {"rating": 4, "count": 0},
            {"rating": 5, "count": 1},
        ])
        self.assertEqual(profile["watchedMovieIds"], [10, 11])
        self.assertEqual(len(profile["embedding"]), 4)
        self.assertEqual(profile["genreSignals"][0]["genre"], "Drama")
        self.assertGreater(profile["genreSignals"][0]["score"], 0)
        self.assertLess(profile["genreSignals"][1]["score"], 0)

    def test_rating_store_persists_ratings_and_updated_profile(self):
        with TemporaryDirectory() as temp_dir:
            store = RatingsStore(Path(temp_dir) / "ratings.sqlite3")
            profile = {
                "embedding": [0.1, 0.2],
                "genreSignals": [{"genre": "Drama", "score": 2.0}],
                "ratingCount": 1,
                "watchedMovieIds": [10],
            }

            store.save_rating_and_profile(10, 5, profile)

            self.assertEqual(store.list_ratings(), [{"movieId": 10, "rating": 5}])
            self.assertEqual(store.get_profile(), profile)

            updated_profile = {**profile, "ratingCount": 2, "watchedMovieIds": [10, 11]}
            store.save_rating_and_profile(11, 4, updated_profile)
            self.assertEqual(store.list_ratings(), [
                {"movieId": 10, "rating": 5},
                {"movieId": 11, "rating": 4},
            ])
            self.assertEqual(store.get_profile()["ratingCount"], 2)

    def test_rating_store_rejects_ratings_outside_one_to_five(self):
        with TemporaryDirectory() as temp_dir:
            store = RatingsStore(Path(temp_dir) / "ratings.sqlite3")

            with self.assertRaises(ValueError):
                store.save_rating_and_profile(10, 6, {})

    def test_rating_store_replaces_a_previous_rating_for_the_same_movie(self):
        with TemporaryDirectory() as temp_dir:
            store = RatingsStore(Path(temp_dir) / "ratings.sqlite3")
            profile = {"embedding": [1.0], "genreSignals": [], "ratingCount": 1}

            store.save_rating_and_profile(10, 5, profile)
            store.save_rating_and_profile(10, 2, profile)

            self.assertEqual(store.list_ratings(), [{"movieId": 10, "rating": 2}])

    def test_neutral_ratings_do_not_create_genre_preference_signals(self):
        profile = build_user_profile(
            [{"movieId": 10, "rating": 3}],
            {10: {"vector": [1.0, 0.0], "payload": {"genres": ["Drama"]}}},
            ["Drama"],
            1,
        )

        self.assertEqual(profile["genreSignals"], [])
        self.assertEqual(profile["ratingCount"], 1)


if __name__ == "__main__":
    unittest.main()
