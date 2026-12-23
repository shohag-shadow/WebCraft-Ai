import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from agent.editor_qa import build_changed_element_context
from agent.schemas import invoke_execution_graph_from_node
from agent.website_editor import (
    WebsiteEditorDecision,
    _build_editor_tools,
    call_website_editor,
)
from graph.website_editor import editor_qa_node
from services.celery import (
    _assistant_chat_metadata,
    _manager_state_is_finished,
    _structured_manager_response,
)
from tools.editor import undo_website_edit


class WebsiteEditorTests(unittest.IsolatedAsyncioTestCase):
    async def test_structured_manager_reply_is_parsed_and_marks_completed_state(self):
        state = {
            "structured_response": {
                "intent": "website_updated",
                "message": "I updated the heading color.",
            },
            "messages": [SimpleNamespace(type="ai", content="")],
        }

        self.assertEqual(
            _structured_manager_response(state),
            {
                "intent": "website_updated",
                "message": "I updated the heading color.",
            },
        )
        self.assertTrue(_manager_state_is_finished(state))
        self.assertFalse(
            _manager_state_is_finished(
                {
                    **state,
                    "messages": [SimpleNamespace(type="human", content="Next request")],
                }
            )
        )

    async def test_structured_pick_element_reply_exposes_chat_picker_action(self):
        state = {
            "structured_response": {
                "intent": "pick_element",
                "message": "Select the heading you want me to change.",
            }
        }

        self.assertEqual(
            _assistant_chat_metadata(state),
            {
                "manager_response": {
                    "intent": "pick_element",
                    "message": "Select the heading you want me to change.",
                },
                "action": "pick_element",
            },
        )

    async def test_editor_tool_result_deterministically_sets_frontend_intent(self):
        state = {
            "structured_response": {
                "intent": "answer",
                "message": "The requested edit is done.",
            },
            "messages": [
                SimpleNamespace(type="human", content="Change the heading."),
                SimpleNamespace(
                    type="tool",
                    name="call_website_editor",
                    content=json.dumps({"status": "updated", "summary": "Changed."}),
                ),
                SimpleNamespace(type="ai", content="The requested edit is done."),
            ],
        }

        self.assertEqual(
            _assistant_chat_metadata(state)["manager_response"]["intent"],
            "website_updated",
        )
        state["messages"][-2] = SimpleNamespace(
            type="tool",
            name="call_website_editor",
            content=json.dumps({"status": "qa_failed", "summary": "Not saved."}),
        )
        self.assertEqual(
            _assistant_chat_metadata(state)["manager_response"],
            {"intent": "edit_failed", "message": "Not saved."},
        )
        state["structured_response"] = None
        self.assertEqual(
            _assistant_chat_metadata(state)["manager_response"]["intent"],
            "edit_failed",
        )
        state["structured_response"] = {
            "intent": "answer",
            "message": "The requested edit is done.",
        }
        state["messages"][-2] = SimpleNamespace(
            type="tool",
            name="undo_website_edit",
            content=json.dumps({"status": "undone", "summary": "Reverted home."}),
        )
        self.assertEqual(
            _assistant_chat_metadata(state)["manager_response"]["intent"],
            "website_updated",
        )

    async def test_undo_restores_only_the_last_edit_and_consumes_undo_step(self):
        runtime = SimpleNamespace(
            state={
                "generated_website": {
                    "pages": ["<main>Updated home</main>", "<main>Current about</main>"],
                    "html": "<main>Updated home</main>",
                    "page_list": [
                        {"slug": "home", "file_name": "index.html"},
                        {"slug": "about", "file_name": "about.html"},
                    ],
                },
                "website_edit_undo": {
                    "pages": [
                        {
                            "page_index": 0,
                            "page_slug": "home",
                            "html": "<main>Previous home</main>",
                        }
                    ],
                    "shared_components": {
                        "header_html": "<header>Previous</header>",
                    },
                    "qa_report": {"passed": True, "summary": "Previous QA."},
                    "qa_passed": True,
                },
                "shared_components": {
                    "header_html": "<header>Current</header>",
                },
                "qa_report": {"passed": True, "summary": "Current QA."},
                "qa_passed": True,
            },
            tool_call_id="undo-call",
        )

        command = undo_website_edit.func(runtime)

        update = command.update
        self.assertEqual(
            update["generated_website"]["pages"],
            ["<main>Previous home</main>", "<main>Current about</main>"],
        )
        self.assertEqual(
            update["generated_website"]["html"],
            "<main>Previous home</main>",
        )
        self.assertEqual(update["qa_report"]["summary"], "Previous QA.")
        self.assertTrue(update["qa_passed"])
        self.assertNotIn("shared_components", update)
        self.assertIsNone(update["website_edit_undo"])
        self.assertEqual(json.loads(update["messages"][0].content)["status"], "undone")

    async def test_undo_restores_a_full_website_regeneration_snapshot(self):
        previous_website = {
            "pages": ["<main>Previous home</main>", "<main>Previous about</main>"],
            "html": "<main>Previous home</main>",
            "page_list": [
                {"slug": "home", "file_name": "index.html"},
                {"slug": "about", "file_name": "about.html"},
            ],
            "custom_metadata": {"theme": "original"},
        }
        runtime = SimpleNamespace(
            state={
                "generated_website": {
                    "pages": ["<main>Regenerated page</main>"],
                    "html": "<main>Regenerated page</main>",
                    "page_list": [{"slug": "landing", "file_name": "index.html"}],
                },
                "website_edit_undo": {
                    "kind": "website_snapshot",
                    "generated_website": previous_website,
                    "qa_report": {"passed": True, "summary": "Original site QA."},
                    "qa_passed": True,
                },
                "qa_report": {"passed": False, "summary": "Regenerated site QA."},
                "qa_passed": False,
            },
            tool_call_id="undo-call",
        )

        command = undo_website_edit.func(runtime)

        update = command.update
        self.assertEqual(update["generated_website"], previous_website)
        self.assertEqual(update["qa_report"]["summary"], "Original site QA.")
        self.assertTrue(update["qa_passed"])
        self.assertIsNone(update["website_edit_undo"])
        self.assertEqual(json.loads(update["messages"][0].content)["status"], "undone")

    async def test_successful_regeneration_saves_the_previous_website_for_undo(self):
        previous_website = {
            "pages": ["<main>Previous page</main>"],
            "html": "<main>Previous page</main>",
            "page_list": [{"slug": "home", "file_name": "index.html"}],
        }
        runtime = SimpleNamespace(
            state={
                "brand_guideline_approved": True,
                "generated_website": previous_website,
                "qa_report": {"passed": True, "summary": "Previous QA."},
                "qa_passed": True,
            },
            tool_call_id="regeneration-call",
        )
        regenerated_website = {
            "pages": ["<main>Regenerated page</main>"],
            "html": "<main>Regenerated page</main>",
        }

        with (
            patch("agent.schemas.get_active_checkpointer", return_value=None),
            patch("agent.schemas._subgraph_config", return_value=None),
            patch("agent.schemas._get_parent_writer", return_value=None),
            patch("graph.execution.build_execution_graph", return_value=object()),
            patch(
                "agent.schemas._invoke_resumable",
                new_callable=AsyncMock,
                return_value={
                    "generated_website": regenerated_website,
                    "qa_report": {"passed": True, "summary": "Regenerated QA."},
                    "qa_passed": True,
                },
            ),
        ):
            command = await invoke_execution_graph_from_node(
                runtime,
                start_node="website_generator_node",
                updates={},
            )

        undo = command.update["website_edit_undo"]
        self.assertEqual(undo["kind"], "website_snapshot")
        self.assertEqual(undo["generated_website"], previous_website)
        self.assertEqual(undo["qa_report"]["summary"], "Previous QA.")
        self.assertTrue(undo["qa_passed"])

    async def test_undo_reports_unavailable_without_a_saved_edit(self):
        runtime = SimpleNamespace(
            state={"generated_website": {"pages": ["<main>Current</main>"]}},
            tool_call_id="undo-call",
        )

        command = undo_website_edit.func(runtime)

        self.assertNotIn("generated_website", command.update)
        self.assertEqual(
            json.loads(command.update["messages"][0].content)["status"],
            "unavailable",
        )

    async def test_undo_rejects_a_snapshot_for_a_different_page(self):
        website = {
            "pages": ["<main>Current page</main>"],
            "page_list": [{"slug": "contact", "file_name": "contact.html"}],
        }
        runtime = SimpleNamespace(
            state={
                "generated_website": website,
                "website_edit_undo": {
                    "pages": [
                        {
                            "page_index": 0,
                            "page_slug": "home",
                            "html": "<main>Previous home</main>",
                        }
                    ]
                },
            },
            tool_call_id="undo-call",
        )

        command = undo_website_edit.func(runtime)

        self.assertNotIn("generated_website", command.update)
        self.assertEqual(
            json.loads(command.update["messages"][0].content)["status"],
            "unavailable",
        )

    async def test_edit_qa_context_contains_only_changed_element_and_local_layout(self):
        context = build_changed_element_context(
            page_html_by_slug={
                "home": (
                    '<main><section id="hero" class="hero-layout">'
                    '<h1 id="title">New title</h1>'
                    '<p id="subtitle">Keep this sibling</p>'
                    '</section><section id="unrelated">Do not include me</section></main>'
                )
            },
            edits=[
                {
                    "page_slug": "home",
                    "id": "title",
                    "before_html": '<h1 id="title">Old title</h1>',
                    "after_html": '<h1 id="title">New title</h1>',
                }
            ],
        )

        self.assertEqual(len(context), 1)
        self.assertIn("Old title", context[0]["before_html"])
        self.assertIn("New title", context[0]["after_html"])
        self.assertEqual(context[0]["layout_context"]["parent"]["id"], "hero")
        self.assertIn(
            "Keep this sibling",
            str(context[0]["layout_context"]["nearby_children"]),
        )
        self.assertNotIn("Do not include me", json.dumps(context))

    async def test_editor_qa_reviews_all_changed_pages_in_one_request(self):
        state = {
            "user_prompt": "Update both page titles.",
            "decision": {"summary": "Updated both titles."},
            "pages": [
                '<main><section id="home_hero" data-wireframe-section-id="home_hero">'
                '<h1 id="home_title">New home</h1></section></main>',
                '<main><section id="about_intro" data-wireframe-section-id="about_intro">'
                '<h1 id="about_title">New about</h1></section></main>',
            ],
            "page_specs": [
                {
                    "slug": "home",
                    "blueprint": {
                        "sections": [{"section_id": "home_hero", "order": 1}]
                    },
                },
                {
                    "slug": "about",
                    "blueprint": {
                        "sections": [{"section_id": "about_intro", "order": 1}]
                    },
                },
            ],
            "touched_page_indices": [0, 1],
            "edit_changes": [
                {
                    "page_slug": "home",
                    "id": "home_title",
                    "before_html": '<h1 id="home_title">Old home</h1>',
                    "after_html": '<h1 id="home_title">New home</h1>',
                },
                {
                    "page_slug": "about",
                    "id": "about_title",
                    "before_html": '<h1 id="about_title">Old about</h1>',
                    "after_html": '<h1 id="about_title">New about</h1>',
                },
            ],
        }
        successful_review = {
            "passed": True,
            "score": 100,
            "errors": [],
            "summary": "Both focused changes passed.",
        }

        with (
            patch("graph.website_editor.get_stream_writer", return_value=lambda _: None),
            patch(
                "graph.website_editor.review_edited_changes",
                new_callable=AsyncMock,
                return_value=successful_review,
            ) as review,
        ):
            result = await editor_qa_node(state)

        review.assert_awaited_once()
        reviewed_elements = review.await_args.kwargs["changed_elements"]
        self.assertEqual(len(reviewed_elements), 2)
        self.assertEqual(
            {element["page_slug"] for element in reviewed_elements},
            {"home", "about"},
        )
        self.assertTrue(result["qa_passed"])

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

    async def test_update_element_edits_shared_markup_only_on_selected_page(self):
        state = {
            "pages": [
                '<html><body><header><a id="brand">Acme</a></header>Home</body></html>',
                '<html><body><header><a id="brand">Acme</a></header>About</body></html>',
            ],
            "page_specs": [
                {"slug": "home", "page_name": "Home"},
                {"slug": "about", "page_name": "About"},
            ],
            "shared_components": {
                "header_html": '<header><a id="brand">Acme</a></header>',
            },
        }
        tools, working_pages = _build_editor_tools(state)
        update = next(tool for tool in tools if tool.name == "update_element")

        update.invoke(
            {
                "page_slug": "home",
                "id": "brand",
                "new_element": '<a id="brand" class="brand">Example</a>',
            }
        )

        self.assertIn(">Example</a>", working_pages[0])
        self.assertIn(">Acme</a>", working_pages[1])

    async def test_selected_element_from_manager_state_reaches_editor_graph(self):
        state = {
            "selected_element_id": "home_hero",
            "selected_page_slug": "home",
            "website_wireframe": {
                "pages": [
                    {
                        "page_name": "Home",
                        "slug": "home",
                        "sections": [{"section_id": "home_hero", "order": 1}],
                    }
                ]
            },
            "website_content": {},
            "generated_website": {
                "pages": [
                    '<main><section id="home_hero" '
                    'data-wireframe-section-id="home_hero"><h1>Home</h1></section></main>'
                ]
            },
        }
        runtime = SimpleNamespace(state=state, tool_call_id="editor-call")
        editor_graph = SimpleNamespace(
            ainvoke=AsyncMock(
                return_value={
                    "result": {
                        "status": "no_change",
                        "summary": "No changes made.",
                        "changed_page_numbers": [],
                        "qa_report": {},
                    }
                }
            )
        )

        with patch(
            "graph.website_editor.build_website_editor_graph",
            return_value=editor_graph,
        ):
            await call_website_editor.coroutine(
                runtime,
                user_prompt="Make the heading blue.",
            )

        editor_input = editor_graph.ainvoke.await_args.args[0]
        self.assertEqual(editor_input["element_id"], "home_hero")
        self.assertEqual(editor_input["page_slug"], "home")
        self.assertIn('id="home_hero"', editor_input["selected_target_html"])

    async def test_editor_clarification_requests_picker_action_for_current_turn(self):
        messages = [
            SimpleNamespace(
                type="human",
                content="Change the heading.",
            ),
            SimpleNamespace(
                type="tool",
                name="call_website_editor",
                content=json.dumps(
                    {
                        "status": "needs_clarification",
                        "clarification_question": "Which element should I update?",
                    }
                ),
            ),
            SimpleNamespace(type="ai", content="Please select an element."),
        ]

        self.assertEqual(
            _assistant_chat_metadata({"messages": messages}),
            {"action": "pick_element"},
        )

    async def test_old_editor_clarification_does_not_add_picker_to_new_turn(self):
        messages = [
            SimpleNamespace(type="human", content="Change the heading."),
            SimpleNamespace(
                type="tool",
                name="call_website_editor",
                content=json.dumps(
                    {
                        "status": "needs_clarification",
                        "clarification_question": "Which element?",
                    }
                ),
            ),
            SimpleNamespace(type="ai", content="Please select an element."),
            SimpleNamespace(type="human", content="What color is the button?"),
            SimpleNamespace(
                type="tool",
                name="call_website_editor",
                content=json.dumps(
                    {"status": "no_change", "summary": "No edit requested."}
                ),
            ),
            SimpleNamespace(type="ai", content="It is blue."),
        ]

        self.assertEqual(_assistant_chat_metadata({"messages": messages}), {})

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
            self.assertEqual(len(kwargs["changed_elements"]), 1)
            self.assertIn("<h1>Old</h1>", kwargs["changed_elements"][0]["before_html"])
            self.assertIn("<h1>New</h1>", kwargs["changed_elements"][0]["after_html"])
            self.assertIn(
                "home_hero",
                json.dumps(kwargs["changed_elements"][0]["layout_context"]),
            )
            return {"passed": True, "score": 100, "errors": [], "summary": "Edit passed QA."}

        with (
            patch("graph.website_editor.create_agent", side_effect=fake_create_agent),
            patch("graph.website_editor.run_agent_call", side_effect=fake_run_agent_call),
            patch("graph.website_editor.review_edited_changes", side_effect=fake_review_page),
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
        self.assertEqual(
            update["website_edit_undo"]["pages"][0]["html"],
            state["generated_website"]["pages"][0],
        )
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
            patch("graph.website_editor.review_edited_changes", side_effect=fake_review_page),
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
