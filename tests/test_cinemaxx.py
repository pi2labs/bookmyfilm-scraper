from datetime import date, time
from types import SimpleNamespace

from scraper.cinemas.cinemaxx import API_BASE_URL, CINEMA_ID, CinemaxxScraper
from scraper.cli import _dates_for_entry, _dates


class FakeResponse:
    def __init__(self, data=None):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeSession:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return FakeResponse()

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        return FakeResponse(self.data)


def test_cinemaxx_uses_api_for_requested_day_and_keeps_metadata_for_tmdb():
    target_date = date(2026, 12, 7)
    session = FakeSession({
        "result": [{
            "filmTitle": "A Film",
            "showingGroups": [
                {
                    "date": "2026-12-07T00:00:00",
                    "sessions": [{
                        "startTime": "2026-12-07T18:30:00",
                        "endTime": "2026-12-07T20:30:00",
                        "bookingUrl": "/book/123",
                        "formattedPrice": "9,99 €",
                        "screenName": "Kino 02",
                        "wheelchairSeatAvailability": 1,
                        "attributes": [
                            {
                                "attributeType": "Session_Special",
                                "name": "3D",
                                "value": "3d",
                            },
                            {
                                "attributeType": "Language",
                                "name": "Englisch",
                                "value": "english",
                            },
                        ],
                    }],
                },
                {
                    "date": "2026-12-08T00:00:00",
                    "sessions": [{
                        "startTime": "2026-12-08T18:30:00",
                    }],
                },
            ],
        }, {
            "filmTitle": "Ice Age: Am Siedepunkt",
            "showingGroups": [{
                "date": "2027-01-27T00:00:00",
                "sessions": [{
                    "startTime": "2027-01-27T18:30:00",
                }],
            }],
        }],
    })
    scraper = CinemaxxScraper(
        target_date,
        http_client=SimpleNamespace(session=session, timeout=5),
    )

    result = scraper.scrape()

    assert session.calls[0][:2] == ("POST", f"{API_BASE_URL}/auth/token")
    assert session.calls[1][:2] == (
        "GET",
        f"{API_BASE_URL}/showings/cinemas/{CINEMA_ID}/films",
    )
    assert "showingDate" not in session.calls[1][2]["params"]
    assert len(result.showtimes) == 3
    showtime = result.showtimes[0]
    assert showtime.date == target_date
    assert showtime.start_time == time(18, 30)
    assert showtime.end_time == time(20, 30)
    assert showtime.language == "Englisch"
    assert showtime.formats == ["3D"]
    assert showtime.screen == "Kino 02"
    assert showtime.wheelchair_accessible
    assert [movie.title for movie in result.movies] == [
        "A Film",
        "Ice Age: Am Siedepunkt",
    ]
    assert result.showtimes[-1].date == date(2027, 1, 27)


def test_cinemaxx_does_not_substitute_tomorrow_when_requested_day_is_empty():
    session = FakeSession({"result": []})
    scraper = CinemaxxScraper(
        date(2026, 12, 10),
        http_client=SimpleNamespace(session=session, timeout=5),
    )

    result = scraper.scrape()

    assert result.showtimes == []
    assert result.warnings == [
        "CinemaxX: no showtimes found in the published schedule."
    ]


def test_cinemaxx_is_scraped_once_for_all_available_dates():
    dates = _dates(date(2026, 12, 7), 10)

    assert _dates_for_entry({"id": "cinemaxx_muenchen"}, dates) == dates[:1]
    assert _dates_for_entry({"id": "mathaeser"}, dates) == dates


def test_cineplex_is_scraped_once_for_all_dates_in_its_program():
    dates = _dates(date(2026, 12, 7), 10)

    assert _dates_for_entry({"id": "cineplex_muenchen"}, dates) == dates[:1]
    assert _dates_for_entry({"id": "cineplex_neufahrn"}, dates) == dates[:1]
