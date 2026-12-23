import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent.website_editor import (
    WebsiteEditorDecision,
    _build_editor_tools,
    call_website_editor,
)


class WebsiteEditorTests(unittest.IsolatedAsyncioTestCase):
    async def test_editor_tools_expose_parent_lookup(self):
        tools, _ = _build_editor_tools(
            {
                "pages": ['<main><section><div id="target">Text</div></section></main>'],
                "page_specs": [{"slug": "home", "page_name": "Home"}],
            }
        )
        parent_lookup = next(
            editor_tool
            for editor_tool in tools
            if editor_tool.name == "get_parent_element_by_id"
        )
        for editor_tool in tools:
            self.assertNotIn("pages", editor_tool.args)
            self.assertNotIn("page_no", editor_tool.args)

        result = parent_lookup.invoke({"id": "target", "page_slug": "home"})

        self.assertEqual(result["page_slug"], "home")
        self.assertEqual(result["parent_tag"], "section")
        self.assertIn('<div id="target">', result["parent_element"])

    async def test_page_slug_scopes_duplicate_element_ids(self):
        tools, working_pages = _build_editor_tools(
            {
                "pages": [
                    '<main><section><h1 id="title">Home</h1></section></main>',
                    '<main><section><h1 id="title">About</h1></section></main>',
                ],
                "page_specs": [
                    {"slug": "home", "page_name": "Home"},
                    {"slug": "about", "page_name": "About"},
                ],
            }
        )
        inspect = next(tool for tool in tools if tool.name == "get_element_by_id")
        update = next(tool for tool in tools if tool.name == "update_element")

        match = inspect.invoke({"id": "title", "page_slug": "about"})
        update.invoke(
            {
                "page_slug": "about",
                "id": "title",
                "new_element": '<h1 id="title">About updated</h1>',
            }
        )

        self.assertEqual(match["page_slug"], "about")
        self.assertIn("About</h1>", match["element"])
        self.assertIn("Home</h1>", working_pages[0])
        self.assertIn("About updated</h1>", working_pages[1])

    async def test_editor_tool_commits_only_after_editor_qa_passes(self):
        state = {
            "brand_name": "Example",
            "website_wireframe": {
                "pages": [
                    {
                        "page_name": "Home",
                        "slug": "home",
                        "sections": [{"section_id": "home_hero", "order": 1}],
                    },
                    {
                        "page_name": "About",
                        "slug": "about",
                        "sections": [{"section_id": "about_intro", "order": 1}],
                    },
                ]
            },
            "website_content": {},
            "design_system": {"colors": {"primary": "#123456"}},
            "shared_components": {},
            "qa_report": {
                "passed": True,
                "summary": "Previous QA passed.",
                "pages": {"home": {"passed": True}, "about": {"passed": True}},
                "shared": {"passed": True},
            },
            "shared_qa_passed": True,
            "qa_passed": True,
            "generated_website": {
                "pages": [
                    '<html><body><main><section id="home_hero" '
                    'data-wireframe-section-id="home_hero"><h1>Old</h1></section></main></body></html>',
                    '<html><body><main><section id="about_intro" '
                    'data-wireframe-section-id="about_intro"><h1>About</h1></section></main></body></html>',
                ],
                "html": "<p>Old root html</p>",
                "page_list": [
                    {"slug": "home", "file_name": "index.html"},
                    {"slug": "about", "file_name": "about.html"},
                ],
            },
        }
        runtime = SimpleNamespace(state=state, tool_call_id="editor-call")

        def fake_create_agent(**kwargs):
            return SimpleNamespace(tools=kwargs["tools"])

        async def fake_run_agent_call(agent, _payload, *, agent_name):
            self.assertEqual(agent_name, "website_editor_agent[attempt-1]")
            lookup = agent.tools[0].invoke({"id": "home_hero"})
            self.assertEqual(len(lookup["matches"]), 1)
            self.assertEqual(lookup["matches"][0]["page_slug"], "home")
            self.assertIn("Old", lookup["matches"][0]["element"])
            agent.tools[2].invoke(
                {
                    "page_slug": "home",
                    "id": "home_hero",
                    "new_element": "<section><h1>New</h1></section>",
                }
            )
            return {
                "structured_response": WebsiteEditorDecision(
                    status="updated",
                    summary="Updated the home hero heading.",
                )
            }

        async def fake_review_page(**kwargs):
            self.assertEqual(kwargs["user_prompt"], "Change the hero heading to New.")
            return {"passed": True, "score": 100, "errors": [], "summary": "Edit passed QA."}

        with (
            patch("graph.website_editor.create_agent", side_effect=fake_create_agent),
            patch("graph.website_editor.run_agent_call", side_effect=fake_run_agent_call),
            patch("graph.website_editor.review_edited_page", side_effect=fake_review_page),
        ):
            command = await call_website_editor.coroutine(
                runtime,
                user_prompt="Change the hero heading to New.",
                section_id="home_hero",
            )

        update = command.update
        edited_site = update["generated_website"]
        self.assertIn("<h1>New</h1>", edited_site["pages"][0])
        self.assertIn('id="home_hero"', edited_site["pages"][0])
        self.assertEqual(edited_site["html"], edited_site["pages"][0])
        self.assertEqual(edited_site["page_list"], state["generated_website"]["page_list"])
        self.assertTrue(update["qa_passed"])
        self.assertFalse(update["qa_report"]["stale"])
        self.assertTrue(update["qa_report"]["editor"]["passed"])
        message = json.loads(update["messages"][0].content)
        self.assertEqual(message["status"], "updated")

    async def test_clarification_result_does_not_save_working_changes(self):
        state = {
            "website_wireframe": {
                "pages": [
                    {
                        "page_name": "Home",
                        "slug": "home",
                        "sections": [{"section_id": "home_hero", "order": 1}],
                    },
                    {
                        "page_name": "About",
                        "slug": "about",
                        "sections": [{"section_id": "about_intro", "order": 1}],
                    },
                ]
            },
            "website_content": {},
            "generated_website": {
                "pages": [
                    '<main><section id="home_hero" data-wireframe-section-id="home_hero">'
                    "<h1>Home</h1></section></main>",
                    '<main><section id="about_intro" data-wireframe-section-id="about_intro">'
                    "<h1>About</h1></section></main>",
                ]
            },
        }
        runtime = SimpleNamespace(state=state, tool_call_id="editor-call")

        def fake_create_agent(**kwargs):
            return SimpleNamespace(tools=kwargs["tools"])

        async def fake_run_agent_call(agent, _payload, *, agent_name):
            agent.tools[2].invoke(
                {
                    "page_slug": "home",
                    "id": "home_hero",
                    "new_element": "<section><h1>Uncommitted</h1></section>",
                }
            )
            return {
                "structured_response": WebsiteEditorDecision(
                    status="needs_clarification",
                    summary="There are multiple possible targets.",
                    clarification_question="Which page and section ID should I edit?",
                )
            }

        with (
            patch("graph.website_editor.create_agent", side_effect=fake_create_agent),
            patch("graph.website_editor.run_agent_call", side_effect=fake_run_agent_call),
        ):
            command = await call_website_editor.coroutine(
                runtime,
                user_prompt="Change the heading.",
            )

        self.assertNotIn("generated_website", command.update)
        message = json.loads(command.update["messages"][0].content)
        self.assertEqual(message["status"], "needs_clarification")
        self.assertEqual(
            message["clarification_question"],
            "Which page and section ID should I edit?",
        )

    async def test_editor_qa_allows_one_repair_then_rejects_failed_edits(self):
        state = {
            "website_wireframe": {
                "pages": [
                    {
                        "page_name": "Home",
                        "slug": "home",
                        "sections": [{"section_id": "home_hero", "order": 1}],
                    },
                    {
                        "page_name": "About",
                        "slug": "about",
                        "sections": [{"section_id": "about_intro", "order": 1}],
                    },
                ]
            },
            "website_content": {},
            "generated_website": {
                "pages": [
                    '<main><section id="home_hero" data-wireframe-section-id="home_hero">'
                    "<h1>Home</h1></section></main>",
                    '<main><section id="about_intro" data-wireframe-section-id="about_intro">'
                    "<h1>About</h1></section></main>",
                ]
            },
        }
        runtime = SimpleNamespace(state=state, tool_call_id="editor-call")
        edit_attempts = 0
        qa_attempts = 0

        def fake_create_agent(**kwargs):
            return SimpleNamespace(tools=kwargs["tools"])

        async def fake_run_agent_call(agent, _payload, *, agent_name):
            nonlocal edit_attempts
            edit_attempts += 1
            agent.tools[2].invoke(
                {
                    "page_slug": "home",
                    "id": "home_hero",
                    "new_element": (
                        f"<section><h1>Attempt {edit_attempts}</h1></section>"
                    ),
                }
            )
            return {
                "structured_response": WebsiteEditorDecision(
                    status="updated",
                    summary=f"Attempted edit {edit_attempts}.",
                )
            }

        async def fake_review_page(**_kwargs):
            nonlocal qa_attempts
            qa_attempts += 1
            return {
                "passed": False,
                "score": 40,
                "errors": [
                    {
                        "severity": "major",
                        "location": "home_hero",
                        "description": "The requested edit is incomplete.",
                        "fix_instruction": "Complete the requested change.",
                    }
                ],
                "summary": "The edit needs repair.",
            }

        with (
            patch("graph.website_editor.create_agent", side_effect=fake_create_agent),
            patch("graph.website_editor.run_agent_call", side_effect=fake_run_agent_call),
            patch("graph.website_editor.review_edited_page", side_effect=fake_review_page),
        ):
            command = await call_website_editor.coroutine(
                runtime,
                user_prompt="Change the hero heading.",
                section_id="home_hero",
            )

        self.assertEqual(edit_attempts, 2)
        self.assertEqual(qa_attempts, 2)
        self.assertNotIn("generated_website", command.update)
        result = json.loads(command.update["messages"][0].content)
        self.assertEqual(result["status"], "qa_failed")
        self.assertIn("No changes were saved", result["summary"])
