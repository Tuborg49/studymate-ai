"""Automated Phase 4 tests for StudyMate AI advanced learning features.

All tests run against isolated temporary SQLite databases so real user data in
``database/studymate.db`` is never modified or polluted with mock rows.
All AI outputs below are explicitly mocked for offline testing.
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

_IMPORT_TMPDIR = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = os.path.join(_IMPORT_TMPDIR.name, "phase4_import.db")

import app as app_module  # noqa: E402
from database.db import (  # noqa: E402
    IST,
    get_connection,
    init_db,
    ist_date_from_iso,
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
            raise RuntimeError(f"Server exited early ({proc.returncode}): {stderr_out}")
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
    raise RuntimeError(f"Server not ready at {url}: {last_err}")


class MockGeminiClient:
    """Mock client mimicking google.genai.Client.models.generate_content."""

    def __init__(self, reply_text=None, error=None):
        self._reply_text = reply_text
        self._error = error
        self.models = SimpleNamespace(generate_content=self._generate_content)

    def _generate_content(self, model, contents):
        if self._error is not None:
            raise self._error
        return SimpleNamespace(text=self._reply_text)


def utc_iso_for_ist_date(ist_date_obj, hour=10, minute=0):
    dt_ist = datetime(ist_date_obj.year, ist_date_obj.month, ist_date_obj.day, hour, minute, tzinfo=IST)
    return dt_ist.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_mock_quiz_json(topic, count=5):
    questions = []
    for i in range(count):
        questions.append(
            {
                "question": f"[MOCK] {topic} Question {i + 1}?",
                "options": [f"Opt A{i}", f"Opt B{i}", f"Opt C{i}", f"Opt D{i}"],
                "correct_index": i % 4,
                "explanation": f"[MOCK] Explanation for question {i + 1}.",
            }
        )
    return json.dumps({"topic": topic, "questions": questions})


class Phase4AdvancedLearningTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_phase4.db")
        init_db(self.db_path)

        app_module.app.config["TESTING"] = True
        app_module.app.config["DATABASE_PATH"] = self.db_path
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_01_non_destructive_migration_from_phase3_schema(self):
        legacy_db = os.path.join(self.tmpdir.name, "legacy_phase3.db")
        conn = sqlite3.connect(legacy_db)
        conn.executescript(
            """
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
                subject TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high')),
                due_date TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE ai_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feature TEXT NOT NULL CHECK (feature IN ('tutor', 'planner', 'quiz', 'summary')),
                prompt TEXT NOT NULL,
                response TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE study_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subjects TEXT NOT NULL,
                exam_date TEXT,
                daily_hours INTEGER NOT NULL CHECK (daily_hours BETWEEN 1 AND 16),
                generated_plan TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE focus_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 1 AND 240),
                session_type TEXT NOT NULL CHECK (session_type IN ('focus', 'break')),
                completed INTEGER NOT NULL DEFAULT 1 CHECK (completed IN (0, 1)),
                created_at TEXT NOT NULL
            );
            CREATE TABLE quizzes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                questions_json TEXT NOT NULL,
                score INTEGER CHECK (score IS NULL OR score >= 0),
                created_at TEXT NOT NULL
            );
            INSERT INTO tasks (title, completed, created_at) VALUES ('Legacy Task', 1, '2026-12-20T10:00:00Z');
            INSERT INTO ai_history (feature, prompt, response, created_at) VALUES ('tutor', 'Old Q', 'Old A', '2026-12-20T10:00:00Z');
            INSERT INTO study_plans (subjects, daily_hours, generated_plan, created_at) VALUES ('Math', 2, 'Old Plan', '2026-12-20T10:00:00Z');
            """
        )
        conn.commit()
        conn.close()

        # Run migration twice to prove idempotency.
        init_db(legacy_db)
        init_db(legacy_db)

        with get_connection(legacy_db) as check_conn:
            tables = {
                r["name"]
                for r in check_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
            for required in ("flashcard_decks", "flashcards", "quiz_attempts", "topic_progress"):
                self.assertIn(required, tables)

            self.assertEqual(check_conn.execute("SELECT title FROM tasks").fetchone()["title"], "Legacy Task")
            self.assertEqual(check_conn.execute("SELECT prompt FROM ai_history").fetchone()["prompt"], "Old Q")
            self.assertEqual(check_conn.execute("SELECT subjects FROM study_plans").fetchone()["subjects"], "Math")

            task_cols = {r["name"] for r in check_conn.execute("PRAGMA table_info(tasks)").fetchall()}
            plan_cols = {r["name"] for r in check_conn.execute("PRAGMA table_info(study_plans)").fetchall()}
            self.assertIn("completed_at", task_cols)
            self.assertIn("difficult_subject", plan_cols)
            self.assertIn("strategy", plan_cols)
            self.assertIn("timetable_json", plan_cols)

        # Upgraded ai_history CHECK constraint must accept 'flashcards'.
        entry = save_ai_history(legacy_db, "flashcards", "[MOCK] P", "[MOCK] R")
        self.assertEqual(entry["feature"], "flashcards")

    def test_02_flashcards_generation_manual_status_and_cascade_delete(self):
        # Gemini failure must save nothing (no fabricated flashcards).
        fail_client = MockGeminiClient(error=ConnectionError("Offline mock"))
        with patch.object(app_module, "client", fail_client):
            fail_resp = self.client.post(
                "/api/flashcards/generate",
                json={"topic": "Graphs", "subject": "DSA", "count": 4},
            )
        self.assertEqual(fail_resp.status_code, 502)
        self.assertEqual(self.client.get("/api/flashcards/decks").get_json()["decks"], [])
        self.assertEqual(self.client.get("/api/history?feature=flashcards").get_json()["history"], [])

        # Mocked fenced JSON response creates deck, cards, and ai_history.
        fenced_json = (
            "```json\n"
            + json.dumps({
                "topic": "Neural Networks",
                "subject": "ML",
                "cards": [
                    {"question": "[MOCK] What is a neuron?", "answer": "[MOCK] Weighted sum + bias + activation."},
                    {"question": "[MOCK] What is ReLU?", "answer": "[MOCK] max(0, x)."},
                    {"question": "[MOCK] What is loss?", "answer": "[MOCK] Error between prediction and target."},
                ],
            })
            + "\n```"
        )
        with patch.object(app_module, "client", MockGeminiClient(reply_text=fenced_json)):
            gen_resp = self.client.post(
                "/api/flashcards/generate",
                json={"topic": "Neural Networks", "subject": "ML", "count": 3},
            )
        self.assertEqual(gen_resp.status_code, 201)
        gen_data = gen_resp.get_json()
        deck_id = gen_data["deck"]["id"]
        cards = gen_data["flashcards"]
        self.assertEqual(gen_data["deck"]["source"], "ai")
        self.assertEqual(len(cards), 3)
        self.assertEqual(len(self.client.get("/api/history?feature=flashcards").get_json()["history"]), 1)

        # Manual deck creation
        manual_resp = self.client.post(
            "/api/flashcards/decks",
            json={
                "topic": "SQL Commands",
                "subject": "DBMS",
                "cards": [
                    {"question": "SELECT purpose?", "answer": "Read rows from a table."},
                    {"question": "DELETE purpose?", "answer": "Remove rows from a table."},
                ],
            },
        )
        self.assertEqual(manual_resp.status_code, 201)
        manual_deck_id = manual_resp.get_json()["deck"]["id"]
        self.assertEqual(manual_resp.get_json()["deck"]["source"], "manual")

        # Mark statuses and validate error on bad status
        self.assertEqual(self.client.patch(f"/api/flashcards/{cards[0]['id']}", json={"status": "mastered"}).status_code, 400)
        u1 = self.client.patch(f"/api/flashcards/{cards[0]['id']}", json={"status": "known"})
        u2 = self.client.patch(f"/api/flashcards/{cards[1]['id']}", json={"status": "practice"})
        self.assertEqual(u1.status_code, 200)
        self.assertEqual(u2.status_code, 200)
        self.assertEqual(u1.get_json()["flashcard"]["review_count"], 1)
        self.assertIsNotNone(u1.get_json()["flashcard"]["last_reviewed_at"])

        # Retrieve deck with updated counts
        fetched_deck = self.client.get(f"/api/flashcards/decks/{deck_id}").get_json()["deck"]
        self.assertEqual(fetched_deck["known_count"], 1)
        self.assertEqual(fetched_deck["practice_count"], 1)
        self.assertEqual(fetched_deck["unseen_count"], 1)
        self.assertEqual(fetched_deck["mastery_percent"], 33)

        # Delete deck cascades to flashcards
        self.assertEqual(self.client.delete(f"/api/flashcards/decks/{deck_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/flashcards/decks/{deck_id}").status_code, 404)
        with get_connection(self.db_path) as conn:
            remaining = conn.execute("SELECT COUNT(*) AS c FROM flashcards WHERE deck_id = ?", (deck_id,)).fetchone()["c"]
            self.assertEqual(remaining, 0)

        # Manual deck remains intact
        decks = self.client.get("/api/flashcards/decks").get_json()["decks"]
        self.assertEqual([d["id"] for d in decks], [manual_deck_id])

    def test_03_interactive_quiz_scoring_attempts_and_legacy_rejection(self):
        # Generate structured 5-question quiz via mocked /api/ai
        with patch.object(app_module, "client", MockGeminiClient(reply_text=make_mock_quiz_json("Recursion", 5))):
            ai_resp = self.client.post(
                "/api/ai",
                json={
                    "feature": "quiz",
                    "prompt": "Create five multiple-choice questions about Recursion.",
                    "metadata": {"topic": "Recursion"},
                },
            )
        self.assertEqual(ai_resp.status_code, 200)
        ai_data = ai_resp.get_json()
        self.assertTrue(ai_data["structured"])
        self.assertEqual(ai_data["question_count"], 5)
        quiz_id = ai_data["quiz_id"]

        # Validation errors on bad answers
        self.assertEqual(self.client.post(f"/api/quizzes/{quiz_id}/attempts", json={"answers": [0, 1]}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/quizzes/{quiz_id}/attempts", json={"answers": [0, 1, 2, 3, 9]}).status_code, 400)

        # Submit attempt #1: correct indices are [0, 1, 2, 3, 0] -> score 2/5 (40%)
        att1 = self.client.post(
            f"/api/quizzes/{quiz_id}/attempts",
            json={"answers": [0, 1, 0, 0, None]},
        )
        self.assertEqual(att1.status_code, 201)
        att1_data = att1.get_json()
        self.assertEqual(att1_data["attempt"]["score"], 2)
        self.assertEqual(att1_data["attempt"]["total_questions"], 5)
        self.assertEqual(att1_data["attempt"]["percentage"], 40.0)
        self.assertTrue(att1_data["results"][0]["is_correct"])
        self.assertFalse(att1_data["results"][2]["is_correct"])
        self.assertEqual(att1_data["results"][2]["correct_index"], 2)
        self.assertIn("Explanation", att1_data["results"][2]["explanation"])

        # Submit attempt #2: score 4/5 (80%)
        att2 = self.client.post(
            f"/api/quizzes/{quiz_id}/attempts",
            json={"answers": [0, 1, 2, 3, 1]},
        )
        self.assertEqual(att2.status_code, 201)
        self.assertEqual(att2.get_json()["attempt"]["score"], 4)
        self.assertEqual(att2.get_json()["attempt"]["percentage"], 80.0)

        # Check latest quiz score updated and attempt history newest-first
        quiz_row = self.client.get(f"/api/quizzes/{quiz_id}").get_json()["quiz"]
        self.assertEqual(quiz_row["score"], 4)
        attempts = self.client.get(f"/api/quizzes/{quiz_id}/attempts").get_json()["attempts"]
        self.assertEqual([a["score"] for a in attempts], [4, 2])
        all_attempts = self.client.get("/api/quiz-attempts").get_json()["attempts"]
        self.assertEqual(len(all_attempts), 2)

        # Legacy text-only quiz must cleanly reject interactive attempt submissions
        legacy_q = self.client.post(
            "/api/quizzes",
            json={"topic": "Legacy Text", "questions_json": {"raw_text": "1. Old text quiz"}},
        ).get_json()["quiz"]["id"]
        self.assertEqual(
            self.client.post(f"/api/quizzes/{legacy_q}/attempts", json={"answers": [0]}).status_code,
            400,
        )

    def test_04_weak_topic_detector_requires_sufficient_data(self):
        def create_and_attempt(topic, answers_list):
            with patch.object(app_module, "client", MockGeminiClient(reply_text=make_mock_quiz_json(topic, 5))):
                resp = self.client.post(
                    "/api/ai",
                    json={"feature": "quiz", "prompt": f"Quiz about {topic}.", "metadata": {"topic": topic}},
                )
            qid = resp.get_json()["quiz_id"]
            for answers in answers_list:
                self.client.post(f"/api/quizzes/{qid}/attempts", json={"answers": answers})
            return qid

        # Correct answers for make_mock_quiz_json(topic, 5) are [0, 1, 2, 3, 0]
        # Single very-low attempt on "Calculus" (20%) must NOT be flagged weak yet.
        create_and_attempt("Calculus", [[1, 2, 3, 0, 0]])
        analysis_single = self.client.get("/api/weak-topics").get_json()
        self.assertEqual(analysis_single["weak_topics"], [])
        self.assertEqual(len(analysis_single["insufficient_data_topics"]), 1)
        self.assertEqual(analysis_single["insufficient_data_topics"][0]["topic"], "Calculus")
        self.assertEqual(analysis_single["insufficient_data_topics"][0]["status"], "insufficient_data")

        # Add a second low attempt on Calculus (40%): now average 30%, delta +20% -> WEAK.
        calc_q2 = create_and_attempt("Calculus", [[0, 1, 0, 0, 1]])
        # Add Developing topic "OS" (60%, 80% -> avg 70%, delta +20%)
        create_and_attempt("OS", [[0, 1, 2, 0, 1], [0, 1, 2, 3, 1]])
        # Add Strong topic "Python" (80%, 100% -> avg 90%, delta +20%)
        create_and_attempt("Python", [[0, 1, 2, 3, 1], [0, 1, 2, 3, 0]])

        analysis = self.client.get("/api/weak-topics").get_json()
        self.assertEqual([t["topic"] for t in analysis["weak_topics"]], ["Calculus"])
        self.assertEqual(analysis["weak_topics"][0]["average_percentage"], 30.0)
        self.assertEqual(analysis["weak_topics"][0]["improvement_delta"], 20.0)
        self.assertEqual([t["topic"] for t in analysis["developing_topics"]], ["OS"])
        self.assertEqual([t["topic"] for t in analysis["strong_topics"]], ["Python"])
        self.assertEqual(analysis["insufficient_data_topics"], [])
        self.assertTrue(any("Calculus" in rec for rec in analysis["recommendations"]))

        # Verify topic_progress persisted directly in SQLite
        with get_connection(self.db_path) as conn:
            rows = {r["topic"]: r["status"] for r in conn.execute("SELECT topic, status FROM topic_progress").fetchall()}
        self.assertEqual(rows, {"Calculus": "weak", "OS": "developing", "Python": "strong"})

        # Deleting one Calculus quiz drops Calculus back to 1 attempt -> insufficient_data
        self.client.delete(f"/api/quizzes/{calc_q2}")
        after_del = self.client.get("/api/weak-topics").get_json()
        self.assertEqual(after_del["weak_topics"], [])
        self.assertEqual([t["topic"] for t in after_del["insufficient_data_topics"]], ["Calculus"])

    def test_05_exam_prep_assistant_structured_strategy_and_timetable(self):
        mock_plan_json = json.dumps({
            "strategy": "[MOCK] Prioritize Algorithms daily and review SQL every other day.",
            "timetable": [
                {"day": "Day 1", "subject": "Algorithms", "focus": "DP practice + breaks", "duration_hours": 2, "priority": "high"},
                {"day": "Day 1", "subject": "SQL", "focus": "Joins & indexing", "duration_hours": 1, "priority": "medium"},
            ],
            "tips": ["[MOCK] Use 25-min focus blocks.", "[MOCK] Revise notes before sleep."],
        })
        with patch.object(app_module, "client", MockGeminiClient(reply_text=mock_plan_json)):
            resp = self.client.post(
                "/api/ai",
                json={
                    "feature": "planner",
                    "prompt": "Subjects: Algorithms, SQL\nExam date: 2027-01-25\nAvailable hours per day: 3\nMost difficult subject: Algorithms",
                    "metadata": {
                        "subjects": "Algorithms, SQL",
                        "exam_date": "2027-01-25",
                        "daily_hours": 3,
                        "difficult_subject": "Algorithms",
                    },
                },
            )
        self.assertEqual(resp.status_code, 200)
        plan_id = resp.get_json()["plan_id"]
        fetched = self.client.get(f"/api/study-plans/{plan_id}").get_json()["study_plan"]
        self.assertEqual(fetched["difficult_subject"], "Algorithms")
        self.assertIn("[MOCK] Prioritize Algorithms", fetched["strategy"])
        self.assertEqual(len(fetched["timetable"]), 2)
        self.assertEqual(fetched["timetable"][0]["subject"], "Algorithms")
        self.assertIn("Subject-wise Timetable", fetched["generated_plan"])

        # Bad timetable validation on direct POST
        bad = self.client.post(
            "/api/study-plans",
            json={
                "subjects": "Physics",
                "daily_hours": 2,
                "generated_plan": "Plan",
                "timetable": "not-a-list",
            },
        )
        self.assertEqual(bad.status_code, 400)

    def test_06_study_streak_ist_boundaries_and_deduplication(self):
        # Verify exact UTC -> IST (UTC+05:30) boundary conversion.
        self.assertEqual(ist_date_from_iso("2026-12-26T18:29:59Z"), "2026-12-26")
        self.assertEqual(ist_date_from_iso("2026-12-26T18:30:00Z"), "2026-12-27")
        self.assertEqual(ist_date_from_iso("2026-12-26T20:00:00Z"), "2026-12-27")

        today_ist = datetime.now(IST).date()

        # Multiple completed activities on TODAY (IST) must count as only 1 streak day.
        f1 = self.client.post("/api/focus-sessions", json={"duration_minutes": 25, "session_type": "focus", "completed": True}).get_json()["focus_session"]["id"]
        f2 = self.client.post("/api/focus-sessions", json={"duration_minutes": 25, "session_type": "focus", "completed": True}).get_json()["focus_session"]["id"]
        t1 = self.client.post("/api/tasks", json={"title": "Streak Task"}).get_json()["task"]["id"]
        self.client.patch(f"/api/tasks/{t1}", json={"completed": True})
        deck_resp = self.client.post(
            "/api/flashcards/decks",
            json={"topic": "Streak Deck", "cards": [{"question": "Q", "answer": "A"}]},
        ).get_json()
        self.client.patch(f"/api/flashcards/{deck_resp['flashcards'][0]['id']}", json={"status": "known"})

        one_day = self.client.get("/api/streak").get_json()
        self.assertEqual(one_day["current_streak"], 1)
        self.assertEqual(one_day["longest_streak"], 1)
        self.assertEqual(one_day["total_active_days"], 1)
        self.assertTrue(one_day["active_today"])

        # Add consecutive days (today-1, today-2) -> current=3, longest=3
        # Plus an older 4-day streak (today-10 .. today-7) -> longest=4, current=3
        with get_connection(self.db_path) as conn:
            conn.execute(
                "INSERT INTO focus_sessions (duration_minutes, session_type, completed, created_at) VALUES (25, 'focus', 1, ?)",
                (utc_iso_for_ist_date(today_ist - timedelta(days=1), 0, 30),),  # early morning IST!
            )
            conn.execute(
                "INSERT INTO focus_sessions (duration_minutes, session_type, completed, created_at) VALUES (25, 'focus', 1, ?)",
                (utc_iso_for_ist_date(today_ist - timedelta(days=2), 23, 50),),  # late night IST!
            )
            for offset in (7, 8, 9, 10):
                conn.execute(
                    "INSERT INTO focus_sessions (duration_minutes, session_type, completed, created_at) VALUES (25, 'focus', 1, ?)",
                    (utc_iso_for_ist_date(today_ist - timedelta(days=offset), 12, 0),),
                )
            # Ensure f1 & f2 stay strictly on today_ist
            conn.execute("UPDATE focus_sessions SET created_at = ? WHERE id = ?", (utc_iso_for_ist_date(today_ist, 1, 0), f1))
            conn.execute("UPDATE focus_sessions SET created_at = ? WHERE id = ?", (utc_iso_for_ist_date(today_ist, 22, 0), f2))

        multi = self.client.get("/api/streak").get_json()
        self.assertEqual(multi["current_streak"], 3)
        self.assertEqual(multi["longest_streak"], 4)
        self.assertEqual(multi["total_active_days"], 7)

        # If today has NO activity, streak remains active from yesterday (2 days).
        with get_connection(self.db_path) as conn:
            conn.execute("DELETE FROM focus_sessions WHERE id IN (?, ?)", (f1, f2))
            conn.execute("UPDATE tasks SET completed = 0, completed_at = NULL WHERE id = ?", (t1,))
            conn.execute("UPDATE flashcards SET status = 'unseen', last_reviewed_at = NULL")
        yesterday_ok = self.client.get("/api/streak").get_json()
        self.assertFalse(yesterday_ok["active_today"])
        self.assertEqual(yesterday_ok["current_streak"], 2)
        self.assertEqual(yesterday_ok["longest_streak"], 4)

    def test_07_personalized_dashboard_and_html_controls(self):
        # Empty dashboard
        empty = self.client.get("/api/dashboard").get_json()
        self.assertIsNone(empty["quiz_performance"]["average_percentage"])
        self.assertEqual(empty["weak_topics_summary"]["weak_count"], 0)
        self.assertEqual(empty["flashcard_progress"]["total_cards"], 0)
        self.assertEqual(empty["streak"]["current_streak"], 0)

        # Populate real records across all features
        t1 = self.client.post("/api/tasks", json={"title": "Complete Lab"}).get_json()["task"]["id"]
        self.client.patch(f"/api/tasks/{t1}", json={"completed": True})
        self.client.post("/api/focus-sessions", json={"duration_minutes": 30, "session_type": "focus", "completed": True})
        deck = self.client.post(
            "/api/flashcards/decks",
            json={"topic": "HTTP", "cards": [{"question": "200?", "answer": "OK"}, {"question": "404?", "answer": "Not Found"}]},
        ).get_json()
        self.client.patch(f"/api/flashcards/{deck['flashcards'][0]['id']}", json={"status": "known"})

        with patch.object(app_module, "client", MockGeminiClient(reply_text=make_mock_quiz_json("HTTP", 5))):
            q1 = self.client.post("/api/ai", json={"feature": "quiz", "prompt": "HTTP quiz", "metadata": {"topic": "HTTP"}}).get_json()["quiz_id"]
        self.client.post(f"/api/quizzes/{q1}/attempts", json={"answers": [0, 0, 0, 0, 1]})  # 20%
        self.client.post(f"/api/quizzes/{q1}/attempts", json={"answers": [0, 1, 0, 0, 1]})  # 40%

        stats = self.client.get("/api/dashboard").get_json()
        self.assertEqual(stats["completed_tasks"], 1)
        self.assertEqual(stats["total_focus_minutes"], 30)
        self.assertEqual(stats["streak"]["current_streak"], 1)
        self.assertEqual(stats["quiz_performance"]["total_attempts"], 2)
        self.assertEqual(stats["quiz_performance"]["average_percentage"], 30.0)
        self.assertEqual(stats["weak_topics_summary"]["weak_count"], 1)
        self.assertEqual(stats["weak_topics_summary"]["top_weak_topics"][0]["topic"], "HTTP")
        self.assertEqual(stats["flashcard_progress"]["known_cards"], 1)
        self.assertEqual(stats["flashcard_progress"]["total_cards"], 2)
        self.assertEqual(stats["flashcard_progress"]["mastery_percent"], 50)

        # Verify all Phase 4 HTML IDs exist
        html = self.client.get("/").get_data(as_text=True)
        for element_id in (
            "streakCurrent",
            "streakLongest",
            "streakDaysStrip",
            "dashQuizAvg",
            "dashWeakCount",
            "dashFlashcardsMastery",
            "dashFlashcardsBar",
            "interactiveQuizContainer",
            "generateFlashcardsButton",
            "flashcardStage",
            "flashcardCard",
            "prevFlashcardButton",
            "nextFlashcardButton",
            "markKnownButton",
            "markPracticeButton",
            "savedDecksPanel",
            "manualDeckForm",
            "weakTopicsRecommendations",
            "weakTopicsGrid",
        ):
            self.assertIn(f'id="{element_id}"', html, f"Missing element id={element_id}")

    def test_08_phase4_persistence_across_flask_restart(self):
        port = find_free_port()
        base_url = f"http://127.0.0.1:{port}"
        server_env = os.environ.copy()
        server_env["DATABASE_PATH"] = self.db_path
        server_env["FLASK_RUN_FROM_CLI"] = "false"

        server_cmd = [
            sys.executable,
            "-c",
            f"import app; app.app.run(host='127.0.0.1', port={port}, debug=False, use_reloader=False)",
        ]

        proc1 = subprocess.Popen(server_cmd, cwd=PROJECT_ROOT, env=server_env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            wait_for_server(f"{base_url}/api/dashboard", proc=proc1)
            _, deck_res = http_json(
                f"{base_url}/api/flashcards/decks",
                method="POST",
                body={
                    "topic": "Restart Flashcards",
                    "cards": [{"question": "Q1", "answer": "A1"}, {"question": "Q2", "answer": "A2"}],
                },
            )
            http_json(f"{base_url}/api/flashcards/{deck_res['flashcards'][0]['id']}", method="PATCH", body={"status": "known"})
            http_json(
                f"{base_url}/api/study-plans",
                method="POST",
                body={
                    "subjects": "DBMS",
                    "daily_hours": 3,
                    "difficult_subject": "Normalization",
                    "strategy": "Daily practice",
                    "timetable": [{"day": "Day 1", "subject": "DBMS", "focus": "3NF", "duration_hours": 3, "priority": "high"}],
                    "generated_plan": "Plan text",
                },
            )
        finally:
            proc1.terminate()
            proc1.wait(timeout=5)
            if proc1.stderr:
                proc1.stderr.close()

        proc2 = subprocess.Popen(server_cmd, cwd=PROJECT_ROOT, env=server_env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            wait_for_server(f"{base_url}/api/dashboard", proc=proc2)
            _, stats = http_json(f"{base_url}/api/dashboard")
            self.assertEqual(stats["flashcard_progress"]["known_cards"], 1)
            self.assertEqual(stats["flashcard_progress"]["total_cards"], 2)
            self.assertEqual(stats["streak"]["current_streak"], 1)
            self.assertEqual(stats["saved_plans"], 1)

            _, plans = http_json(f"{base_url}/api/study-plans")
            self.assertEqual(plans["study_plans"][0]["difficult_subject"], "Normalization")
            self.assertEqual(plans["study_plans"][0]["timetable"][0]["subject"], "DBMS")
        finally:
            proc2.terminate()
            proc2.wait(timeout=5)
            if proc2.stderr:
                proc2.stderr.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
