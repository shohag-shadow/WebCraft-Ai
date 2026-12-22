import unittest

from tools.beautiful_soup import (
    get_element_by_id,
    get_element_by_text,
    update_element,
)


class BeautifulSoupToolTests(unittest.TestCase):
    def test_get_element_by_id_uses_one_based_page_number(self):
        result = get_element_by_id.invoke(
            {
                "pages": ["<p id='intro'>First</p>", "<p id='intro'>Second</p>"],
                "page_no": 2,
                "id": "intro",
            }
        )

        self.assertEqual(result["page_no"], 2)
        self.assertIn("Second", result["element"])

    def test_get_element_by_text_returns_deepest_matches_across_pages(self):
        result = get_element_by_text.invoke(
            {
                "pages": [
                    "<main><p><strong>Fresh coffee</strong> daily</p></main>",
                    "<button>FRESH COFFEE</button>",
                ],
                "text": " fresh   coffee ",
            }
        )

        self.assertEqual([match["page_no"] for match in result["matches"]], [1, 2])
        self.assertEqual([match["tag"] for match in result["matches"]], ["strong", "button"])

    def test_update_element_returns_pages_with_replaced_html(self):
        result = update_element.invoke(
            {
                "pages": ["<html><body><p id='intro'>Old</p></body></html>", "<p>Other</p>"],
                "page_no": 1,
                "id": "intro",
                "new_element": '<section id="intro"><h1>New</h1></section>',
            }
        )

        self.assertEqual(len(result["pages"]), 2)
        self.assertIn("<h1>New</h1>", result["pages"][0])
        self.assertNotIn(">Old<", result["pages"][0])
        self.assertEqual(result["pages"][1], "<p>Other</p>")

    def test_invalid_page_number_is_reported(self):
        with self.assertRaisesRegex(ValueError, "page_no must be between"):
            get_element_by_id.invoke(
                {"pages": ["<p id='intro'>Text</p>"], "page_no": 0, "id": "intro"}
            )

    def test_missing_element_is_reported(self):
        with self.assertRaisesRegex(ValueError, "No element with id"):
            update_element.invoke(
                {
                    "pages": ["<p>Text</p>"],
                    "page_no": 1,
                    "id": "missing",
                    "new_element": "<p>Replacement</p>",
                }
            )
