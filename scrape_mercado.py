#!/usr/bin/env python3
"""Scrape Mercado Familiar dates for ONE municipality from MiAgendaPR.com.

Usage:
    python scrape_mercado.py                 # uses MUNICIPIO below
    python scrape_mercado.py Cayey           # override the municipality
    python scrape_mercado.py Cayey --all     # include past dates too

Output: mercado.json (same folder)
Install: pip install requests beautifulsoup4
"""
import json
import re
import sys
import unicodedata
from datetime import date, datetime

import requests
from bs4 import BeautifulSoup

URL = "https://www.miagendapr.com/event/proximas-fechas-del-mercado-familiar/"
MUNICIPIO = "San Juan"      # change to "Cayey" to test with December data
OUT_FILE = "mercado.json"

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}
MES_RE = "|".join(MESES)

# "Martes, 1 de diciembre"
DATE_RE = re.compile(
    rf"^(lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo),?\s+"
    rf"(\d{{1,2}})\s+de\s+({MES_RE})\b", re.I)
# "Diciembre 2026" (month section heading, gives us the year)
HEADER_RE = re.compile(rf"\b({MES_RE})\s+(20\d{{2}})\b", re.I)
# "• Cayey – Estadio Pedro Montañez"
ENTRY_RE = re.compile(r"^[•·]\s*(.+?)\s+[–—-]\s+(.+)$")
TIME_RE = re.compile(r"^🕑\s*(.+)$")
MAPS_RE = re.compile(r"\[\[(.+?)\]\]")
NOTE_RE = re.compile(r"^Nota:\s*(.+)$", re.I)


def norm(s: str) -> str:
    """Lowercase + strip accents so 'San Germán' == 'san german'."""
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower().strip()


HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-PR,es;q=0.9,en;q=0.8",
    "Referer": "https://www.google.com/",
}


def download(url: str) -> str:
    """Try to look like a real Chrome browser (some sites block scripts)."""
    errors = []
    try:  # best option: copies Chrome's network fingerprint
        from curl_cffi import requests as cffi
        r = cffi.get(url, impersonate="chrome", timeout=30, headers={"Accept-Language": HEADERS["Accept-Language"]})
        if r.status_code == 200:
            return r.text
        errors.append(f"curl_cffi: HTTP {r.status_code}")
    except Exception as e:  # not installed or failed
        errors.append(f"curl_cffi: {e}")
    r = requests.get(url, timeout=30, headers=HEADERS)
    if r.status_code == 200:
        return r.text
    raise RuntimeError(f"No se pudo descargar la pagina (HTTP {r.status_code}). Intentos: {errors}")


def fetch_lines(url: str = URL, html: str | None = None) -> list[str]:
    if html is None:
        html = download(url)
    soup = BeautifulSoup(html, "html.parser")
    # Keep the Google Maps link: swap each "oprime aquí" link for [[url]]
    for a in soup.find_all("a", href=True):
        if "oprime" in a.get_text().lower():
            a.replace_with(f"[[{a['href']}]]")
    # <br> and block tags = real line breaks; inline tags (<strong>, <a>) are not,
    # otherwise "• <strong>Cayey</strong> – ..." would be split across lines.
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for blk in soup.find_all(["p", "div", "li", "blockquote", "h1", "h2", "h3", "h4"]):
        blk.append("\n")
    text = soup.get_text("")
    text = text.replace("\xa0", " ")
    return [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if ln.strip()]


def parse(lines: list[str]) -> list[dict]:
    events, year, cur_date, cur = [], None, None, None
    for ln in lines:
        ln = ln.lstrip("> ").strip()

        if (m := DATE_RE.match(ln)):
            if year is None:
                year = date.today().year
            weekday, day, mes = m.group(1), int(m.group(2)), MESES[m.group(3).lower()]
            cur_date = date(year, mes, day)
            cur = None
            continue

        # Section headings like "🍍 Diciembre 2026" set the year (not date lines)
        if (h := HEADER_RE.search(ln)) and len(ln) < 40 and not ln.startswith("•"):
            year = int(h.group(2))
            continue

        if (m := ENTRY_RE.match(ln)) and cur_date:
            cur = {"date": cur_date.isoformat(), "weekday": cur_date.strftime("%A"),
                   "municipio": m.group(1).strip(), "lugar": m.group(2).strip(),
                   "hora": None, "mapa": None, "nota": None}
            events.append(cur)
            continue

        if cur:
            if (m := MAPS_RE.search(ln)):
                cur["mapa"] = m.group(1)
            elif (m := TIME_RE.match(ln)):
                cur["hora"] = m.group(1).strip()
            elif (m := NOTE_RE.match(ln)):
                cur["nota"] = m.group(1).strip()
    return events


def scrape(municipio: str, include_past: bool = False, html: str | None = None) -> dict:
    events = parse(fetch_lines(html=html))
    target = norm(municipio)
    mine = [e for e in events if norm(e["municipio"]) == target]
    if not include_past:
        today = date.today().isoformat()
        mine = [e for e in mine if e["date"] >= today]
    mine.sort(key=lambda e: e["date"])
    return {
        "municipio": municipio,
        "checked": datetime.now().isoformat(timespec="minutes"),
        "source": URL,
        "total_events_on_page": len(events),
        "events": mine,
    }


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    result = scrape(args[0] if args else MUNICIPIO, include_past="--all" in sys.argv)
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"{len(result['events'])} event(s) for {result['municipio']} "
          f"(page had {result['total_events_on_page']} total) -> {OUT_FILE}")
