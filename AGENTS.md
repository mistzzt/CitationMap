# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

CitationMap is a Python tool that generates interactive HTML world maps showing where Google Scholar citations come from geographically. Distributed on PyPI as `citation-map`.

## Commands

```bash
# Install locally for development
pip install -e .

# Install from PyPI
pip install citation-map --upgrade

# Run the demo
python demo/demo.py
```

There is no test suite, linter, or CI/CD pipeline configured.

## Architecture

The codebase is a two-module Python package with a 5-stage pipeline:

### Pipeline (`citation_map/citation_map.py`)

`generate_citation_map(scholar_id, ...)` orchestrates these stages sequentially, with pickle-based caching between stages 1 and 2:

1. **Find Citing Authors** — fetches publications via `scholarly`, then finds all citing authors using multiprocessing (default 16 processes)
2. **Find Citing Affiliations** — two strategies: **conservative** (Google Scholar verified org ID only) vs **aggressive** (self-reported affiliation string)
3. **Clean Affiliation Names** — rule-based NLP to extract institution names from free-text
4. **Geocode Affiliations** — converts affiliations to lat/lon via `geopy.Nominatim` (single-threaded per API policy); includes hardcoded locations for major tech companies
5. **Generate Map & Export** — creates interactive `folium` map + CSV export

### Web Scraping (`citation_map/scholarly_support.py`)

Wraps Selenium WebDriver (Chrome) for CAPTCHA handling. Uses a global Chrome instance with manual user-triggered CAPTCHA solving via browser popup. Random delays (1-5s) between requests.

### Key Design Decisions

- Tuple-based data flow through pipeline stages: `(author_id, citing_paper, cited_paper)` extended with affiliation/location data at each stage
- Two-level pickle caching in `cache/{scholar_id}/` allows switching between conservative/aggressive approaches without re-scraping
- Multiprocessing requires `if __name__ == '__main__'` guard in user scripts
- Chrome browser must be installed (not headless — needed for manual CAPTCHA solving)
