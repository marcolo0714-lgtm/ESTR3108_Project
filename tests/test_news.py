"""Provider failures and historical headline normalization; no external calls."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from trading_lab.common import read
from trading_lab.data import _alpha_news, _massive_news, _request_json, connectivity


class NewsTests(unittest.TestCase):
    def test_massive_paginates_filters_and_caches_without_key_or_sentiment(self):
        article = {"title": "Historical headline", "article_url": "https://example.org/a",
                   "publisher": {"name": "Example"}, "published_utc": "2026-11-16T20:59:00Z",
                   "tickers": ["AAPL"], "insights": [{"sentiment": "positive"}]}
        future = {**article, "article_url": "https://example.org/future", "published_utc": "2026-11-17T00:00:00Z"}
        wrong_stock = {**article, "article_url": "https://example.org/other", "tickers": ["MSFT"]}
        pages = [{"status": "OK", "results": [article],
                  "next_url": "https://api.massive.com/v2/reference/news?cursor=page2&apiKey=SECRET"},
                 {"status": "OK", "results": [future, wrong_stock]}]
        with tempfile.TemporaryDirectory() as tmp, patch("trading_lab.data.ROOT", Path(tmp)), \
                patch("trading_lab.data.load_dotenv"), patch.dict("os.environ", {"MASSIVE_API_KEY": "SECRET"}), \
                patch("trading_lab.data._request_json", side_effect=pages) as request, \
                patch("trading_lab.data.time.sleep"), patch("builtins.print"):
            args = ("AAPL", datetime(2026, 11, 9), datetime(2026, 11, 16))
            news = _massive_news(*args)
            self.assertEqual(len(news), 1)
            self.assertEqual(news[0]["publication_time"], "2026-11-16T20:59:00+00:00")
            self.assertEqual(_massive_news(*args), news)
            self.assertEqual(request.call_count, 2)
            for path in Path(tmp).rglob("*.json"):
                self.assertNotIn("SECRET", path.read_text())
                self.assertNotIn("sentiment", path.read_text())

    def test_massive_rejects_untrusted_pagination_host(self):
        with tempfile.TemporaryDirectory() as tmp, patch("trading_lab.data.ROOT", Path(tmp)), \
                patch("trading_lab.data.load_dotenv"), patch.dict("os.environ", {"MASSIVE_API_KEY": "SECRET"}), \
                patch("trading_lab.data._request_json", return_value={"status": "OK", "results": [],
                      "next_url": "https://example.org/v2/reference/news?cursor=x"}), patch("builtins.print"):
            with self.assertRaisesRegex(RuntimeError, "pagination URL"):
                _massive_news("AAPL", datetime(2026, 11, 9), datetime(2026, 11, 16))

    def test_massive_connectivity_does_not_require_gdelt(self):
        with patch("socket.getaddrinfo"):
            hosts = connectivity({"news_provider": "massive"})
        self.assertIn("api.massive.com", hosts)
        self.assertNotIn("api.gdeltproject.org", hosts)

    def test_rate_limit_waits_before_retry(self):
        limited = Mock(status_code=429, headers={"Retry-After": "45"})
        success = Mock(status_code=200)
        success.json.return_value = {"articles": []}
        with patch("trading_lab.data.requests.get", side_effect=[limited, success]), \
                patch("trading_lab.data.time.sleep") as sleep, patch("builtins.print"):
            self.assertEqual(_request_json("https://example.org", {}, "GDELT"), {"articles": []})
            sleep.assert_called_once_with(45)

    def test_transient_non_json_response_is_retried(self):
        first = Mock(status_code=200)
        first.json.side_effect = ValueError("HTML response")
        second = Mock(status_code=200)
        second.json.return_value = {"articles": []}
        with patch("trading_lab.data.requests.get", side_effect=[first, second]) as get, \
                patch("trading_lab.data.time.sleep"), patch("builtins.print"):
            self.assertEqual(_request_json("https://example.org", {}, "GDELT"), {"articles": []})
            self.assertEqual(get.call_count, 2)

    def test_http_errors_do_not_expose_credentials(self):
        with patch("trading_lab.data.requests.get", return_value=Mock(status_code=403)):
            with self.assertRaisesRegex(RuntimeError, "HTTP 403") as error:
                _request_json("https://example.org", {"apikey": "SECRET"}, "Alpha Vantage")
        self.assertNotIn("SECRET", str(error.exception))

    def test_alpha_headlines_cache_omits_key_and_sentiment(self):
        article = {"title": "Historical headline", "url": "https://example.org/a",
                   "source": "Example", "time_published": "20261116T205900",
                   "overall_sentiment_score": 1, "summary": "Excluded"}
        future = {**article, "url": "https://example.org/future", "time_published": "20261118T000000"}
        with tempfile.TemporaryDirectory() as tmp, patch("trading_lab.data.ROOT", Path(tmp)), \
                patch("trading_lab.data.load_dotenv"), \
                patch.dict("os.environ", {"ALPHAVANTAGE_API_KEY": "SECRET"}), \
                patch("trading_lab.data._request_json", return_value={"feed": [article, future]}) as request, \
                patch("builtins.print"):
            args = ("AAPL", datetime(2026, 11, 9), datetime(2026, 11, 16))
            news = _alpha_news(*args)
            self.assertEqual(len(news), 1)
            self.assertEqual(news[0]["publication_time"], "2026-11-16T20:59:00+00:00")
            self.assertEqual(_alpha_news(*args), news)
            self.assertEqual(request.call_count, 1)
            cache = next(Path(tmp).rglob("*.json")).read_text()
            for excluded in ("SECRET", "sentiment_score", "Excluded"):
                self.assertNotIn(excluded, cache)

    def test_entitlement_response_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp, patch("trading_lab.data.ROOT", Path(tmp)), \
                patch("trading_lab.data.load_dotenv"), \
                patch.dict("os.environ", {"ALPHAVANTAGE_API_KEY": "SECRET"}), \
                patch("trading_lab.data._request_json", return_value={"Information": "Premium endpoint"}), \
                patch("builtins.print"):
            with self.assertRaisesRegex(RuntimeError, "entitlement"):
                _alpha_news("AAPL", datetime(2026, 11, 9), datetime(2026, 11, 16))
            self.assertEqual(list(Path(tmp).rglob("*.json")), [])

    def test_alpha_connectivity_does_not_require_gdelt(self):
        with patch("socket.getaddrinfo"):
            hosts = connectivity({"news_provider": "alpha_vantage"})
        self.assertIn("www.alphavantage.co", hosts)
        self.assertNotIn("api.gdeltproject.org", hosts)
