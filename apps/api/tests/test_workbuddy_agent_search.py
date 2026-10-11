"""Offline WorkBuddy retrieval through the account Agent and graph provider.

All credentials, search results and model responses are synthetic. Temporary
databases keep these tests independent of desktop login and daily user data.
"""
from dataclasses import replace
import io
import json
from pathlib import Path
from threading import Event, Thread
import unittest
from urllib.error import HTTPError

from skillsmap.core.contracts import validate
from skillsmap.integrations.ai_provider import AIRuntime, AIRequestCancelled, WorkBuddyGraphProvider
from skillsmap.services.agent_conversations import AgentConversationService
import test_goal_conversations as fixtures
import test_agent_conversations as agent_fixtures
from test_ai_integration import Transport, completion

proposal = agent_fixtures.proposal


RESULTS = dict(results=[dict(title="Python official list tutorial",
                            url="https://docs.python.org/3/tutorial/datastructures.html",
                            snippet="Lists support append and extend.")])


class WorkBuddyAgentSearchTests(unittest.TestCase):
    setUp = fixtures.GoalConversationTests.setUp
    tearDown = fixtures.GoalConversationTests.tearDown
    login = fixtures.GoalConversationCases.login
    write = fixtures.GoalConversationCases.write
    start = agent_fixtures.AgentConversationTests.start
    send = agent_fixtures.AgentConversationTests.send
    get = agent_fixtures.AgentConversationTests.get

    def settings(self):
        return replace(self.app.state.settings, ai_enabled=True, ai_provider="workbuddy",
                       workbuddy_api_key="synthetic-local-key", search_provider="workbuddy",
                       graph_search_enabled=True,
                       ai_budget_path=str(Path(self.temp.name) / "budget.sqlite"))

    def service(self, transport):
        settings = self.settings()
        service = AgentConversationService(settings, AIRuntime(settings, opener=transport), self.app.state.db)
        self.app.state.agent = service
        return service

    def test_agent_generated_query_returns_real_tool_observation_and_persists_count(self):
        conversation = self.start()
        answer = proposal()["plan"]
        answer["answer"] = "Read the official list tutorial [S1]."
        query = "Python list append extend official tutorial"
        transport = Transport(completion(json.dumps(dict(tool="web_search", query=query))),
                              RESULTS, completion(json.dumps(answer)), completion(json.dumps(answer)))
        self.service(transport)
        response = self.send(conversation, "Find the official Python list tutorial", use_search=True, autonomous=True)
        self.assertEqual(response.status_code, 200, response.text)
        saved = response.json()
        validate(saved, "AgentConversation")
        run = saved["runs"][0]
        self.assertEqual((run["model_calls"], run["search_calls"]), (3, 1))
        result = saved["messages"][-1]["result"]
        validate(result, "AIChatResponse")
        self.assertEqual(result["search_provider"], "workbuddy")
        self.assertEqual(result["search_depth"], "basic")
        self.assertEqual(result["model"], "deepseek-v4.1-flash")
        self.assertEqual(result["sources"][0]["citation_id"], "S1")
        self.assertTrue(result["sources"][0]["source_id"].startswith("workbuddy-"))
        self.assertEqual(result["sources"][0]["verification_status"], "unverified")
        self.assertEqual(result["usage"]["search_calls"], 1)
        self.assertIsNone(result["usage"]["search_credits"])
        self.assertEqual(transport.requests[1][0], "http://127.0.0.1:8787/v1/search")
        self.assertEqual(transport.requests[1][1], dict(query=query, max_results=5))
        observation = json.loads(transport.requests[2][1]["messages"][-1]["content"])["tool_result"]["observation"]
        self.assertEqual(observation["sources"], result["sources"])
        self.assertIn("append and extend", observation["materials"][0]["text"])
        self.assertEqual(self.get(conversation), saved)
        self.assertTrue(all(endpoint.startswith("http://127.0.0.1:8787/v1/") for endpoint, _, _ in transport.requests))

    def test_agent_can_answer_without_search_when_enabled(self):
        conversation = self.start()
        transport = Transport(*[completion(json.dumps(proposal()["plan"]))] * 2)
        self.service(transport)
        response = self.send(conversation, "Hello", use_search=True, autonomous=True)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(transport.requests), 2)
        result = response.json()["messages"][-1]["result"]
        self.assertEqual(result["usage"]["search_calls"], 0)
        self.assertIsNone(result["search_provider"])
        self.assertEqual(result["sources"], [])

    def test_search_timeout_counts_attempt_without_retry_or_provider_fallback(self):
        conversation = self.start()
        transport = Transport(TimeoutError("synthetic-private-upstream"),
                              completion(json.dumps(proposal()["plan"])), completion(json.dumps(proposal()["plan"])))
        self.service(transport)
        response = self.send(conversation, "Find Python tutorials", use_search=True)
        self.assertEqual(response.status_code, 200, response.text)
        saved = response.json()
        run = saved["runs"][0]
        self.assertEqual((run["model_calls"], run["search_calls"]), (2, 1))
        self.assertEqual(saved["messages"][-1]["result"]["sources"], [])
        self.assertEqual(sum(endpoint.endswith("/search") for endpoint, _, _ in transport.requests), 1)
        self.assertTrue(all(endpoint.startswith("http://127.0.0.1:8787/v1/") for endpoint, _, _ in transport.requests))
        self.assertTrue(any(step["stage"] == "search" and step["status"] == "failed" for step in run["execution"]["steps"]))
        self.assertNotIn("synthetic-private-upstream", response.text)

    def test_search_auth_and_quota_failures_do_not_consume_more_planning_calls(self):
        for reason, upstream_status, api_status in (("auth", 401, 503), ("quota", 429, 429)):
            with self.subTest(reason=reason):
                conversation = self.start()
                error = HTTPError("http://127.0.0.1:8787/v1/search", upstream_status, "private", {},
                                  io.BytesIO(json.dumps(dict(detail=dict(reason=reason, message="private"))).encode()))
                # Extra synthetic answers expose an accidental planner continuation.
                transport = Transport(completion(json.dumps(dict(tool="web_search", query="Python official tutorial"))),
                                      error, *[completion(json.dumps(proposal()["plan"]))] * 3)
                self.service(transport)
                response = self.send(conversation, "Search for Python", use_search=True, autonomous=True)
                self.assertEqual(response.status_code, api_status, response.text)
                self.assertEqual(len(transport.requests), 2)
                saved = self.get(conversation)
                self.assertEqual(saved["runs"][0]["status"], "failed")
                self.assertEqual((saved["runs"][0]["model_calls"], saved["runs"][0]["search_calls"]), (1, 1))

    def test_malformed_plan_still_gets_schema_feedback_and_review(self):
        conversation = self.start()
        transport = Transport(completion(json.dumps(dict(answer="invalid missing action"))),
                              completion(json.dumps(proposal()["plan"])), completion(json.dumps(proposal()["plan"])))
        self.service(transport)
        response = self.send(conversation, "Hello", autonomous=True)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["runs"][0]["model_calls"], 3)
        feedback = json.loads(transport.requests[1][1]["messages"][-1]["content"])
        self.assertIn("schema_feedback", feedback)

    def test_explicit_stop_after_issued_search_ignores_results_and_stops_models(self):
        conversation = self.start()
        entered, release = Event(), Event()
        issued, errors = [], []
        def opener(request, timeout):
            issued.append(request.full_url)
            entered.set()
            release.wait(5)
            response = io.BytesIO(json.dumps(RESULTS).encode())
            response.status = 200
            return response
        service = self.service(opener)
        owner = self.client.get("/api/v1/auth/session").json()["user"]["user_id"]
        body = dict(base_conversation_version=conversation["conversation_version"], message="Search Python",
                    node_id=None, images=[], use_search=True, explanation_preference="")
        with self.app.state.db.transaction() as session:
            snapshot, _ = service.begin(session, owner, conversation["conversation_id"], body, "cancel-search")
        def run():
            try:
                service.reply(snapshot)
            except Exception as error:
                errors.append(type(error))
        thread = Thread(target=run)
        thread.start()
        try:
            self.assertTrue(entered.wait(5))
            stopped = self.write("/agent-runs/" + snapshot["run_id"] + "/stop", {})
            self.assertEqual(stopped.status_code, 200, stopped.text)
        finally:
            release.set()
            thread.join(8)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [AIRequestCancelled])
        self.assertEqual(issued, ["http://127.0.0.1:8787/v1/search"])
        saved = self.get(conversation)
        self.assertEqual(len(saved["messages"]), 1)
        self.assertEqual(saved["runs"][0]["status"], "cancelled")
        self.assertEqual((saved["runs"][0]["model_calls"], saved["runs"][0]["search_calls"]), (0, 1))

    def test_graph_materials_share_workbuddy_search_runtime(self):
        transport = Transport(RESULTS)
        runtime = AIRuntime(self.settings(), opener=transport)
        provider = WorkBuddyGraphProvider(runtime)
        materials = provider.materials(dict(kind="initial", goal=dict(spec=dict(title="Python list"))))
        self.assertEqual(len(materials), 1)
        self.assertTrue(materials[0]["source_ref"]["source_id"].startswith("workbuddy-"))
        self.assertEqual(transport.requests[0][0], "http://127.0.0.1:8787/v1/search")
        self.assertIn("Python list", transport.requests[0][1]["query"])
        self.assertEqual(runtime.search_model_calls, 0)
        self.assertEqual(provider.calls_used, 0)


if __name__ == "__main__":
    unittest.main()
