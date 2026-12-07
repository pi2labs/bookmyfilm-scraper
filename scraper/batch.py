from datetime import date
from pathlib import Path
from scraper.runner import run_scraper


def run_all(target_date: date, output_root="output", headed=False):
    from scraper.runner import SCRAPERS
    reports = []
    for name in SCRAPERS:
        reports.append(run_scraper(name, target_date, output_root, headed=headed))
    return reports
