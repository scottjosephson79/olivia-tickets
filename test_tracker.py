#!/usr/bin/env python3
"""Unit tests for filtering, fee calculation, quiet hours, deduplication, and dashboard output."""

import json
import tempfile
import unittest
from pathlib import Path

from olivia_la_tracker import (
    AlertState,
    TicketOffer,
    exceeds_max_terrace_row,
    format_sms_body,
    is_accessible_seating,
    is_in_quiet_hours,
    is_la_event,
    is_non_ticket_item,
    is_obstructed_view,
    is_olivia_rodrigo_concert,
    is_side_or_behind_stage_section,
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

    def test_intuit_dome_side_stage_section_exclusion(self):
        # Side-stage and behind-stage sections at Intuit Dome (11-23) must be excluded
        for bad in ("T11", "T12", "T 12", "T22", "T23", "TERR11", "TERR12", "TERR22", "TERR23",
                    "TERRACE 12", "TERRACE T22", "M12", "M22", "MAIN12", "MAIN22",
                    "S11A", "S12B", "S22A", "S23B", "HL22B", "W14", "TW15", "12B", "23D"):
            self.assertTrue(is_side_or_behind_stage_section("Intuit Dome", bad), f"Should exclude {bad}")

        # Straight-on / good angled sections (1-10, 24-32, Floor/GA) must be kept
        for good in ("T1", "T2", "T3", "T6", "T7", "T8", "T9", "T10", "T24", "T25", "T26", "T27",
                     "T28", "T29", "T30", "T31", "T32", "TERR04", "TERR25", "TERRACE 9", "TERRACE T3",
                     "C8", "C9", "C10", "C24", "C25", "M1", "M2", "M28", "FLOOR", "GA FLOOR", "S8B", "HL9E"):
            self.assertFalse(is_side_or_behind_stage_section("Intuit Dome", good), f"Should keep {good}")

    def test_accessible_seating_exclusion(self):
        self.assertTrue(is_accessible_seating([], "Wheelchair Accessible", "TERR25", "13W"))
        self.assertTrue(is_accessible_seating([], "", "T25", "13W"))
        self.assertTrue(is_accessible_seating(["wheelchair_accessible"], "", "T10", "5"))
        self.assertTrue(is_accessible_seating([], "ADA companion seat", "T8", "12"))
        self.assertTrue(is_accessible_seating([], "", "T6", "WC"))
        self.assertFalse(is_accessible_seating([], "XFER", "T5", "9"))
        self.assertFalse(is_accessible_seating([], "", "FLOOR", "W"))

    def test_terrace_row_cap(self):
        # Row 14 in Terrace sections excluded when cap=13
        self.assertTrue(exceeds_max_terrace_row("T7", "14", 13))
        self.assertTrue(exceeds_max_terrace_row("TERR07", "14", 13))
        self.assertTrue(exceeds_max_terrace_row("TERRACE 9", "14", 13))
        self.assertTrue(exceeds_max_terrace_row("TERRACE T3", "15", 13))
        # Row 13 and lower kept
        self.assertFalse(exceeds_max_terrace_row("T7", "13", 13))
        self.assertFalse(exceeds_max_terrace_row("TERR27", "4", 13))
        self.assertFalse(exceeds_max_terrace_row("T8", "6", 13))
        # Lower Bowl / Club / Floor never excluded by Terrace cap
        self.assertFalse(exceeds_max_terrace_row("M2", "18", 13))
        self.assertFalse(exceeds_max_terrace_row("MAIN04", "22", 13))
        self.assertFalse(exceeds_max_terrace_row("C9", "16", 13))
        self.assertFalse(exceeds_max_terrace_row("FLOOR", "GA", 13))
        # Cap=0 disables row cap
        self.assertFalse(exceeds_max_terrace_row("T7", "14", 0))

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
            self.assertIn("Sec T23 R6", html_text)
            self.assertIn("Ticketmaster", html_text)
            self.assertIn("CashorTrade", html_text)
            data = json.loads((out / "data.json").read_text(encoding="utf-8"))
            self.assertEqual(data["match_count"], 1)


if __name__ == "__main__":
    unittest.main()
