import os
import re
import unicodedata
from datetime import date
from decimal import Decimal
from pathlib import Path

import requests

from scraper.models import MovieRecord, ScrapeResult


API_BASE_URL = "https://api.themoviedb.org/3"
IMAGE_BASE_URL = "https://image.tmdb.org/t/p/w500"
REQUEST_TIMEOUT = 15
LANGUAGE = "de-DE"
LANGUAGE_SUFFIX = re.compile(r"\s*\((?:türk|turk|arab|engl|poln|alban)\.\)\s*$", re.I)


def _normalized_title(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).casefold().replace("ı", "i")
    return "".join(
        char for char in normalized
        if char.isalnum() and unicodedata.category(char) != "Mn"
    )


def _title_variants(title: str) -> list[str]:
    variants = [title]
    without_language = LANGUAGE_SUFFIX.sub("", title).strip()
    if without_language != title:
        variants.append(without_language)
        without_alternate = re.sub(r"\s+\([^()]*\)\s*$", "", without_language).strip()
        if without_alternate != without_language:
            variants.append(without_alternate)
    return list(dict.fromkeys(variants))


class TmdbClient:
    def __init__(
        self,
        access_token: str | None = None,
        session=None,
        *,
        api_key: str | None = None,
    ):
        if not access_token and not api_key:
            raise ValueError("A TMDB Read Access Token or API key is required.")
        self.access_token = access_token
        self.api_key = api_key
        self.session = session or requests.Session()

    def close(self):
        self.session.close()

    def enrich_movie(self, movie: MovieRecord) -> bool:
        variants = _title_variants(movie.title)
        normalized_titles = {_normalized_title(variant) for variant in variants}
        match = None
        for query in variants:
            search = self._get(
                "/search/movie",
                {
                    "query": query,
                    "include_adult": "false",
                    "language": LANGUAGE,
                    "page": 1,
                },
            )
            match = next(
                (
                    item for item in search.get("results", [])
                    if normalized_titles.intersection({
                        _normalized_title(item.get("title") or ""),
                        _normalized_title(item.get("original_title") or ""),
                    })
                ),
                None,
            )
            if match:
                break
        if match is None:
            return False

        details = self._get(
            f"/movie/{match['id']}",
            {
                "append_to_response": "release_dates,videos",
                "language": LANGUAGE,
            },
        )
        if not details.get("overview"):
            english_details = self._get(
                f"/movie/{match['id']}",
                {"language": "en-US"},
            )
            details["overview"] = english_details.get("overview", "")
        self._apply_details(movie, details)
        return True

    def _get(self, endpoint: str, params: dict) -> dict:
        request_params = dict(params)
        headers = {"Accept": "application/json"}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        else:
            request_params["api_key"] = self.api_key

        response = self.session.get(
            f"{API_BASE_URL}{endpoint}",
            params=request_params,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        return response.json()

    @staticmethod
    def _apply_details(movie: MovieRecord, details: dict):
        rating = details.get("vote_average")
        if rating is not None:
            movie.rating = Decimal(str(rating))
        movie.synopsis = details.get("overview") or movie.synopsis
        movie.duration = details.get("runtime") or movie.duration
        movie.genres = ", ".join(
            genre["name"] for genre in details.get("genres", [])
            if genre.get("name")
        ) or movie.genres
        movie.age_group = _german_certification(
            details.get("release_dates", {}).get("results", [])
        ) or movie.age_group
        movie.release_date = _german_release_date(
            details.get("release_dates", {}).get("results", [])
        ) or movie.release_date

        poster_path = details.get("poster_path")
        if poster_path:
            movie.poster_url = f"{IMAGE_BASE_URL}{poster_path}"

        trailers = [
            video for video in details.get("videos", {}).get("results", [])
            if video.get("site", "").casefold() == "youtube"
            and video.get("type", "").casefold() == "trailer"
            and video.get("key")
        ]
        if trailers:
            trailer = next(
                (video for video in trailers if video.get("official")),
                trailers[0],
            )
            movie.trailer_url = f"https://www.youtube.com/watch?v={trailer['key']}"


def _german_certification(release_dates: list[dict]) -> str:
    german_releases = next(
        (
            country.get("release_dates", [])
            for country in release_dates
            if country.get("iso_3166_1") == "DE"
        ),
        [],
    )
    return next(
        (
            release.get("certification", "").strip()
            for release in german_releases
            if release.get("certification", "").strip()
        ),
        "",
    )


def _german_release_date(release_dates: list[dict]) -> date | None:
    german_releases = next(
        (
            country.get("release_dates", [])
            for country in release_dates
            if country.get("iso_3166_1") == "DE"
        ),
        [],
    )
    priorities = {3: 0, 2: 1, 1: 2}
    dated_releases = []
    for release in german_releases:
        value = release.get("release_date", "")
        try:
            release_date = date.fromisoformat(value[:10])
        except (TypeError, ValueError):
            continue
        dated_releases.append(
            (priorities.get(release.get("type"), 3), release_date)
        )
    if not dated_releases:
        return None
    return min(dated_releases)[1]


def load_tmdb_credentials(dotenv_path: Path | None = None) -> tuple[str | None, str | None]:
    path = dotenv_path or Path.cwd() / ".env"
    dotenv_values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("export "):
                stripped = stripped[len("export "):].lstrip()
            name, separator, value = stripped.partition("=")
            if not separator:
                continue
            value = value.strip()
            if value.startswith(("'", '"')):
                quote = value[0]
                closing_quote = value.find(quote, 1)
                if closing_quote < 0:
                    raise ValueError(f"Unclosed quote in {path} for {name.strip()}.")
                value = value[1:closing_quote]
            else:
                value = value.split("#", 1)[0].strip()
            dotenv_values[name.strip()] = value

    access_token = os.getenv("TMDB_ACCESS_TOKEN") or dotenv_values.get("TMDB_ACCESS_TOKEN")
    api_key = os.getenv("TMDB_API_KEY") or dotenv_values.get("TMDB_API_KEY")
    return access_token, api_key


def enrich_result(
    result: ScrapeResult,
    access_token: str | None,
    api_key: str | None = None,
):
    access_token = access_token.strip() if access_token else None
    api_key = api_key.strip() if api_key else None
    if not access_token and not api_key:
        result.warnings.append(
            "TMDB enrichment skipped; set TMDB_ACCESS_TOKEN or TMDB_API_KEY in .env."
        )
        return

    client = TmdbClient(access_token, api_key=api_key)
    try:
        for movie in result.movies:
            if not client.enrich_movie(movie):
                result.warnings.append(
                    f"No exact TMDB title match found for movie: {movie.title}"
                )
    finally:
        client.close()


def enrich_result_from_environment(result: ScrapeResult):
    access_token, api_key = load_tmdb_credentials()
    enrich_result(result, access_token, api_key)
