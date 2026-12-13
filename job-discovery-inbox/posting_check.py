"""Checks a job posting before the scout keeps it.

Search results and job feeds often point at postings that have closed, and
their search snippets rarely say where a job really is. This module asks the
job's own ATS (Ashby, Lever, Greenhouse, SmartRecruiters, Personio) for the
live posting, or reads the page itself for other sites, and answers three
questions:

1. Is the posting still open?
2. Where is it (city, country, remote)?
3. Can the candidate work there, given the countries they may already work in
   and whether the posting offers visa sponsorship?
"""

from __future__ import annotations

import html
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import parse_qs, urlparse

TIMEOUT = 8
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,de;q=0.8",
}

OPEN, CLOSED, UNKNOWN = "open", "closed", "unknown"


@dataclass
class PostingInfo:
    """What the check learned about one posting."""

    status: str = UNKNOWN          # open | closed | unknown
    reason: str = ""               # why it is closed, or why the check couldn't tell
    title: str = ""
    company: str = ""
    location: str = ""             # human-readable, e.g. "Berlin, Germany (Hybrid)"
    countries: Set[str] = field(default_factory=set)   # canonical country names
    remote: Optional[bool] = None
    text: str = ""                 # plain-text job description, when available
    checked_with: str = ""         # "ashby", "lever", ..., "page"


# --- Countries ---------------------------------------------------------------

_COUNTRY_ALIASES: Dict[str, Tuple[str, ...]] = {
    "germany": ("germany", "deutschland", "de", "deu"),
    "austria": ("austria", "österreich", "at", "aut"),
    "switzerland": ("switzerland", "schweiz", "suisse", "ch", "che"),
    "netherlands": ("netherlands", "the netherlands", "nederland", "holland", "nl", "nld"),
    "belgium": ("belgium", "belgië", "belgique", "be", "bel"),
    "luxembourg": ("luxembourg", "lu", "lux"),
    "france": ("france", "fr", "fra"),
    "spain": ("spain", "españa", "es", "esp"),
    "portugal": ("portugal", "pt", "prt"),
    "italy": ("italy", "italia", "it", "ita"),
    "ireland": ("ireland", "ie", "irl"),
    "united kingdom": ("united kingdom", "uk", "u.k.", "gb", "gbr", "great britain",
                       "england", "scotland", "wales", "northern ireland"),
    "denmark": ("denmark", "danmark", "dk", "dnk"),
    "sweden": ("sweden", "sverige", "se", "swe"),
    "norway": ("norway", "norge", "no", "nor"),
    "finland": ("finland", "suomi", "fi", "fin"),
    "estonia": ("estonia", "ee", "est"),
    "latvia": ("latvia", "lv", "lva"),
    "lithuania": ("lithuania", "lt", "ltu"),
    "poland": ("poland", "polska", "pl", "pol"),
    "czechia": ("czechia", "czech republic", "cz", "cze"),
    "slovakia": ("slovakia", "sk", "svk"),
    "hungary": ("hungary", "magyarország", "hu", "hun"),
    "romania": ("romania", "ro", "rou"),
    "bulgaria": ("bulgaria", "bg", "bgr"),
    "greece": ("greece", "gr", "grc"),
    "croatia": ("croatia", "hr", "hrv"),
    "slovenia": ("slovenia", "si", "svn"),
    "serbia": ("serbia", "rs", "srb"),
    "cyprus": ("cyprus", "cy", "cyp"),
    "malta": ("malta", "mt", "mlt"),
    "ukraine": ("ukraine", "ua", "ukr"),
    "turkey": ("turkey", "türkiye", "turkiye", "tr", "tur"),
    "united states": ("united states", "united states of america", "usa", "us", "u.s.", "u.s.a."),
    "canada": ("canada", "ca", "can"),
    "mexico": ("mexico", "mx", "mex"),
    "brazil": ("brazil", "brasil", "br", "bra"),
    "argentina": ("argentina", "ar", "arg"),
    "india": ("india", "in", "ind"),
    "israel": ("israel", "il", "isr"),
    "united arab emirates": ("united arab emirates", "uae", "ae", "are"),
    "singapore": ("singapore", "sg", "sgp"),
    "japan": ("japan", "jp", "jpn"),
    "china": ("china", "cn", "chn"),
    "australia": ("australia", "au", "aus"),
    "new zealand": ("new zealand", "nz", "nzl"),
    "philippines": ("philippines", "ph", "phl"),
    "south africa": ("south africa", "za", "zaf"),
    "nigeria": ("nigeria", "ng", "nga"),
    "egypt": ("egypt", "eg", "egy"),
}

# Two- and three-letter codes are matched only when a whole location field is
# the code ("DE", "USA") or the part after the last comma ("Berlin, DE");
# inside free text they collide with ordinary words ("in", "it", "no").
_CODE_TO_COUNTRY: Dict[str, str] = {}
_NAME_TO_COUNTRY: Dict[str, str] = {}
for _country, _aliases in _COUNTRY_ALIASES.items():
    for _alias in _aliases:
        if len(_alias.replace(".", "")) <= 3:
            _CODE_TO_COUNTRY[_alias.replace(".", "")] = _country
        else:
            _NAME_TO_COUNTRY[_alias] = _country

_CITY_TO_COUNTRY: Dict[str, str] = {}
for _country, _cities in {
    "germany": ("berlin", "munich", "münchen", "muenchen", "hamburg", "frankfurt", "cologne", "köln",
                "koeln", "düsseldorf", "dusseldorf", "duesseldorf", "stuttgart", "leipzig", "dresden",
                "karlsruhe", "nuremberg", "nürnberg", "nuernberg", "erlangen", "hannover", "hanover",
                "bonn", "essen", "dortmund", "mannheim", "heidelberg", "darmstadt", "aachen", "bremen",
                "freiburg", "potsdam", "mainz", "wiesbaden", "böblingen", "boeblingen", "ingolstadt",
                "regensburg", "augsburg", "ulm", "wolfsburg", "kiel", "münster", "muenster"),
    "united kingdom": ("london", "manchester", "edinburgh", "bristol", "cambridge", "oxford", "leeds",
                       "glasgow", "birmingham", "belfast", "cardiff", "sheffield"),
    "france": ("paris", "lyon", "bordeaux", "toulouse", "nantes", "lille", "marseille", "nice",
               "montpellier", "strasbourg", "villeneuve d'ascq"),
    "netherlands": ("amsterdam", "rotterdam", "utrecht", "eindhoven", "the hague", "den haag", "delft",
                    "groningen"),
    "belgium": ("brussels", "bruxelles", "brussel", "leuven", "antwerp", "antwerpen", "ghent", "gent"),
    "austria": ("vienna", "wien", "graz", "linz", "salzburg", "innsbruck"),
    "switzerland": ("zurich", "zürich", "geneva", "genève", "basel", "bern", "lausanne", "zug", "lugano"),
    "poland": ("warsaw", "warszawa", "krakow", "kraków", "wroclaw", "wrocław", "gdansk", "gdańsk",
               "poznan", "poznań", "lodz", "łódź"),
    "spain": ("madrid", "barcelona", "valencia", "seville", "sevilla", "malaga", "málaga", "bilbao"),
    "portugal": ("lisbon", "lisboa", "porto"),
    "italy": ("milan", "milano", "rome", "roma", "turin", "torino", "bologna"),
    "ireland": ("dublin", "cork", "galway"),
    "denmark": ("copenhagen", "københavn", "aarhus"),
    "sweden": ("stockholm", "gothenburg", "göteborg", "malmö", "malmo"),
    "norway": ("oslo", "bergen"),
    "finland": ("helsinki", "espoo", "tampere"),
    "estonia": ("tallinn", "tartu"),
    "czechia": ("prague", "praha", "brno"),
    "hungary": ("budapest",),
    "romania": ("bucharest", "bucurești", "cluj-napoca", "cluj"),
    "greece": ("athens",),
    "ukraine": ("kyiv", "kiev", "lviv", "kharkiv"),
    "turkey": ("istanbul", "ankara"),
    "israel": ("tel aviv", "jerusalem", "haifa"),
    "united states": ("new york", "san francisco", "seattle", "boston", "austin", "chicago",
                      "los angeles", "denver", "atlanta", "pleasanton", "raleigh", "san jose",
                      "palo alto", "mountain view", "miami", "washington, d.c."),
    "canada": ("toronto", "vancouver", "montreal", "montréal", "ottawa", "calgary", "waterloo"),
    "india": ("bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "delhi", "new delhi",
              "gurgaon", "gurugram", "noida", "chennai", "kolkata"),
    "singapore": ("singapore",),
    "australia": ("sydney", "melbourne", "brisbane"),
    "brazil": ("são paulo", "sao paulo", "rio de janeiro"),
    "argentina": ("buenos aires",),
    "united arab emirates": ("dubai", "abu dhabi"),
}.items():
    for _city in _cities:
        _CITY_TO_COUNTRY[_city] = _country

_US_STATES = frozenset(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
    "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split()
)
_US_STATE_RE = re.compile(r",\s*(" + "|".join(sorted(_US_STATES)) + r")\b(?!\s*[a-z])")

_UPPER_CODES = {"US": "united states", "USA": "united states", "UK": "united kingdom"}
_UPPER_CODE_RE = re.compile(r"(?<![A-Za-z.])(U\.S\.A\.|U\.S\.|U\.K\.|USA|US|UK)(?![A-Za-z])")

_NAME_RE = re.compile(
    r"(?<![\w])(" + "|".join(sorted((re.escape(n) for n in list(_NAME_TO_COUNTRY) + list(_CITY_TO_COUNTRY)),
                                    key=len, reverse=True)) + r")(?![\w])",
    re.IGNORECASE,
)


def canonical_country(value: str) -> Optional[str]:
    """Maps a country name or ISO code ("DE", "Deutschland", "USA") to its canonical name."""
    if not value:
        return None
    v = value.strip().lower().rstrip(".")
    return _NAME_TO_COUNTRY.get(v) or _CODE_TO_COUNTRY.get(v.replace(".", ""))


def countries_in(location: str) -> Set[str]:
    """Countries named in a location string, from country names, codes, known cities and US states.

    "Berlin, Germany" -> {"germany"}; "Pleasanton, CA" -> {"united states"};
    "Remote (US or Canada)" -> {"united states", "canada"}.
    """
    found: Set[str] = set()
    if not location:
        return found
    for m in _NAME_RE.finditer(location):
        word = m.group(1).lower()
        found.add(_NAME_TO_COUNTRY.get(word) or _CITY_TO_COUNTRY[word])
    # "Remote U.S.", "London UK": upper-case codes inside a longer location.
    for m in _UPPER_CODE_RE.finditer(location):
        found.add(_UPPER_CODES[m.group(1).replace(".", "")])
    # "Austin, TX": a US state code, but only when nothing else names a country,
    # so "Berlin, DE" stays Germany rather than Delaware.
    if not found and _US_STATE_RE.search(location):
        found.add("united states")
    # Whole field, comma-separated parts, or parenthesised parts that are just a code.
    for part in re.split(r"[,/;()|]| or | and ", location):
        token = part.strip()
        if len(token.replace(".", "")) > 3:
            continue
        if "united states" in found and token.upper() in _US_STATES:
            continue  # "Pleasanton, CA" is California, not Canada
        code = canonical_country(token)
        if code:
            found.add(code)
    return found


# --- Page text helpers -------------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<(script|style|noscript)\b.*?</\1>", re.IGNORECASE | re.DOTALL)


def html_to_text(markup: str) -> str:
    if not markup:
        return ""
    text = _SCRIPT_RE.sub(" ", markup)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


CLOSED_MARKERS = (
    "this job has expired",
    "job has expired",
    "this job is no longer available",
    "job is no longer available",
    "position is no longer available",
    "this position has been filled",
    "position has been filled",
    "no longer accepting applications",
    "not accepting applications",
    "this job posting is closed",
    "this job is closed",
    "the job you are looking for is no longer",
    "job you're looking for is no longer",
    "this vacancy has been filled",
    "vacancy is no longer available",
    "diese stelle ist leider nicht mehr verfügbar",
    "diese stelle ist nicht mehr verfügbar",
    "die stelle ist bereits besetzt",
    "stellenanzeige ist nicht mehr aktiv",
    "cette offre n'est plus disponible",
)


def closed_marker(text: str) -> Optional[str]:
    lower = (text or "").lower()
    for marker in CLOSED_MARKERS:
        if marker in lower:
            return marker
    return None


def _job_id_from_path(path: str) -> Optional[str]:
    """The last path segment that looks like a posting id (digits, UUID, or id-slug)."""
    for seg in reversed([s for s in path.split("/") if s]):
        if re.fullmatch(r"[0-9a-f]{8}-[0-9a-f-]{27,}", seg, re.IGNORECASE):
            return seg.lower()
        m = re.match(r"(\d{4,})", seg)
        if m:
            return m.group(1)
    return None


# --- ATS checks --------------------------------------------------------------

def _get(session, url: str, **kwargs):
    return session.get(url, headers=HEADERS, timeout=TIMEOUT, **kwargs)


# Ashby boards and Personio feeds list every job a company has, so one fetch
# serves all of that company's matches in a run.
_BOARD_CACHE: Dict[str, Any] = {}


def clear_cache() -> None:
    _BOARD_CACHE.clear()


def _cached_get(session, url: str):
    if url not in _BOARD_CACHE:
        _BOARD_CACHE[url] = _get(session, url)
    return _BOARD_CACHE[url]


def _join_locations(parts: Iterable[str]) -> str:
    seen: List[str] = []
    for p in parts:
        p = (p or "").strip()
        if p and p not in seen:
            seen.append(p)
    return " / ".join(seen)


def _with_workplace(location: str, workplace: str) -> str:
    workplace = (workplace or "").strip().lower()
    label = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site", "on-site": "On-site"}.get(workplace)
    if label and label.lower() not in location.lower():
        return f"{location} ({label})" if location else label
    return location


def check_ashby(session, org: str, job_id: str) -> PostingInfo:
    res = _cached_get(session, f"https://api.ashbyhq.com/posting-api/job-board/{org}")
    if res.status_code != 200:
        return PostingInfo(reason=f"Ashby board returned HTTP {res.status_code}", checked_with="ashby")
    jobs = res.json().get("jobs", []) or []
    job = next((j for j in jobs if str(j.get("id", "")).lower() == job_id.lower()
                or job_id.lower() in str(j.get("jobUrl", "")).lower()), None)
    if not job:
        return PostingInfo(status=CLOSED, reason="no longer on the company's Ashby job board", checked_with="ashby")
    if job.get("isListed") is False:
        return PostingInfo(status=CLOSED, reason="unlisted on Ashby", checked_with="ashby")
    locs = [job.get("location", "")] + [s.get("location", "") for s in job.get("secondaryLocations") or []]
    countries: Set[str] = set()
    addr = ((job.get("address") or {}).get("postalAddress") or {})
    if canonical_country(addr.get("addressCountry", "")):
        countries.add(canonical_country(addr["addressCountry"]))
    for loc in locs:
        countries |= countries_in(loc)
    workplace = job.get("workplaceType") or ""
    return PostingInfo(
        status=OPEN, title=job.get("title", ""), location=_with_workplace(_join_locations(locs), workplace),
        countries=countries, remote=(workplace.lower() == "remote") or bool(job.get("isRemote")),
        text=job.get("descriptionPlain") or html_to_text(job.get("descriptionHtml", "")),
        checked_with="ashby",
    )


def check_lever(session, host: str, company: str, job_id: str) -> PostingInfo:
    api_host = "api.eu.lever.co" if ".eu." in host else "api.lever.co"
    res = _get(session, f"https://{api_host}/v0/postings/{company}/{job_id}")
    if res.status_code == 404:
        return PostingInfo(status=CLOSED, reason="Lever says the posting no longer exists", checked_with="lever")
    if res.status_code != 200:
        return PostingInfo(reason=f"Lever returned HTTP {res.status_code}", checked_with="lever")
    job = res.json()
    cats = job.get("categories") or {}
    locs = [cats.get("location", "")] + list(cats.get("allLocations") or [])
    countries = set()
    if canonical_country(job.get("country", "")):
        countries.add(canonical_country(job["country"]))
    for loc in locs:
        countries |= countries_in(loc)
    lists = " ".join(f"{li.get('text', '')} {html_to_text(li.get('content', ''))}" for li in job.get("lists") or [])
    text = " ".join([job.get("descriptionPlain", ""), lists, job.get("additionalPlain", "")])
    workplace = job.get("workplaceType") or ""
    return PostingInfo(
        status=OPEN, title=job.get("text", ""), location=_with_workplace(_join_locations(locs), workplace),
        countries=countries, remote=workplace.lower() == "remote", text=text.strip(), checked_with="lever",
    )


def check_greenhouse(session, board: str, job_id: str) -> PostingInfo:
    res = _get(session, f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}")
    if res.status_code == 404:
        return PostingInfo(status=CLOSED, reason="Greenhouse says the posting no longer exists",
                           checked_with="greenhouse")
    if res.status_code != 200:
        return PostingInfo(reason=f"Greenhouse returned HTTP {res.status_code}", checked_with="greenhouse")
    job = res.json()
    loc = (job.get("location") or {}).get("name", "")
    offices = [o.get("location") or o.get("name", "") for o in job.get("offices") or []]
    countries = countries_in(loc)
    if not countries:
        for o in offices:
            countries |= countries_in(o)
    return PostingInfo(
        status=OPEN, title=job.get("title", ""), company=job.get("company_name", "") or "",
        location=loc or _join_locations(offices), countries=countries,
        remote="remote" in loc.lower() or None, text=html_to_text(html.unescape(job.get("content", ""))),
        checked_with="greenhouse",
    )


def check_smartrecruiters(session, company: str, job_id: str) -> PostingInfo:
    res = _get(session, f"https://api.smartrecruiters.com/v1/companies/{company}/postings/{job_id}")
    if res.status_code == 404:
        return PostingInfo(status=CLOSED, reason="SmartRecruiters says the posting no longer exists",
                           checked_with="smartrecruiters")
    if res.status_code != 200:
        return PostingInfo(reason=f"SmartRecruiters returned HTTP {res.status_code}", checked_with="smartrecruiters")
    job = res.json()
    if job.get("active") is False:
        return PostingInfo(status=CLOSED, reason="SmartRecruiters marks the posting inactive",
                           checked_with="smartrecruiters")
    loc = job.get("location") or {}
    loc_text = loc.get("fullLocation") or ", ".join(
        p for p in (loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()) if p)
    countries = countries_in(loc_text)
    if canonical_country(loc.get("country", "")):
        countries.add(canonical_country(loc["country"]))
    sections = ((job.get("jobAd") or {}).get("sections") or {})
    text = " ".join(html_to_text((s or {}).get("text", "")) for s in sections.values())
    remote = bool(loc.get("remote"))
    return PostingInfo(
        status=OPEN, title=job.get("name", ""), company=(job.get("company") or {}).get("name", ""),
        location=_with_workplace(loc_text, "remote" if remote else ("hybrid" if loc.get("hybrid") else "")),
        countries=countries, remote=remote, text=text, checked_with="smartrecruiters",
    )


def check_personio(session, host: str, job_id: str) -> PostingInfo:
    page = _get(session, f"https://{host}/job/{job_id}?language=en", allow_redirects=True)
    if page.status_code in (404, 410):
        return PostingInfo(status=CLOSED, reason="Personio says the posting no longer exists",
                           checked_with="personio")
    feed = _cached_get(session, f"https://{host}/xml?language=en")
    if feed.status_code != 200:
        if page.status_code == 200:
            return _from_page_html(page.text, checked_with="personio")
        return PostingInfo(reason=f"Personio returned HTTP {page.status_code}", checked_with="personio")
    try:
        root = ET.fromstring(feed.content)
    except ET.ParseError:
        return _from_page_html(page.text, checked_with="personio") if page.status_code == 200 else PostingInfo(
            reason="Personio feed unreadable", checked_with="personio")
    for pos in root.iter("position"):
        if (pos.findtext("id") or "").strip() != job_id:
            continue
        offices = [pos.findtext("office") or ""] + [o.text or "" for o in pos.iter("office")]
        location = _join_locations(offices)
        countries: Set[str] = set()
        for o in offices:
            countries |= countries_in(o)
        text = " ".join(html_to_text(d.findtext("value") or "") for d in pos.iter("jobDescription"))
        return PostingInfo(
            status=OPEN, title=pos.findtext("name") or "", company=pos.findtext("subcompany") or "",
            location=location, countries=countries, text=text, checked_with="personio",
            remote="remote" in location.lower() or None,
        )
    return PostingInfo(status=CLOSED, reason="no longer in the company's Personio job feed", checked_with="personio")


# --- Generic page check ------------------------------------------------------

def _json_ld_postings(markup: str) -> List[Dict[str, Any]]:
    postings = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', markup or "",
                            re.IGNORECASE | re.DOTALL):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                if item.get("@type") == "JobPosting" or "JobPosting" in (item.get("@type") or []):
                    postings.append(item)
                stack.extend(v for v in item.get("@graph", []) if isinstance(v, dict))
            elif isinstance(item, list):
                stack.extend(item)
    return postings


def _from_page_html(markup: str, checked_with: str = "page") -> PostingInfo:
    text = html_to_text(markup)[:30000]
    marker = closed_marker(text)
    if marker:
        return PostingInfo(status=CLOSED, reason=f'page says "{marker}"', checked_with=checked_with)

    info = PostingInfo(status=OPEN, text=text, checked_with=checked_with)
    for posting in _json_ld_postings(markup):
        info.title = info.title or str(posting.get("title", ""))
        org = posting.get("hiringOrganization") or {}
        if isinstance(org, dict):
            info.company = info.company or str(org.get("name", ""))
        valid = str(posting.get("validThrough", ""))[:10]
        try:
            if valid and datetime.strptime(valid, "%Y-%m-%d").date() < date.today():
                return PostingInfo(status=CLOSED, reason=f"posting expired on {valid}", checked_with=checked_with)
        except ValueError:
            pass
        locs = posting.get("jobLocation") or []
        locs = locs if isinstance(locs, list) else [locs]
        parts = []
        for loc in locs:
            addr = (loc or {}).get("address") or {}
            if isinstance(addr, str):
                parts.append(addr)
                info.countries |= countries_in(addr)
                continue
            country = addr.get("addressCountry")
            if isinstance(country, dict):
                country = country.get("name", "")
            city = addr.get("addressLocality", "")
            parts.append(", ".join(p for p in (city, country) if p))
            if canonical_country(str(country or "")):
                info.countries.add(canonical_country(str(country)))
            info.countries |= countries_in(city or "")
        reqs = posting.get("applicantLocationRequirements") or []
        for req in reqs if isinstance(reqs, list) else [reqs]:
            name = req.get("name", "") if isinstance(req, dict) else str(req)
            info.countries |= countries_in(name) | ({canonical_country(name)} - {None})
        if str(posting.get("jobLocationType", "")).upper() == "TELECOMMUTE":
            info.remote = True
            parts.append("Remote")
        info.location = info.location or _join_locations(parts)
        desc = html_to_text(str(posting.get("description", "")))
        if desc:
            info.text = desc
    return info


def check_page(session, url: str) -> PostingInfo:
    res = _get(session, url, allow_redirects=True)
    if res.status_code in (404, 410):
        return PostingInfo(status=CLOSED, reason=f"page returns HTTP {res.status_code}")
    if res.status_code != 200:
        return PostingInfo(reason=f"page returned HTTP {res.status_code}")
    # A posting that redirects to a page without its id (usually the careers index) has closed.
    job_id = _job_id_from_path(urlparse(url).path) or next(iter(parse_qs(urlparse(url).query).get("gh_jid", [])), None)
    final = str(getattr(res, "url", "") or url)
    if job_id and final != url and job_id not in final.lower():
        return PostingInfo(status=CLOSED, reason=f"posting now redirects to {final}")
    return _from_page_html(res.text)


# --- Dispatcher --------------------------------------------------------------

def check_posting(url: str, session=None) -> PostingInfo:
    """Looks a posting up at its source. Never raises; a failed check returns status "unknown"."""
    if not url:
        return PostingInfo(reason="no URL")
    if session is None:
        import requests
        session = requests
    parsed = urlparse(url)
    host = parsed.netloc.lower().split(":")[0]
    parts = [p for p in parsed.path.split("/") if p]
    try:
        if host in ("x.com", "twitter.com", "www.x.com", "www.twitter.com"):
            return PostingInfo(reason="social post, not a job posting")
        if host == "jobs.ashbyhq.com" and len(parts) >= 2:
            return check_ashby(session, parts[0], parts[1])
        if host.endswith("lever.co") and host.startswith("jobs.") and len(parts) >= 2:
            return check_lever(session, host, parts[0], parts[1])
        if host.endswith("greenhouse.io") and "jobs" in parts:
            i = parts.index("jobs")
            if i >= 1 and len(parts) > i + 1 and parts[i + 1].isdigit():
                return check_greenhouse(session, parts[i - 1], parts[i + 1])
        if host == "jobs.smartrecruiters.com" and len(parts) >= 2:
            m = re.match(r"(\d+)", parts[1])
            if m:
                return check_smartrecruiters(session, parts[0], m.group(1))
        if host.endswith(".jobs.personio.de") or host.endswith(".jobs.personio.com"):
            if len(parts) >= 2 and parts[0] == "job" and parts[1].isdigit():
                return check_personio(session, host, parts[1])
        return check_page(session, url)
    except Exception as exc:  # network errors, bad JSON: keep the lead, flag the check as unknown
        return PostingInfo(reason=f"check failed: {type(exc).__name__}")


# --- Work permit -------------------------------------------------------------

_AUTH_RE = re.compile(
    r"(?:authori[sz]ed\s+to\s+work\s+in|authori[sz]ation\s+to\s+work\s+in|work\s+authori[sz]ation\s+(?:in|for)|"
    r"right\s+to\s+work\s+in|eligible\s+to\s+work\s+in|permit\s+to\s+work\s+in|legally\s+(?:able|allowed)\s+to\s+work\s+in)"
    r"\s+(?:the\s+)?([A-Za-zÀ-ÿ .]{2,30})",
    re.IGNORECASE,
)
_VISA_SPONSOR_RE = re.compile(
    r"visa\s+sponsorship|sponsor(?:s|ing)?\s+(?:your\s+|work\s+|the\s+)?(?:visas?|work\s+permits?)|"
    r"visa\s+(?:support|assistance|help)|(?:support|help|assistance)\s+with\s+(?:your\s+|the\s+)?"
    r"(?:visa|work\s+permit|immigration)|work\s+permit\s+(?:support|assistance|sponsorship)|"
    r"immigration\s+support|blue\s+card\s+(?:support|sponsorship|application)",
    re.IGNORECASE,
)
_NO_SPONSOR_RE = re.compile(
    r"(no|not|unable\s+to|cannot|can't|do\s+not|does\s+not|won't|will\s+not)\s+(offer\s+|provide\s+)?"
    r"(visa\s+)?sponsor(ship)?",
    re.IGNORECASE,
)


def required_work_countries(text: str) -> Set[str]:
    """Countries the posting says you must already be allowed to work in."""
    found: Set[str] = set()
    for m in _AUTH_RE.finditer(text or ""):
        found |= countries_in(m.group(1))
    return found


def offers_visa_sponsorship(text: str) -> bool:
    """True when the posting offers help with a visa or work permit.

    Relocation help alone doesn't count: it doesn't give you the right to work.
    """
    for m in _VISA_SPONSOR_RE.finditer(text or ""):
        prefix = text[max(0, m.start() - 40):m.start()].lower()
        if re.search(r"\b(no|not|cannot|can't|unable\s+to|without|don't|do\s+not|does\s+not)\b[\w\s]{0,20}$", prefix):
            continue
        return True
    return False


def work_permit_problem(
    info: PostingInfo,
    work_countries: Iterable[str],
    offers_sponsorship: Callable[[str], bool] = offers_visa_sponsorship,
    fallback_location: str = "",
) -> Optional[str]:
    """Why the candidate can't take this job, or None.

    `work_countries` are the countries the candidate may already work in. A job
    elsewhere is kept only if the posting offers visa or work-permit sponsorship.
    Unknown locations are kept: the check only rules out what it can see.
    """
    allowed = {canonical_country(c) or c.strip().lower() for c in work_countries if c and c.strip()}
    if not allowed:
        return None
    text = info.text or ""
    countries = set(info.countries) or countries_in(fallback_location)
    needs = required_work_countries(text)
    sponsored = offers_sponsorship(text) and not _NO_SPONSOR_RE.search(text)

    if needs and not (needs & allowed) and not sponsored:
        names = ", ".join(sorted(c.title() for c in needs))
        return f"requires existing work authorization in {names}"
    if countries and not (countries & allowed) and not sponsored:
        names = ", ".join(sorted(c.title() for c in countries))
        return f"based in {names} with no visa sponsorship mentioned"
    return None
