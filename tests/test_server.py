import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
from unittest.mock import patch

import server
from scripts.ratings import RatingsStore


class RatingResetApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.store = RatingsStore(Path(self.temp_dir.name) / "ratings.sqlite3")
        profile = {
            "embedding": [0.1, 0.2],
            "genreSignals": [{"genre": "Drama", "score": 2.0}],
            "ratingCount": 1,
            "watchedMovieIds": [10],
        }
        self.store.save_rating_and_profile(10, 5, profile)
        self.store.save_rating_and_profile(11, 4, {
            **profile,
            "ratingCount": 1,
            "watchedMovieIds": [11],
        }, user_id="another-user")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), server.MovieHandler)
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.store_patch = patch.object(server, "RatingsStore", return_value=self.store)
        self.store_patch.start()

    def tearDown(self):
        self.store_patch.stop()
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join(timeout=2)
        self.temp_dir.cleanup()

    def test_delete_ratings_resets_only_sanapp_and_keeps_catalog_independent(self):
        url = f"http://127.0.0.1:{self.server.server_port}/api/ratings"
        request = Request(url, method="DELETE")

        with patch.object(server, "qdrant_request") as qdrant_request:
            with urlopen(request) as response:
                payload = json.loads(response.read().decode("utf-8"))

        self.assertEqual(payload["userId"], "sanapp")
        self.assertEqual(payload["deletedRatings"], 1)
        self.assertEqual(payload["profile"]["ratingCount"], 0)
        self.assertIsNone(payload["profile"]["averageRating"])
        self.assertEqual(self.store.list_ratings(), [])
        self.assertIsNotNone(self.store.get_profile("another-user"))
        self.assertEqual(
            self.store.list_ratings("another-user"),
            [{"movieId": 11, "rating": 4}],
        )
        qdrant_request.assert_not_called()

    def test_static_client_files_are_not_cached(self):
        url = f"http://127.0.0.1:{self.server.server_port}/app.js"

        with urlopen(url) as response:
            self.assertEqual(response.headers.get("Cache-Control"), "no-store")
            self.assertIn(b"resetSanappProfile", response.read())


if __name__ == "__main__":
    unittest.main()
