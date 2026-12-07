import re
from bs4 import BeautifulSoup, Tag
from scraper.cinemas.base import BaseCinemaScraper
from scraper.models import (
    ScrapeResult, MovieRecord, TheaterRecord, ScreenRecord,
    FormatRecord, MovieTheaterRecord, ShowtimeRecord
)
from scraper.utils import (
    clean_text, parse_time, parse_price, absolute_url,
    language_from_marker, normalize_screen, unique_by
)


class MathaeserScraper(BaseCinemaScraper):
    id = "mathaeser"
    name = "Mathäser"
    city = "München"
    url = "https://www.mathaeser.de/mm/programm"

    def scrape(self) -> ScrapeResult:
        program_url = self._day_program_url()
        soup = self.http.soup(program_url)
        result = ScrapeResult()
        result.theaters.append(TheaterRecord(self.name, self.city))

        candidates = soup.select("section.movie") or soup.select(
            "article, [class*='film'], [class*='movie'], [class*='Film'], [class*='Movie']"
        )

        seen_titles = set()
        for node in candidates:
            title = self._title(node)
            if not title or len(title) < 2:
                continue
            if self._looks_like_non_movie(title):
                continue

            # Avoid treating arbitrary nested film elements as independent movies.
            normalized = title.casefold()
            if normalized in seen_titles:
                continue
            seen_titles.add(normalized)

            movie = MovieRecord(title=title)
            result.movies.append(movie)
            result.movie_theaters.append(MovieTheaterRecord(title, self.name))

            # Parse showtime blocks inside the movie section.
            shows = self._showtimes(node, title)
            for show in shows:
                result.showtimes.append(show)
                if show.screen:
                    result.screens.append(ScreenRecord(show.screen, self.name))
                for fmt in show.formats:
                    result.formats.append(FormatRecord(fmt))

        # If the site's markup nests all content differently, use a second
        # text-driven fallback. It is intentionally conservative.
        if not result.showtimes:
            result.warnings.append(
                "No Mathäser showtimes were extracted; inspect debug/mathaeser.html and update selectors."
            )

        result.screens = unique_by(result.screens, lambda x: (x.name, x.theater))
        result.formats = unique_by(result.formats, lambda x: x.name)
        result.movie_theaters = unique_by(result.movie_theaters, lambda x: (x.movie, x.theater))
        result.showtimes = unique_by(
            result.showtimes,
            lambda x: (x.movie, x.date, x.start_time, x.screen, x.language, tuple(x.formats))
        )
        return result

    def _day_program_url(self) -> str:
        base_url = re.sub(r"/woche(?:-\d+)?$", "", self.url.rstrip("/"))
        return f"{base_url}/tagesprogramm-{self.target_date.isoformat()}"

    def _title(self, node: Tag) -> str:
        title_link = node.select_one("h2 a[href*='/filmdetail/']")
        if title_link:
            return clean_text(title_link.get_text(" ", strip=True))

        for selector in ("h2", "h3", "h1", "[class*='title']", "[class*='filmname']"):
            el = node.select_one(selector)
            if el:
                text = clean_text(el.get_text(" ", strip=True))
                if text and not re.fullmatch(r"(Filminfos|Trailer|Heute|Morgen)", text, re.I):
                    return text
        # Some layouts put the title as the first strong heading.
        for el in node.select("strong, b"):
            text = clean_text(el.get_text(" ", strip=True))
            if 2 <= len(text) <= 150 and not parse_time(text):
                return text
        return ""

    def _showtimes(self, node: Tag, title: str):
        out = []
        performances = node.select(".prog2__cont")
        if performances:
            for performance in performances:
                time_el = performance.select_one(".prog2__time")
                if not time_el:
                    continue
                context = clean_text(performance.get_text(" ", strip=True))
                lang, original = language_from_marker(context)
                out.append(
                    ShowtimeRecord(
                        movie=title,
                        booking_link=absolute_url(self.url, time_el.get("href")),
                        theater=self.name,
                        date=self.target_date,
                        start_time=parse_time(time_el.get_text(" ", strip=True)),
                        screen=self._screen(context),
                        original_version=original,
                        formats=self._formats(context),
                        price=parse_price(context),
                        language=lang,
                    )
                )
            return out

        # First preference: links/buttons containing a clock and a hall nearby.
        for el in node.select("a, button, [class*='showtime'], [class*='time']"):
            text = clean_text(el.get_text(" ", strip=True))
            t = parse_time(text)
            if not t:
                continue
            context = clean_text(el.parent.get_text(" ", strip=True) if el.parent else text)
            screen = self._screen(context)
            lang, original = language_from_marker(context)
            formats = self._formats(context)
            price = parse_price(context)
            href = el.get("href")
            out.append(
                ShowtimeRecord(
                    movie=title,
                    booking_link=absolute_url(self.url, href),
                    theater=self.name,
                    date=self.target_date,
                    start_time=t,
                    screen=screen,
                    original_version=original,
                    formats=formats,
                    price=price,
                    language=lang,
                )
            )
        return out

    @staticmethod
    def _screen(text):
        m = re.search(r"\b((?:Dolby Cinema)|(?:\(m\)K?\s*\d+)|(?:Kino\s*\d+))\b", text, re.I)
        return normalize_screen(m.group(1)) if m else ""

    @staticmethod
    def _formats(text):
        up = text.upper()
        found = []
        for marker in ("D-BOX", "DOLBY CINEMA", "ATMOS", "3D", "2D"):
            if marker in up:
                found.append(marker.title() if marker != "3D" and marker != "2D" else marker)
        return found or ["2D"]

    @staticmethod
    def _duration(node):
        m = re.search(r"(\d{2,3})\s*Minuten", clean_text(node.get_text(" ", strip=True)), re.I)
        return int(m.group(1)) if m else None

    @staticmethod
    def _genre(node):
        text = clean_text(node.get_text(" ", strip=True))
        m = re.search(r"Genre:\s*([^|]+?)(?:FSK:|Dauer:|Produktionsjahr:|$)", text, re.I)
        return clean_text(m.group(1)) if m else ""

    @staticmethod
    def _fsk(node):
        text = clean_text(node.get_text(" ", strip=True))
        m = re.search(r"FSK:\s*(?:ab\s*)?(\d+)", text, re.I)
        return m.group(1) if m else ""

    @staticmethod
    def _synopsis(node):
        # Keep synopsis extraction conservative; movie pages are preferable
        # for rich metadata.
        for selector in ("[class*='synopsis']", "[class*='description']", "p"):
            el = node.select_one(selector)
            if el:
                text = clean_text(el.get_text(" ", strip=True))
                if len(text) > 40 and not parse_time(text):
                    return text[:2000]
        return ""

    @staticmethod
    def _poster(node):
        img = node.select_one("img")
        return img.get("src") or img.get("data-src") or "" if img else ""

    @staticmethod
    def _looks_like_non_movie(title):
        return title.casefold() in {
            "filminfos", "trailer", "kinoprogramm im mathäser filmpalast",
            "saalübersicht", "heute", "morgen"
        }
