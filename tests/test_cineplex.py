from datetime import date, time

from scraper.cinemas.cineplex import CineplexScraper
from scraper.models import MovieRecord
from scraper.runner import load_registry, scraper_for_registry


class FakeBrowser:
    def __init__(self, html):
        self.html = html
        self.calls = []

    def get_html(self, url, name):
        self.calls.append((url, name))
        return self.html


def test_cineplex_scrapes_all_dates_from_program_and_handles_year_rollover():
    html = """
    <div class="W8WhJW_screening-section">
      <div class="W8WhJW_screening-section__movie-table-wrapper">
        <h2>Winter Film</h2>
        <div>123' FSK 12 Action / Drama</div>
        <img src="https://images.example/poster.jpg">
        <div class="showday">
          <h3>MI 30.12.</h3>
          <div>Kino 1
            <a href="https://tickets.cineplex.de/show/dec">18:10</a>
          </div>
        </div>
        <div class="showday">
          <h3>FR 01.01.</h3>
          <div>Kino 2
            <a href="https://tickets.cineplex.de/show/jan">20:25</a>
          </div>
        </div>
      </div>
    </div>
    """
    browser = FakeBrowser(html)
    scraper = CineplexScraper(
        date(2026, 12, 30),
        browser_client=browser,
    )

    result = scraper.scrape()

    assert browser.calls == [
        ("https://www.cineplex.de/germering/programm", "cineplex_germering")
    ]
    assert [movie.title for movie in result.movies] == ["Winter Film"]
    assert result.movies[0] == MovieRecord(title="Winter Film")
    assert [
        (show.date, show.start_time)
        for show in result.showtimes
    ] == [
        (date(2026, 12, 30), time(18, 10)),
        (date(2027, 1, 1), time(20, 25)),
    ]


def test_neufahrn_registry_uses_cineplex_scraper():
    entry = next(
        theater for theater in load_registry()
        if theater["id"] == "cineplex_neufahrn"
    )

    assert entry["url"] == "https://www.cineplex.de/neufahrn/programm"
    assert scraper_for_registry(entry) is CineplexScraper


def test_cineplex_uses_embedded_performance_dates():
    html = r"""
    <script>
      self.__next_f.push([1,
        "performanceId\":\"future\",\"performanceDateAndTime\":\"2027-05-01T19:00:00+02:00\""]);
    </script>
    <article>
      <div class="movie-card">
        <h2>Future Film</h2>
        <div>100' FSK 12 Drama</div>
        <a href="https://tickets.cineplex.de/checkout/359/future">19:00</a>
      </div>
    </article>
    """
    scraper = CineplexScraper(
        date(2026, 12, 9),
        browser_client=FakeBrowser(html),
    )

    result = scraper.scrape()

    assert len(result.showtimes) == 1
    assert result.showtimes[0].date == date(2027, 5, 1)


def test_cineplex_adds_unlinked_embedded_performances_without_duplicates():
    html = r"""
    <script>
      self.__next_f.push([1,
        "{\"movieTitle\":\"Winter Film\",\"centerWinticketId\":\"venue\",\"centerName\":\"Cineplex Germering\",\"centerCineOrderNumber\":\"359\",\"auditoriumCapabilities\":\"$a1\",\"auditoriumName\":\"Kino 4\",\"performanceId\":\"hidden\",\"performanceDateAndTime\":\"2027-01-03T18:00:00+01:00\",\"performanceIsSellable\":true,\"releaseCapabilities\":\"$b2\",\"isAtmos\":true,\"fourdDbox\":false\n
        a1:{\"auditoriumHasBarrierefrei\":true}\n
        b2:{\"twoDthreeDCapability\":\"3D\",\"technicalCapabilities\":\"$c3\"}\n
        c3:[\"IMAX\"]"]);
    </script>
    <div class="movie-card">
      <h2>Winter Film</h2>
      <div>123' FSK 12 Action / Drama</div>
      <div class="showday">
        <h3>SO 03.01.</h3>
        <div>Kino 4
          <a href="https://tickets.cineplex.de/checkout/359/visible">19:00</a>
        </div>
      </div>
    </div>
    """
    scraper = CineplexScraper(
        date(2026, 12, 30),
        browser_client=FakeBrowser(html),
    )

    result = scraper.scrape()

    assert len(result.showtimes) == 2
    hidden = next(
        show for show in result.showtimes
        if show.booking_link.endswith("/hidden")
    )
    assert (hidden.date, hidden.start_time) == (
        date(2027, 1, 3),
        time(18, 0),
    )
    assert hidden.screen == "Kino 4"
    assert set(hidden.formats) == {"3D", "IMAX", "ATMOS"}
    assert hidden.wheelchair_accessible


def test_cineplex_preserves_simultaneous_screenings_in_unspaced_auditoriums():
    html = """
    <div class="screening-section">
      <h2>Concert Film</h2>
      <div>
        <h3>DI 29.12.</h3>
        <div>Kino15, Cineplex Neufahrn
          <a href="https://tickets.cineplex.de/checkout/318/first">12:45</a>
        </div>
        <div>Kino16, Cineplex Neufahrn
          <a href="https://tickets.cineplex.de/checkout/318/second">12:45</a>
        </div>
      </div>
    </div>
    """
    scraper = CineplexScraper(date(2026, 12, 11), browser_client=FakeBrowser(html))
    scraper.city = "Neufahrn"

    result = scraper.scrape()

    assert [(show.start_time, show.screen) for show in result.showtimes] == [
        (time(12, 45), "Kino 15"),
        (time(12, 45), "Kino 16"),
    ]
