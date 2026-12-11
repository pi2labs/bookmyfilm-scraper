# BookMyFilm Scraper

Standalone Python scraper for Book My Film.

This project is deliberately independent from Django/PostgreSQL. It:

1. Scrapes cinema websites.
2. Normalizes movies, theaters, screens, formats and showtimes.
3. Validates the result.
4. Generates Excel files that can be imported manually through the existing Book My Film Django admin.

## Supported scraper families

- Mathäser Filmpalast
- CinemaxX
- Cineplex
- Cinema München
- City Kinos München

The first implementation intentionally favors resilient parsing and multiple selector/text fallbacks over brittle absolute XPath expressions.

## Requirements

- Python 3.11+
- Playwright Chromium for JavaScript-heavy sites
- A TMDB Read Access Token to populate movie metadata in `Movie.xlsx`

Install:

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install -r requirements.txt
python -m playwright install chromium
```

## Usage

Set the TMDB Read Access Token in `.env` as `TMDB_ACCESS_TOKEN`, or use the v3
API key as `TMDB_API_KEY`. The Read Access Token is preferred. Do not put either
credential in source code or commit it to the repository.

PowerShell:

```powershell
$env:TMDB_ACCESS_TOKEN = "your_tmdb_read_access_token"
# Or, if using a v3 API key:
$env:TMDB_API_KEY = "your_tmdb_api_key"
```

Linux/macOS:

```bash
export TMDB_ACCESS_TOKEN="your_tmdb_read_access_token"
# Or, if using a v3 API key:
export TMDB_API_KEY="your_tmdb_api_key"
```

The scraper also reads these variable names from a project-root `.env` file.
When set, it looks up each movie in TMDB and fills rating, synopsis, duration
in minutes, genres, German age certification and theatrical release date,
poster URL and YouTube trailer URL in `Movie.xlsx`. It prefers the German
theatrical date (falling back to limited release or premiere) and German
synopsis text, then falls back to English.
Only exact title matches are used; non-matches are listed as warnings in
`scrape_report.json`. Without a token, the scraper still exports titles, slugs
and any metadata already collected from cinema websites, and records that TMDB
enrichment was skipped.

For Cineplex, movie records contain only the cinema title before TMDB
enrichment. The exporter generates the slug from that title; unavailable or
unmatched TMDB metadata remains empty rather than using Cineplex metadata.

TMDB data is subject to TMDB's terms of use and attribution requirements.

Scrape one theater:

```bash
python -m scraper.cli mathaeser
```

Scrape all configured theaters:

```bash
python -m scraper.cli all
```

Specific date:

```bash
python -m scraper.cli mathaeser --date 2026-09-08
```

Dry run:

```bash
python -m scraper.cli all --dry-run
```

Save debug HTML:

```bash
python -m scraper.cli mathaeser --debug
```

Use Playwright visibly:

```bash
python -m scraper.cli cinemaxx --headed
```

Output:

```text
output/
  2026-09-08/
    Movie.xlsx
    Theater.xlsx
    Screen.xlsx
    Format.xlsx
    MovieTheater.xlsx
    Showtime.xlsx
    scrape_report.json
```

## Important import note

The exporter intentionally uses the same human-readable values expected by the current Django import resources:

- Movie -> title
- Theater -> name
- Screen -> name
- Format -> name
- Showtime -> movie/theater/screen/formats text

It does NOT generate production database IDs.

Before importing `Showtime.xlsx`, the corresponding Movie, Theater, Screen and Format records should exist in Django.

## Data quality

The runner refuses to write a successful output when a scraper returns zero movies/showtimes unless `--allow-empty` is explicitly supplied.

Every run produces `scrape_report.json`.

## Architecture

```text
Cinema website
      |
      +-- requests/BeautifulSoup
      |
      +-- Playwright when JS is required
      |
      v
Cinema-specific parser
      |
      v
Normalized records
      |
      v
Validation
      |
      v
Excel exporter
      |
      v
Django Admin import
```

## Disclaimer

Cinema websites change. Selectors and parser rules should be treated as configuration/code that may require maintenance. Respect each site's robots.txt, terms, rate limits and applicable law.


## Multi-day scraping

The CLI defaults to a 10-day requested window:

```bash
python -m scraper.cli all --date 2026-09-08 --days 10
```

The scraper collects all results it can obtain and writes ONE combined import
package. For date-based cinemas, `--days` controls the requested window; the
default 10 dates cover today and the next 9 days. The option is not a promise
that a cinema publishes that many days; each cinema controls its own
publication horizon. CinemaxX retrieves every film and showtime in its
published schedule, including dates beyond that window. Cineplex Germering and
Neufahrn each render their published schedule on one program page; the scraper collects all displayed
dates and embedded performances from that page, including sessions without a
rendered ticket link, and does not use `--days` as a limit. Mathäser follows
its weekly program pages until no further week is published.

Important: if a cinema only publishes 7 days, running the scraper every 10 days
creates a 3-day freshness gap. If you want the frontend to always have the
latest schedule, schedule the scraper at least as often as the shortest
publication horizon. A 10-day cadence is appropriate only if a freshness gap
of a few days is acceptable.

## Movie ↔ theater relationship

The scraper does NOT write a giant theater list into the Movie row.

Instead:

```text
Movie
  |
  +--- MovieTheater ---> Theater

Showtime
  |
  +--- Movie
  +--- Theater
  +--- Screen
```

`MovieTheater.xlsx` is derived from scraped showtimes, so the relationship is
created separately and can scale to many theaters. The scraper intentionally
does NOT put a huge comma-separated theater list into `Movie.xlsx`.

This matches the Django `Movie.theaters` ManyToMany relationship through
`MovieTheater`.

## Chain families

The uploaded Book My Film theater list contains 142 theaters. The project
currently covers the major families visible in that dataset (Cineplex,
CinemaxX, Mathäser, KINOPOLIS, Cinema München and City Kinos).

Independent cinemas are deliberately NOT assigned a fake generic scraper.
They need their actual official program URL and their own parser family when
their markup/API differs. The registry has disabled placeholders for this
purpose.

## Recommended import order

1. Theater.xlsx
2. Screen.xlsx
3. Format.xlsx
4. Movie.xlsx
5. MovieTheater.xlsx
6. Showtime.xlsx

Because Showtime has foreign keys to Movie, Theater and Screen.

For a large run, import the reference tables first, then relationships and
showtimes.
