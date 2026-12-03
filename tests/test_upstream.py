"""Checks for upstream integration boundaries; no network or paid calls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from trading_lab.upstream_frozen import FrozenInterface


class UpstreamBoundaries(unittest.TestCase):
    def test_missing_sources_are_never_fabricated(self):
        interface = FrozenInterface()
        interface.observation = {"date": "2026-09-21"}
        for name in ["get_reddit_global_news", "get_simfin_balance_sheet", "get_google_news"]:
            self.assertIn("Unavailable", getattr(interface, name)("AAPL", "2027-01-01"))

    def test_tools_return_only_supplied_history_even_for_future_request(self):
        interface = FrozenInterface()
        interface.observation = {"price_bars": [{"date": "2026-09-21", "close": 100}]}
        result = interface.get_YFin_data("AAPL", "2027-01-01")
        self.assertIn("2026-09-21", result)
        self.assertNotIn("2027-01-01", result)

    def test_native_function_loads_upstream_body_without_cli_side_effects(self):
        # Importing the adapter itself does not initialize native frameworks.
        from trading_lab.upstream_agents import native_function
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "source.py"
            path.write_text("raise RuntimeError('CLI side effect')\ndef step(x):\n    return x + 1\n")
            function = native_function(path, "step", {})
            self.assertEqual(function(4), 5)


if __name__ == "__main__":
    unittest.main()
