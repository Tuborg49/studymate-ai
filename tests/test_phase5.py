"""Automated Phase 5 tests for StudyMate AI analytics, upcoming exams, and UI/UX contracts.

Runs strictly against isolated temporary SQLite databases so real user data in
``database/studymate.db`` is never modified.
"""

from datetime import datetime, timedelta, timezone
import json
import os
import re
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

_IMPORT_TMPDIR = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = os.path.join(_IMPORT_TMPDIR.name, "phase5_import.db")

import app as app_module  # noqa: E402
from database.db import IST, init_db  # noqa: E402


def tearDownModule():
    _IMPORT_TMPDIR.cleanup()


class MockGeminiClient:
    def __init__(self, reply_text):
        self._reply_text = reply_text
        self.models = SimpleNamespace(generate_content=lambda model, contents: SimpleNamespace(text=self._reply_text))


class Phase5UIUXAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_phase5.db")
        init_db(self.db_path)

        app_module.app.config["TESTING"] = True
        app_module.app.config["DATABASE_PATH"] = self.db_path
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_01_analytics_empty_state_has_no_fake_data(self):
        res = self.client.get("/api/analytics")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()

        self.assertEqual(len(data["weekly_study_activity"]), 7)
        self.assertTrue(all(d["total_activities"] == 0 for d in data["weekly_study_activity"]))
        self.assertEqual(len(data["focus_time_series"]), 7)
        self.assertTrue(all(d["minutes"] == 0 for d in data["focus_time_series"]))
        self.assertEqual(data["quiz_performance_series"], [])
        self.assertEqual(data["task_completion"]["total"], 0)
        self.assertEqual(data["task_completion"]["completed"], 0)
        self.assertEqual(len(data["streak_calendar"]), 28)
        self.assertTrue(all(d["level"] == 0 for d in data["streak_calendar"]))
        self.assertEqual(data["upcoming_exams"], [])
        self.assertEqual(data["today_summary"]["total_activities"], 0)

    def test_02_analytics_aggregates_real_sqlite_records(self):
        today_ist = datetime.now(IST).date()
        soon_exam = (today_ist + timedelta(days=3)).strftime("%Y-%m-%d")
        later_exam = (today_ist + timedelta(days=20)).strftime("%Y-%m-%d")
        past_exam = (today_ist - timedelta(days=2)).strftime("%Y-%m-%d")

        # Tasks across priorities
        t1 = self.client.post("/api/tasks", json={"title": "High Done", "priority": "high"}).get_json()["task"]["id"]
        self.client.patch(f"/api/tasks/{t1}", json={"completed": True})
        self.client.post("/api/tasks", json={"title": "High Open", "priority": "high"})
        self.client.post("/api/tasks", json={"title": "Low Open", "priority": "low"})

        # Focus session
        self.client.post("/api/focus-sessions", json={"duration_minutes": 40, "session_type": "focus", "completed": True})

        # Flashcard review
        deck = self.client.post(
            "/api/flashcards/decks",
            json={"topic": "UX", "cards": [{"question": "Q", "answer": "A"}]},
        ).get_json()
        self.client.patch(f"/api/flashcards/{deck['flashcards'][0]['id']}", json={"status": "known"})

        # Quiz attempt
        quiz_json = json.dumps({
            "topic": "Analytics",
            "questions": [
                {"question": "Q1?", "options": ["A", "B", "C", "D"], "correct_index": 0, "explanation": "A"},
                {"question": "Q2?", "options": ["A", "B", "C", "D"], "correct_index": 1, "explanation": "B"},
            ],
        })
        with patch.object(app_module, "client", MockGeminiClient(quiz_json)):
            q_id = self.client.post("/api/ai", json={"feature": "quiz", "prompt": "Quiz", "metadata": {"topic": "Analytics"}}).get_json()["quiz_id"]
        self.client.post(f"/api/quizzes/{q_id}/attempts", json={"answers": [0, 0]})  # 50%

        # Study plans (soon, later, past)
        self.client.post("/api/study-plans", json={"subjects": "Later Exam", "exam_date": later_exam, "daily_hours": 2, "generated_plan": "P2"})
        self.client.post("/api/study-plans", json={"subjects": "Past Exam", "exam_date": past_exam, "daily_hours": 2, "generated_plan": "P0"})
        self.client.post("/api/study-plans", json={"subjects": "Soon Exam", "exam_date": soon_exam, "daily_hours": 3, "difficult_subject": "Math", "generated_plan": "P1"})

        data = self.client.get("/api/analytics").get_json()
        self.assertEqual(data["today_summary"]["tasks_completed"], 1)
        self.assertEqual(data["today_summary"]["focus_minutes"], 40)
        self.assertEqual(data["today_summary"]["quiz_attempts"], 1)
        self.assertEqual(data["today_summary"]["flashcards_reviewed"], 1)
        self.assertEqual(data["today_summary"]["total_activities"], 4)

        self.assertEqual(data["task_completion"]["total"], 3)
        self.assertEqual(data["task_completion"]["completed"], 1)
        self.assertEqual(data["task_completion"]["pending"], 2)
        self.assertEqual(data["task_completion"]["percentage"], 33)
        self.assertEqual(data["task_completion"]["by_priority"]["high"], {"total": 2, "completed": 1})
        self.assertEqual(data["task_completion"]["by_priority"]["low"], {"total": 1, "completed": 0})

        self.assertEqual(len(data["quiz_performance_series"]), 1)
        self.assertEqual(data["quiz_performance_series"][0]["percentage"], 50.0)

        # Past exam excluded; sorted soonest first
        self.assertEqual([e["subjects"] for e in data["upcoming_exams"]], ["Soon Exam", "Later Exam"])
        self.assertEqual(data["upcoming_exams"][0]["days_remaining"], 3)
        self.assertEqual(data["upcoming_exams"][1]["days_remaining"], 20)

        # Last day in 28-day heatmap corresponds to today with level 2 (4 activities)
        self.assertEqual(data["streak_calendar"][-1]["activities"], 4)
        self.assertEqual(data["streak_calendar"][-1]["level"], 2)

        # Dashboard also exposes upcoming_exams & today_summary
        dash = self.client.get("/api/dashboard").get_json()
        self.assertEqual(len(dash["upcoming_exams"]), 2)
        self.assertEqual(dash["today_summary"]["focus_minutes"], 40)

    def test_03_semantic_html_sidebar_nav_and_accessibility_contract(self):
        html = self.client.get("/").get_data(as_text=True)

        # Semantic landmarks
        for tag in ("<aside", "<nav", "<header", "<main", "<footer", "skip-link"):
            self.assertIn(tag, html, f"Missing landmark/pattern: {tag}")

        # All 8 requested sidebar nav items
        for nav_label in (
            "Dashboard",
            "AI Study Planner",
            "Personal AI Tutor",
            "Quiz Generator",
            "Flashcards",
            "Study History",
            "Analytics",
            "Settings",
        ):
            self.assertIn(f"<span>{nav_label}</span>", html, f"Missing sidebar link: {nav_label}")

        # Key Phase 5 IDs
        for el_id in (
            "appSidebar",
            "sidebarToggle",
            "sidebarBackdrop",
            "topbarSectionTitle",
            "topbarDate",
            "welcomeGreeting",
            "welcomeSubtitle",
            "todayTasksCompleted",
            "todayFocusMinutes",
            "todayQuizAttempts",
            "todayFlashcardsReviewed",
            "upcomingExamsList",
            "weeklyActivityChart",
            "focusTimeChart",
            "quizPerformanceChart",
            "taskCompletionChart",
            "streakCalendarGrid",
            "flashcardProgressBar",
            "settingsLightBtn",
            "settingsDarkBtn",
            "settingsMotionStatus",
            "settingsDbSummary",
        ):
            self.assertIn(f'id="{el_id}"', html, f"Missing Phase 5 element id={el_id}")

        # Every input/textarea/select has an associated <label for="...">
        control_ids = re.findall(r'<(?:input|textarea|select)\b[^>]*\bid="([^"]+)"', html)
        for cid in control_ids:
            self.assertIn(f'for="{cid}"', html, f"Missing <label for='{cid}'>")


if __name__ == "__main__":
    unittest.main(verbosity=2)
