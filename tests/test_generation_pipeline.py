import unittest
from unittest.mock import patch

from agent.image_generation import ImageInfo, fake_image_generation_tool
from agent.pages import build_page_specs
from agent.page_pipeline import route_after_page_generate, route_after_page_qa
from agent.wireframe_creator import WebsiteWireframeDetails
from graph.execution import (
    _dispatch_page_sends,
    build_execution_graph,
    route_after_pages,
)
from pydantic import ValidationError


def _named_node(name, function):
    function.__name__ = name
    return function


class GenerationHelpersTests(unittest.TestCase):
    def test_page_generation_dispatch_includes_brand_but_not_raw_seo_analysis(self):
        state = {
            "brand_name": "Demo",
            "brand_guideline": {"visual_style_guidelines": ["Use warm colors"]},
            "seo_analysis": {"primary_keywords": ["local bakery"]},
            "website_wireframe": {
                "pages": [
                    {"page_name": "Home", "slug": "home", "sections": []},
                    {"page_name": "About", "slug": "about", "sections": []},
                ]
            },
            "website_content": {"pages": []},
        }

        sends = _dispatch_page_sends(state)

        self.assertEqual(len(sends), 2)
        self.assertEqual(
            sends[0].arg["brand_guideline"],
            state["brand_guideline"],
        )
        self.assertNotIn("seo_analysis", sends[0].arg)

    def test_fake_image_urls_are_stable_and_derived_from_names(self):
        image = ImageInfo(name="TR 0001 / Hero", alt="A warm cafe interior")

        result = fake_image_generation_tool.invoke(
            {"images": [{"name": image.name, "alt": image.alt}]}
        )

        self.assertEqual(
            result["images"][0]["url"],
            "https://picsum.photos/seed/tr-0001-hero/800/600",
        )
        self.assertEqual(result["images"][0]["alt"], image.alt)

    def test_duplicate_page_slugs_produce_unique_navigation_files(self):
        specs = build_page_specs(
            {
                "pages": [
                    {"page_name": "Home", "slug": "home", "sections": []},
                    {"page_name": "About", "slug": "home", "sections": []},
                ]
            },
            {"pages": []},
        )

        self.assertEqual([page["slug"] for page in specs], ["home", "home-2"])
        self.assertEqual(
            [page["file_name"] for page in specs],
            ["index.html", "home-2.html"],
        )
        self.assertEqual(
            [page["file_name"] for page in specs[0]["all_pages"]],
            ["index.html", "home-2.html"],
        )

    def test_wireframe_is_limited_to_two_or_three_pages(self):
        page = {
            "page_name": "Page",
            "slug": "page",
            "page_goal": "Explain the business",
            "sections": [
                {
                    "section_id": f"section-{index}",
                    "order": index,
                    "section_type": "Content",
                    "content_slots_needed": ["headline"],
                }
                for index in range(2)
            ],
        }

        with self.assertRaises(ValidationError):
            WebsiteWireframeDetails.model_validate({"pages": [page]})
        with self.assertRaises(ValidationError):
            WebsiteWireframeDetails.model_validate({"pages": [page] * 4})

    def test_wireframe_preserves_user_requested_section_count_and_order(self):
        sections = [
            {
                "section_id": f"section-{index}",
                "order": index,
                "section_type": "Content",
                "content_slots_needed": ["headline"],
            }
            for index in range(6)
        ]

        wireframe = WebsiteWireframeDetails.model_validate(
            {
                "pages": [
                    {
                        "page_name": "Home",
                        "slug": "home",
                        "page_goal": "Present the requested structure",
                        "sections": sections,
                    },
                    {
                        "page_name": "Contact",
                        "slug": "contact",
                        "page_goal": "Help visitors get in touch",
                        "sections": sections[:2],
                    },
                ]
            }
        )

        self.assertEqual(
            [section.section_id for section in wireframe.pages[0].sections],
            [f"section-{index}" for index in range(6)],
        )

    def test_generation_failure_retries_once_then_stops(self):
        self.assertEqual(
            route_after_page_generate(
                {"page_generate_error": "", "page_generate_attempts": 1}
            ),
            "page_structure_qa_node",
        )
        self.assertEqual(
            route_after_page_generate(
                {"page_generate_error": "TimeoutError", "page_generate_attempts": 1}
            ),
            "page_generate_node",
        )
        self.assertEqual(
            route_after_page_generate(
                {"page_generate_error": "TimeoutError", "page_generate_attempts": 2}
            ),
            "page_result_node",
        )
        self.assertEqual(
            route_after_page_qa(
                {
                    "page_qa_error": "TimeoutError: qa timed out",
                    "page_qa_passed": False,
                    "page_qa_attempts": 1,
                    "page_generate_attempts": 1,
                }
            ),
            "page_result_node",
        )

    def test_route_after_pages_retries_only_failed_pages(self):
        state = {
            "website_wireframe": {
                "pages": [
                    {"page_name": "Home", "slug": "home", "sections": []},
                    {"page_name": "About", "slug": "about", "sections": []},
                    {"page_name": "Destinations", "slug": "destinations", "sections": []},
                ]
            },
            "website_content": {"pages": []},
            "page_results": [
                {"slug": "home", "order": 0, "html": "<html></html>", "failed": False},
                {"slug": "about", "order": 1, "html": "<html></html>", "failed": False},
                {"slug": "destinations", "order": 2, "html": "", "failed": True},
            ],
        }

        sends = route_after_pages(state)
        self.assertIsInstance(sends, list)
        self.assertEqual([send.arg["page_slug"] for send in sends], ["destinations"])

        state["page_results"].append(
            {"slug": "destinations", "order": 2, "html": "", "failed": True}
        )
        self.assertEqual(route_after_pages(state), "execution_finalize_node")

    def test_page_repair_loop_stops_after_one_repair_cycle(self):
        self.assertEqual(
            route_after_page_qa(
                {
                    "page_qa_passed": False,
                    "page_qa_attempts": 2,
                    "page_generate_attempts": 2,
                }
            ),
            "page_result_node",
        )

    def test_page_specs_and_dispatch_enforce_compact_multi_page_output(self):
        pages = [
            {"page_name": f"Page {index}", "slug": f"page-{index}", "sections": []}
            for index in range(4)
        ]
        specs = build_page_specs({"pages": pages}, {"pages": []})
        self.assertEqual(len(specs), 3)
        self.assertEqual(len(_dispatch_page_sends({
            "website_wireframe": {"pages": pages},
            "website_content": {"pages": []},
        })), 3)

        with self.assertRaisesRegex(ValueError, "at least two"):
            _dispatch_page_sends({
                "website_wireframe": {"pages": pages[:1]},
                "website_content": {"pages": []},
            })


class ExecutionGraphRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def _invoke_with_fakes(self, start_node):
        from graph import execution

        calls = {"wireframe": 0, "design": 0, "content": 0}

        async def fake_wireframe(state):
            calls["wireframe"] += 1
            return {
                "website_wireframe": {
                    "pages": [
                        {"page_name": "Home", "slug": "home", "sections": []},
                        {"page_name": "About", "slug": "about", "sections": []},
                    ]
                }
            }

        async def fake_design(state):
            calls["design"] += 1
            return {"design_system": {"colors": {}}}

        async def fake_content(state):
            calls["content"] += 1
            self.assertTrue(state.get("website_wireframe"))
            self.assertTrue(state.get("design_system"))
            return {
                "website_content": {
                    "pages": [
                        {"page_name": "Home", "slug": "home", "sections": []},
                        {"page_name": "About", "slug": "about", "sections": []},
                    ]
                }
            }

        async def fake_shared(state):
            return {"shared_components": {"header_html": "", "footer_html": ""}}

        async def fake_shared_qa(state):
            return {
                "shared_qa_report": {"passed": True, "errors": []},
                "shared_qa_passed": True,
                "shared_qa_attempts": 1,
            }

        async def fake_page_pipeline(state):
            return {
                "page_results": [
                    {
                        "slug": state["page_slug"],
                        "order": state["page_order"],
                        "page_name": state["page_name"],
                        "file_name": state["page_file_name"],
                        "html": "<html><body></body></html>",
                        "qa_report": {"passed": True, "errors": []},
                        "qa_passed": True,
                        "qa_attempts": 1,
                    }
                ]
            }

        fake_nodes = (
            ("website_wireframe_node", fake_wireframe),
            ("design_system_node", fake_design),
            ("content_generator_node", fake_content),
            ("shared_components_node", fake_shared),
            ("shared_components_qa_node", fake_shared_qa),
            ("page_pipeline_graph", fake_page_pipeline),
        )
        with (
            patch.object(execution, "website_wireframe_node", _named_node(*fake_nodes[0])),
            patch.object(execution, "design_system_node", _named_node(*fake_nodes[1])),
            patch.object(execution, "content_generator_node", _named_node(*fake_nodes[2])),
            patch.object(execution, "shared_components_node", _named_node(*fake_nodes[3])),
            patch.object(execution, "shared_components_qa_node", _named_node(*fake_nodes[4])),
            patch.object(execution, "page_pipeline_graph", _named_node(*fake_nodes[5])),
        ):
            graph = build_execution_graph(start_node=start_node)
            existing_wireframe = (
                {
                    "pages": [
                        {"page_name": "Home", "slug": "home", "sections": []},
                        {"page_name": "About", "slug": "about", "sections": []},
                    ]
                }
                if start_node in {"design_system_node", "content_generator_node"}
                else {}
            )
            existing_design = (
                {"colors": {}}
                if start_node in {"website_wireframe_node", "content_generator_node"}
                else {}
            )
            result = await graph.ainvoke(
                {
                    "brand_name": "Demo",
                    "user_prompt": "",
                    "business_niche": "Cafe",
                    "audience_analysis": {},
                    "competitor_analysis": {},
                    "seo_analysis": {},
                    "brand_guideline": {},
                    "website_wireframe": existing_wireframe,
                    "design_system": existing_design,
                    "website_content": {},
                    "generated_website": {},
                    "shared_components": {},
                    "shared_qa_report": {},
                    "shared_qa_passed": False,
                    "shared_qa_attempts": 0,
                    "qa_report": {},
                    "qa_passed": False,
                    "qa_attempts": 0,
                    "execution_completed": False,
                    "page_results": [],
                    "start_node": start_node,
                }
            )
        return calls, result

    async def test_parallel_inputs_join_before_running_content_once(self):
        calls, result = await self._invoke_with_fakes("start_parallel")

        self.assertEqual(calls, {"wireframe": 1, "design": 1, "content": 1})
        self.assertTrue(result["execution_completed"])
        self.assertTrue(result["qa_passed"])
        self.assertEqual(result["generated_website"]["page_list"][0]["file_name"], "index.html")

    async def test_wireframe_rerun_does_not_wait_for_design_node(self):
        calls, result = await self._invoke_with_fakes("website_wireframe_node")

        self.assertEqual(calls, {"wireframe": 1, "design": 0, "content": 1})
        self.assertTrue(result["execution_completed"])
        self.assertTrue(result["qa_passed"])

    async def test_design_system_rerun_does_not_wait_for_wireframe_node(self):
        calls, result = await self._invoke_with_fakes("design_system_node")

        self.assertEqual(calls, {"wireframe": 0, "design": 1, "content": 1})
        self.assertTrue(result["execution_completed"])
        self.assertTrue(result["qa_passed"])


class AnalysisGraphRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_targeted_analysis_rerun_reaches_guideline_without_other_branches(self):
        from graph import analysis

        calls = {"audience": 0, "guideline": 0}

        async def fake_audience(state):
            calls["audience"] += 1
            return {"audience_analysis": {"updated": True}}

        async def fake_guideline(state):
            calls["guideline"] += 1
            return {"brand_guideline": {"updated": True}, "analysis_completed": True}

        with (
            patch.object(
                analysis,
                "audience_analyser_node",
                _named_node("audience_analyser_node", fake_audience),
            ),
            patch.object(
                analysis,
                "brand_guideline_node",
                _named_node("brand_guideline_node", fake_guideline),
            ),
        ):
            graph = analysis.build_analysis_graph(start_node="audience_analyser_node")
            result = await graph.ainvoke({"start_node": "audience_analyser_node"})

        self.assertEqual(calls, {"audience": 1, "guideline": 1})
        self.assertTrue(result["analysis_completed"])


if __name__ == "__main__":
    unittest.main()
