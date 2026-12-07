import re
from bs4 import BeautifulSoup
from scraper.cinemas.base import BaseCinemaScraper
from scraper.models import (
    ScrapeResult, MovieRecord, TheaterRecord, ScreenRecord,
    FormatRecord, MovieTheaterRecord, ShowtimeRecord
)
from scraper.utils import (
    clean_text, parse_time, parse_price, absolute_url,
    language_from_marker, extract_dates, unique_by
)


class KinopolisScraper(BaseCinemaScraper):
    """
    KINOPOLIS uses a common weekly program structure across locations.
    A location URL should be supplied in the registry/config.
    """
    id = "kinopolis"
    name = "Kinopolis"
    city = ""
    url = ""

    def scrape(self) -> ScrapeResult:
        html = self.browser.get_html(self.url, f"kinopolis_{self.city}".replace(" ", "_"))
        soup = BeautifulSoup(html, "lxml")
        result = ScrapeResult()
        result.theaters.append(TheaterRecord(self.name, self.city))

        # The page exposes a movie block followed by date/showtime information.
        for container in soup.select(
            "article, [class*='film'], [class*='movie'], [class*='Film'], [class*='Movie']"
        ):
            title = self._title(container)
            if not title or self._bad_title(title):
                continue

            result.movies.append(MovieRecord(
                title=title,
                duration=self._duration(container),
                genres=self._genre(container),
                age_group=self._fsk(container),
                poster_url=self._poster(container),
            ))
            result.movie_theaters.append(MovieTheaterRecord(title, self.name))

            current_date = self._container_date(container) or self.target_date

            for el in container.select("a, button, time, [class*='time'], [class*='showtime']"):
                text = clean_text(el.get_text(" ", strip=True))
                t = parse_time(text)
                if not t:
                    continue
                ctx = clean_text(el.parent.get_text(" ", strip=True) if el.parent else text)
                screen = self._screen(ctx)
                lang, original = language_from_marker(ctx)
                formats = self._formats(ctx)
                result.showtimes.append(ShowtimeRecord(
                    movie=title,
                    booking_link=absolute_url(self.url, el.get("href")),
                    theater=self.name,
                    date=current_date,
                    start_time=t,
                    screen=screen,
                    original_version=original,
                    formats=formats,
                    price=parse_price(ctx),
                    language=lang,
                ))
                if screen:
                    result.screens.append(ScreenRecord(screen, self.name))
                for fmt in formats:
                    result.formats.append(FormatRecord(fmt))

        result.movies = unique_by(result.movies, lambda x: x.title.casefold())
        result.movie_theaters = unique_by(result.movie_theaters, lambda x: (x.movie, x.theater))
        result.screens = unique_by(result.screens, lambda x: (x.name, x.theater))
        result.formats = unique_by(result.formats, lambda x: x.name)
        result.showtimes = unique_by(
            result.showtimes,
            lambda x: (x.movie, x.date, x.start_time, x.screen, x.language, tuple(x.formats))
        )

        if not result.showtimes:
            result.warnings.append(
                f"Kinopolis {self.city}: no showtimes extracted; inspect rendered HTML."
            )
        return result

    def _container_date(self, node):
        dates = extract_dates(node.get_text(" ", strip=True), self.target_date.year)
        return dates[0] if dates else None

    @staticmethod
    def _title(node):
        for selector in ("h1", "h2", "h3", "[class*='title']", "[class*='film']"):
            el = node.select_one(selector)
            if el:
                text = clean_text(el.get_text(" ", strip=True))
                if 2 <= len(text) <= 180:
                    return text
        return ""

    @staticmethod
    def _screen(text):
        m = re.search(r"\b(?:Kino|Saal)\s*([A-Za-z0-9-]+)", text, re.I)
        return f"Kino {m.group(1)}" if m else ""

    @staticmethod
    def _formats(text):
        up = text.upper()
        return [x for x in ("3D", "2D", "IMAX", "D-BOX", "ATMOS", "DOLBY CINEMA") if x in up] or ["2D"]

    @staticmethod
    def _duration(node):
        m = re.search(r"(\d{2,3})\s*(?:min|minuten)\b", clean_text(node.get_text(" ", strip=True)), re.I)
        return int(m.group(1)) if m else None

    @staticmethod
    def _genre(node):
        text = clean_text(node.get_text(" ", strip=True))
        m = re.search(r"Genre:\s*(.+?)(?:FSK:|Dauer:|Produktionsjahr:|Start:|$)", text, re.I)
        return clean_text(m.group(1)) if m else ""

    @staticmethod
    def _fsk(node):
        m = re.search(r"FSK:\s*(?:ab\s*)?(\d+)", clean_text(node.get_text(" ", strip=True)), re.I)
        return m.group(1) if m else ""

    @staticmethod
    def _poster(node):
        img = node.select_one("img")
        return (img.get("src") or img.get("data-src") or "") if img else ""

    @staticmethod
    def _bad_title(title):
        return bool(re.search(r"^(kinopolis|kinoprogramm|filtern|ticket)$", title, re.I))
