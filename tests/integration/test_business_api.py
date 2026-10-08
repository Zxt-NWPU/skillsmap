"""Real PostgreSQL HTTP integration tests; each run owns a disposable schema."""

import os, sys, uuid, unittest, copy, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api/src"))
from sqlalchemy import create_engine, text, select
from sqlalchemy.engine import make_url
from fastapi.testclient import TestClient
from alembic import command
from alembic.config import Config
from skillsmap.core.config import Settings
from skillsmap.api.application import create_app
from skillsmap.services.jobs import run_once
from skillsmap.models.entities import Job, Patch

ORIGIN = "http://127.0.0.1:5173"
SPEC = dict(
    title="学习自定义技能",
    domain="跨领域",
    purpose="完成项目",
    current_level="入门",
    boundary=dict(
        included_topics=["基础与应用"],
        excluded_topics=["超出范围"],
        target_depth="application",
        notes="",
    ),
    explanation_preference="举例说明",
)


class PostgresFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = os.environ.get("SKILLSMAP_TEST_DATABASE_URL")
        if not url or not url.startswith("postgresql"):
            raise unittest.SkipTest(
                "Set SKILLSMAP_TEST_DATABASE_URL to a dedicated PostgreSQL test database"
            )
        if not (make_url(url).database or "").endswith("_tests"):
            raise ValueError("Integration tests require a dedicated database ending in _tests")
        cls.schema = "test_" + uuid.uuid4().hex
        cls.admin = create_engine(url, isolation_level="AUTOCOMMIT")
        with cls.admin.connect() as c:
            c.execute(text("CREATE SCHEMA " + cls.schema))
        cls.url = (
            make_url(url)
            .update_query_dict({"options": "-csearch_path=" + cls.schema})
            .render_as_string(hide_password=False)
        )
        old = os.environ.get("SKILLSMAP_DATABASE_URL")
        os.environ["SKILLSMAP_DATABASE_URL"] = cls.url
        try:
            command.upgrade(Config(str(ROOT / "apps/api/alembic.ini")), "head")
        finally:
            if old is None:
                os.environ.pop("SKILLSMAP_DATABASE_URL", None)
            else:
                os.environ["SKILLSMAP_DATABASE_URL"] = old

    @classmethod
    def tearDownClass(cls):
        with cls.admin.connect() as c:
            c.execute(text("DROP SCHEMA " + cls.schema + " CASCADE"))
        cls.admin.dispose()

    def setUp(self):
        self.app = create_app(self.settings())
        self.client = TestClient(self.app, client=(uuid.uuid4().hex, 50000))
        self.client.__enter__()
        self.csrf = self.client.get("/api/v1/auth/session").json()["csrf_token"]
        self.name = "user_" + uuid.uuid4().hex[:20]
        self.password = "Synthetic-password-2026"
        response = self.write(
            "/auth/register", dict(username=self.name, password=self.password)
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.csrf = response.json()["csrf_token"]

    def tearDown(self):
        self.client.__exit__(None, None, None)

    def settings(self):
        return Settings(self.url, run_worker=False)

    def write(self, path, body, method="post", key=None, client=None, csrf=None):
        return getattr(client or self.client, method)(
            "/api/v1" + path,
            json=body,
            headers={
                "Origin": ORIGIN,
                "X-CSRF-Token": csrf or self.csrf,
                "Idempotency-Key": key or uuid.uuid4().hex,
            },
        )

    def goal(self, spec=None):
        spec = SPEC if spec is None else spec
        r = self.write("/goals", spec)
        self.assertEqual(r.status_code, 201, r.text)
        g = r.json()
        r = self.write(
            "/goals/" + g["goal_id"],
            dict(base_goal_version=1, spec=spec, confirm=True),
            "patch",
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def candidate(self, g, kind="initial", node=None, target=None, expected_status="succeeded"):
        base = dict(
            base_goal_version=g["goal_version"], base_graph_version=g["graph_version"]
        )
        if kind == "initial":
            path = "/goals/" + g["goal_id"] + "/generation-jobs"
            body = base
        else:
            path = "/goals/" + g["goal_id"] + "/patch-proposals"
            body = dict(
                **base,
                kind=kind,
                node_id=node,
                instruction="细分或回退",
                source_goal_id=None,
                target_graph_version=target
            )
        r = self.write(path, body)
        self.assertEqual(r.status_code, 202, r.text)
        job = r.json()
        run_once(self.app.state.db, settings=self.app.state.settings)
        j = self.client.get("/api/v1/jobs/" + job["job_id"]).json()
        self.assertEqual(j["status"], expected_status, j)
        if expected_status == "degraded":
            self.assertIsNotNone(j["error"])
            self.assertEqual(j["error"]["code"], "SOURCE_INSUFFICIENT")
        return self.client.get("/api/v1/patches/" + j["result_patch_id"]).json()

    def accept(self, g, p, key=None):
        return self.write(
            "/patches/" + p["patch_id"] + "/accept",
            dict(
                base_goal_version=g["goal_version"],
                base_graph_version=g["graph_version"],
                acknowledge_warnings=True,
            ),
            key=key,
        )

    def initialized(self):
        g = self.goal()
        p = self.candidate(g)
        r = self.accept(g, p)
        self.assertEqual(r.status_code, 200, r.text)
        return self.client.get("/api/v1/goals/" + g["goal_id"]).json(), r.json()

class BusinessTests(PostgresFixture):
    def test_initial_candidate_and_three_relations(self):
        g = self.goal()
        p = self.candidate(g)
        self.assertEqual(
            self.client.get("/api/v1/goals/" + g["goal_id"] + "/graph").status_code, 404
        )
        self.assertEqual(p["content_status"], "mock")
        r = self.accept(g, p)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(
            {e["relation"] for e in r.json()["edges"]},
            {"prerequisite", "composition", "application"},
        )

    def test_idempotency_and_payload_conflict(self):
        key = uuid.uuid4().hex
        a = self.write("/goals", SPEC, key=key)
        b = self.write("/goals", SPEC, key=key)
        self.assertEqual(a.json(), b.json())
        self.assertEqual(
            self.write("/goals", {**SPEC, "title": "另一目标"}, key=key).status_code,
            409,
        )

    def test_account_isolation_and_identity_rejection(self):
        g, _ = self.initialized()
        other = TestClient(self.app, client=(uuid.uuid4().hex, 50000))
        csrf = other.get("/api/v1/auth/session").json()["csrf_token"]
        r = self.write(
            "/auth/register",
            dict(username="other_" + uuid.uuid4().hex[:15], password=self.password),
            client=other,
            csrf=csrf,
        )
        self.assertEqual(r.status_code, 200, r.text)
        for suffix in (
            "",
            "/graph",
            "/jobs",
            "/view-state",
            "/graph-versions",
            "/patch-proposals",
        ):
            self.assertEqual(
                other.get("/api/v1/goals/" + g["goal_id"] + suffix).status_code, 404
            )
        self.assertEqual(other.get("/api/v1/goals").json(), [])
        self.assertEqual(other.get("/api/v1/learner-events").json()["items"], [])
        self.assertEqual(
            self.write("/goals", {**SPEC, "user_id": "forged"}).status_code, 422
        )
        other.close()

    def test_csrf_origin_and_logout(self):
        self.assertEqual(self.write("/goals", SPEC, csrf="invalid").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/v1/goals",
                json=SPEC,
                headers={
                    "Origin": "https://unknown.example",
                    "X-CSRF-Token": self.csrf,
                },
            ).status_code,
            403,
        )
        cookie = dict(self.client.cookies)
        self.assertEqual(self.write("/auth/logout", {}).status_code, 200)
        self.client.cookies.update(cookie)
        self.assertEqual(self.client.get("/api/v1/goals").status_code, 401)

    def test_expand_reject_rollback_preserves_learning(self):
        g, graph = self.initialized()
        n = graph["nodes"][0]
        event = self.write(
            "/learner-events",
            dict(
                goal_id=g["goal_id"],
                node_id=n["node_id"],
                scope=n["scope"],
                note="我已完成练习",
                occurred_at="2026-10-03T00:00:00Z",
                supersedes_event_id=None,
            ),
        )
        self.assertEqual(event.status_code, 201, event.text)
        p = self.candidate(g, "expand", n["node_id"])
        r = self.write(
            "/patches/" + p["patch_id"] + "/reject",
            dict(
                base_goal_version=g["goal_version"],
                base_graph_version=1,
                acknowledge_warnings=False,
            ),
        )
        self.assertEqual(r.status_code, 200)
        p = self.candidate(g, "expand", n["node_id"])
        self.assertEqual(self.accept(g, p).status_code, 200)
        g["graph_version"] = 2
        p = self.candidate(g, "rollback", target=1)
        r = self.accept(g, p)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()["nodes"]), len(graph["nodes"]))
        self.assertEqual(r.json()["graph_version"], 3)
        self.assertEqual(
            self.client.get("/api/v1/learner-events").json()["items"], [event.json()]
        )

    def test_view_independent_version(self):
        g, graph = self.initialized()
        view = self.client.get("/api/v1/goals/" + g["goal_id"] + "/view-state").json()
        view["viewport"]["zoom"] = 0.8
        data = dict(base_view_version=0, state=view)
        r = self.write("/goals/" + g["goal_id"] + "/view-state", data, "put")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(
            self.write(
                "/goals/" + g["goal_id"] + "/view-state", data, "put"
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.get("/api/v1/goals/" + g["goal_id"]).json()["graph_version"], 1
        )

    def test_concurrent_accept_one_version(self):
        g, graph = self.initialized()
        a = self.candidate(g, "expand", graph["nodes"][0]["node_id"])
        b = self.candidate(g, "expand", graph["nodes"][1]["node_id"])

        def accept(p):
            c = TestClient(self.app)
            c.cookies.update(self.client.cookies)
            try:
                return self.write(
                    "/patches/" + p["patch_id"] + "/accept",
                    dict(
                        base_goal_version=2,
                        base_graph_version=1,
                        acknowledge_warnings=True,
                    ),
                    client=c,
                ).status_code
            finally:
                c.close()

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(accept, [a, b]))
        self.assertEqual(sorted(results), [200, 409])
        self.assertEqual(
            self.client.get("/api/v1/goals/" + g["goal_id"]).json()["graph_version"], 2
        )

    def test_atomic_invalid_patch(self):
        g = self.goal()
        p = self.candidate(g)
        with self.app.state.db.transaction() as s:
            row = s.get(Patch, p["patch_id"])
            data = copy.deepcopy(row.data)
            data["operations"].append(
                {
                    "op": "add_edge",
                    "value": {
                        **data["operations"][-1]["value"],
                        "edge_id": uuid.uuid4().hex,
                        "target_id": "missing",
                    },
                }
            )
            row.data = data
        self.assertEqual(self.accept(g, p).status_code, 422)
        self.assertEqual(
            self.client.get("/api/v1/goals/" + g["goal_id"]).json()["graph_version"], 0
        )
        self.assertEqual(
            self.client.get("/api/v1/patches/" + p["patch_id"]).json()["status"],
            "proposed",
        )

    def test_expired_lease_recovery_and_restart(self):
        g = self.goal()
        r = self.write(
            "/goals/" + g["goal_id"] + "/generation-jobs",
            dict(base_goal_version=2, base_graph_version=0),
        )
        self.assertEqual(r.status_code, 202, r.text)
        with self.app.state.db.transaction() as s:
            j = s.get(Job, r.json()["job_id"])
            j.status = "running"
            j.lease_until = time.time() - 1
            j.lease_token = "crashed-worker"
        run_once(self.app.state.db, settings=self.app.state.settings)
        p = self.client.get("/api/v1/jobs/" + r.json()["job_id"]).json()
        self.assertEqual(p["status"], "succeeded")
        self.assertEqual(
            self.accept(
                g, self.client.get("/api/v1/patches/" + p["result_patch_id"]).json()
            ).status_code,
            200,
        )
        app = create_app(Settings(self.url, run_worker=False))
        with TestClient(app) as c:
            c.cookies.update(self.client.cookies)
            self.assertEqual(
                c.get("/api/v1/goals/" + g["goal_id"] + "/graph").json()[
                    "graph_version"
                ],
                1,
            )

    def test_stale_candidate_and_bad_event(self):
        g = self.goal()
        p = self.candidate(g)
        self.write(
            "/goals/" + g["goal_id"],
            dict(
                base_goal_version=2, spec={**SPEC, "purpose": "改变边界"}, confirm=True
            ),
            "patch",
        )
        self.assertEqual(self.accept(g, p).status_code, 409)
        self.assertEqual(
            self.write(
                "/patches/" + p["patch_id"] + "/reject",
                dict(
                    base_goal_version=2,
                    base_graph_version=0,
                    acknowledge_warnings=False,
                ),
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/v1/learner-events?cursor=missing").status_code, 404
        )

    def test_invalid_input_has_contract_error(self):
        response = self.client.get("/api/v1/learner-events?limit=not-an-integer")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["code"], "VALIDATION_FAILED")
        g, graph = self.initialized()
        n = graph["nodes"][0]
        body = dict(
            goal_id=g["goal_id"],
            node_id=n["node_id"],
            scope=n["scope"],
            note="自述",
            occurred_at="2026-10-03T00:00:00Z",
            supersedes_event_id=None,
        )
        self.assertEqual(
            self.write(
                "/learner-events", {**body, "assessment": {"score": 100}}
            ).status_code,
            422,
        )
        self.assertEqual(self.client.get("/api/v1/learner-events").json()["items"], [])

    def test_old_worker_cannot_publish_after_lease_reclaimed(self):
        from threading import Event
        from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter
        from sqlalchemy import func

        g = self.goal()
        r = self.write(
            "/goals/" + g["goal_id"] + "/generation-jobs",
            dict(base_goal_version=2, base_graph_version=0),
        )
        self.assertEqual(r.status_code, 202)
        started, release = Event(), Event()

        class DelayedAdapter:
            def propose(self, payload):
                started.set()
                if not release.wait(15):
                    raise RuntimeError("Test release timeout")
                return MockAlgorithmAdapter().propose(payload)

        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(run_once, self.app.state.db, DelayedAdapter(), self.app.state.settings)
            try:
                self.assertTrue(started.wait(10))
                with self.app.state.db.transaction() as s:
                    s.get(Job, r.json()["job_id"]).lease_until = time.time() - 1
                run_once(self.app.state.db, settings=self.app.state.settings)
                latest = self.client.get("/api/v1/jobs/" + r.json()["job_id"]).json()
            finally:
                release.set()
            first.result(timeout=10)
        self.assertEqual(
            self.client.get("/api/v1/jobs/" + r.json()["job_id"]).json()[
                "result_patch_id"
            ],
            latest["result_patch_id"],
        )
        with self.app.state.db.transaction() as s:
            self.assertEqual(
                s.scalar(
                    select(func.count())
                    .select_from(Patch)
                    .where(Patch.goal_id == g["goal_id"])
                ),
                1,
            )


if __name__ == "__main__":
    unittest.main()
