#!/usr/bin/env python3
"""
Olivia Rodrigo — Los Angeles Ticket Tracker & Mobile Dashboard

Checks multiple ticket marketplaces for Olivia Rodrigo shows in Los Angeles
(Intuit Dome / LA metro), updates a mobile-friendly HTML dashboard (for GitHub
Pages + Pixel/Android Chrome "Add to home screen"), and sends an SMS via an
Email-to-SMS gateway whenever 1 non-obstructed view ticket is available for
<= $300 all-in (with fees).

Built-in marketplaces (zero API key required):
  1. Gametime       — per-listing all-in total, qty=1 lots, view disclosures
  2. TicketSmarter  — per-listing TicketNetwork inventory, base+fee, qty=1 splits, notes

Optional marketplace (free API key in .env / GitHub Secrets):
  3. SeatGeek API   — event-level all-in lowest price

Zero external dependencies: runs on macOS system Python 3.9+ and GitHub Actions.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import dataclasses
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import html as html_lib
import json
import os
from pathlib import Path
import random
import re
import smtplib
import ssl
import sys
import time
from typing import Dict, List, Optional, Sequence, Tuple
import urllib.error
import urllib.parse
import urllib.request

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None  # type: ignore

APP_DIR = Path(__file__).resolve().parent
DEFAULT_ENV_PATH = APP_DIR / ".env"
DEFAULT_STATE_PATH = APP_DIR / "state.json"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

# Verified quick-launch links for manual comparison across all legitimate ticket sites
QUICK_LINKS = [
    {
        "name": "Ticketmaster",
        "badge": "Face Value Exchange",
        "highlight": True,
        "url": "https://www.ticketmaster.com/olivia-rodrigo-tickets/artist/2836194",
        "note": "Primary + official face-value resale & cancelled scalper drops",
    },
    {
        "name": "CashorTrade",
        "badge": "Face Value Only",
        "highlight": True,
        "url": "https://cashortrade.org/olivia-rodrigo-tickets",
        "note": "Fan-to-fan face-value resale",
    },
    {
        "name": "TickPick",
        "badge": "$0 Buyer Fees",
        "highlight": False,
        "url": "https://www.tickpick.com/concerts/olivia-rodrigo-tickets/",
        "note": "All-in pricing, no buyer service fees",
    },
    {
        "name": "StubHub",
        "badge": "Largest Inventory",
        "highlight": False,
        "url": "https://www.stubhub.com/olivia-rodrigo-tickets/performer/101864867",
        "note": "All-in pricing toggle",
    },
    {
        "name": "SeatGeek",
        "badge": "Deal Score",
        "highlight": False,
        "url": "https://seatgeek.com/olivia-rodrigo-tickets",
        "note": "All-in pricing + Deal Score",
    },
    {
        "name": "Vivid Seats",
        "badge": "Broker Network",
        "highlight": False,
        "url": "https://www.vividseats.com/olivia-rodrigo-tickets/performer/130861",
        "note": "Large secondary selection",
    },
    {
        "name": "MegaSeats",
        "badge": "$0 Buyer Fees",
        "highlight": False,
        "url": "https://www.megaseats.com/performers/olivia-rodrigo",
        "note": "TicketNetwork inventory, no buyer fees",
    },
    {
        "name": "Seat Views",
        "badge": "Intuit Dome Photos",
        "highlight": False,
        "url": "https://aviewfrommyseat.com/venue/Intuit+Dome/",
        "note": "Verify section/row sightlines before buying",
    },
]

# Exact Ticketmaster Intuit Dome event URLs by YYYY-MM-DD (Primary + Face Value Exchange)
TICKETMASTER_LA_URLS: Dict[str, str] = {
    "2027-01-12": "https://www.ticketmaster.com/olivia-rodrigo-the-unraveled-tour-inglewood-california-01-12-2027/event/0900649DE7C663B2",
    "2027-01-13": "https://www.ticketmaster.com/olivia-rodrigo-the-unraveled-tour-inglewood-california-01-13-2027/event/0900649DE7FE6418",
    "2027-01-16": "https://www.ticketmaster.com/olivia-rodrigo-the-unraveled-tour-inglewood-california-01-16-2027/event/0900649DE84C64CD",
    "2027-01-17": "https://www.ticketmaster.com/olivia-rodrigo-the-unraveled-tour-inglewood-california-01-17-2027/event/0900649DE899654B",
    "2027-01-20": "https://www.ticketmaster.com/olivia-rodrigo-the-unraveled-tour-inglewood-california-01-20-2027/event/090064A4B79AF95E",
    "2027-01-21": "https://www.ticketmaster.com/olivia-rodrigo-the-unraveled-tour-inglewood-california-01-21-2027/event/090064A4B7A6F97C",
    "2027-01-24": "https://www.ticketmaster.com/olivia-rodrigo-the-unraveled-tour-inglewood-california-01-24-2027/event/090064A4B7B2F9A0",
    "2027-01-25": "https://www.ticketmaster.com/olivia-rodrigo-the-unraveled-tour-inglewood-california-01-25-2027/event/090064A4B7BFF9BB",
    "2027-01-28": "https://www.ticketmaster.com/olivia-rodrigo-the-unraveled-tour-inglewood-california-01-28-2027/event/090064A4B7CBF9E1",
    "2027-01-29": "https://www.ticketmaster.com/olivia-rodrigo-the-unraveled-tour-inglewood-california-01-29-2027/event/090064A4B7E1FA1A",
}

# Exact CashorTrade Intuit Dome event URLs by YYYY-MM-DD
CASHORTRADE_LA_URLS: Dict[str, str] = {
    "2027-01-12": "https://cashortrade.org/olivia-rodrigo-at-intuit-dome-tickets/event/6bf047f8-59d4-4881-be57-77fe57d471c7",
    "2027-01-13": "https://cashortrade.org/olivia-rodrigo-at-intuit-dome-tickets/event/9a99d212-5514-4aeb-ba12-62127d3f4ff2",
    "2027-01-16": "https://cashortrade.org/olivia-rodrigo-at-intuit-dome-tickets/event/3aac2618-7f6d-455e-b4c5-462333e45404",
    "2027-01-17": "https://cashortrade.org/olivia-rodrigo-at-intuit-dome-tickets/event/1e9c369c-e826-4086-b5e9-7ae826a7c330",
    "2027-01-20": "https://cashortrade.org/olivia-rodrigo-at-intuit-dome-tickets/event/498c7ed8-8f3a-4b5d-a12d-bdf09ffc345a",
    "2027-01-21": "https://cashortrade.org/olivia-rodrigo-at-intuit-dome-tickets/event/82a0cd27-82cc-44f2-87d8-6f761bf29196",
    "2027-01-24": "https://cashortrade.org/olivia-rodrigo-at-intuit-dome-tickets/event/5dc63972-66ef-4707-b470-24184006c569",
    "2027-01-25": "https://cashortrade.org/olivia-rodrigo-at-intuit-dome-tickets/event/b32f1756-1919-42e1-8796-dc3f647ae7d5",
    "2027-01-28": "https://cashortrade.org/olivia-rodrigo-at-intuit-dome-tickets/event/61ebabf4-a4a9-4cc2-91a4-4a4c97bad4af",
    "2027-01-29": "https://cashortrade.org/olivia-rodrigo-at-intuit-dome-tickets/event/80222155-3532-471c-9109-e373f43f639b",
}

# Los Angeles area matching (Intuit Dome is in Inglewood, CA)
LA_CITY_KEYWORDS = (
    "los angeles",
    "inglewood",
    "pasadena",
    "anaheim",
    "hollywood",
    "west hollywood",
    "santa monica",
    "carson",
    "long beach",
)

LA_VENUE_KEYWORDS = (
    "intuit dome",
    "kia forum",
    "the forum",
    "crypto.com arena",
    "sofi stadium",
    "hollywood bowl",
    "greek theatre",
    "rose bowl",
    "bmo stadium",
    "dodger stadium",
    "peacock theater",
    "shrine auditorium",
)

# Obstructed / restricted view disclosures & note phrases to reject
OBSTRUCTED_DISCLOSURE_CODES = {
    "limited_view",
    "obstructed_view",
    "obstructed",
    "partial_view",
    "restricted_view",
    "side_view",
    "side_stage",
    "behind_stage",
    "rear_view",
    "rear_stage",
    "no_view",
    "no_stage_view",
    "screen_view",
    "video_view",
    "blocked_view",
}

OBSTRUCTED_TEXT_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bobstruct(?:ed|ion)?\b",
        r"\blimited[\s_-]+view\b",
        r"\bpartial[\s_-]+view\b",
        r"\brestricted[\s_-]+view\b",
        r"\bside[\s_-]+(?:stage[\s_-]+)?view\b",
        r"\brear[\s_-]+(?:stage[\s_-]+)?view\b",
        r"\bbehind[\s_-]+(?:the[\s_-]+)?stage\b",
        r"\bno[\s_-]+(?:stage[\s_-]+)?view\b",
        r"\bblocked[\s_-]+view\b",
        r"\bvideo[\s_-]+(?:screen[\s_-]+)?view\b",
        r"\bscreen[\s_-]+only\b",
        r"\bpillar\b",
        r"\bpole[\s_-]+obstruct",
        r"\boverhang\b",
        r"\bpossible[\s_-]+obstruct",
    )
]

# Non-concert-ticket listings to always exclude (parking passes, VIP add-ons without ticket)
NON_TICKET_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bparking\b",
        r"\bgarage\b",
        r"\bvalet\b",
        r"\blounge[\s_-]+pass\b",
        r"\bclub[\s_-]+access[\s_-]+only\b",
        r"\bvip[\s_-]+upgrade\b",
        r"\bupgrade[\s_-]+only\b",
        r"\bdoes[\s_-]+not[\s_-]+include[\s_-]+(?:concert|event|show)[\s_-]+ticket\b",
        r"\bno[\s_-]+event[\s_-]+ticket\b",
        r"\bwalk[\s_-]+to[\s_-]+the[\s_-]+venue\b",
    )
]


@dataclasses.dataclass(frozen=True)
class TicketOffer:
    marketplace: str
    event_id: str
    listing_id: str
    event_name: str
    event_date: str  # ISO local date/time string, e.g. 2027-01-25T19:00:00
    venue: str
    city: str
    section: str
    row: str
    base_price: float
    fees: float
    total_price: float
    url: str
    view_verified: bool = True
    notes: str = ""

    @property
    def dedupe_key(self) -> str:
        return f"{self.marketplace}:{self.event_id}:{self.listing_id}"

    @property
    def date_key(self) -> str:
        return self.event_date[:10]

    @property
    def short_date(self) -> str:
        try:
            dt = datetime.fromisoformat(self.event_date.replace("Z", "+00:00"))
            return dt.strftime("%a %b %-d")
        except Exception:
            return self.event_date[:10]


def load_dotenv(path: Path) -> None:
    """Minimal .env loader (does not overwrite existing environment variables)."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        os.environ.setdefault(key, val)


def parse_bool_env(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def get_display_now(tz_name: str = "America/Los_Angeles") -> Tuple[datetime, str]:
    """Return current datetime in the user's configured timezone and a short label."""
    if ZoneInfo is not None:
        try:
            tz = ZoneInfo(tz_name)
            dt = datetime.now(tz)
            return dt, dt.tzname() or tz_name
        except Exception:
            pass
    # Fallback to PST (-8)
    dt = datetime.now(timezone(timedelta(hours=-8)))
    return dt, "PT"


def is_in_quiet_hours(now_hour: int, start_hour: int, end_hour: int) -> bool:
    """Return True if now_hour (0-23) falls within [start_hour, end_hour), wrapping midnight."""
    start_hour = start_hour % 24
    end_hour = end_hour % 24
    if start_hour == end_hour:
        return False
    if start_hour < end_hour:
        return start_hour <= now_hour < end_hour
    return now_hour >= start_hour or now_hour < end_hour


def is_la_event(venue_name: str, city: str, state: str = "") -> bool:
    v = (venue_name or "").lower()
    c = (city or "").lower()
    s = (state or "").strip().lower()
    if s and s not in ("ca", "california"):
        return False
    if any(k in v for k in LA_VENUE_KEYWORDS):
        return True
    if any(k in c for k in LA_CITY_KEYWORDS):
        return True
    return False


def is_olivia_rodrigo_concert(name: str) -> bool:
    n = (name or "").lower()
    if "olivia rodrigo" not in n:
        return False
    exclude = ("parking", "dance party", "tribute", "listening party", "pre-party", "after party")
    return not any(word in n for word in exclude)


def is_obstructed_view(disclosures: Sequence[str], notes: str, section: str = "", row: str = "") -> bool:
    for d in disclosures:
        d_norm = str(d).strip().lower().replace(" ", "_").replace("-", "_")
        if d_norm in OBSTRUCTED_DISCLOSURE_CODES:
            return True
        if any(pat.search(str(d)) for pat in OBSTRUCTED_TEXT_PATTERNS):
            return True
    combined = " ".join(part for part in (notes, section, row) if part)
    return any(pat.search(combined) for pat in OBSTRUCTED_TEXT_PATTERNS)


# Intuit Dome side-stage & behind-stage sections (numbers 11-23 on the arena arc:
# T11/T12, T22/T23, M12/M22, S11/S12/S22/S23, HL11-HL23, W14-W20, TW13-TW21).
INTUIT_DOME_SIDE_OR_BEHIND_SECTION_RE = re.compile(
    r"^(?:T|TERR|TERRACE|TW|W|WALL|M|MAIN|S|SUITE|HL|HALO[\s_-]*LOFT)?\s*(?:T)?0?(1[1-9]|2[0-3])[A-Z]?$",
    re.IGNORECASE,
)


def is_side_or_behind_stage_section(venue: str, section: str) -> bool:
    """Exclude Intuit Dome side-stage and behind-stage sections even if seller omits limited_view."""
    if "intuit" not in (venue or "").lower():
        return False
    sec = re.sub(r"\s+", " ", (section or "").strip())
    if not sec:
        return False
    return bool(INTUIT_DOME_SIDE_OR_BEHIND_SECTION_RE.match(sec))


# Wheelchair / ADA accessible seating disclosures, notes & row markers (e.g. Row 13W)
ADA_TEXT_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bwheelchair\b",
        r"\bada\b",
        r"\baccessible\b",
        r"\bhandicap(?:ped)?\b",
        r"\bcompanion[\s_-]+seat",
        r"\bmobility[\s_-]+impaired\b",
        r"\bw/c\b",
    )
]
ADA_ROW_RE = re.compile(r"^(?:\d+W|WC|W/C|ADA)$", re.IGNORECASE)


def is_accessible_seating(
    disclosures: Sequence[str], notes: str, section: str = "", row: str = ""
) -> bool:
    """Exclude wheelchair / ADA accessible seating."""
    if row and ADA_ROW_RE.match(row.strip()):
        return True
    for d in disclosures:
        d_str = str(d).strip()
        if d_str.lower() in ("ada", "wc", "wheelchair", "wheelchair_accessible", "accessible"):
            return True
        if any(pat.search(d_str) for pat in ADA_TEXT_PATTERNS):
            return True
    combined = " ".join(part for part in (notes, section, row) if part)
    return any(pat.search(combined) for pat in ADA_TEXT_PATTERNS)


TERRACE_SECTION_RE = re.compile(r"^(?:T|TERR|TERRACE)\s*(?:T)?0?\d+[A-Z]?$", re.IGNORECASE)
ROW_NUM_RE = re.compile(r"^(\d+)")


def exceeds_max_terrace_row(section: str, row: str, max_terrace_row: Optional[int]) -> bool:
    """Return True if a Terrace section's row exceeds max_terrace_row (never filters Lower Bowl/Club/Floor)."""
    if not max_terrace_row or max_terrace_row <= 0:
        return False
    sec = re.sub(r"\s+", " ", (section or "").strip())
    if not TERRACE_SECTION_RE.match(sec):
        return False
    m = ROW_NUM_RE.match((row or "").strip())
    if not m:
        return False
    return int(m.group(1)) > max_terrace_row


def is_non_ticket_item(section: str, row: str, notes: str) -> bool:
    combined = " ".join(part for part in (section, row, notes) if part)
    return any(pat.search(combined) for pat in NON_TICKET_PATTERNS)


def http_get(url: str, accept: str = "application/json, text/html, */*", timeout: int = 15) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Marketplace Providers
# ---------------------------------------------------------------------------

class GametimeProvider:
    name = "Gametime"
    SEARCH_URL = "https://mobile.gametime.co/v1/search?q=Olivia+Rodrigo"
    PERFORMER_EVENTS_URL = "https://mobile.gametime.co/v1/events?performer_id={performer_id}&per_page=50"
    LISTINGS_URL = "https://mobile.gametime.co/v1/listings?event_id={event_id}"
    DEFAULT_PERFORMER_ID = "61ae3ca38c6aa10001fa7728"

    def _find_performer_id(self) -> str:
        try:
            data = json.loads(http_get(self.SEARCH_URL, accept="application/json"))
            for p in data.get("performers") or []:
                if (p.get("name") or "").strip().lower() == "olivia rodrigo":
                    return str(p["id"])
            for item in data.get("events") or []:
                ev = item.get("event") or {}
                if is_olivia_rodrigo_concert(ev.get("name", "")):
                    for perf in ev.get("performers") or []:
                        if perf.get("primary") and perf.get("id"):
                            return str(perf["id"])
        except Exception:
            pass
        return self.DEFAULT_PERFORMER_ID

    def fetch_la_offers(self) -> Tuple[List[TicketOffer], int]:
        performer_id = self._find_performer_id()
        events_resp = json.loads(
            http_get(self.PERFORMER_EVENTS_URL.format(performer_id=performer_id), accept="application/json")
        )
        raw_events = events_resp.get("events") or []

        la_events = []
        for item in raw_events:
            ev = item.get("event") or item
            venue = item.get("venue") or {}
            if not is_olivia_rodrigo_concert(ev.get("name", "")):
                continue
            if not is_la_event(venue.get("name", ""), venue.get("city", ""), venue.get("state", "")):
                continue
            la_events.append((ev, venue))

        def _fetch_event(ev_venue: Tuple[Dict, Dict]) -> List[TicketOffer]:
            ev, venue = ev_venue
            event_id = str(ev["id"])
            event_url = ev.get("seo_url") or f"https://gametime.co/events/{event_id}"
            try:
                listings_resp = json.loads(
                    http_get(self.LISTINGS_URL.format(event_id=event_id), accept="application/json")
                )
            except Exception as exc:
                print(f"[Gametime] Failed to fetch listings for {event_id}: {exc}", file=sys.stderr)
                return []

            ev_offers: List[TicketOffer] = []
            for item in listings_resp.get("listings") or []:
                lots = item.get("lots") or []
                if 1 not in lots:
                    continue

                price_obj = item.get("price") or {}
                total_cents = price_obj.get("total")
                prefee_cents = price_obj.get("prefee")
                if not total_cents:
                    continue

                total_dollars = round(float(total_cents) / 100.0, 2)
                base_dollars = round(float(prefee_cents) / 100.0, 2) if prefee_cents else total_dollars
                fees_dollars = round(max(0.0, total_dollars - base_dollars), 2)

                section = str(item.get("section") or "").strip()
                row = str(item.get("row") or "").strip()
                disclosures = list(item.get("disclosures") or [])
                spot = item.get("spot") or {}
                disclosures.extend(spot.get("disclosures") or [])
                notes = str(item.get("notes") or "")

                if is_non_ticket_item(section, row, notes):
                    continue
                if is_obstructed_view(disclosures, notes, section, row):
                    continue
                if is_side_or_behind_stage_section(str(venue.get("name") or ""), section):
                    continue
                if is_accessible_seating(disclosures, notes, section, row):
                    continue

                ev_offers.append(
                    TicketOffer(
                        marketplace=self.name,
                        event_id=event_id,
                        listing_id=str(item.get("id") or f"{section}-{row}-{total_cents}"),
                        event_name=str(ev.get("name") or "Olivia Rodrigo"),
                        event_date=str(ev.get("datetime_local") or ""),
                        venue=str(venue.get("name") or "Intuit Dome"),
                        city=f"{venue.get('city', 'Inglewood')}, {venue.get('state', 'CA')}",
                        section=section,
                        row=row,
                        base_price=base_dollars,
                        fees=fees_dollars,
                        total_price=total_dollars,
                        url=event_url,
                        view_verified=True,
                        notes=", ".join(sorted(set(str(d) for d in disclosures))) if disclosures else "",
                    )
                )
            return ev_offers

        offers: List[TicketOffer] = []
        with ThreadPoolExecutor(max_workers=5) as pool:
            for fut in as_completed(pool.submit(_fetch_event, pair) for pair in la_events):
                offers.extend(fut.result())

        return offers, len(la_events)


class TicketSmarterProvider:
    """
    Queries TicketSmarter (TicketNetwork exchange inventory).
    Filters strictly to tgType == 1 (event tickets, never parking passes)
    and 1 in splits, computing total = tgPrice + tgServiceFee.
    """

    name = "TicketSmarter"
    PERFORMER_URL = "https://www.ticketsmarter.com/p/olivia-rodrigo-tickets"
    TICKETS_API = "https://www.ticketsmarter.com/api/tickets/tn?EventID={event_id}"

    def _fetch_la_events(self) -> List[Dict]:
        html = http_get(self.PERFORMER_URL, accept="text/html")
        match = re.search(r"var\s+esRequest\s*=\s*(\{.*?\});\s*</script>", html, re.S)
        if not match:
            raise RuntimeError("Could not locate esRequest event payload on TicketSmarter performer page.")
        es_req = json.loads(match.group(1))
        data_block = es_req.get("data") or {}
        raw_events = data_block.get("data") if isinstance(data_block, dict) else data_block
        if not isinstance(raw_events, list):
            return []

        la_events = []
        for ev in raw_events:
            if not isinstance(ev, dict):
                continue
            venue = ev.get("venue") or {}
            title = str(ev.get("title") or "")
            if not is_olivia_rodrigo_concert(title):
                continue
            if not is_la_event(venue.get("name", ""), venue.get("city", ""), venue.get("state", "")):
                continue
            la_events.append(ev)
        return la_events

    def fetch_la_offers(self) -> Tuple[List[TicketOffer], int]:
        la_events = self._fetch_la_events()

        def _fetch_event(ev: Dict) -> List[TicketOffer]:
            event_id = str(ev["id"])
            rel_url = str(ev.get("url") or "")
            event_url = (
                rel_url
                if rel_url.startswith("http")
                else f"https://www.ticketsmarter.com{rel_url}"
            )
            venue = ev.get("venue") or {}
            try:
                raw_listings = json.loads(
                    http_get(self.TICKETS_API.format(event_id=event_id), accept="application/json")
                )
            except Exception as exc:
                print(f"[TicketSmarter] Failed to fetch listings for {event_id}: {exc}", file=sys.stderr)
                return []

            if not isinstance(raw_listings, list):
                return []

            ev_offers: List[TicketOffer] = []
            for item in raw_listings:
                if item.get("tgType") != 1:
                    continue
                splits = [int(s) for s in (item.get("splits") or []) if str(s).isdigit()]
                if 1 not in splits:
                    continue

                base_price = float(item.get("tgPrice") or 0)
                service_fee = float(item.get("tgServiceFee") or 0)
                if base_price <= 0:
                    continue
                total_price = round(base_price + service_fee, 2)

                section = str(item.get("tgUserSec") or "").strip()
                row = str(item.get("tgUserRow") or "").strip()
                notes = str(item.get("tgNotes") or "").strip()

                if is_non_ticket_item(section, row, notes):
                    continue
                if is_obstructed_view([], notes, section, row):
                    continue
                if is_side_or_behind_stage_section(str(venue.get("name") or ""), section):
                    continue
                if is_accessible_seating([], notes, section, row):
                    continue

                ev_offers.append(
                    TicketOffer(
                        marketplace=self.name,
                        event_id=event_id,
                        listing_id=str(item.get("tgID") or f"{section}-{row}-{total_price}"),
                        event_name=str(ev.get("title") or "Olivia Rodrigo"),
                        event_date=str(ev.get("datetime_local") or ""),
                        venue=str(venue.get("name") or "Intuit Dome"),
                        city=f"{venue.get('city', 'Inglewood')}, {venue.get('state', 'CA')}",
                        section=section,
                        row=row,
                        base_price=round(base_price, 2),
                        fees=round(service_fee, 2),
                        total_price=total_price,
                        url=event_url,
                        view_verified=True,
                        notes=notes,
                    )
                )
            return ev_offers

        offers: List[TicketOffer] = []
        with ThreadPoolExecutor(max_workers=5) as pool:
            for fut in as_completed(pool.submit(_fetch_event, ev) for ev in la_events):
                offers.extend(fut.result())

        return offers, len(la_events)


class SeatGeekProvider:
    """
    Optional official SeatGeek Platform API provider (free client_id).
    Note: SeatGeek's public API reports event-level all-in lowest_price,
    not per-seat view flags, so alerts include a [Verify view] reminder.
    """

    name = "SeatGeek"
    EVENTS_URL = "https://api.seatgeek.com/2/events"

    def __init__(self, client_id: str, client_secret: str = "") -> None:
        self.client_id = client_id
        self.client_secret = client_secret

    def fetch_la_offers(self) -> Tuple[List[TicketOffer], int]:
        params = {
            "performers.slug": "olivia-rodrigo",
            "per_page": "50",
            "client_id": self.client_id,
        }
        if self.client_secret:
            params["client_secret"] = self.client_secret
        url = f"{self.EVENTS_URL}?{urllib.parse.urlencode(params)}"
        data = json.loads(http_get(url, accept="application/json"))
        events = data.get("events") or []

        la_count = 0
        offers: List[TicketOffer] = []
        for ev in events:
            venue = ev.get("venue") or {}
            title = str(ev.get("short_title") or ev.get("title") or "")
            if not is_olivia_rodrigo_concert(title):
                continue
            if not is_la_event(venue.get("name", ""), venue.get("city", ""), venue.get("state", "")):
                continue
            la_count += 1
            stats = ev.get("stats") or {}
            lowest = stats.get("lowest_price")
            if lowest is None:
                continue
            lowest_val = round(float(lowest), 2)
            offers.append(
                TicketOffer(
                    marketplace=self.name,
                    event_id=str(ev["id"]),
                    listing_id=f"lowest-{int(round(lowest_val))}",
                    event_name=title,
                    event_date=str(ev.get("datetime_local") or ""),
                    venue=str(venue.get("name") or "Intuit Dome"),
                    city=f"{venue.get('city', 'Inglewood')}, {venue.get('state', 'CA')}",
                    section="Lowest All-In (Verify View)",
                    row="-",
                    base_price=lowest_val,
                    fees=0.0,
                    total_price=lowest_val,
                    url=str(ev.get("url") or ""),
                    view_verified=False,
                    notes="SeatGeek public API does not expose obstructed-view tags; verify before buying.",
                )
            )
        return offers, la_count


# ---------------------------------------------------------------------------
# State & Deduplication
# ---------------------------------------------------------------------------

class AlertState:
    def __init__(self, path: Path, cooldown_hours: float = 24.0) -> None:
        self.path = path
        self.cooldown_seconds = cooldown_hours * 3600.0
        self.alerted: Dict[str, Dict] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("alerted"), dict):
                self.alerted = data["alerted"]
        except Exception as exc:
            print(f"[State] Warning: could not load {self.path}: {exc}", file=sys.stderr)

    def save(self) -> None:
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "alerted": self.alerted,
        }
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def should_alert(self, offer: TicketOffer, now_ts: Optional[float] = None) -> bool:
        now = now_ts if now_ts is not None else time.time()
        prev = self.alerted.get(offer.dedupe_key)
        if not prev:
            return True
        prev_price = float(prev.get("total_price", 999999))
        if offer.total_price <= prev_price - 5.0:
            return True
        last_ts = float(prev.get("ts", 0))
        return (now - last_ts) >= self.cooldown_seconds

    def mark_alerted(self, offer: TicketOffer, now_ts: Optional[float] = None) -> None:
        now = now_ts if now_ts is not None else time.time()
        self.alerted[offer.dedupe_key] = {
            "ts": now,
            "total_price": offer.total_price,
            "event_date": offer.event_date,
            "section": offer.section,
            "row": offer.row,
            "marketplace": offer.marketplace,
        }


# ---------------------------------------------------------------------------
# Email-to-SMS Notifier
# ---------------------------------------------------------------------------

def sms_is_configured() -> bool:
    return all(
        os.environ.get(k, "").strip()
        for k in ("SMTP_USER", "SMTP_PASSWORD", "SMS_GATEWAY_EMAIL")
    )


def format_sms_body(offers: Sequence[TicketOffer], max_price: float) -> str:
    sorted_offers = sorted(offers, key=lambda o: o.total_price)
    top = sorted_offers[:3]
    lines = [f"Olivia Rodrigo LA <= ${max_price:.0f} ({len(sorted_offers)} found):"]
    for o in top:
        tag = "" if o.view_verified else " [Verify view]"
        seat = f"Sec {o.section} Row {o.row}" if o.row and o.row != "-" else o.section
        lines.append(
            f"- ${o.total_price:.2f} all-in | {o.short_date} | {seat} ({o.marketplace}){tag}\n  {o.url}"
        )
    if len(sorted_offers) > 3:
        lines.append(f"+ {len(sorted_offers) - 3} more matching tickets")
    dashboard_url = (os.environ.get("DASHBOARD_URL") or "").strip() or "https://scottjosephson79.github.io/olivia-tickets/"
    lines.append(f"\nDashboard: {dashboard_url}")
    return "\n".join(lines)


def send_email_to_sms(body: str, subject: str = "") -> None:
    smtp_host = (os.environ.get("SMTP_HOST") or "").strip() or "smtp.gmail.com"
    smtp_port = int((os.environ.get("SMTP_PORT") or "").strip() or "587")
    smtp_user = (os.environ.get("SMTP_USER") or "").strip()
    smtp_password = (os.environ.get("SMTP_PASSWORD") or "").strip()
    sms_to = (os.environ.get("SMS_GATEWAY_EMAIL") or "").strip()
    from_addr = (os.environ.get("SMTP_FROM") or "").strip() or smtp_user

    missing = [
        name
        for name, val in (
            ("SMTP_USER", smtp_user),
            ("SMTP_PASSWORD", smtp_password),
            ("SMS_GATEWAY_EMAIL", sms_to),
        )
        if not val
    ]
    if missing:
        raise RuntimeError(
            f"Missing required Email-to-SMS settings: {', '.join(missing)}"
        )

    recipients = [addr.strip() for addr in sms_to.split(",") if addr.strip()]
    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = ", ".join(recipients)
    if subject:
        msg["Subject"] = subject
    msg.set_content(body)

    context = ssl.create_default_context()
    if smtp_port == 465:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, context=context, timeout=20) as server:
            server.login(smtp_user, smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(smtp_user, smtp_password)
            server.send_message(msg)


# ---------------------------------------------------------------------------
# Mobile Dashboard Generator (GitHub Pages)
# ---------------------------------------------------------------------------

def _esc(text: str) -> str:
    return html_lib.escape(str(text), quote=True)


def write_dashboard(
    dashboard_dir: Path,
    all_offers: Sequence[TicketOffer],
    matches: Sequence[TicketOffer],
    provider_stats: Sequence[Dict],
    max_price: float,
    tz_name: str,
    max_terrace_row: Optional[int] = 13,
) -> Path:
    """Generate mobile-friendly docs/index.html, docs/data.json, and docs/history.json."""
    dashboard_dir.mkdir(parents=True, exist_ok=True)
    now_dt, tz_label = get_display_now(tz_name)
    updated_human = now_dt.strftime(f"%b %-d, %-I:%M %p {tz_label}")
    updated_iso = datetime.now(timezone.utc).isoformat()

    verified_offers = [o for o in all_offers if o.view_verified]
    ranked_verified = sorted(verified_offers, key=lambda o: (o.total_price, o.event_date))
    cheapest_overall = ranked_verified[0] if ranked_verified else None

    # Update rolling price history (keep last 96 points)
    history_path = dashboard_dir / "history.json"
    history: List[Dict] = []
    if history_path.exists():
        try:
            loaded = json.loads(history_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                history = loaded[-95:]
        except Exception:
            history = []
    if cheapest_overall is not None:
        history.append(
            {
                "ts": updated_iso,
                "price": cheapest_overall.total_price,
                "date": cheapest_overall.date_key,
                "marketplace": cheapest_overall.marketplace,
            }
        )
    history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")

    lowest_seen = min((h["price"] for h in history), default=None)

    # Group offers by show date (include all known CashorTrade LA dates too)
    by_date: Dict[str, Dict[str, TicketOffer]] = {}
    date_labels: Dict[str, str] = {}
    for dkey in sorted(CASHORTRADE_LA_URLS.keys()):
        by_date[dkey] = {}
        try:
            date_labels[dkey] = datetime.fromisoformat(dkey).strftime("%a, %b %-d")
        except Exception:
            date_labels[dkey] = dkey

    for o in all_offers:
        dkey = o.date_key
        by_date.setdefault(dkey, {})
        if dkey not in date_labels:
            date_labels[dkey] = o.short_date
        existing = by_date[dkey].get(o.marketplace)
        if existing is None or o.total_price < existing.total_price:
            by_date[dkey][o.marketplace] = o

    # Write machine-readable JSON snapshot (no personal credentials)
    data_payload = {
        "updated_at_utc": updated_iso,
        "updated_human": updated_human,
        "max_price": max_price,
        "max_terrace_row": max_terrace_row,
        "match_count": len(matches),
        "cheapest_verified": dataclasses.asdict(cheapest_overall) if cheapest_overall else None,
        "lowest_seen": lowest_seen,
        "providers": list(provider_stats),
        "top_offers": [dataclasses.asdict(o) for o in ranked_verified[:12]],
    }
    (dashboard_dir / "data.json").write_text(json.dumps(data_payload, indent=2), encoding="utf-8")

    # Build HTML sections
    if matches:
        banner_class = "banner-hit"
        banner_title = f"🎯 {len(matches)} Ticket{'s' if len(matches) != 1 else ''} Found ≤ ${max_price:.0f} All-In!"
        banner_sub = (
            f"Cheapest match: ${matches[0].total_price:.2f} on {matches[0].short_date} "
            f"(Sec {matches[0].section} Row {matches[0].row} via {matches[0].marketplace})"
        )
    elif cheapest_overall is not None:
        diff = cheapest_overall.total_price - max_price
        banner_class = "banner-wait"
        banner_title = f"Cheapest LA Single Right Now: ${cheapest_overall.total_price:.2f}"
        banner_sub = (
            f"${diff:.2f} above your ${max_price:.0f} target · "
            f"{cheapest_overall.short_date} · Sec {cheapest_overall.section} Row {cheapest_overall.row} "
            f"({cheapest_overall.marketplace})"
        )
    else:
        banner_class = "banner-wait"
        banner_title = "Scanning LA Shows..."
        banner_sub = "No unobstructed single listings returned in the latest run."

    # Quick-launch buttons HTML
    quick_cards = []
    for q in QUICK_LINKS:
        hl = " quick-highlight" if q["highlight"] else ""
        quick_cards.append(
            f'<a class="quick-btn{hl}" href="{_esc(q["url"])}" target="_blank" rel="noopener">'
            f'<span class="q-name">{_esc(q["name"])}</span>'
            f'<span class="q-badge">{_esc(q["badge"])}</span>'
            f"</a>"
        )

    # Top 8 cheapest unobstructed singles HTML
    top_rows = []
    for o in ranked_verified[:8]:
        hit_cls = " row-hit" if o.total_price <= max_price else ""
        fee_note = f"base ${o.base_price:.0f} + ${o.fees:.0f} fee" if o.fees > 0 else "all-in"
        top_rows.append(
            f'<a class="offer-row{hit_cls}" href="{_esc(o.url)}" target="_blank" rel="noopener">'
            f'<div class="offer-left">'
            f'<div class="offer-date">{_esc(o.short_date)} · <span class="mkt">{_esc(o.marketplace)}</span></div>'
            f'<div class="offer-seat">Sec {_esc(o.section)} · Row {_esc(o.row)} <span class="muted">({fee_note})</span></div>'
            f"</div>"
            f'<div class="offer-price">${o.total_price:.2f}</div>'
            f"</a>"
        )
    top_rows_html = "\n".join(top_rows) if top_rows else '<p class="muted">No listings found.</p>'

    # Per-date cards (all 10 Intuit Dome nights)
    date_cards = []
    for dkey in sorted(by_date.keys()):
        mkts = by_date[dkey]
        label = date_labels.get(dkey, dkey)
        best_for_date = min(
            (o.total_price for o in mkts.values() if o.view_verified),
            default=None,
        )
        card_hit = " date-hit" if (best_for_date is not None and best_for_date <= max_price) else ""
        best_badge = (
            f'<span class="date-best{" best-hit" if card_hit else ""}">From ${best_for_date:.2f}</span>'
            if best_for_date is not None
            else '<span class="date-best muted">No singles</span>'
        )

        pills = []
        for mname in ("Gametime", "TicketSmarter", "SeatGeek"):
            o = mkts.get(mname)
            if o is not None:
                vtag = "" if o.view_verified else "*"
                row_tag = f" R{o.row}" if o.row and o.row != "-" else ""
                pills.append(
                    f'<a class="pill" href="{_esc(o.url)}" target="_blank" rel="noopener">'
                    f"{_esc(mname)}: <strong>${o.total_price:.0f}</strong>{vtag} "
                    f'<span class="pill-sub">Sec {_esc(o.section)}{_esc(row_tag)}</span></a>'
                )
        tm_url = TICKETMASTER_LA_URLS.get(dkey)
        if tm_url:
            pills.append(
                f'<a class="pill pill-tm" href="{_esc(tm_url)}" target="_blank" rel="noopener">'
                f"Ticketmaster →</a>"
            )
        cot_url = CASHORTRADE_LA_URLS.get(dkey)
        if cot_url:
            pills.append(
                f'<a class="pill pill-cot" href="{_esc(cot_url)}" target="_blank" rel="noopener">'
                f"CashorTrade →</a>"
            )

        date_cards.append(
            f'<div class="date-card{card_hit}">'
            f'<div class="date-head"><span class="date-title">{_esc(label)}</span>{best_badge}</div>'
            f'<div class="pill-row">{"".join(pills)}</div>'
            f"</div>"
        )

    # Provider summary footer
    prov_items = []
    for ps in provider_stats:
        status = f"{ps['listings']} singles" if not ps.get("error") else f"error: {ps['error']}"
        prov_items.append(f"{_esc(ps['name'])} ({_esc(status)})")
    lowest_str = f" · 24h+ low: ${lowest_seen:.2f}" if lowest_seen is not None else ""
    sms_badge = "Alerts active" if sms_is_configured() else "Alert secrets not set yet"
    row_pill = f" · ≤R{max_terrace_row}" if max_terrace_row and max_terrace_row > 0 else ""
    row_filter_note = (
        f" · Terrace Row ≤ {max_terrace_row}" if max_terrace_row and max_terrace_row > 0 else ""
    )

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <meta name="robots" content="noindex, nofollow" />
  <meta name="theme-color" content="#120b1f" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <title>Olivia Rodrigo LA Tickets</title>
  <link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>💜</text></svg>" />
  <style>
    :root {{
      --bg: #0f0a1a;
      --card: #1a122b;
      --card-2: #231838;
      --border: #332452;
      --text: #f5f2ff;
      --muted: #a99bc7;
      --accent: #a855f7;
      --accent-soft: rgba(168, 85, 247, 0.18);
      --green: #22c55e;
      --green-soft: rgba(34, 197, 94, 0.18);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.4;
      -webkit-font-smoothing: antialiased;
    }}
    .wrap {{
      max-width: 720px;
      margin: 0 auto;
      padding: 16px 14px 40px;
    }}
    header {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 10px;
      margin-bottom: 14px;
    }}
    h1 {{
      font-size: 1.25rem;
      margin: 0 0 4px;
      letter-spacing: -0.01em;
    }}
    .meta {{
      font-size: 0.8rem;
      color: var(--muted);
    }}
    .target-pill {{
      background: var(--accent-soft);
      border: 1px solid var(--accent);
      color: #e9d5ff;
      padding: 5px 10px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
      white-space: nowrap;
    }}
    .banner {{
      border-radius: 14px;
      padding: 14px 16px;
      margin-bottom: 18px;
      border: 1px solid var(--border);
    }}
    .banner-hit {{
      background: var(--green-soft);
      border-color: var(--green);
    }}
    .banner-wait {{
      background: var(--card);
    }}
    .banner-title {{
      font-size: 1.08rem;
      font-weight: 700;
      margin-bottom: 4px;
    }}
    .banner-sub {{
      font-size: 0.85rem;
      color: var(--muted);
    }}
    h2 {{
      font-size: 0.9rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      margin: 22px 0 10px;
    }}
    .quick-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 8px;
    }}
    @media (min-width: 520px) {{
      .quick-grid {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
    }}
    .quick-btn {{
      display: flex;
      flex-direction: column;
      gap: 2px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 10px 12px;
      text-decoration: none;
      color: var(--text);
      transition: transform 0.08s ease, border-color 0.12s ease;
    }}
    .quick-btn:active {{ transform: scale(0.98); }}
    .quick-btn:hover {{ border-color: var(--accent); }}
    .quick-highlight {{
      background: linear-gradient(135deg, rgba(168,85,247,0.22), rgba(59,130,246,0.14));
      border-color: var(--accent);
    }}
    .q-name {{ font-weight: 700; font-size: 0.92rem; }}
    .q-badge {{ font-size: 0.72rem; color: var(--muted); }}
    .offer-list {{
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}
    .offer-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 11px 14px;
      text-decoration: none;
      color: var(--text);
    }}
    .offer-row:hover {{ border-color: var(--accent); }}
    .row-hit {{
      border-color: var(--green);
      background: var(--green-soft);
    }}
    .offer-date {{ font-weight: 700; font-size: 0.92rem; }}
    .mkt {{ color: #c084fc; font-weight: 600; }}
    .offer-seat {{ font-size: 0.82rem; color: var(--text); margin-top: 2px; }}
    .offer-price {{
      font-size: 1.05rem;
      font-weight: 800;
      white-space: nowrap;
    }}
    .row-hit .offer-price {{ color: #4ade80; }}
    .date-list {{
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}
    .date-card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 11px 13px;
    }}
    .date-hit {{ border-color: var(--green); }}
    .date-head {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 8px;
    }}
    .date-title {{ font-weight: 700; font-size: 0.95rem; }}
    .date-best {{
      font-size: 0.82rem;
      font-weight: 700;
      color: #e9d5ff;
    }}
    .best-hit {{ color: #4ade80; }}
    .pill-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .pill {{
      display: inline-flex;
      align-items: center;
      gap: 4px;
      background: var(--card-2);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 5px 9px;
      font-size: 0.78rem;
      color: var(--text);
      text-decoration: none;
    }}
    .pill:hover {{ border-color: var(--accent); }}
    .pill-sub {{ color: var(--muted); font-size: 0.72rem; }}
    .pill-tm {{
      border-color: rgba(59, 130, 246, 0.6);
      color: #bfdbfe;
    }}
    .pill-cot {{
      border-color: rgba(168, 85, 247, 0.5);
      color: #e9d5ff;
    }}
    .muted {{ color: var(--muted); }}
    footer {{
      margin-top: 24px;
      padding-top: 14px;
      border-top: 1px solid var(--border);
      font-size: 0.76rem;
      color: var(--muted);
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>💜 Olivia Rodrigo · LA (Intuit Dome)</h1>
        <div class="meta">Updated {_esc(updated_human)}{_esc(lowest_str)} · {_esc(sms_badge)}</div>
      </div>
      <div class="target-pill">1 Seat ≤ ${max_price:.0f}{_esc(row_pill)}</div>
    </header>

    <div class="banner {banner_class}">
      <div class="banner-title">{_esc(banner_title)}</div>
      <div class="banner-sub">{_esc(banner_sub)}</div>
    </div>

    <h2>Quick Check All Sites</h2>
    <div class="quick-grid">
      {"".join(quick_cards)}
    </div>

    <h2>Cheapest Unobstructed Singles (Live)</h2>
    <div class="offer-list">
      {top_rows_html}
    </div>

    <h2>All 10 LA Nights (Jan 2027)</h2>
    <div class="date-list">
      {"".join(date_cards)}
    </div>

    <footer>
      <div>Live feeds: {" · ".join(prov_items)}</div>
      <div style="margin-top:4px;">Filters: 1 standard ticket purchasable · fees included{_esc(row_filter_note)} · obstructed, limited, side-stage (T11–T12, T22–T23, M12, M22), behind-stage, wheelchair/ADA &amp; parking excluded.</div>
    </footer>
  </div>
</body>
</html>
"""
    index_path = dashboard_dir / "index.html"
    index_path.write_text(html_doc, encoding="utf-8")
    return index_path


# ---------------------------------------------------------------------------
# Main Runner
# ---------------------------------------------------------------------------

def build_providers(include_seatgeek: bool = True) -> List:
    providers: List = [GametimeProvider(), TicketSmarterProvider()]
    sg_client_id = os.environ.get("SEATGEEK_CLIENT_ID", "").strip()
    sg_client_secret = os.environ.get("SEATGEEK_CLIENT_SECRET", "").strip()
    if include_seatgeek and sg_client_id:
        providers.append(SeatGeekProvider(sg_client_id, sg_client_secret))
    return providers


def run_check(
    max_price: float,
    state: AlertState,
    dry_run: bool = False,
    include_unverified_view: bool = False,
    dashboard_dir: Optional[Path] = None,
    max_terrace_row: Optional[int] = 13,
) -> List[TicketOffer]:
    providers = build_providers(include_seatgeek=True)
    all_offers: List[TicketOffer] = []
    provider_stats: List[Dict] = []

    tz_name = os.environ.get("DISPLAY_TIMEZONE", "America/Los_Angeles").strip() or "America/Los_Angeles"
    now_dt, tz_label = get_display_now(tz_name)
    ts_str = now_dt.strftime(f"%Y-%m-%d %H:%M:%S {tz_label}")
    row_desc = f", Terrace <= Row {max_terrace_row}" if max_terrace_row and max_terrace_row > 0 else ""
    print(f"\n[{ts_str}] Scanning LA Olivia Rodrigo shows (1 unobstructed ticket <= ${max_price:.2f} w/ fees{row_desc})...")

    for provider in providers:
        try:
            raw_offers, event_count = provider.fetch_la_offers()
            offers = [
                o for o in raw_offers
                if not exceeds_max_terrace_row(o.section, o.row, max_terrace_row)
            ]
            cheapest = min((o.total_price for o in offers), default=None)
            cheapest_str = f"${cheapest:.2f}" if cheapest is not None else "none"
            print(
                f"  - {provider.name}: {event_count} LA shows, "
                f"{len(offers)} unobstructed single listings (cheapest: {cheapest_str})"
            )
            provider_stats.append(
                {
                    "name": provider.name,
                    "shows": event_count,
                    "listings": len(offers),
                    "cheapest": cheapest,
                    "error": None,
                }
            )
            all_offers.extend(offers)
        except Exception as exc:
            print(f"  - {provider.name}: ERROR ({exc})", file=sys.stderr)
            provider_stats.append(
                {
                    "name": provider.name,
                    "shows": 0,
                    "listings": 0,
                    "cheapest": None,
                    "error": str(exc),
                }
            )

    matches = [
        o
        for o in all_offers
        if o.total_price <= max_price and (o.view_verified or include_unverified_view)
    ]
    matches.sort(key=lambda o: (o.total_price, o.event_date))

    if dashboard_dir is not None:
        out_html = write_dashboard(
            dashboard_dir=dashboard_dir,
            all_offers=all_offers,
            matches=matches,
            provider_stats=provider_stats,
            max_price=max_price,
            tz_name=tz_name,
            max_terrace_row=max_terrace_row,
        )
        print(f"  Dashboard updated: {out_html}")

    if not matches:
        ranked = sorted((o for o in all_offers if o.view_verified), key=lambda o: o.total_price)[:5]
        if ranked:
            print(f"  No matches <= ${max_price:.2f}. Current cheapest unobstructed LA singles:")
            for o in ranked:
                print(
                    f"    * ${o.total_price:.2f} (base ${o.base_price:.2f} + ${o.fees:.2f} fee) | "
                    f"{o.short_date} | {o.venue} | Sec {o.section} Row {o.row} | {o.marketplace}"
                )
        else:
            print("  No qualifying LA listings found.")
        return []

    new_matches = [o for o in matches if state.should_alert(o)]
    print(f"  MATCHES FOUND: {len(matches)} total ({len(new_matches)} new to alert)")
    for o in matches[:10]:
        marker = "NEW" if o in new_matches else "SEEN"
        print(
            f"    [{marker}] ${o.total_price:.2f} (base ${o.base_price:.2f} + ${o.fees:.2f} fee) | "
            f"{o.short_date} | Sec {o.section} Row {o.row} | {o.marketplace} | {o.url}"
        )

    if new_matches:
        sms_body = format_sms_body(new_matches, max_price)
        quiet_enabled = parse_bool_env("QUIET_HOURS_ENABLED", default=False)
        quiet_start = int(os.environ.get("QUIET_START_HOUR", "23") or "23")
        quiet_end = int(os.environ.get("QUIET_END_HOUR", "7") or "7")

        if dry_run:
            print("\n  [DRY RUN] Would send Email-to-SMS with body:\n" + "-" * 50)
            print(sms_body)
            print("-" * 50)
        elif quiet_enabled and is_in_quiet_hours(now_dt.hour, quiet_start, quiet_end):
            print(
                f"  Quiet hours active ({quiet_start:02d}:00-{quiet_end:02d}:00 {tz_label}); "
                "dashboard updated, deferring SMS until morning."
            )
        elif not sms_is_configured():
            print(
                "  SMS not sent: Email-to-SMS secrets (SMTP_USER/SMTP_PASSWORD/SMS_GATEWAY_EMAIL) "
                "are not configured yet. Dashboard still updated."
            )
        else:
            subject = f"Olivia Rodrigo LA Ticket <= ${max_price:.0f} ({len(new_matches)} found)"
            send_email_to_sms(sms_body, subject=subject)
            for o in new_matches:
                state.mark_alerted(o)
            state.save()
            print("  Alert sent successfully via SMTP!")

    return new_matches


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Track Olivia Rodrigo Los Angeles tickets (1 non-obstructed ticket <= $300 w/ fees)."
    )
    parser.add_argument(
        "--env",
        type=Path,
        default=DEFAULT_ENV_PATH,
        help=f"Path to .env config file (default: {DEFAULT_ENV_PATH})",
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=DEFAULT_STATE_PATH,
        help=f"Path to alert deduplication state file (default: {DEFAULT_STATE_PATH})",
    )
    parser.add_argument(
        "--dashboard-dir",
        type=Path,
        default=None,
        help="Optional output folder for mobile HTML dashboard (e.g. docs for GitHub Pages).",
    )
    parser.add_argument(
        "--max-price",
        type=float,
        default=None,
        help="Max all-in price in USD including fees (default: MAX_PRICE env or 400)",
    )
    parser.add_argument(
        "--max-terrace-row",
        type=int,
        default=None,
        help="Max Terrace row to include (0 disables cap; default: MAX_TERRACE_ROW env or 13).",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Keep running continuously on an interval instead of checking once.",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help="Seconds between checks in --watch mode (default: CHECK_INTERVAL_SECONDS env or 600).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run a live check and print results/SMS preview without sending a text or updating state.",
    )
    parser.add_argument(
        "--test-sms",
        action="store_true",
        help="Send a test text message via your configured Email-to-SMS gateway and exit.",
    )
    parser.add_argument(
        "--include-seatgeek-unverified",
        action="store_true",
        help="Also trigger SMS alerts on SeatGeek event-level lowest_price (which lacks obstructed-view flags).",
    )
    args = parser.parse_args(argv)

    load_dotenv(args.env)

    if args.test_sms:
        test_msg = "Test alert from Olivia Rodrigo LA Ticket Tracker! Email/SMS alerting is working."
        send_email_to_sms(test_msg, subject="Olivia Rodrigo LA Tracker — Test Alert")
        print("Test alert sent! Check your inbox/messages in 5-30 seconds.")
        return 0

    max_price = (
        args.max_price
        if args.max_price is not None
        else float(os.environ.get("MAX_PRICE") or "400")
    )
    max_terrace_row = (
        args.max_terrace_row
        if args.max_terrace_row is not None
        else int(os.environ.get("MAX_TERRACE_ROW") or "13")
    )
    interval = (
        args.interval
        if args.interval is not None
        else int(os.environ.get("CHECK_INTERVAL_SECONDS") or "600")
    )
    cooldown_hours = float(os.environ.get("ALERT_COOLDOWN_HOURS") or "24")
    state = AlertState(args.state, cooldown_hours=cooldown_hours)

    if not args.watch:
        run_check(
            max_price=max_price,
            state=state,
            dry_run=args.dry_run,
            include_unverified_view=args.include_seatgeek_unverified,
            dashboard_dir=args.dashboard_dir,
            max_terrace_row=max_terrace_row,
        )
        return 0

    print(f"Starting continuous watch mode (every ~{interval}s). Press Ctrl+C to stop.")
    while True:
        try:
            run_check(
                max_price=max_price,
                state=state,
                dry_run=args.dry_run,
                include_unverified_view=args.include_seatgeek_unverified,
                dashboard_dir=args.dashboard_dir,
                max_terrace_row=max_terrace_row,
            )
        except KeyboardInterrupt:
            print("\nStopped.")
            return 0
        except Exception as exc:
            print(f"[Watch] Unexpected error during check: {exc}", file=sys.stderr)

        sleep_for = max(30, interval + random.randint(-15, 15))
        try:
            time.sleep(sleep_for)
        except KeyboardInterrupt:
            print("\nStopped.")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
