import unittest
from unittest.mock import patch

from tools.beautiful_soup import (
    ensure_wireframe_section_ids,
    get_element_by_id,
    get_parent_element_by_id,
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

    def test_get_parent_element_by_id_returns_direct_parent(self):
        result = get_parent_element_by_id.invoke(
            {
                "pages": [
                    '<main id="content"><section><div id="target"><span>Text</span>'
                    "</div></section></main>"
                ],
                "page_no": 1,
                "id": "target",
            }
        )

        self.assertEqual(result["parent_tag"], "section")
        self.assertIsNone(result["parent_id"])
        self.assertIn('<div id="target">', result["parent_element"])
        self.assertNotIn('<main id="content">', result["parent_element"])

    def test_get_parent_element_by_id_supports_wireframe_section_id(self):
        result = get_parent_element_by_id.invoke(
            {
                "pages": [
                    '<main><section id="home-hero" '
                    'data-wireframe-section-id="home_hero"><h1>Hero</h1></section></main>'
                ],
                "page_no": 1,
                "id": "home_hero",
            }
        )

        self.assertEqual(result["parent_tag"], "main")
        self.assertIn('data-wireframe-section-id="home_hero"', result["parent_element"])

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

    def test_wireframe_section_ids_are_assigned_and_existing_anchors_are_updated(self):
        html, report = ensure_wireframe_section_ids(
            """
            <html><body><main>
              <section id="generated-one"><h2>Intro</h2></section>
              <section><h2>Contact</h2></section>
              <a href="#generated-one">Jump</a>
            </main></body></html>
            """,
            {
                "sections": [
                    {"section_id": "home_intro", "order": 1},
                    {"section_id": "home_contact", "order": 2},
                ]
            },
        )

        self.assertTrue(report["passed"])
        self.assertIn('id="home_intro"', html)
        self.assertIn('data-wireframe-section-id="home_intro"', html)
        self.assertIn('href="#home_intro"', html)
        self.assertEqual(
            [item["html_id"] for item in report["assigned_ids"]],
            ["home_intro", "home_contact"],
        )

    def test_wireframe_section_count_mismatch_fails_deterministic_qa(self):
        _, report = ensure_wireframe_section_ids(
            "<main><section>Only one</section></main>",
            {
                "sections": [
                    {"section_id": "intro", "order": 1},
                    {"section_id": "contact", "order": 2},
                ]
            },
        )

        self.assertFalse(report["passed"])
        self.assertEqual(report["expected_sections"], 2)
        self.assertEqual(report["found_sections"], 1)
        self.assertTrue(report["errors"])

    def test_duplicate_wireframe_ids_are_disambiguated_but_fail_qa(self):
        html, report = ensure_wireframe_section_ids(
            "<main><section>One</section><section>Two</section></main>",
            {
                "sections": [
                    {"section_id": "duplicate", "order": 1},
                    {"section_id": "duplicate", "order": 2},
                ]
            },
        )

        self.assertFalse(report["passed"])
        self.assertIn('id="duplicate"', html)
        self.assertIn('id="duplicate-2"', html)

    def test_tools_can_find_and_replace_by_wireframe_section_id(self):
        result = get_element_by_id.invoke(
            {
                "pages": [
                    '<main><section id="home-hero" '
                    'data-wireframe-section-id="home hero"><h1>Old</h1></section></main>'
                ],
                "page_no": 1,
                "id": "home hero",
            }
        )
        self.assertIn("Old", result["element"])

        updated = update_element.invoke(
            {
                "pages": [
                    '<main><section id="home-hero" '
                    'data-wireframe-section-id="home hero"><h1>Old</h1></section></main>'
                ],
                "page_no": 1,
                "id": "home hero",
                "new_element": "\n<section class='updated'><h1>New</h1></section>\n",
            }
        )

        self.assertIn('id="home-hero"', updated["pages"][0])
        self.assertIn('data-wireframe-section-id="home hero"', updated["pages"][0])
        self.assertIn("New", updated["pages"][0])


class SectionIdentityPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_page_pipeline_adds_wireframe_ids_before_final_qa(self):
        from agent import page_pipeline

        async def fake_generate_page_html(**_kwargs):
            return (
                "<html><body><main>"
                "<section><h1>Welcome</h1></section>"
                "<section><h2>Contact</h2></section>"
                "</main></body></html>"
            )

        async def fake_review_page(**_kwargs):
            return {"passed": True, "score": 100, "errors": [], "summary": "Looks good."}

        with (
            patch.object(page_pipeline, "generate_page_html", fake_generate_page_html),
            patch.object(page_pipeline, "review_page", fake_review_page),
        ):
            graph = page_pipeline.build_page_pipeline_graph()
            result = await graph.ainvoke(
                {
                    "page_slug": "home",
                    "page_name": "Home",
                    "page_file_name": "index.html",
                    "page_wireframe": {
                        "sections": [
                            {"section_id": "home_hero", "order": 1},
                            {"section_id": "home_contact", "order": 2},
                        ]
                    },
                    "page_content": {},
                    "design_system": {},
                    "all_pages": [],
                    "shared_components": {},
                }
            )

        page = result["page_results"][0]
        self.assertTrue(page["qa_passed"])
        self.assertIn('id="home_hero"', page["html"])
        self.assertIn('id="home_contact"', page["html"])
        self.assertTrue(page["qa_report"]["section_id_qa"]["passed"])
