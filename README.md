Kansas SOS Business Entity Scraper

A powerful and fully automated web scraper for collecting business entity records from the Kansas Secretary of State (SOS) website.
This tool uses Selenium, BeautifulSoup, and optional 2Captcha integration to handle dynamic pages, CAPTCHAs, and multi-window navigation reliably.

⭐ Overview

This scraper automates the Kansas Business Entity Search process, extracts complete business record details, and stores them as structured JSON files.
It is specifically built to handle:

reCAPTCHA (manual or auto via 2Captcha API)

Dynamic DOM changes

Overlay blockers

Multi-window entity detail pages

Large-scale batch searches

Reliable extraction using regex + HTML parsing

Use it to analyze businesses, create datasets, or perform large-volume searches.

📌 Key Features
✔ Automated Search

Enters defined keywords into the Kansas SOS business search portal.

✔ CAPTCHA Handling

Auto-solve via 2Captcha (optional)

Manual solving fallback

✔ Smart Table Detection

Accurately detects and extracts business result rows, even if the website markup changes.

✔ Multi-window Management

Safely opens entity detail pages in new tabs/windows and extracts data.

✔ Data Extraction

Pulls fields such as:

Business ID

Business Name

Entity Type

Jurisdiction

Status

Formation Date

Resident Agent

Reporting dates

And more (as available)

✔ Data Storage

Saves raw HTML

Converts into clean JSON

Automatically deletes processed HTML files

✔ Anti-Stale Element Logic

Collects all result links before opening detail pages to avoid Selenium stale element errors.
