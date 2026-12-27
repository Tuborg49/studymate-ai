"""SQLite database helpers and schema management for StudyMate AI."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "studymate.db")
IST = timezone(timedelta(hours=5, minutes=30))
IST_LABEL = "Asia/Kolkata (IST, UTC+05:30)"
MIN_ATTEMPTS_FOR_TOPIC_CLASSIFICATION = 2
VALID_AI_FEATURES = ("tutor", "planner", "quiz", "summary", "flashcards")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
    subject TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high')),
    due_date TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    feature TEXT NOT NULL CHECK (feature IN ('tutor', 'planner', 'quiz', 'summary', 'flashcards')),
    prompt TEXT NOT NULL,
    response TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subjects TEXT NOT NULL,
    exam_date TEXT,
    daily_hours INTEGER NOT NULL CHECK (daily_hours BETWEEN 1 AND 16),
    difficult_subject TEXT NOT NULL DEFAULT '',
    strategy TEXT NOT NULL DEFAULT '',
    timetable_json TEXT,
    generated_plan TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS focus_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 1 AND 240),
    session_type TEXT NOT NULL CHECK (session_type IN ('focus', 'break')),
    completed INTEGER NOT NULL DEFAULT 1 CHECK (completed IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quizzes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    questions_json TEXT NOT NULL,
    score INTEGER CHECK (score IS NULL OR score >= 0),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quiz_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL,
    topic TEXT NOT NULL,
    score INTEGER NOT NULL CHECK (score >= 0),
    total_questions INTEGER NOT NULL CHECK (total_questions >= 1),
    percentage REAL NOT NULL CHECK (percentage >= 0 AND percentage <= 100),
    answers_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS topic_progress (
    topic_key TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    attempts_count INTEGER NOT NULL DEFAULT 0,
    best_percentage REAL NOT NULL DEFAULT 0,
    latest_percentage REAL NOT NULL DEFAULT 0,
    average_percentage REAL NOT NULL DEFAULT 0,
    improvement_delta REAL,
    status TEXT NOT NULL CHECK (status IN ('insufficient_data', 'weak', 'developing', 'strong')),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS flashcard_decks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'ai' CHECK (source IN ('ai', 'manual')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS flashcards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deck_id INTEGER NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'unseen' CHECK (status IN ('unseen', 'known', 'practice')),
    review_count INTEGER NOT NULL DEFAULT 0 CHECK (review_count >= 0),
    last_reviewed_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (deck_id) REFERENCES flashcard_decks(id) ON DELETE CASCADE
);
"""


def utc_now_iso():
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today_ist_date():
    """Return today's date object in Indian Standard Time (UTC+05:30)."""
    return datetime.now(IST).date()


def today_ist_str():
    """Return today's YYYY-MM-DD date string in Indian Standard Time."""
    return today_ist_date().strftime("%Y-%m-%d")


def ist_date_from_iso(iso_string):
    """Convert an ISO-8601 UTC timestamp string to an IST YYYY-MM-DD date string."""
    if not iso_string or not isinstance(iso_string, str):
        return None
    raw = iso_string.strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(IST).strftime("%Y-%m-%d")
    except ValueError:
        return None


def normalize_topic_key(topic):
    return " ".join(str(topic or "").strip().lower().split())


@contextmanager
def get_connection(db_path=DEFAULT_DB_PATH):
    """Open a SQLite connection with WAL mode and Row factory, closing cleanly."""
    parent = os.path.dirname(os.path.abspath(db_path))
    if parent:
        os.makedirs(parent, exist_ok=True)

    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_column(conn, table_name, column_name, column_def):
    existing = {
        row["name"] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    if column_name not in existing:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_def}")


def _migrate_ai_history_check_if_needed(conn):
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='ai_history'"
    ).fetchone()
    if not row or not row["sql"]:
        return
    if "'flashcards'" in row["sql"]:
        return

    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute(
            """
            CREATE TABLE ai_history_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feature TEXT NOT NULL CHECK (feature IN ('tutor', 'planner', 'quiz', 'summary', 'flashcards')),
                prompt TEXT NOT NULL,
                response TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO ai_history_new (id, feature, prompt, response, created_at) "
            "SELECT id, feature, prompt, response, created_at FROM ai_history"
        )
        conn.execute("DROP TABLE ai_history")
        conn.execute("ALTER TABLE ai_history_new RENAME TO ai_history")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def init_db(db_path=DEFAULT_DB_PATH):
    """Create all StudyMate AI tables and run non-destructive Phase 4 migrations."""
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        _ensure_column(conn, "tasks", "completed_at", "TEXT")
        _ensure_column(conn, "study_plans", "difficult_subject", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "study_plans", "strategy", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "study_plans", "timetable_json", "TEXT")
        _migrate_ai_history_check_if_needed(conn)


def serialize_task(row):
    keys = row.keys()
    return {
        "id": row["id"],
        "title": row["title"],
        "completed": bool(row["completed"]),
        "subject": row["subject"],
        "priority": row["priority"],
        "due_date": row["due_date"],
        "completed_at": row["completed_at"] if "completed_at" in keys else None,
        "created_at": row["created_at"],
    }


def serialize_history(row):
    return {
        "id": row["id"],
        "feature": row["feature"],
        "prompt": row["prompt"],
        "response": row["response"],
        "created_at": row["created_at"],
    }


def serialize_study_plan(row):
    keys = row.keys()
    raw_timetable = row["timetable_json"] if "timetable_json" in keys else None
    timetable = None
    if raw_timetable:
        try:
            parsed = json.loads(raw_timetable)
            if isinstance(parsed, list):
                timetable = parsed
        except (TypeError, ValueError):
            timetable = None

    return {
        "id": row["id"],
        "subjects": row["subjects"],
        "exam_date": row["exam_date"],
        "daily_hours": row["daily_hours"],
        "difficult_subject": row["difficult_subject"] if "difficult_subject" in keys else "",
        "strategy": row["strategy"] if "strategy" in keys else "",
        "timetable": timetable,
        "generated_plan": row["generated_plan"],
        "created_at": row["created_at"],
    }


def serialize_focus_session(row):
    return {
        "id": row["id"],
        "duration_minutes": row["duration_minutes"],
        "session_type": row["session_type"],
        "completed": bool(row["completed"]),
        "created_at": row["created_at"],
    }


def serialize_quiz(row):
    raw_json = row["questions_json"]
    try:
        parsed = json.loads(raw_json)
    except (TypeError, ValueError):
        parsed = None

    return {
        "id": row["id"],
        "topic": row["topic"],
        "questions_json": raw_json,
        "questions": parsed,
        "score": row["score"],
        "created_at": row["created_at"],
    }


def serialize_quiz_attempt(row):
    raw_answers = row["answers_json"]
    try:
        answers = json.loads(raw_answers)
    except (TypeError, ValueError):
        answers = []

    return {
        "id": row["id"],
        "quiz_id": row["quiz_id"],
        "topic": row["topic"],
        "score": int(row["score"]),
        "total_questions": int(row["total_questions"]),
        "percentage": round(float(row["percentage"]), 1),
        "answers": answers,
        "created_at": row["created_at"],
    }


def serialize_flashcard(row):
    return {
        "id": row["id"],
        "deck_id": row["deck_id"],
        "question": row["question"],
        "answer": row["answer"],
        "status": row["status"],
        "review_count": int(row["review_count"]),
        "last_reviewed_at": row["last_reviewed_at"],
        "created_at": row["created_at"],
    }


def serialize_flashcard_deck(row):
    keys = row.keys()
    total = int(row["total_cards"]) if "total_cards" in keys else 0
    known = int(row["known_count"]) if "known_count" in keys else 0
    practice = int(row["practice_count"]) if "practice_count" in keys else 0
    unseen = int(row["unseen_count"]) if "unseen_count" in keys else max(0, total - known - practice)
    mastery = round((known / total) * 100) if total > 0 else 0
    return {
        "id": row["id"],
        "topic": row["topic"],
        "subject": row["subject"],
        "source": row["source"],
        "total_cards": total,
        "known_count": known,
        "practice_count": practice,
        "unseen_count": unseen,
        "mastery_percent": mastery,
        "created_at": row["created_at"],
    }


# ---------------------------------------------------------------------------
# Tasks CRUD
# ---------------------------------------------------------------------------

def list_tasks(db_path=DEFAULT_DB_PATH):
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, title, completed, subject, priority, due_date, completed_at, created_at "
            "FROM tasks ORDER BY id ASC"
        ).fetchall()
    return [serialize_task(row) for row in rows]


def find_duplicate_active_task(db_path, title, exclude_id=None):
    with get_connection(db_path) as conn:
        if exclude_id is None:
            row = conn.execute(
                "SELECT id FROM tasks "
                "WHERE LOWER(TRIM(title)) = LOWER(TRIM(?)) AND completed = 0 "
                "LIMIT 1",
                (title,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id FROM tasks "
                "WHERE LOWER(TRIM(title)) = LOWER(TRIM(?)) AND completed = 0 "
                "AND id != ? LIMIT 1",
                (title, exclude_id),
            ).fetchone()
    return row is not None


def create_task(db_path, title, subject="", priority="medium", due_date=None):
    created_at = utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO tasks (title, completed, subject, priority, due_date, completed_at, created_at) "
            "VALUES (?, 0, ?, ?, ?, NULL, ?)",
            (title, subject, priority, due_date, created_at),
        )
        row = conn.execute(
            "SELECT id, title, completed, subject, priority, due_date, completed_at, created_at "
            "FROM tasks WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return serialize_task(row)


def get_task(db_path, task_id):
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, title, completed, subject, priority, due_date, completed_at, created_at "
            "FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    return serialize_task(row) if row else None


def update_task(db_path, task_id, updates):
    allowed_fields = ("title", "completed", "subject", "priority", "due_date")
    assignments = []
    params = []

    for field in allowed_fields:
        if field in updates:
            value = updates[field]
            if field == "completed":
                completed_flag = 1 if value else 0
                assignments.append("completed = ?")
                params.append(completed_flag)
                assignments.append("completed_at = ?")
                params.append(utc_now_iso() if completed_flag == 1 else None)
                continue
            assignments.append(f"{field} = ?")
            params.append(value)

    if not assignments:
        return get_task(db_path, task_id)

    params.append(task_id)
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            f"UPDATE tasks SET {', '.join(assignments)} WHERE id = ?",
            params,
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT id, title, completed, subject, priority, due_date, completed_at, created_at "
            "FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    return serialize_task(row)


def delete_task(db_path, task_id):
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# AI History
# ---------------------------------------------------------------------------

def save_ai_history(db_path, feature, prompt, response):
    created_at = utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO ai_history (feature, prompt, response, created_at) "
            "VALUES (?, ?, ?, ?)",
            (feature, prompt, response, created_at),
        )
        row = conn.execute(
            "SELECT id, feature, prompt, response, created_at "
            "FROM ai_history WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return serialize_history(row)


def list_ai_history(db_path=DEFAULT_DB_PATH, feature=None, limit=50):
    with get_connection(db_path) as conn:
        if feature:
            rows = conn.execute(
                "SELECT id, feature, prompt, response, created_at "
                "FROM ai_history WHERE feature = ? "
                "ORDER BY id DESC LIMIT ?",
                (feature, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, feature, prompt, response, created_at "
                "FROM ai_history ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [serialize_history(row) for row in rows]


def get_ai_history(db_path, history_id):
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, feature, prompt, response, created_at "
            "FROM ai_history WHERE id = ?",
            (history_id,),
        ).fetchone()
    return serialize_history(row) if row else None


def delete_ai_history(db_path, history_id):
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM ai_history WHERE id = ?", (history_id,))
        return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Study Plans
# ---------------------------------------------------------------------------

def save_study_plan(
    db_path,
    subjects,
    exam_date,
    daily_hours,
    generated_plan,
    difficult_subject="",
    strategy="",
    timetable=None,
):
    created_at = utc_now_iso()
    timetable_json = json.dumps(timetable) if isinstance(timetable, list) else None
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO study_plans "
            "(subjects, exam_date, daily_hours, difficult_subject, strategy, timetable_json, generated_plan, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                subjects,
                exam_date,
                daily_hours,
                difficult_subject or "",
                strategy or "",
                timetable_json,
                generated_plan,
                created_at,
            ),
        )
        row = conn.execute(
            "SELECT id, subjects, exam_date, daily_hours, difficult_subject, strategy, timetable_json, generated_plan, created_at "
            "FROM study_plans WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return serialize_study_plan(row)


def list_study_plans(db_path=DEFAULT_DB_PATH, limit=50):
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, subjects, exam_date, daily_hours, difficult_subject, strategy, timetable_json, generated_plan, created_at "
            "FROM study_plans ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [serialize_study_plan(row) for row in rows]


def get_study_plan(db_path, plan_id):
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, subjects, exam_date, daily_hours, difficult_subject, strategy, timetable_json, generated_plan, created_at "
            "FROM study_plans WHERE id = ?",
            (plan_id,),
        ).fetchone()
    return serialize_study_plan(row) if row else None


def delete_study_plan(db_path, plan_id):
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM study_plans WHERE id = ?", (plan_id,))
        return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Quizzes
# ---------------------------------------------------------------------------

def save_quiz(db_path, topic, questions_json, score=None):
    created_at = utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO quizzes (topic, questions_json, score, created_at) "
            "VALUES (?, ?, ?, ?)",
            (topic, questions_json, score, created_at),
        )
        row = conn.execute(
            "SELECT id, topic, questions_json, score, created_at "
            "FROM quizzes WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return serialize_quiz(row)


def list_quizzes(db_path=DEFAULT_DB_PATH, limit=50):
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, topic, questions_json, score, created_at "
            "FROM quizzes ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [serialize_quiz(row) for row in rows]


def get_quiz(db_path, quiz_id):
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, topic, questions_json, score, created_at "
            "FROM quizzes WHERE id = ?",
            (quiz_id,),
        ).fetchone()
    return serialize_quiz(row) if row else None


def update_quiz_score(db_path, quiz_id, score):
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE quizzes SET score = ? WHERE id = ?",
            (score, quiz_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT id, topic, questions_json, score, created_at "
            "FROM quizzes WHERE id = ?",
            (quiz_id,),
        ).fetchone()
    return serialize_quiz(row)


def delete_quiz(db_path, quiz_id):
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM quizzes WHERE id = ?", (quiz_id,))
        deleted = cursor.rowcount > 0
        if deleted:
            _recompute_all_topic_progress(conn)
        return deleted


# ---------------------------------------------------------------------------
# Quiz Attempts & Weak Topic Detector
# ---------------------------------------------------------------------------

def _classify_topic_status(attempts_count, average_percentage):
    if attempts_count < MIN_ATTEMPTS_FOR_TOPIC_CLASSIFICATION:
        return "insufficient_data"
    if average_percentage < 60.0:
        return "weak"
    if average_percentage < 80.0:
        return "developing"
    return "strong"


def _recompute_all_topic_progress(conn):
    """Synchronize topic_progress strictly from saved quiz_attempts."""
    rows = conn.execute(
        "SELECT id, quiz_id, topic, score, total_questions, percentage, created_at "
        "FROM quiz_attempts ORDER BY id ASC"
    ).fetchall()

    grouped = {}
    for row in rows:
        key = normalize_topic_key(row["topic"])
        if not key:
            continue
        bucket = grouped.setdefault(key, {"topic": row["topic"].strip(), "attempts": []})
        bucket["topic"] = row["topic"].strip()
        bucket["attempts"].append(row)

    now = utc_now_iso()
    conn.execute("DELETE FROM topic_progress")

    for key, info in grouped.items():
        attempts = info["attempts"]
        count = len(attempts)
        percentages = [float(a["percentage"]) for a in attempts]
        best_pct = round(max(percentages), 1)
        latest_pct = round(percentages[-1], 1)
        avg_pct = round(sum(percentages) / count, 1)
        improvement = round(percentages[-1] - percentages[0], 1) if count >= 2 else None
        status = _classify_topic_status(count, avg_pct)

        conn.execute(
            "INSERT INTO topic_progress "
            "(topic_key, topic, attempts_count, best_percentage, latest_percentage, "
            "average_percentage, improvement_delta, status, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (key, info["topic"], count, best_pct, latest_pct, avg_pct, improvement, status, now),
        )


def save_quiz_attempt(db_path, quiz_id, topic, score, total_questions, answers):
    created_at = utc_now_iso()
    percentage = round((score / total_questions) * 100.0, 1) if total_questions > 0 else 0.0
    answers_json = json.dumps(answers)

    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO quiz_attempts "
            "(quiz_id, topic, score, total_questions, percentage, answers_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (quiz_id, topic, score, total_questions, percentage, answers_json, created_at),
        )
        conn.execute("UPDATE quizzes SET score = ? WHERE id = ?", (score, quiz_id))
        _recompute_all_topic_progress(conn)

        row = conn.execute(
            "SELECT id, quiz_id, topic, score, total_questions, percentage, answers_json, created_at "
            "FROM quiz_attempts WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return serialize_quiz_attempt(row)


def list_quiz_attempts(db_path=DEFAULT_DB_PATH, quiz_id=None, limit=50):
    with get_connection(db_path) as conn:
        if quiz_id is not None:
            rows = conn.execute(
                "SELECT id, quiz_id, topic, score, total_questions, percentage, answers_json, created_at "
                "FROM quiz_attempts WHERE quiz_id = ? ORDER BY id DESC LIMIT ?",
                (quiz_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, quiz_id, topic, score, total_questions, percentage, answers_json, created_at "
                "FROM quiz_attempts ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [serialize_quiz_attempt(row) for row in rows]


def _query_weak_topics_analysis(conn):
    _recompute_all_topic_progress(conn)

    progress_rows = conn.execute(
        "SELECT topic_key, topic, attempts_count, best_percentage, latest_percentage, "
        "average_percentage, improvement_delta, status, updated_at "
        "FROM topic_progress ORDER BY average_percentage ASC, topic ASC"
    ).fetchall()

    attempt_rows = conn.execute(
        "SELECT id, quiz_id, topic, score, total_questions, percentage, created_at "
        "FROM quiz_attempts ORDER BY id ASC"
    ).fetchall()

    history_by_key = {}
    for row in attempt_rows:
        key = normalize_topic_key(row["topic"])
        history_by_key.setdefault(key, []).append(
            {
                "attempt_id": row["id"],
                "quiz_id": row["quiz_id"],
                "score": int(row["score"]),
                "total_questions": int(row["total_questions"]),
                "percentage": round(float(row["percentage"]), 1),
                "created_at": row["created_at"],
            }
        )

    all_topics = []
    weak_topics = []
    developing_topics = []
    strong_topics = []
    insufficient_data_topics = []

    for row in progress_rows:
        entry = {
            "topic": row["topic"],
            "attempts_count": int(row["attempts_count"]),
            "best_percentage": round(float(row["best_percentage"]), 1),
            "latest_percentage": round(float(row["latest_percentage"]), 1),
            "average_percentage": round(float(row["average_percentage"]), 1),
            "improvement_delta": (
                round(float(row["improvement_delta"]), 1)
                if row["improvement_delta"] is not None
                else None
            ),
            "status": row["status"],
            "updated_at": row["updated_at"],
            "history": history_by_key.get(row["topic_key"], []),
        }
        all_topics.append(entry)
        if entry["status"] == "weak":
            weak_topics.append(entry)
        elif entry["status"] == "developing":
            developing_topics.append(entry)
        elif entry["status"] == "strong":
            strong_topics.append(entry)
        else:
            insufficient_data_topics.append(entry)

    recommendations = []
    if weak_topics:
        for item in weak_topics[:3]:
            recommendations.append(
                f"Revise {item['topic']} (average {item['average_percentage']}% across {item['attempts_count']} attempts)."
            )
    if developing_topics:
        for item in developing_topics[:2]:
            recommendations.append(
                f"Keep practicing {item['topic']} to push it from {item['average_percentage']}% above 80%."
            )
    if insufficient_data_topics and not weak_topics:
        names = ", ".join(item["topic"] for item in insufficient_data_topics[:3])
        recommendations.append(
            f"Take at least {MIN_ATTEMPTS_FOR_TOPIC_CLASSIFICATION} quiz attempts on {names} before classifying strengths or weaknesses."
        )
    if not all_topics:
        recommendations.append(
            f"Complete interactive quizzes (at least {MIN_ATTEMPTS_FOR_TOPIC_CLASSIFICATION} attempts per topic) to unlock weak topic insights."
        )

    return {
        "min_attempts_required": MIN_ATTEMPTS_FOR_TOPIC_CLASSIFICATION,
        "weak_topics": weak_topics,
        "developing_topics": developing_topics,
        "strong_topics": strong_topics,
        "insufficient_data_topics": insufficient_data_topics,
        "recommendations": recommendations,
        "all_topics": all_topics,
    }


def get_weak_topics_analysis(db_path=DEFAULT_DB_PATH):
    with get_connection(db_path) as conn:
        return _query_weak_topics_analysis(conn)


def _query_quiz_performance(conn):
    row = conn.execute(
        "SELECT COUNT(*) AS total_attempts, "
        "COALESCE(AVG(percentage), 0) AS avg_pct, "
        "COALESCE(MAX(percentage), 0) AS best_pct "
        "FROM quiz_attempts"
    ).fetchone()
    latest_row = conn.execute(
        "SELECT percentage FROM quiz_attempts ORDER BY id DESC LIMIT 1"
    ).fetchone()
    scored_quizzes = conn.execute(
        "SELECT COUNT(*) AS c FROM quizzes WHERE score IS NOT NULL"
    ).fetchone()["c"]
    total_attempts = int(row["total_attempts"])

    return {
        "total_attempts": total_attempts,
        "scored_quizzes": int(scored_quizzes),
        "average_percentage": round(float(row["avg_pct"]), 1) if total_attempts > 0 else None,
        "best_percentage": round(float(row["best_pct"]), 1) if total_attempts > 0 else None,
        "latest_percentage": round(float(latest_row["percentage"]), 1) if latest_row else None,
    }


# ---------------------------------------------------------------------------
# Flashcards
# ---------------------------------------------------------------------------

def create_flashcard_deck(db_path, topic, cards, subject="", source="ai"):
    created_at = utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO flashcard_decks (topic, subject, source, created_at) "
            "VALUES (?, ?, ?, ?)",
            (topic, subject or "", source, created_at),
        )
        deck_id = cursor.lastrowid
        for card in cards:
            conn.execute(
                "INSERT INTO flashcards (deck_id, question, answer, status, review_count, last_reviewed_at, created_at) "
                "VALUES (?, ?, ?, 'unseen', 0, NULL, ?)",
                (deck_id, card["question"], card["answer"], created_at),
            )

        deck_row = conn.execute(
            "SELECT d.id, d.topic, d.subject, d.source, d.created_at, "
            "COUNT(f.id) AS total_cards, "
            "COALESCE(SUM(CASE WHEN f.status = 'known' THEN 1 ELSE 0 END), 0) AS known_count, "
            "COALESCE(SUM(CASE WHEN f.status = 'practice' THEN 1 ELSE 0 END), 0) AS practice_count, "
            "COALESCE(SUM(CASE WHEN f.status = 'unseen' THEN 1 ELSE 0 END), 0) AS unseen_count "
            "FROM flashcard_decks d "
            "LEFT JOIN flashcards f ON f.deck_id = d.id "
            "WHERE d.id = ? GROUP BY d.id",
            (deck_id,),
        ).fetchone()
        card_rows = conn.execute(
            "SELECT id, deck_id, question, answer, status, review_count, last_reviewed_at, created_at "
            "FROM flashcards WHERE deck_id = ? ORDER BY id ASC",
            (deck_id,),
        ).fetchall()

    return serialize_flashcard_deck(deck_row), [serialize_flashcard(r) for r in card_rows]


def list_flashcard_decks(db_path=DEFAULT_DB_PATH, limit=50):
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT d.id, d.topic, d.subject, d.source, d.created_at, "
            "COUNT(f.id) AS total_cards, "
            "COALESCE(SUM(CASE WHEN f.status = 'known' THEN 1 ELSE 0 END), 0) AS known_count, "
            "COALESCE(SUM(CASE WHEN f.status = 'practice' THEN 1 ELSE 0 END), 0) AS practice_count, "
            "COALESCE(SUM(CASE WHEN f.status = 'unseen' THEN 1 ELSE 0 END), 0) AS unseen_count "
            "FROM flashcard_decks d "
            "LEFT JOIN flashcards f ON f.deck_id = d.id "
            "GROUP BY d.id ORDER BY d.id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [serialize_flashcard_deck(row) for row in rows]


def get_flashcard_deck(db_path, deck_id):
    with get_connection(db_path) as conn:
        deck_row = conn.execute(
            "SELECT d.id, d.topic, d.subject, d.source, d.created_at, "
            "COUNT(f.id) AS total_cards, "
            "COALESCE(SUM(CASE WHEN f.status = 'known' THEN 1 ELSE 0 END), 0) AS known_count, "
            "COALESCE(SUM(CASE WHEN f.status = 'practice' THEN 1 ELSE 0 END), 0) AS practice_count, "
            "COALESCE(SUM(CASE WHEN f.status = 'unseen' THEN 1 ELSE 0 END), 0) AS unseen_count "
            "FROM flashcard_decks d "
            "LEFT JOIN flashcards f ON f.deck_id = d.id "
            "WHERE d.id = ? GROUP BY d.id",
            (deck_id,),
        ).fetchone()
        if not deck_row:
            return None, None
        card_rows = conn.execute(
            "SELECT id, deck_id, question, answer, status, review_count, last_reviewed_at, created_at "
            "FROM flashcards WHERE deck_id = ? ORDER BY id ASC",
            (deck_id,),
        ).fetchall()
    return serialize_flashcard_deck(deck_row), [serialize_flashcard(r) for r in card_rows]


def update_flashcard_status(db_path, card_id, status):
    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id, review_count FROM flashcards WHERE id = ?",
            (card_id,),
        ).fetchone()
        if not existing:
            return None

        if status in ("known", "practice"):
            now = utc_now_iso()
            conn.execute(
                "UPDATE flashcards SET status = ?, review_count = review_count + 1, last_reviewed_at = ? "
                "WHERE id = ?",
                (status, now, card_id),
            )
        else:
            conn.execute(
                "UPDATE flashcards SET status = 'unseen', last_reviewed_at = NULL WHERE id = ?",
                (card_id,),
            )

        row = conn.execute(
            "SELECT id, deck_id, question, answer, status, review_count, last_reviewed_at, created_at "
            "FROM flashcards WHERE id = ?",
            (card_id,),
        ).fetchone()
    return serialize_flashcard(row)


def delete_flashcard_deck(db_path, deck_id):
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM flashcard_decks WHERE id = ?", (deck_id,))
        return cursor.rowcount > 0


def _query_flashcard_progress(conn):
    decks_count = conn.execute("SELECT COUNT(*) AS c FROM flashcard_decks").fetchone()["c"]
    row = conn.execute(
        "SELECT COUNT(*) AS total, "
        "COALESCE(SUM(CASE WHEN status = 'known' THEN 1 ELSE 0 END), 0) AS known, "
        "COALESCE(SUM(CASE WHEN status = 'practice' THEN 1 ELSE 0 END), 0) AS practice, "
        "COALESCE(SUM(CASE WHEN status = 'unseen' THEN 1 ELSE 0 END), 0) AS unseen "
        "FROM flashcards"
    ).fetchone()
    total = int(row["total"])
    known = int(row["known"])
    return {
        "total_decks": int(decks_count),
        "total_cards": total,
        "known_cards": known,
        "practice_cards": int(row["practice"]),
        "unseen_cards": int(row["unseen"]),
        "mastery_percent": round((known / total) * 100) if total > 0 else 0,
    }


# ---------------------------------------------------------------------------
# Focus Sessions
# ---------------------------------------------------------------------------

def save_focus_session(db_path, duration_minutes, session_type, completed=True):
    created_at = utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO focus_sessions (duration_minutes, session_type, completed, created_at) "
            "VALUES (?, ?, ?, ?)",
            (duration_minutes, session_type, 1 if completed else 0, created_at),
        )
        row = conn.execute(
            "SELECT id, duration_minutes, session_type, completed, created_at "
            "FROM focus_sessions WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return serialize_focus_session(row)


def list_focus_sessions(db_path=DEFAULT_DB_PATH, limit=50):
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, duration_minutes, session_type, completed, created_at "
            "FROM focus_sessions ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [serialize_focus_session(row) for row in rows]


def _query_focus_summary(conn, days=7):
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    totals = conn.execute(
        "SELECT COUNT(*) AS count, COALESCE(SUM(duration_minutes), 0) AS minutes "
        "FROM focus_sessions WHERE session_type = 'focus' AND completed = 1"
    ).fetchone()

    today_row = conn.execute(
        "SELECT COUNT(*) AS count, COALESCE(SUM(duration_minutes), 0) AS minutes "
        "FROM focus_sessions "
        "WHERE session_type = 'focus' AND completed = 1 "
        "AND substr(created_at, 1, 10) = ?",
        (today_utc,),
    ).fetchone()

    daily_rows = conn.execute(
        "SELECT substr(created_at, 1, 10) AS day, "
        "COUNT(*) AS sessions, COALESCE(SUM(duration_minutes), 0) AS minutes "
        "FROM focus_sessions "
        "WHERE session_type = 'focus' AND completed = 1 "
        "GROUP BY day "
        "ORDER BY day DESC "
        "LIMIT ?",
        (days,),
    ).fetchall()

    daily_activity = [
        {
            "date": row["day"],
            "sessions": int(row["sessions"]),
            "minutes": int(row["minutes"]),
        }
        for row in daily_rows
    ]

    return {
        "total_sessions": int(totals["count"]),
        "total_minutes": int(totals["minutes"]),
        "today_date": today_utc,
        "today_sessions": int(today_row["count"]),
        "today_minutes": int(today_row["minutes"]),
        "daily_activity": daily_activity,
    }


def get_focus_summary(db_path=DEFAULT_DB_PATH, days=7):
    with get_connection(db_path) as conn:
        return _query_focus_summary(conn, days=days)


# ---------------------------------------------------------------------------
# Study Streak Tracker (Indian Standard Time, UTC+05:30)
# ---------------------------------------------------------------------------

def _query_study_streak(conn, recent_days_count=7):
    counts_by_ist_date = {}

    def record_ts(ts):
        ist_day = ist_date_from_iso(ts)
        if ist_day:
            counts_by_ist_date[ist_day] = counts_by_ist_date.get(ist_day, 0) + 1

    for row in conn.execute(
        "SELECT created_at FROM focus_sessions WHERE session_type = 'focus' AND completed = 1"
    ).fetchall():
        record_ts(row["created_at"])

    for row in conn.execute(
        "SELECT COALESCE(completed_at, created_at) AS ts FROM tasks WHERE completed = 1"
    ).fetchall():
        record_ts(row["ts"])

    for row in conn.execute("SELECT created_at FROM quiz_attempts").fetchall():
        record_ts(row["created_at"])

    # Include legacy scored quizzes only when no quiz_attempts row exists for them.
    for row in conn.execute(
        "SELECT q.created_at FROM quizzes q "
        "WHERE q.score IS NOT NULL AND NOT EXISTS ("
        "SELECT 1 FROM quiz_attempts qa WHERE qa.quiz_id = q.id)"
    ).fetchall():
        record_ts(row["created_at"])

    for row in conn.execute(
        "SELECT last_reviewed_at FROM flashcards "
        "WHERE status IN ('known', 'practice') AND last_reviewed_at IS NOT NULL"
    ).fetchall():
        record_ts(row["last_reviewed_at"])

    active_day_strs = sorted(counts_by_ist_date.keys())
    active_date_objs = [datetime.strptime(d, "%Y-%m-%d").date() for d in active_day_strs]
    active_set = set(active_date_objs)

    today = today_ist_date()
    today_str = today.strftime("%Y-%m-%d")
    yesterday = today - timedelta(days=1)

    current_streak = 0
    cursor_day = today if today in active_set else (yesterday if yesterday in active_set else None)
    while cursor_day is not None and cursor_day in active_set:
        current_streak += 1
        cursor_day -= timedelta(days=1)

    longest_streak = 0
    running = 0
    prev_day = None
    for day_obj in active_date_objs:
        if prev_day is not None and (day_obj - prev_day).days == 1:
            running += 1
        else:
            running = 1
        if running > longest_streak:
            longest_streak = running
        prev_day = day_obj

    recent_days = []
    for offset in range(recent_days_count - 1, -1, -1):
        d_str = (today - timedelta(days=offset)).strftime("%Y-%m-%d")
        activity_count = counts_by_ist_date.get(d_str, 0)
        recent_days.append(
            {
                "date": d_str,
                "active": activity_count > 0,
                "activities": activity_count,
            }
        )

    return {
        "timezone": IST_LABEL,
        "today_ist": today_str,
        "active_today": today in active_set,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "total_active_days": len(active_date_objs),
        "recent_days": recent_days,
    }


def get_study_streak(db_path=DEFAULT_DB_PATH, recent_days_count=7):
    with get_connection(db_path) as conn:
        return _query_study_streak(conn, recent_days_count=recent_days_count)


def _query_upcoming_exams(conn, limit=5):
    today_str = today_ist_str()
    today_obj = today_ist_date()
    rows = conn.execute(
        "SELECT id, subjects, exam_date, daily_hours, difficult_subject "
        "FROM study_plans "
        "WHERE exam_date IS NOT NULL AND exam_date != '' AND exam_date >= ? "
        "ORDER BY exam_date ASC LIMIT ?",
        (today_str, limit),
    ).fetchall()

    exams = []
    for row in rows:
        try:
            exam_obj = datetime.strptime(row["exam_date"], "%Y-%m-%d").date()
            days_remaining = max(0, (exam_obj - today_obj).days)
        except ValueError:
            days_remaining = None
        exams.append(
            {
                "id": row["id"],
                "subjects": row["subjects"],
                "exam_date": row["exam_date"],
                "days_remaining": days_remaining,
                "daily_hours": int(row["daily_hours"]),
                "difficult_subject": row["difficult_subject"] or "",
            }
        )
    return exams


def _query_analytics_data(conn):
    today = today_ist_date()
    today_str = today.strftime("%Y-%m-%d")

    focus_min_by_day = {}
    focus_cnt_by_day = {}
    tasks_by_day = {}
    quizzes_by_day = {}
    cards_by_day = {}

    def inc(mapping, day_key, amount=1):
        if day_key:
            mapping[day_key] = mapping.get(day_key, 0) + amount

    for row in conn.execute(
        "SELECT duration_minutes, created_at FROM focus_sessions "
        "WHERE session_type = 'focus' AND completed = 1"
    ).fetchall():
        day = ist_date_from_iso(row["created_at"])
        inc(focus_cnt_by_day, day, 1)
        inc(focus_min_by_day, day, int(row["duration_minutes"]))

    for row in conn.execute(
        "SELECT COALESCE(completed_at, created_at) AS ts FROM tasks WHERE completed = 1"
    ).fetchall():
        inc(tasks_by_day, ist_date_from_iso(row["ts"]), 1)

    for row in conn.execute("SELECT created_at FROM quiz_attempts").fetchall():
        inc(quizzes_by_day, ist_date_from_iso(row["created_at"]), 1)

    # Include legacy scored quizzes without quiz_attempts rows
    for row in conn.execute(
        "SELECT q.created_at FROM quizzes q "
        "WHERE q.score IS NOT NULL AND NOT EXISTS ("
        "SELECT 1 FROM quiz_attempts qa WHERE qa.quiz_id = q.id)"
    ).fetchall():
        inc(quizzes_by_day, ist_date_from_iso(row["created_at"]), 1)

    for row in conn.execute(
        "SELECT last_reviewed_at FROM flashcards "
        "WHERE status IN ('known', 'practice') AND last_reviewed_at IS NOT NULL"
    ).fetchall():
        inc(cards_by_day, ist_date_from_iso(row["last_reviewed_at"]), 1)

    def day_total(d_str):
        return (
            focus_cnt_by_day.get(d_str, 0)
            + tasks_by_day.get(d_str, 0)
            + quizzes_by_day.get(d_str, 0)
            + cards_by_day.get(d_str, 0)
        )

    weekly_study_activity = []
    for offset in range(6, -1, -1):
        d_obj = today - timedelta(days=offset)
        d_str = d_obj.strftime("%Y-%m-%d")
        weekly_study_activity.append(
            {
                "date": d_str,
                "label": d_obj.strftime("%a"),
                "focus_minutes": focus_min_by_day.get(d_str, 0),
                "focus_sessions": focus_cnt_by_day.get(d_str, 0),
                "tasks_completed": tasks_by_day.get(d_str, 0),
                "quiz_attempts": quizzes_by_day.get(d_str, 0),
                "flashcards_reviewed": cards_by_day.get(d_str, 0),
                "total_activities": day_total(d_str),
            }
        )

    streak_calendar = []
    for offset in range(27, -1, -1):
        d_obj = today - timedelta(days=offset)
        d_str = d_obj.strftime("%Y-%m-%d")
        total = day_total(d_str)
        level = 0 if total == 0 else (1 if total <= 2 else (2 if total <= 5 else 3))
        streak_calendar.append(
            {
                "date": d_str,
                "label": d_obj.strftime("%d %b"),
                "activities": total,
                "active": total > 0,
                "level": level,
            }
        )

    quiz_rows = conn.execute(
        "SELECT id, topic, score, total_questions, percentage, created_at "
        "FROM quiz_attempts ORDER BY id DESC LIMIT 10"
    ).fetchall()
    quiz_performance_series = [
        {
            "id": row["id"],
            "topic": row["topic"],
            "score": int(row["score"]),
            "total_questions": int(row["total_questions"]),
            "percentage": round(float(row["percentage"]), 1),
            "created_at": row["created_at"],
        }
        for row in reversed(quiz_rows)
    ]

    task_totals = conn.execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(completed), 0) AS completed FROM tasks"
    ).fetchone()
    total_tasks = int(task_totals["total"])
    completed_tasks = int(task_totals["completed"])
    pending_tasks = max(0, total_tasks - completed_tasks)

    by_priority = {
        "high": {"total": 0, "completed": 0},
        "medium": {"total": 0, "completed": 0},
        "low": {"total": 0, "completed": 0},
    }
    for row in conn.execute(
        "SELECT priority, COUNT(*) AS total, COALESCE(SUM(completed), 0) AS completed "
        "FROM tasks GROUP BY priority"
    ).fetchall():
        p = row["priority"]
        if p in by_priority:
            by_priority[p] = {"total": int(row["total"]), "completed": int(row["completed"])}

    today_summary = {
        "date_ist": today_str,
        "tasks_completed": tasks_by_day.get(today_str, 0),
        "focus_minutes": focus_min_by_day.get(today_str, 0),
        "focus_sessions": focus_cnt_by_day.get(today_str, 0),
        "quiz_attempts": quizzes_by_day.get(today_str, 0),
        "flashcards_reviewed": cards_by_day.get(today_str, 0),
        "total_activities": day_total(today_str),
    }

    return {
        "timezone": IST_LABEL,
        "today_ist": today_str,
        "today_summary": today_summary,
        "weekly_study_activity": weekly_study_activity,
        "focus_time_series": [
            {
                "date": item["date"],
                "label": item["label"],
                "minutes": item["focus_minutes"],
                "sessions": item["focus_sessions"],
            }
            for item in weekly_study_activity
        ],
        "quiz_performance_series": quiz_performance_series,
        "task_completion": {
            "total": total_tasks,
            "completed": completed_tasks,
            "pending": pending_tasks,
            "percentage": round((completed_tasks / total_tasks) * 100) if total_tasks > 0 else 0,
            "by_priority": by_priority,
        },
        "streak_calendar": streak_calendar,
        "upcoming_exams": _query_upcoming_exams(conn, limit=5),
    }


def get_analytics_data(db_path=DEFAULT_DB_PATH):
    with get_connection(db_path) as conn:
        return _query_analytics_data(conn)


# ---------------------------------------------------------------------------
# Dashboard Aggregates
# ---------------------------------------------------------------------------

def get_dashboard_stats(db_path=DEFAULT_DB_PATH, days=7):
    with get_connection(db_path) as conn:
        task_row = conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(completed), 0) AS completed FROM tasks"
        ).fetchone()
        focus_summary = _query_focus_summary(conn, days=days)
        streak = _query_study_streak(conn, recent_days_count=7)
        quiz_performance = _query_quiz_performance(conn)
        weak_analysis = _query_weak_topics_analysis(conn)
        flashcard_progress = _query_flashcard_progress(conn)
        analytics = _query_analytics_data(conn)
        plans_count = conn.execute("SELECT COUNT(*) AS c FROM study_plans").fetchone()["c"]
        quizzes_count = conn.execute("SELECT COUNT(*) AS c FROM quizzes").fetchone()["c"]
        history_count = conn.execute("SELECT COUNT(*) AS c FROM ai_history").fetchone()["c"]

    total_tasks = int(task_row["total"])
    completed_tasks = int(task_row["completed"])
    progress_percent = round((completed_tasks / total_tasks) * 100) if total_tasks > 0 else 0

    return {
        "total_tasks": total_tasks,
        "completed_tasks": completed_tasks,
        "progress_percent": progress_percent,
        "focus_sessions_completed": focus_summary["total_sessions"],
        "total_focus_minutes": focus_summary["total_minutes"],
        "today_focus_date": focus_summary["today_date"],
        "today_focus_sessions": focus_summary["today_sessions"],
        "today_focus_minutes": focus_summary["today_minutes"],
        "daily_focus_activity": focus_summary["daily_activity"],
        "saved_plans": int(plans_count),
        "saved_quizzes": int(quizzes_count),
        "ai_history_count": int(history_count),
        "streak": streak,
        "quiz_performance": quiz_performance,
        "weak_topics_summary": {
            "weak_count": len(weak_analysis["weak_topics"]),
            "developing_count": len(weak_analysis["developing_topics"]),
            "strong_count": len(weak_analysis["strong_topics"]),
            "insufficient_data_count": len(weak_analysis["insufficient_data_topics"]),
            "top_weak_topics": [
                {
                    "topic": item["topic"],
                    "average_percentage": item["average_percentage"],
                    "attempts_count": item["attempts_count"],
                }
                for item in weak_analysis["weak_topics"][:3]
            ],
        },
        "flashcard_progress": flashcard_progress,
        "upcoming_exams": analytics["upcoming_exams"],
        "today_summary": analytics["today_summary"],
    }
