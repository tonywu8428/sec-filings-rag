import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from financial_rag.assets import prepare
from financial_rag.pipeline import Pipeline, resolve_method


class PublicInterface(unittest.TestCase):
    def test_aliases(self):
        for new, old in [
            ("structured", "g6h"),
            ("structured-fast", "g6h-fast"),
            ("bm25", "bm25"),
        ]:
            self.assertEqual(resolve_method(new), old)
            self.assertEqual(resolve_method(old), old)
        with self.assertRaises(ValueError):
            resolve_method("unknown")

    def test_missing_data(self):
        with TemporaryDirectory() as t, self.assertRaisesRegex(ValueError, "prepare"):
            Pipeline(Path(t))

    def test_placeholder_contact(self):
        with (
            TemporaryDirectory() as t,
            patch.dict("os.environ", {"SEC_USER_AGENT": "Test user@example.com"}),
            patch("urllib.request.urlopen") as url,
        ):
            with self.assertRaisesRegex(ValueError, "SEC_USER_AGENT"):
                prepare(Path(t))
            url.assert_not_called()

    def test_viewer_sources(self):
        import json

        from financial_rag.assets import RES

        html = (RES / "demo.html").read_text(encoding="utf8")
        data = json.loads(
            html.split('id="data" type="application/json">')[1].split("</script>")[0]
        )
        docs = {
            d["document_id"]: d
            for d in map(json.loads, (RES / "documents.jsonl").read_text().splitlines())
        }
        self.assertEqual(len({item["id"] for item in data}), 4)
        for item in data:
            doc = docs[item["doc"]]
            self.assertEqual(item["url"], doc["source_url"])
            self.assertIn(item["doc"], item["answer"])
            self.assertLessEqual(item["end"], doc["clean_characters"])
            self.assertEqual(item["end"] - item["start"], len(item["excerpt"]))

    def test_score_cli(self):
        import io
        import json

        from financial_rag.cli import main

        with (
            patch("sys.argv", ["financial-rag", "score"]),
            patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            self.assertEqual(main(), 0)
            self.assertEqual(
                json.loads(out.getvalue()),
                {
                    "zh/structured": 15,
                    "en/structured": 17,
                    "zh/bm25": 10,
                    "en/bm25": 11,
                },
            )
