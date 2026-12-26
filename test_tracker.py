#!/usr/bin/env python3
"""Unit tests for filtering, fee calculation, quiet hours, deduplication, and dashboard output."""

import json
import tempfile
import unittest
from pathlib import Path

from olivia_la_tracker import (
    AlertState,
    TicketOffer,
    format_sms_body,
    is_in_quiet_hours,
    is_la_event,
    is_non_ticket_item,
    is_obstructed_view,
    is_olivia_rodrigo_concert,
    write_dashboard,
)


class TrackerTests(unittest.TestCase):
    def test_la_filter_accepts_intuit_dome_and_rejects_brooklyn(self):
        self.assertTrue(is_la_event("Intuit Dome", "Inglewood", "CA"))
        self.assertTrue(is_la_event("Kia Forum", "Inglewood", "CA"))
        self.assertTrue(is_la_event("Crypto.com Arena", "Los Angeles", "CA"))
        self.assertFalse(is_la_event("Barclays Center", "Brooklyn", "NY"))
        self.assertFalse(is_la_event("Madison Square Garden", "New York", "NY"))

    def test_concert_filter_excludes_parking_and_parties(self):
        self.assertTrue(is_olivia_rodrigo_concert("Olivia Rodrigo"))
        self.assertTrue(is_olivia_rodrigo_concert("Olivia Rodrigo with The Last Dinner Party"))
        self.assertFalse(is_olivia_rodrigo_concert("Olivia Rodrigo Parking"))
        self.assertFalse(is_olivia_rodrigo_concert("Olivia Rodrigo Dance Party"))

    def test_obstructed_view_detection(self):
        self.assertTrue(is_obstructed_view(["limited_view"], ""))
        self.assertTrue(is_obstructed_view(["obstructed_view"], ""))
        self.assertTrue(is_obstructed_view([], "Side View"))
        self.assertTrue(is_obstructed_view([], "Obstructed view - possible pillar"))
        self.assertTrue(is_obstructed_view([], "Behind Stage - No Stage View"))
        self.assertTrue(is_obstructed_view([], "limited view - Partial Suite"))
        self.assertFalse(is_obstructed_view([], "XFER Mobile Transfer"))
        self.assertFalse(is_obstructed_view(["club_access"], "Aisle seat"))

    def test_non_ticket_exclusion(self):
        self.assertTrue(is_non_ticket_item("619 South Prairie Avenue", "GA", "Over a 15-minute walk to the venue"))
        self.assertTrue(is_non_ticket_item("South Garage Parking", "GA", ""))
        self.assertTrue(is_non_ticket_item("VIP Lounge Pass", "1", "Does not include concert ticket"))
        self.assertFalse(is_non_ticket_item("T23", "6", "XFER"))

    def test_quiet_hours_wrap_around_midnight(self):
        self.assertTrue(is_in_quiet_hours(23, 23, 7))
        self.assertTrue(is_in_quiet_hours(2, 23, 7))
        self.assertTrue(is_in_quiet_hours(6, 23, 7))
        self.assertFalse(is_in_quiet_hours(7, 23, 7))
        self.assertFalse(is_in_quiet_hours(14, 23, 7))
        self.assertFalse(is_in_quiet_hours(22, 23, 7))

    def test_dedupe_and_price_drop_realert(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = AlertState(Path(tmp) / "state.json", cooldown_hours=24)
            offer = TicketOffer(
                marketplace="Gametime",
                event_id="ev1",
                listing_id="lst1",
                event_name="Olivia Rodrigo",
                event_date="2027-01-25T19:00:00",
                venue="Intuit Dome",
                city="Inglewood, CA",
                section="T23",
                row="6",
                base_price=250.0,
                fees=40.0,
                total_price=290.0,
                url="https://gametime.co/example",
            )
            self.assertTrue(state.should_alert(offer, now_ts=1000))
            state.mark_alerted(offer, now_ts=1000)
            self.assertFalse(state.should_alert(offer, now_ts=2000))
            cheaper = TicketOffer(**{**offer.__dict__, "total_price": 280.0})
            self.assertTrue(state.should_alert(cheaper, now_ts=2000))
            self.assertTrue(state.should_alert(offer, now_ts=1000 + 25 * 3600))

    def test_sms_format(self):
        offer = TicketOffer(
            marketplace="Gametime",
            event_id="ev1",
            listing_id="lst1",
            event_name="Olivia Rodrigo",
            event_date="2027-01-25T19:00:00",
            venue="Intuit Dome",
            city="Inglewood, CA",
            section="T23",
            row="6",
            base_price=250.0,
            fees=40.0,
            total_price=290.0,
            url="https://gametime.co/example",
        )
        msg = format_sms_body([offer], max_price=300)
        self.assertIn("$290.00 all-in", msg)
        self.assertIn("Sec T23 Row 6", msg)
        self.assertIn("Gametime", msg)

    def test_dashboard_generation(self):
        offer = TicketOffer(
            marketplace="Gametime",
            event_id="ev1",
            listing_id="lst1",
            event_name="Olivia Rodrigo",
            event_date="2027-01-25T19:00:00",
            venue="Intuit Dome",
            city="Inglewood, CA",
            section="T23",
            row="6",
            base_price=250.0,
            fees=40.0,
            total_price=290.0,
            url="https://gametime.co/example",
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "docs"
            html_path = write_dashboard(
                dashboard_dir=out,
                all_offers=[offer],
                matches=[offer],
                provider_stats=[{"name": "Gametime", "shows": 10, "listings": 1, "cheapest": 290.0, "error": None}],
                max_price=300.0,
                tz_name="America/Los_Angeles",
            )
            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("$290.00", html_text)
            self.assertIn("Ticketmaster", html_text)
            self.assertIn("CashorTrade", html_text)
            data = json.loads((out / "data.json").read_text(encoding="utf-8"))
            self.assertEqual(data["match_count"], 1)


if __name__ == "__main__":
    unittest.main()
