import csv
import json
import os
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from scripts.ratings import (
    RatingsStore,
    SANAPP_USER_ID,
    build_user_profile,
)
from scripts.train import COLLECTION_NAME, MODEL_PATH, QdrantError, qdrant_request


ROOT = Path(__file__).resolve().parent
MOVIES_CSV = ROOT / "data" / "ml-latest-small" / "movies.csv"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "3000"))
MAX_REQUEST_BYTES = 4096
MOVIE_CATALOG = None
PROFILE_UPDATE_LOCK = threading.Lock()
STATIC_FILES = {
    "/": (ROOT / "index.html", "text/html; charset=utf-8"),
    "/index.html": (ROOT / "index.html", "text/html; charset=utf-8"),
    "/app.js": (ROOT / "app.js", "text/javascript; charset=utf-8"),
    "/style.css": (ROOT / "style.css", "text/css; charset=utf-8"),
}


def load_model():
    if not MODEL_PATH.is_file():
        raise FileNotFoundError("Modelo ausente. Execute npm run train antes de consultar usuários.")
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def load_movie_catalog():
    global MOVIE_CATALOG
    if MOVIE_CATALOG is None:
        if not MOVIES_CSV.is_file():
            raise FileNotFoundError("Catálogo MovieLens ausente. Execute npm run train primeiro.")
        with MOVIES_CSV.open(newline="", encoding="utf-8") as file:
            MOVIE_CATALOG = {
                int(row["movieId"]): {
                    "id": int(row["movieId"]),
                    "title": row["title"],
                    "genres": [
                        genre
                        for genre in row["genres"].split("|")
                        if genre and genre != "(no genres listed)"
                    ],
                }
                for row in csv.DictReader(file)
            }
    return MOVIE_CATALOG


def fetch_movie_points(movie_ids):
    response = qdrant_request(
        "POST",
        f"/collections/{COLLECTION_NAME}/points",
        {"ids": movie_ids, "with_payload": True, "with_vector": True},
    )
    return {
        point["id"]: {"vector": point["vector"], "payload": point["payload"]}
        for point in response["result"]
    }


def update_sanapp_profile(movie_id, rating):
    with PROFILE_UPDATE_LOCK:
        store = RatingsStore()
        ratings = store.list_ratings()
        ratings = [entry for entry in ratings if entry["movieId"] != movie_id]
        ratings.append({"movieId": movie_id, "rating": rating})
        model = load_model()
        movie_points = fetch_movie_points([entry["movieId"] for entry in ratings])
        profile = build_user_profile(
            ratings,
            movie_points,
            model["genres"],
            model["latentDimensions"],
        )
        store.save_rating_and_profile(movie_id, rating, profile)
        return profile


def empty_sanapp_profile():
    return {
        "ratingCount": 0,
        "averageRating": None,
        "ratingDistribution": [
            {"rating": value, "count": 0}
            for value in range(1, 6)
        ],
        "genreSignals": [],
    }


class MovieHandler(BaseHTTPRequestHandler):
    server_version = "CineVetores/1.0"

    def do_GET(self):
        request = urlsplit(self.path)
        if request.path.startswith("/api/"):
            self.handle_api(request.path, parse_qs(request.query))
            return

        static_file = STATIC_FILES.get(request.path)
        if static_file is None:
            self.send_json(404, {"error": "Recurso não encontrado."})
            return

        file_path, content_type = static_file
        try:
            body = file_path.read_bytes()
        except OSError as error:
            self.log_error("Não foi possível ler %s: %s", file_path.name, error)
            self.send_json(500, {"error": "Não foi possível carregar a interface."})
            return

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def handle_api(self, path, query):
        if path == "/api/health":
            self.health()
        elif path == "/api/users":
            self.users()
        elif path == "/api/movies":
            self.movies(query)
        elif path == "/api/recommendations":
            self.recommendations(query)
        else:
            self.send_json(404, {"error": "Endpoint não encontrado."})

    def do_POST(self):
        request = urlsplit(self.path)
        if request.path != "/api/ratings":
            self.send_json(404, {"error": "Endpoint não encontrado."})
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json(400, {"error": "Content-Length inválido."})
            return
        if content_length < 1:
            self.send_json(400, {"error": "O corpo JSON é obrigatório."})
            return
        if content_length > MAX_REQUEST_BYTES:
            self.send_json(413, {"error": "O corpo da requisição excede o limite permitido."})
            return
        try:
            body = json.loads(self.rfile.read(content_length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json(400, {"error": "Envie um corpo JSON válido."})
            return
        if not isinstance(body, dict):
            self.send_json(400, {"error": "O corpo JSON deve ser um objeto."})
            return

        movie_id = body.get("movieId")
        rating = body.get("rating")
        if type(movie_id) is not int or type(rating) is not int:
            self.send_json(400, {"error": "movieId e rating devem ser números inteiros."})
            return
        if not 1 <= rating <= 5:
            self.send_json(400, {"error": "A avaliação deve ser um número entre 1 e 5."})
            return

        try:
            movie = load_movie_catalog().get(movie_id)
        except (OSError, csv.Error) as error:
            self.send_json(503, {"error": str(error)})
            return
        if movie is None:
            self.send_json(404, {"error": f"Filme {movie_id} não existe no catálogo."})
            return
        try:
            profile = update_sanapp_profile(movie_id, rating)
        except (
            QdrantError,
            OSError,
            ValueError,
            KeyError,
            sqlite3.Error,
            json.JSONDecodeError,
        ) as error:
            self.send_json(503, {"error": f"Não foi possível atualizar o perfil: {error}"})
            return

        self.send_json(200, {
            "userId": SANAPP_USER_ID,
            "rating": {"movieId": movie_id, "title": movie["title"], "value": rating},
            "profile": profile,
        })

    def do_DELETE(self):
        request = urlsplit(self.path)
        if request.path != "/api/ratings":
            self.send_json(404, {"error": "Endpoint não encontrado."})
            return

        try:
            with PROFILE_UPDATE_LOCK:
                deleted_ratings = RatingsStore().reset_user()
        except (OSError, sqlite3.Error) as error:
            self.send_json(503, {"error": f"Não foi possível zerar o perfil Sanapp: {error}"})
            return

        self.send_json(200, {
            "userId": SANAPP_USER_ID,
            "deletedRatings": deleted_ratings,
            "profile": empty_sanapp_profile(),
        })

    def health(self):
        try:
            qdrant_request("GET", "/")
            model = load_model()
        except (QdrantError, OSError, json.JSONDecodeError) as error:
            self.send_json(503, {"status": "unavailable", "error": str(error)})
            return
        self.send_json(200, {
            "status": "ok",
            "qdrant": "available",
            "trained": True,
            "movieCount": model["movieCount"],
            "userCount": len(model["users"]),
        })

    def users(self):
        try:
            model = load_model()
        except (OSError, sqlite3.Error, json.JSONDecodeError) as error:
            self.send_json(503, {"error": str(error)})
            return
        users = [
            {
                "id": user["id"],
                "name": f"Usuário {user['id']}",
                "ratingsCount": user["ratingsCount"],
            }
            for user in model["users"]
        ]
        users.insert(0, {
            "id": SANAPP_USER_ID,
            "name": "Sanapp",
            "ratingsCount": len(RatingsStore().list_ratings()),
        })
        self.send_json(200, {"users": users})

    def movies(self, query):
        search = query.get("q", [""])[0].strip().casefold()
        if len(search) < 2:
            self.send_json(200, {"movies": []})
            return
        try:
            catalog = load_movie_catalog()
        except (OSError, csv.Error) as error:
            self.send_json(503, {"error": str(error)})
            return
        matches = [
            movie
            for movie in catalog.values()
            if search in movie["title"].casefold()
        ][:20]
        self.send_json(200, {"movies": matches})

    def recommendations(self, query):
        values = query.get("userId", [])
        if not values:
            self.send_json(400, {"error": "Informe o parâmetro userId."})
            return
        try:
            user_id = values[0]
            limit = min(max(int(query.get("limit", ["12"])[0]), 1), 30)
        except ValueError:
            self.send_json(400, {"error": "userId e limit devem ser números inteiros."})
            return

        try:
            model = load_model()
        except (OSError, json.JSONDecodeError) as error:
            self.send_json(503, {"error": str(error)})
            return
        if user_id == SANAPP_USER_ID:
            try:
                store = RatingsStore()
                profile = store.get_profile()
                ratings = store.list_ratings()
            except (OSError, sqlite3.Error, json.JSONDecodeError) as error:
                self.send_json(503, {"error": f"Não foi possível carregar o perfil Sanapp: {error}"})
                return
            if not ratings or profile is None:
                self.send_json(200, {
                    "userId": SANAPP_USER_ID,
                    "items": [],
                    "profile": empty_sanapp_profile(),
                })
                return
            embedding = profile["embedding"]
            watched_movie_ids = profile["watchedMovieIds"]
            average_rating = profile.get("averageRating")
            if average_rating is None:
                average_rating = round(
                    sum(entry["rating"] for entry in ratings) / len(ratings),
                    2,
                )
            rating_distribution = profile.get("ratingDistribution")
            if rating_distribution is None:
                rating_distribution = [
                    {
                        "rating": value,
                        "count": sum(1 for entry in ratings if entry["rating"] == value),
                    }
                    for value in range(1, 6)
                ]
            profile_summary = {
                "ratingCount": profile["ratingCount"],
                "averageRating": average_rating,
                "ratingDistribution": rating_distribution,
                "genreSignals": profile.get("genreSignals", []),
            }
        else:
            try:
                numeric_user_id = int(user_id)
            except ValueError:
                self.send_json(400, {"error": "userId deve ser 'sanapp' ou um ID MovieLens."})
                return
            user = next(
                (entry for entry in model["users"] if entry["id"] == numeric_user_id),
                None,
            )
            if user is None:
                self.send_json(404, {"error": f"Usuário {user_id} não existe no conjunto MovieLens."})
                return
            embedding = user["embedding"]
            watched_movie_ids = user["watchedMovieIds"]
            profile_summary = {
                "ratingCount": user["ratingsCount"],
                "averageRating": None,
                "ratingDistribution": [],
                "genreSignals": [],
            }

        payload = {
            "vector": embedding,
            "limit": limit,
            "with_payload": True,
            "filter": {
                "must_not": [{
                    "key": "movieId",
                    "match": {"any": watched_movie_ids},
                }],
            },
        }
        try:
            response = qdrant_request(
                "POST",
                f"/collections/{COLLECTION_NAME}/points/search",
                payload,
            )
        except QdrantError as error:
            self.send_json(503, {"error": str(error)})
            return

        items = []
        for point in response["result"]:
            movie = point["payload"]
            items.append({
                "id": movie["movieId"],
                "title": movie["title"],
                "genres": movie["genres"],
                "averageRating": movie["averageRating"],
                "ratingCount": movie["ratingCount"],
                "score": point["score"],
            })
        self.send_json(200, {
            "userId": user_id,
            "items": items,
            "profile": profile_summary,
        })

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format_string, *args):
        print(f"{self.address_string()} - {format_string % args}")


def main():
    server = ThreadingHTTPServer((HOST, PORT), MovieHandler)
    print(f"CineVetores disponível em http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando CineVetores…", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
