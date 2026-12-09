from datetime import date
from bs4 import BeautifulSoup
from scraper.cinemas.mathaeser import MathaeserScraper


class FakeHttp:
    def __init__(self, html):
        self.html = html
        self.urls = []

    def soup(self, url):
        self.urls.append(url)
        html = self.html[url] if isinstance(self.html, dict) else self.html
        return BeautifulSoup(html, "lxml")


def test_mathaeser_extracts_movie_showtime_screen():
    html = """
    <article>
      <h2>The Odyssey</h2>
      <div>Genre: Action Fantasy FSK: ab 12 Jahre Dauer: 173 Minuten</div>
      <div>
        <a href="/ticket">20:00</a>
        <span>Kino 7</span>
        <span>OV Englisch</span>
      </div>
    </article>
    """
    scraper = MathaeserScraper(
        date(2026, 9, 8),
        http_client=FakeHttp(html),
        browser_client=None,
    )
    result = scraper.scrape()

    assert result.movies[0].title == "The Odyssey"
    assert result.showtimes[0].screen == "Kino 7"
    assert str(result.showtimes[0].start_time) == "20:00:00"
    assert result.showtimes[0].original_version is True


def test_mathaeser_program_keeps_only_title_and_date_specific_showtimes():
    html = """
    <section class="bg-2 movie mb-2">
      <h2>
        <a href="/mm/filmdetail/example/id" class="hl-link">A Film</a>
        / <span>English Title</span>
      </h2>
      <div>Genre: Drama FSK: ab 12 Jahre Dauer: 120 Minuten</div>
      <div class="prog2__cont">
        <div class="prog2__wrap">
          <a class="prog2__time" href="/mm/programm/vorstellung/one">14:15</a>
          <div class="prog2__hall"><a class="prog2__hall-num"><div>Kino 2</div></a></div>
          <span>OV Englisch ab 9,49 €</span>
        </div>
      </div>
      <div class="prog2__cont">
        <div class="prog2__wrap">
          <a class="prog2__time" href="/mm/programm/vorstellung/two">20:30</a>
          <div class="prog2__hall"><a class="prog2__hall-num"><div>Dolby Cinema</div></a></div>
        </div>
      </div>
    </section>
    """
    target_date = date(2026, 12, 4)
    http = FakeHttp(html)
    scraper = MathaeserScraper(target_date, http_client=http, browser_client=None)

    result = scraper.scrape()

    movie = result.movies[0]
    assert http.urls == [
        "https://www.mathaeser.de/mm/programm"
    ]
    assert movie.title == "A Film"
    assert movie.rating is None
    assert movie.synopsis == ""
    assert movie.duration is None
    assert movie.genres == ""
    assert movie.age_group == ""
    assert movie.poster_url == ""
    assert len(result.showtimes) == 2
    assert {show.date for show in result.showtimes} == {target_date}
    assert {str(show.start_time) for show in result.showtimes} == {
        "14:15:00",
        "20:30:00",
    }
    assert {show.movie for show in result.showtimes} == {"A Film"}


def test_mathaeser_follows_week_pages_and_maps_performances_to_dates():
    first_url = "https://www.mathaeser.de/mm/programm"
    second_url = "https://www.mathaeser.de/mm/programm/woche-2"
    first_page = """
    <script>let programDate = new Date('2026-12-09');</script>
    <svg class="triangle--right"
         onclick="window.location.href='/mm/programm/woche-2'"></svg>
    <section class="movie">
      <h2><a href="/mm/filmdetail/repeat/id">Repeat</a></h2>
      <div class="prog-nav__item" data-index="0"
           data-performance-ids=[FIRST]>
        <div class="prog-nav__day">Mi. 09.12.</div>
      </div>
      <div class="prog2__cont" data-performance-id="FIRST">
        <a class="prog2__time" href="/mm/programm/vorstellung/first">19:00</a>
        <span>Kino 2</span>
      </div>
    </section>
    """
    second_page = """
    <script>let programDate = new Date('2026-12-30');</script>
    <section class="movie">
      <h2><a href="/mm/filmdetail/repeat/id">Repeat</a></h2>
      <div class="prog-nav__item" data-index="0"
           data-performance-ids=[LATER]>
        <div class="prog-nav__day">Mi. 30.12.</div>
      </div>
      <div class="prog2__cont" data-performance-id="LATER">
        <a class="prog2__time" href="/mm/programm/vorstellung/later">20:15</a>
        <span>Kino 3</span>
      </div>
    </section>
    """
    http = FakeHttp({first_url: first_page, second_url: second_page})
    scraper = MathaeserScraper(
        date(2026, 12, 4), http_client=http, browser_client=None
    )

    result = scraper.scrape()

    assert http.urls == [first_url, second_url]
    assert [movie.title for movie in result.movies] == ["Repeat"]
    assert {show.date for show in result.showtimes} == {
        date(2026, 12, 9),
        date(2026, 12, 30),
    }


def test_mathaeser_uses_displayed_day_instead_of_data_index():
    html = """
    <script>let programDate = new Date('2026-12-09');</script>
    <section class="movie">
      <h2><a href="/mm/filmdetail/example/id">A Film</a></h2>
      <div class="prog-nav__item" data-index="0"
           data-performance-ids=[FUTURE]>
        <div class="prog-nav__day">Di. 15.12.</div>
      </div>
      <div class="prog-nav__item" data-index="1"
           data-performance-ids=[TODAY]>
        <div class="prog-nav__day">Heute</div>
      </div>
      <div class="prog-nav__item" data-index="2"
           data-performance-ids=[TOMORROW]>
        <div class="prog-nav__day">Morgen</div>
      </div>
      <div class="prog2__cont" data-performance-id="FUTURE">
        <a class="prog2__time">19:45</a>
      </div>
      <div class="prog2__cont" data-performance-id="TODAY">
        <a class="prog2__time">14:15</a>
      </div>
      <div class="prog2__cont" data-performance-id="TOMORROW">
        <a class="prog2__time">17:00</a>
      </div>
    </section>
    """
    scraper = MathaeserScraper(
        date(2026, 12, 9), http_client=FakeHttp(html), browser_client=None
    )

    result = scraper.scrape()

    dates_by_time = {show.start_time.hour: show.date for show in result.showtimes}
    assert dates_by_time == {
        19: date(2026, 12, 15),
        14: date(2026, 12, 9),
        17: date(2026, 12, 10),
    }
