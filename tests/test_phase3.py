"""Automated Phase 3 tests for StudyMate AI SQLite persistence and Flask APIs.

All tests operate on isolated temporary SQLite databases so real user data in
``database/studymate.db`` is never modified or polluted with sample test rows.
Gemini calls are mocked; no live Gemini API key is required.
"""

from datetime import datetime, timedelta, timezone
import http.client
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlparse

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Ensure importing app.py initializes an isolated temp DB rather than touching
# database/studymate.db during test collection.
_IMPORT_TMPDIR = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = os.path.join(_IMPORT_TMPDIR.name, "import_test.db")

import app as app_module  # noqa: E402
from database.db import (  # noqa: E402
    get_connection,
    init_db,
    save_ai_history,
)


def tearDownModule():
    _IMPORT_TMPDIR.cleanup()


def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def http_json(url, method="GET", body=None):
    parsed = urlparse(url)
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    payload = None
    headers = {}
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"

    conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
    try:
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        return resp.status, json.loads(raw) if raw else None
    finally:
        conn.close()


def wait_for_server(url, timeout_sec=10, proc=None):
    parsed = urlparse(url)
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    deadline = time.time() + timeout_sec
    last_err = None
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
            raise RuntimeError(
                f"Server process exited early with code {proc.returncode}: {stderr_out}"
            )
        conn = None
        try:
            conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=1)
            conn.request("GET", path)
            resp = conn.getresponse()
            body = resp.read().decode("utf-8", errors="replace")
            if resp.status == 200:
                return
            last_err = f"HTTP {resp.status}: {body[:200]}"
        except Exception as exc:
            last_err = exc
        finally:
            if conn is not None:
                conn.close()
        time.sleep(0.15)
    stderr_out = ""
    if proc is not None and proc.poll() is not None and proc.stderr:
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace")
    raise RuntimeError(f"Server did not become ready at {url}: {last_err} {stderr_out}")


class MockGeminiClient:
    """Minimal mock mimicking google.genai.Client.models.generate_content."""

    def __init__(self, reply_text=None, error=None):
        self._reply_text = reply_text
        self._error = error
        self.models = SimpleNamespace(generate_content=self._generate_content)

    def _generate_content(self, model, contents):
        if self._error is not None:
            raise self._error
        return SimpleNamespace(text=self._reply_text)


class Phase3PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_studymate.db")
        init_db(self.db_path)

        app_module.app.config["TESTING"] = True
        app_module.app.config["DATABASE_PATH"] = self.db_path
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_01_database_schema_creation_and_idempotency(self):
        fresh_db = os.path.join(self.tmpdir.name, "fresh.db")
        init_db(fresh_db)
        # Re-running init_db must succeed cleanly without losing tables.
        init_db(fresh_db)

        expected_tables = {
            "tasks": {"id", "title", "completed", "subject", "priority", "due_date", "created_at"},
            "ai_history": {"id", "feature", "prompt", "response", "created_at"},
            "study_plans": {"id", "subjects", "exam_date", "daily_hours", "generated_plan", "created_at"},
            "quizzes": {"id", "topic", "questions_json", "score", "created_at"},
            "focus_sessions": {"id", "duration_minutes", "session_type", "completed", "created_at"},
        }

        with get_connection(fresh_db) as conn:
            found = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
            self.assertTrue(set(expected_tables.keys()).issubset(found))

            for table, cols in expected_tables.items():
                actual_cols = {
                    row["name"]
                    for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
                }
                self.assertTrue(cols.issubset(actual_cols))

            # Confirm CHECK constraints reject invalid values.
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO tasks (title, priority, created_at) VALUES (?, ?, ?)",
                    ("Bad Priority", "urgent", "2026-12-27T00:00:00Z"),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO focus_sessions (duration_minutes, session_type, completed, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (0, "focus", 1, "2026-12-27T00:00:00Z"),
                )

    def test_02_task_crud_and_validation(self):
        # Empty / invalid requests
        self.assertEqual(self.client.post("/api/tasks", json={"title": "   "}).status_code, 400)
        self.assertEqual(
            self.client.post("/api/tasks", json={"title": "Valid", "priority": "critical"}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/tasks", json={"title": "Valid", "due_date": "27-12-2026"}).status_code,
            400,
        )

        # Create task
        resp = self.client.post(
            "/api/tasks",
            json={
                "title": "Revise Linear Algebra",
                "subject": "Math",
                "priority": "high",
                "due_date": "2026-12-30",
            },
        )
        self.assertEqual(resp.status_code, 201)
        task = resp.get_json()["task"]
        task_id = task["id"]
        self.assertEqual(task["title"], "Revise Linear Algebra")
        self.assertEqual(task["subject"], "Math")
        self.assertEqual(task["priority"], "high")
        self.assertEqual(task["due_date"], "2026-12-30")
        self.assertFalse(task["completed"])

        # Duplicate active task rejected
        dup = self.client.post("/api/tasks", json={"title": "  revise linear algebra  "})
        self.assertEqual(dup.status_code, 409)

        # Read tasks
        listed = self.client.get("/api/tasks").get_json()["tasks"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["id"], task_id)

        # Edit task + clear due date
        upd = self.client.patch(
            f"/api/tasks/{task_id}",
            json={
                "title": "Revise Eigenvalues",
                "subject": "Linear Algebra",
                "priority": "low",
                "due_date": "",
            },
        )
        self.assertEqual(upd.status_code, 200)
        edited = upd.get_json()["task"]
        self.assertEqual(edited["title"], "Revise Eigenvalues")
        self.assertEqual(edited["subject"], "Linear Algebra")
        self.assertEqual(edited["priority"], "low")
        self.assertIsNone(edited["due_date"])

        # Complete task
        comp = self.client.patch(f"/api/tasks/{task_id}", json={"completed": True})
        self.assertEqual(comp.status_code, 200)
        self.assertTrue(comp.get_json()["task"]["completed"])

        # Same title allowed again after completion
        recreate = self.client.post("/api/tasks", json={"title": "Revise Eigenvalues"})
        self.assertEqual(recreate.status_code, 201)
        second_id = recreate.get_json()["task"]["id"]

        # Delete tasks & verify 404 on repeat
        self.assertEqual(self.client.delete(f"/api/tasks/{task_id}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/tasks/{task_id}").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/tasks/{second_id}").status_code, 200)
        self.assertEqual(self.client.get("/api/tasks").get_json()["tasks"], [])

    def test_03_study_plan_save_open_list_delete(self):
        # Direct POST save
        direct = self.client.post(
            "/api/study-plans",
            json={
                "subjects": "Machine Learning, Statistics",
                "exam_date": "2027-01-15",
                "daily_hours": 4,
                "generated_plan": "## Day 1\n- 2h Linear Regression\n- 2h Probability",
            },
        )
        self.assertEqual(direct.status_code, 201)
        plan1_id = direct.get_json()["study_plan"]["id"]

        # Mocked /api/ai planner save
        mock_client = MockGeminiClient(reply_text="## Mocked Test Plan\n- 1h Python\n- 1h SQL")
        with patch.object(app_module, "client", mock_client):
            ai_resp = self.client.post(
                "/api/ai",
                json={
                    "feature": "planner",
                    "prompt": "Subjects: Python, SQL\nExam date: 2027-01-20\nAvailable hours per day: 2",
                    "metadata": {"subjects": "Python, SQL", "exam_date": "2027-01-20", "daily_hours": 2},
                },
            )
        self.assertEqual(ai_resp.status_code, 200)
        ai_data = ai_resp.get_json()
        self.assertTrue(ai_data["saved"])
        plan2_id = ai_data["plan_id"]

        # List newest first
        plans = self.client.get("/api/study-plans").get_json()["study_plans"]
        self.assertEqual([p["id"] for p in plans], [plan2_id, plan1_id])

        # Open single plan
        opened = self.client.get(f"/api/study-plans/{plan1_id}")
        self.assertEqual(opened.status_code, 200)
        self.assertEqual(opened.get_json()["study_plan"]["subjects"], "Machine Learning, Statistics")
        self.assertEqual(self.client.get("/api/study-plans/99999").status_code, 404)

        # Delete plan
        self.assertEqual(self.client.delete(f"/api/study-plans/{plan1_id}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/study-plans/{plan1_id}").status_code, 404)
        remaining = self.client.get("/api/study-plans").get_json()["study_plans"]
        self.assertEqual([p["id"] for p in remaining], [plan2_id])

    def test_04_ai_tutor_history_and_no_fabricated_response_on_failure(self):
        # When Gemini fails / is unavailable, no row may be fabricated in ai_history.
        failing_client = MockGeminiClient(error=ConnectionError("Simulated offline"))
        with patch.object(app_module, "client", failing_client):
            fail_resp = self.client.post(
                "/api/ai",
                json={"feature": "tutor", "prompt": "What is gradient descent?"},
            )
        self.assertEqual(fail_resp.status_code, 502)
        self.assertEqual(self.client.get("/api/history").get_json()["history"], [])

        # Missing client also must not fabricate/save any row.
        with patch.object(app_module, "client", None):
            missing_resp = self.client.post(
                "/api/ai",
                json={"feature": "tutor", "prompt": "What is backpropagation?"},
            )
        self.assertEqual(missing_resp.status_code, 500)
        self.assertEqual(self.client.get("/api/history").get_json()["history"], [])

        # Sample test record inserted directly into the isolated test DB.
        sample_entry = save_ai_history(
            self.db_path,
            "tutor",
            "[SAMPLE TEST RECORD] Explain recursion simply.",
            "[SAMPLE TEST RECORD] Recursion is when a function calls itself until a base case.",
        )

        # Mocked successful Gemini tutor call saves prompt & response.
        mock_client = MockGeminiClient(reply_text="[MOCKED] A neuron computes a weighted sum plus bias.")
        with patch.object(app_module, "client", mock_client):
            ok_resp = self.client.post(
                "/api/ai",
                json={"feature": "tutor", "prompt": "Explain a single neuron."},
            )
        self.assertEqual(ok_resp.status_code, 200)
        mocked_history_id = ok_resp.get_json()["history_id"]

        # Filter by feature=tutor
        tutor_list = self.client.get("/api/history?feature=tutor").get_json()["history"]
        self.assertEqual(len(tutor_list), 2)
        self.assertEqual(tutor_list[0]["id"], mocked_history_id)
        self.assertEqual(tutor_list[1]["id"], sample_entry["id"])

        # Open single entry
        single = self.client.get(f"/api/history/{sample_entry['id']}")
        self.assertEqual(single.status_code, 200)
        self.assertIn("[SAMPLE TEST RECORD]", single.get_json()["entry"]["prompt"])
        self.assertEqual(self.client.get("/api/history/99999").status_code, 404)

        # Delete entry
        self.assertEqual(self.client.delete(f"/api/history/{sample_entry['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/history/{sample_entry['id']}").status_code, 404)

    def test_05_quiz_history_scores_and_deletion(self):
        # Save structured quiz via direct POST
        structured = [
            {
                "question": "What does SQL stand for?",
                "options": ["Structured Query Language", "Simple Queue List", "System Query Log", "None"],
                "answer": "Structured Query Language",
            }
        ]
        q1_resp = self.client.post(
            "/api/quizzes",
            json={"topic": "SQL Basics", "questions_json": structured, "score": 4},
        )
        self.assertEqual(q1_resp.status_code, 201)
        q1 = q1_resp.get_json()["quiz"]
        self.assertEqual(q1["score"], 4)
        self.assertEqual(q1["questions"], structured)

        # Mocked /api/ai quiz generation saves with score=None initially
        mock_client = MockGeminiClient(reply_text="1. Mocked Q1?\nA) One\nB) Two\nC) Three\nD) Four")
        with patch.object(app_module, "client", mock_client):
            ai_resp = self.client.post(
                "/api/ai",
                json={
                    "feature": "quiz",
                    "prompt": "Create five multiple-choice questions about Python Lists.",
                    "metadata": {"topic": "Python Lists"},
                },
            )
        self.assertEqual(ai_resp.status_code, 200)
        q2_id = ai_resp.get_json()["quiz_id"]

        # Update quiz score + validate invalid score
        self.assertEqual(self.client.patch(f"/api/quizzes/{q2_id}", json={"score": -1}).status_code, 400)
        self.assertEqual(self.client.patch(f"/api/quizzes/{q2_id}", json={"score": "five"}).status_code, 400)
        upd = self.client.patch(f"/api/quizzes/{q2_id}", json={"score": 5})
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.get_json()["quiz"]["score"], 5)

        # Retrieve single quiz & list all attempts
        single = self.client.get(f"/api/quizzes/{q2_id}")
        self.assertEqual(single.status_code, 200)
        self.assertEqual(single.get_json()["quiz"]["topic"], "Python Lists")
        self.assertEqual(self.client.get("/api/quizzes/99999").status_code, 404)

        quizzes = self.client.get("/api/quizzes").get_json()["quizzes"]
        self.assertEqual([q["id"] for q in quizzes], [q2_id, q1["id"]])

        # Delete quiz
        self.assertEqual(self.client.delete(f"/api/quizzes/{q1['id']}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/quizzes/{q1['id']}").status_code, 404)

    def test_06_focus_sessions_and_daily_activity(self):
        # Validation checks
        self.assertEqual(
            self.client.post("/api/focus-sessions", json={"duration_minutes": 0, "session_type": "focus"}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/focus-sessions", json={"duration_minutes": 25, "session_type": "nap"}).status_code,
            400,
        )
        self.assertEqual(self.client.get("/api/focus-sessions?days=0").status_code, 400)

        # Record 2 completed focus sessions, 1 break, and 1 incomplete focus session
        s1 = self.client.post(
            "/api/focus-sessions",
            json={"duration_minutes": 25, "session_type": "focus", "completed": True},
        )
        s2 = self.client.post(
            "/api/focus-sessions",
            json={"duration_minutes": 50, "session_type": "focus", "completed": True},
        )
        s_break = self.client.post(
            "/api/focus-sessions",
            json={"duration_minutes": 5, "session_type": "break", "completed": True},
        )
        s_incomplete = self.client.post(
            "/api/focus-sessions",
            json={"duration_minutes": 25, "session_type": "focus", "completed": False},
        )
        self.assertEqual(s1.status_code, 201)
        self.assertEqual(s2.status_code, 201)
        self.assertEqual(s_break.status_code, 201)
        self.assertEqual(s_incomplete.status_code, 201)

        # Move s2 back by 2 days inside the isolated test DB to test daily grouping
        two_days_ago = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%dT12:00:00Z")
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        older_date = two_days_ago[:10]
        with get_connection(self.db_path) as conn:
            conn.execute(
                "UPDATE focus_sessions SET created_at = ? WHERE id = ?",
                (two_days_ago, s2.get_json()["focus_session"]["id"]),
            )

        data = self.client.get("/api/focus-sessions?days=7").get_json()
        self.assertEqual(len(data["focus_sessions"]), 4)
        summary = data["summary"]
        # Only completed focus sessions count toward totals (25 + 50 = 75 min, 2 sessions).
        self.assertEqual(summary["total_sessions"], 2)
        self.assertEqual(summary["total_minutes"], 75)
        self.assertEqual(summary["today_sessions"], 1)
        self.assertEqual(summary["today_minutes"], 25)
        self.assertEqual(
            data["daily_activity"],
            [
                {"date": today_str, "sessions": 1, "minutes": 25},
                {"date": older_date, "sessions": 1, "minutes": 50},
            ],
        )

    def test_07_dashboard_analytics(self):
        # Empty DB should report 0% without division-by-zero
        empty_stats = self.client.get("/api/dashboard").get_json()
        self.assertEqual(empty_stats["total_tasks"], 0)
        self.assertEqual(empty_stats["completed_tasks"], 0)
        self.assertEqual(empty_stats["progress_percent"], 0)
        self.assertEqual(empty_stats["focus_sessions_completed"], 0)
        self.assertEqual(empty_stats["total_focus_minutes"], 0)
        self.assertEqual(empty_stats["daily_focus_activity"], [])

        # Populate tasks (2 completed out of 3 -> 67%), focus session, plan, quiz, history
        t1 = self.client.post("/api/tasks", json={"title": "Task A"}).get_json()["task"]["id"]
        t2 = self.client.post("/api/tasks", json={"title": "Task B"}).get_json()["task"]["id"]
        self.client.post("/api/tasks", json={"title": "Task C"})
        self.client.patch(f"/api/tasks/{t1}", json={"completed": True})
        self.client.patch(f"/api/tasks/{t2}", json={"completed": True})

        self.client.post(
            "/api/focus-sessions",
            json={"duration_minutes": 25, "session_type": "focus", "completed": True},
        )
        self.client.post(
            "/api/study-plans",
            json={"subjects": "DSA", "daily_hours": 3, "generated_plan": "Day 1: Arrays"},
        )
        self.client.post(
            "/api/quizzes",
            json={"topic": "Graphs", "questions_json": {"raw_text": "Q1"}, "score": 3},
        )
        save_ai_history(self.db_path, "tutor", "Sample Q", "Sample A")

        stats = self.client.get("/api/dashboard").get_json()
        self.assertEqual(stats["total_tasks"], 3)
        self.assertEqual(stats["completed_tasks"], 2)
        self.assertEqual(stats["progress_percent"], 67)
        self.assertEqual(stats["focus_sessions_completed"], 1)
        self.assertEqual(stats["total_focus_minutes"], 25)
        self.assertEqual(stats["today_focus_sessions"], 1)
        self.assertEqual(stats["today_focus_minutes"], 25)
        self.assertEqual(len(stats["daily_focus_activity"]), 1)
        self.assertEqual(stats["saved_plans"], 1)
        self.assertEqual(stats["saved_quizzes"], 1)
        self.assertEqual(stats["ai_history_count"], 1)

    def test_08_frontend_template_contains_all_phase3_controls(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)

        required_ids = [
            "themeButton",
            "totalTasks",
            "completedTasks",
            "progressPercent",
            "focusSessions",
            "focusMinutes",
            "progressBar",
            "taskForm",
            "taskList",
            "focusSummaryTotalSessions",
            "focusSummaryTotalMinutes",
            "focusSummaryTodayMinutes",
            "dailyFocusChart",
            "toggleFocusHistoryButton",
            "focusHistoryPanel",
            "togglePlansButton",
            "savedPlansPanel",
            "toggleTutorHistoryButton",
            "tutorHistoryPanel",
            "toggleQuizzesButton",
            "quizScoreBar",
            "quizStatsSummary",
            "savedQuizzesPanel",
            "historyFilter",
            "toggleHistoryButton",
            "historyPanel",
        ]
        for element_id in required_ids:
            self.assertIn(f'id="{element_id}"', html, f"Missing element id={element_id}")

    def test_09_persistence_across_flask_server_restart(self):
        port = find_free_port()
        base_url = f"http://127.0.0.1:{port}"
        server_env = os.environ.copy()
        server_env["DATABASE_PATH"] = self.db_path
        server_env["FLASK_RUN_FROM_CLI"] = "false"

        server_cmd = [
            sys.executable,
            "-c",
            (
                "import app; "
                f"app.app.run(host='127.0.0.1', port={port}, debug=False, use_reloader=False)"
            ),
        ]

        # Start Flask server #1 and persist records.
        proc1 = subprocess.Popen(
            server_cmd,
            cwd=PROJECT_ROOT,
            env=server_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            wait_for_server(f"{base_url}/api/dashboard", proc=proc1)
            _, created_task = http_json(
                f"{base_url}/api/tasks",
                method="POST",
                body={"title": "Persist Across Restart", "subject": "CS", "priority": "high"},
            )
            task_id = created_task["task"]["id"]
            http_json(f"{base_url}/api/tasks/{task_id}", method="PATCH", body={"completed": True})
            http_json(
                f"{base_url}/api/study-plans",
                method="POST",
                body={"subjects": "OS", "daily_hours": 2, "generated_plan": "Plan Body"},
            )
            http_json(
                f"{base_url}/api/quizzes",
                method="POST",
                body={"topic": "Paging", "questions_json": {"raw_text": "Quiz Body"}, "score": 5},
            )
            http_json(
                f"{base_url}/api/focus-sessions",
                method="POST",
                body={"duration_minutes": 25, "session_type": "focus", "completed": True},
            )
            save_ai_history(self.db_path, "tutor", "Restart Prompt", "Restart Response")
        finally:
            proc1.terminate()
            proc1.wait(timeout=5)
            if proc1.stderr:
                proc1.stderr.close()

        # Start a brand-new Flask server #2 pointing at the exact same SQLite DB.
        proc2 = subprocess.Popen(
            server_cmd,
            cwd=PROJECT_ROOT,
            env=server_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            wait_for_server(f"{base_url}/api/dashboard", proc=proc2)
            _, stats = http_json(f"{base_url}/api/dashboard")
            self.assertEqual(stats["total_tasks"], 1)
            self.assertEqual(stats["completed_tasks"], 1)
            self.assertEqual(stats["progress_percent"], 100)
            self.assertEqual(stats["focus_sessions_completed"], 1)
            self.assertEqual(stats["total_focus_minutes"], 25)
            self.assertEqual(stats["saved_plans"], 1)
            self.assertEqual(stats["saved_quizzes"], 1)
            self.assertEqual(stats["ai_history_count"], 1)

            _, tasks_data = http_json(f"{base_url}/api/tasks")
            self.assertEqual(tasks_data["tasks"][0]["title"], "Persist Across Restart")

            _, plans_data = http_json(f"{base_url}/api/study-plans")
            self.assertEqual(plans_data["study_plans"][0]["subjects"], "OS")

            _, quizzes_data = http_json(f"{base_url}/api/quizzes")
            self.assertEqual(quizzes_data["quizzes"][0]["score"], 5)

            _, history_data = http_json(f"{base_url}/api/history?feature=tutor")
            self.assertEqual(history_data["history"][0]["prompt"], "Restart Prompt")

            _, focus_data = http_json(f"{base_url}/api/focus-sessions")
            self.assertEqual(focus_data["summary"]["total_minutes"], 25)
        finally:
            proc2.terminate()
            proc2.wait(timeout=5)
            if proc2.stderr:
                proc2.stderr.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
