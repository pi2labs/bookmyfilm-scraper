from abc import ABC, abstractmethod
from datetime import date
from scraper.models import ScrapeResult


class BaseCinemaScraper(ABC):
    id = ""
    name = ""
    city = ""
    url = ""

    def __init__(self, target_date: date, http_client=None, browser_client=None, debug=False):
        self.target_date = target_date
        self.http = http_client
        self.browser = browser_client
        self.debug = debug

    @abstractmethod
    def scrape(self) -> ScrapeResult:
        raise NotImplementedError
