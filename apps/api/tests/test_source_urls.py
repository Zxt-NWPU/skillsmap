"""Search links must remain safe and conform to the actual shared URI contract."""
import unittest

from skillsmap.core.contracts import validate
from skillsmap.integrations.source_urls import normalize_source_url


class SourceUrlTests(unittest.TestCase):
    def test_international_links_and_spaces_are_encoded_and_idempotent(self):
        cases = {
            "HTTPS://Example.com/教程/列表?q=中文 空格#章节":
                "https://example.com/%E6%95%99%E7%A8%8B/%E5%88%97%E8%A1%A8?q=%E4%B8%AD%E6%96%87%20%E7%A9%BA%E6%A0%BC#%E7%AB%A0%E8%8A%82",
            "https://例子.com/课": "https://xn--fsqu00a.com/%E8%AF%BE",
            "https://example.com/a%20b?q=a+b&sig=x%2Fy%3D&x=1&x=2":
                "https://example.com/a%20b?q=a+b&sig=x%2Fy%3D&x=1&x=2",
            "https://example.com/100%bad%": "https://example.com/100%bad%25",
            "https://example.com:8443/a b": "https://example.com:8443/a%20b",
            "https://[2606:4700:4700::1111]:443/a": "https://[2606:4700:4700::1111]:443/a",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                actual = normalize_source_url(raw)
                self.assertEqual(actual, expected)
                self.assertEqual(normalize_source_url(actual), actual)
                source = dict(source_id="synthetic", url=actual, title="来源",
                              verification_status="unverified", checked_at=None)
                validate(source, "SourceRef")
                validate(dict(citation_id="S1", **source), "AIChatSource")

    def test_unsafe_or_unrepresentable_links_are_rejected_before_urlsplit(self):
        cases = [None, 7, "javascript:alert(1)", "//example.com/a", " https://example.com/a",
                 "http://127.0.0.1/a", "http://[::1]/a", "https://localhost./a",
                 "https://a.local./a", "https://u:p@example.com/a", "https://@example.com/a",
                 "https://example.com:bad/a", "https://example.com:99999/a",
                 "https://exam ple.com/a", "https://example..com/a", "https://example.com\\@other.test/a",
                 "https://example.com/a\nb", "https://example.com/a\tb", "https://example.com/\x00",
                 "https://example.com/\u200b", "https://example.com/\ud800",
                 "https://example.com/" + "中" * 300, "https://example.com/" + "a" * 2001]
        for raw in cases:
            with self.subTest(raw=repr(raw)):
                self.assertIsNone(normalize_source_url(raw))
