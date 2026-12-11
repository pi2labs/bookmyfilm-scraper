from datetime import date
from decimal import Decimal

from scraper.models import MovieRecord, ScrapeResult
from scraper.tmdb import TmdbClient, enrich_result, load_tmdb_credentials


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeSession:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []
        self.closed = False

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return FakeResponse(next(self.responses))

    def close(self):
        self.closed = True


def test_tmdb_enriches_movie_with_german_metadata():
    session = FakeSession([
        {
            "results": [
                {"id": 42, "title": "Ein Film!", "original_title": "A Film"}
            ]
        },
        {
            "overview": "Movie description",
            "vote_average": 7.8,
            "runtime": 108,
            "genres": [{"name": "Drama"}, {"name": "Komödie"}],
            "poster_path": "/poster.jpg",
            "release_dates": {
                "results": [{
                    "iso_3166_1": "DE",
                    "release_dates": [
                        {
                            "certification": "12",
                            "release_date": "2026-07-10T00:00:00.000Z",
                            "type": 3,
                        },
                        {
                            "release_date": "2026-07-01T00:00:00.000Z",
                            "type": 4,
                        },
                    ],
                }]
            },
            "videos": {
                "results": [
                    {
                        "site": "YouTube",
                        "type": "Trailer",
                        "key": "official-key",
                        "official": True,
                    }
                ]
            },
        },
    ])
    movie = MovieRecord(title="Ein Film")

    assert TmdbClient("test-token", session).enrich_movie(movie)

    assert movie.synopsis == "Movie description"
    assert movie.rating == Decimal("7.8")
    assert movie.duration == 108
    assert movie.genres == "Drama, Komödie"
    assert movie.age_group == "12"
    assert movie.release_date == date(2026, 7, 10)
    assert movie.poster_url == "https://image.tmdb.org/t/p/w500/poster.jpg"
    assert movie.trailer_url == "https://www.youtube.com/watch?v=official-key"
    assert session.calls[0][1]["headers"]["Authorization"] == "Bearer test-token"
    assert session.calls[1][1]["params"]["language"] == "de-DE"


def test_tmdb_preserves_zero_rating_and_existing_rating_if_unavailable():
    movie = MovieRecord(title="A Film", rating=Decimal("8"))

    TmdbClient._apply_details(movie, {"vote_average": 0})
    assert movie.rating == Decimal("0")

    TmdbClient._apply_details(movie, {})
    assert movie.rating == Decimal("0")


def test_tmdb_matches_language_suffix_and_title_diacritics():
    session = FakeSession([
        {
            "results": [
                {"id": 43, "title": "2 Aile Arasında", "original_title": "2 Aile Arasında"}
            ]
        },
        {
            "overview": "Description",
            "runtime": 100,
            "genres": [],
            "release_dates": {"results": []},
            "videos": {"results": []},
        },
    ])
    movie = MovieRecord(title="2 Aile Arasinda (türk.)")

    assert TmdbClient("test-token", session).enrich_movie(movie)
    assert movie.duration == 100


def test_german_release_date_falls_back_to_premiere():
    session = FakeSession([
        {"results": [{"id": 43, "title": "A Film", "original_title": "A Film"}]},
        {
            "release_dates": {
                "results": [{
                    "iso_3166_1": "DE",
                    "release_dates": [
                        {"release_date": "2026-04-04T00:00:00.000Z", "type": 1},
                        {"release_date": "2026-04-06T00:00:00.000Z", "type": 2},
                    ],
                }]
            }
        },
        {"overview": "English fallback"},
    ])
    movie = MovieRecord(title="A Film")

    assert TmdbClient("test-token", session).enrich_movie(movie)
    assert movie.release_date == date(2026, 4, 6)


def test_tmdb_no_exact_match_is_reported():
    session = FakeSession([{"results": [{"id": 42, "title": "Different Film"}]}])
    client = TmdbClient("test-token", session)
    result = ScrapeResult(movies=[MovieRecord(title="Wanted Film")])

    assert client.enrich_movie(result.movies[0]) is False
    assert len(session.calls) == 1


def test_tmdb_api_key_uses_api_key_parameter():
    session = FakeSession([{"results": []}])
    client = TmdbClient(api_key="test-key", session=session)

    client._get("/search/movie", {"query": "A Film"})

    url, request = session.calls[0]
    assert url.endswith("/search/movie")
    assert request["params"] == {"query": "A Film", "api_key": "test-key"}
    assert "Authorization" not in request["headers"]


def test_tmdb_uses_english_synopsis_when_german_is_unavailable():
    session = FakeSession([
        {"results": [{"id": 42, "title": "A Film", "original_title": "A Film"}]},
        {"runtime": 108, "overview": ""},
        {"overview": "English movie description"},
    ])
    movie = MovieRecord(title="A Film")

    assert TmdbClient("test-token", session).enrich_movie(movie)

    assert movie.synopsis == "English movie description"
    assert len(session.calls) == 3


def test_enrichment_without_token_records_warning():
    result = ScrapeResult(movies=[MovieRecord(title="A Film")])

    enrich_result(result, None)

    assert result.warnings == [
        "TMDB enrichment skipped; set TMDB_ACCESS_TOKEN or TMDB_API_KEY in .env."
    ]


def test_load_tmdb_credentials_reads_dotenv_and_prefers_environment(tmp_path, monkeypatch):
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        'TMDB_ACCESS_TOKEN="file-token"\nTMDB_API_KEY=file-key\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("TMDB_ACCESS_TOKEN", "environment-token")
    monkeypatch.delenv("TMDB_API_KEY", raising=False)

    assert load_tmdb_credentials(dotenv) == ("environment-token", "file-key")
