from datetime import datetime
import json
import os
import re
import sqlite3

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from google import genai
from google.genai import errors as genai_errors

from database.db import (
    DEFAULT_DB_PATH,
    create_flashcard_deck,
    create_task,
    delete_ai_history,
    delete_flashcard_deck,
    delete_quiz,
    delete_study_plan,
    delete_task,
    find_duplicate_active_task,
    get_ai_history,
    get_analytics_data,
    get_dashboard_stats,
    get_flashcard_deck,
    get_focus_summary,
    get_quiz,
    get_study_plan,
    get_study_streak,
    get_task,
    get_weak_topics_analysis,
    init_db,
    list_ai_history,
    list_flashcard_decks,
    list_focus_sessions,
    list_quiz_attempts,
    list_quizzes,
    list_study_plans,
    list_tasks,
    save_ai_history,
    save_focus_session,
    save_quiz,
    save_quiz_attempt,
    save_study_plan,
    update_flashcard_status,
    update_quiz_score,
    update_task,
)

load_dotenv()

app = Flask(__name__)
app.config["DATABASE_PATH"] = os.getenv("DATABASE_PATH", DEFAULT_DB_PATH)

init_db(app.config["DATABASE_PATH"])

api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
client = genai.Client(api_key=api_key) if api_key else None
GEMINI_MODEL = "gemini-3.1-flash-lite"


def redact_secret(text):
    value = str(text)
    if api_key and api_key in value:
        value = value.replace(api_key, "[REDACTED]")
    return value


def extract_api_error_reason(exc):
    details = getattr(exc, "details", None)
    if isinstance(details, dict):
        err_obj = details.get("error")
        if isinstance(err_obj, dict):
            items = err_obj.get("details")
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("reason"):
                        return str(item["reason"])
    return None


def handle_gemini_error(exc, feature):
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        status = getattr(exc, "status", None)
        reason = extract_api_error_reason(exc)
        message = redact_secret(getattr(exc, "message", "") or exc)
        app.logger.error(
            "Gemini API error (feature=%s, model=%s, code=%s, status=%s, reason=%s): %s",
            feature,
            GEMINI_MODEL,
            code,
            status,
            reason or "none",
            message,
        )

        if code == 401 or status == "UNAUTHENTICATED":
            return jsonify({
                "error": (
                    "Gemini API rejected the API key (HTTP 401). "
                    "Verify GEMINI_API_KEY in .env is a valid Google AI Studio key "
                    "with Generative Language API access."
                )
            }), 502

        if code == 403 or status == "PERMISSION_DENIED":
            return jsonify({
                "error": (
                    "Gemini API denied access (HTTP 403). Check your API key "
                    "restrictions and ensure Generative Language API is enabled."
                )
            }), 502

        if code == 404 or status == "NOT_FOUND":
            return jsonify({
                "error": (
                    f"Configured Gemini model ({GEMINI_MODEL}) was not found or is "
                    "unavailable for this API key (HTTP 404)."
                )
            }), 502

        if code == 429 or status == "RESOURCE_EXHAUSTED":
            return jsonify({
                "error": (
                    "Gemini API quota or rate limit exceeded (HTTP 429). "
                    "Please wait and try again."
                )
            }), 429

        return jsonify({
            "error": (
                f"Gemini API request failed (HTTP {code or 'unknown'}). "
                "Please try again later."
            )
        }), 502

    if isinstance(exc, (ConnectionError, TimeoutError)):
        app.logger.error(
            "Gemini network error (feature=%s, model=%s, type=%s): %s",
            feature,
            GEMINI_MODEL,
            type(exc).__name__,
            redact_secret(exc),
        )
        return jsonify({
            "error": (
                "Could not reach the Gemini API due to a network error. "
                "Check your internet connection and try again."
            )
        }), 502

    app.logger.error(
        "Unexpected Gemini error (feature=%s, model=%s, type=%s): %s",
        feature,
        GEMINI_MODEL,
        type(exc).__name__,
        redact_secret(exc),
    )
    return jsonify({
        "error": (
            "Gemini could not complete the request. "
            "Check your API key, model availability, and API quota."
        )
    }), 502

MAX_PROMPT_LENGTH = 20_000
MAX_PLAN_LENGTH = 50_000
MAX_TITLE_LENGTH = 150
MAX_SUBJECT_LENGTH = 80
MAX_TOPIC_LENGTH = 200
MAX_CARD_TEXT_LENGTH = 1_500
VALID_PRIORITIES = ("low", "medium", "high")
VALID_SESSION_TYPES = ("focus", "break")
VALID_FLASHCARD_STATUSES = ("unseen", "known", "practice")

INSTRUCTIONS = {
    "tutor": (
        "You are a friendly college AI tutor. "
        "Explain concepts in simple English, give an example, "
        "and finish with one practice question."
    ),
    "planner": (
        "You are an AI exam preparation assistant. Create a realistic preparation "
        "strategy and subject-wise timetable based on the student's subjects, "
        "exam date, daily study hours, and most difficult subject. "
        "Respond with valid JSON only (no extra prose outside JSON) using this shape: "
        '{"strategy": "concise strategy string", '
        '"timetable": [{"day": "Day 1", "subject": "Subject", "focus": "Topics & breaks", '
        '"duration_hours": 2, "priority": "high"}], '
        '"tips": ["tip 1", "tip 2"], '
        '"markdown_summary": "readable markdown summary"}. '
        "Keep priority as low, medium, or high."
    ),
    "quiz": (
        "You are an educational quiz generator. Create five multiple-choice questions "
        "with exactly four options each, one correct answer index (0-3), and a brief "
        "simple explanation. Respond with valid JSON only (no extra prose outside JSON) "
        'using this shape: {"topic": "Topic name", "questions": ['
        '{"question": "Question text?", "options": ["Opt A", "Opt B", "Opt C", "Opt D"], '
        '"correct_index": 0, "explanation": "Short explanation."}]}.'
    ),
    "summary": (
        "You are a study-notes summarizer. Create a short summary, "
        "important definitions, key points, and revision questions. "
        "Use only information supported by the supplied notes."
    ),
    "flashcards": (
        "You are a study flashcard creator. Create clear, concise question-and-answer "
        "flashcards in simple English suitable for quick revision. "
        "Respond with valid JSON only (no extra prose outside JSON) using this shape: "
        '{"topic": "Topic name", "subject": "Subject name", "cards": ['
        '{"question": "Question text?", "answer": "Clear concise answer."}]}.'
    ),
}


def db_path():
    return app.config["DATABASE_PATH"]


def db_error_response():
    app.logger.exception("Database operation failed")
    return jsonify({"error": "A database error occurred. Please try again."}), 500


def parse_json_object():
    if not request.is_json:
        return None, (jsonify({"error": "Request body must be valid JSON."}), 400)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, (jsonify({"error": "Request body must be a valid JSON object."}), 400)
    return data, None


def is_strict_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate_date_str(value):
    if value is None or value == "":
        return None, None
    if not isinstance(value, str):
        return None, "Date must be a YYYY-MM-DD string."
    cleaned = value.strip()
    if not cleaned or cleaned.lower() == "not specified":
        return None, None
    try:
        datetime.strptime(cleaned, "%Y-%m-%d")
    except ValueError:
        return None, "Date must use YYYY-MM-DD format."
    return cleaned, None


def parse_limit_arg(default=50, max_limit=100):
    raw = request.args.get("limit")
    if raw is None or raw == "":
        return default, None
    try:
        limit = int(raw)
    except ValueError:
        return None, (jsonify({"error": "Query parameter 'limit' must be an integer."}), 400)
    if limit < 1 or limit > max_limit:
        return None, (
            jsonify({"error": f"Query parameter 'limit' must be between 1 and {max_limit}."}),
            400,
        )
    return limit, None


def extract_json_payload(text):
    """Parse JSON from raw AI output, optionally wrapped in markdown code fences."""
    if not isinstance(text, str):
        return None
    stripped = text.strip()
    if not stripped:
        return None

    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", stripped, flags=re.IGNORECASE)
    candidates = [stripped]
    if fenced:
        candidates.insert(0, fenced.group(1).strip())

    for candidate in candidates:
        try:
            return json.loads(candidate)
        except ValueError:
            continue

    first_brace = stripped.find("{")
    last_brace = stripped.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        try:
            return json.loads(stripped[first_brace:last_brace + 1])
        except ValueError:
            return None
    return None


def normalize_flashcards(parsed):
    """Validate flashcard items into a clean list of {question, answer} dicts."""
    raw_cards = None
    if isinstance(parsed, dict) and isinstance(parsed.get("cards"), list):
        raw_cards = parsed["cards"]
    elif isinstance(parsed, list):
        raw_cards = parsed

    if not raw_cards:
        return None

    cards = []
    for item in raw_cards:
        if not isinstance(item, dict):
            continue
        question = item.get("question")
        answer = item.get("answer")
        if not isinstance(question, str) or not isinstance(answer, str):
            continue
        q_clean = question.strip()[:MAX_CARD_TEXT_LENGTH]
        a_clean = answer.strip()[:MAX_CARD_TEXT_LENGTH]
        if q_clean and a_clean:
            cards.append({"question": q_clean, "answer": a_clean})

    return cards if cards else None


def normalize_quiz_questions(parsed):
    """Validate MCQ items into [{question, options[4], correct_index, explanation}]."""
    raw_questions = None
    if isinstance(parsed, dict) and isinstance(parsed.get("questions"), list):
        raw_questions = parsed["questions"]
    elif isinstance(parsed, list):
        raw_questions = parsed

    if not raw_questions:
        return None

    letter_map = {"a": 0, "b": 1, "c": 2, "d": 3}
    questions = []
    for item in raw_questions:
        if not isinstance(item, dict):
            continue
        q_text = item.get("question")
        raw_options = item.get("options")
        if not isinstance(q_text, str) or not q_text.strip():
            continue
        if not isinstance(raw_options, list) or len(raw_options) != 4:
            continue
        options = [str(opt).strip() for opt in raw_options]
        if any(not opt for opt in options):
            continue

        correct_index = item.get("correct_index")
        if not is_strict_int(correct_index) or not (0 <= correct_index <= 3):
            raw_answer = item.get("answer")
            if isinstance(raw_answer, str):
                ans_clean = raw_answer.strip()
                if ans_clean.lower() in letter_map:
                    correct_index = letter_map[ans_clean.lower()]
                else:
                    match_idx = next(
                        (idx for idx, opt in enumerate(options) if opt.lower() == ans_clean.lower()),
                        None,
                    )
                    correct_index = match_idx
            else:
                correct_index = None

        if not is_strict_int(correct_index) or not (0 <= correct_index <= 3):
            continue

        explanation = item.get("explanation")
        exp_clean = explanation.strip() if isinstance(explanation, str) else ""
        questions.append(
            {
                "question": q_text.strip(),
                "options": options,
                "correct_index": correct_index,
                "explanation": exp_clean or "Review the concept behind this option.",
            }
        )

    return questions if questions else None


def normalize_timetable(raw_timetable):
    if not isinstance(raw_timetable, list):
        return None
    normalized = []
    for row in raw_timetable:
        if not isinstance(row, dict):
            continue
        day = str(row.get("day") or "").strip()[:80]
        subject = str(row.get("subject") or "").strip()[:120]
        focus = str(row.get("focus") or "").strip()[:300]
        raw_hours = row.get("duration_hours")
        duration = None
        if isinstance(raw_hours, (int, float)) and not isinstance(raw_hours, bool) and raw_hours > 0:
            duration = round(float(raw_hours), 1)
        priority = str(row.get("priority") or "medium").strip().lower()
        if priority not in VALID_PRIORITIES:
            priority = "medium"
        if subject or focus:
            normalized.append(
                {
                    "day": day or f"Session {len(normalized) + 1}",
                    "subject": subject or "General Revision",
                    "focus": focus or "Concept review & practice",
                    "duration_hours": duration,
                    "priority": priority,
                }
            )
    return normalized if normalized else None


def build_plan_markdown(subjects, exam_date, daily_hours, difficult_subject, strategy, timetable, tips):
    lines = ["## Exam Preparation Strategy"]
    if strategy:
        lines.append(strategy)
    meta_parts = [f"**Subjects:** {subjects}", f"**Daily Hours:** {daily_hours}h/day"]
    if exam_date:
        meta_parts.append(f"**Exam Date:** {exam_date}")
    if difficult_subject:
        meta_parts.append(f"**Focus Priority:** {difficult_subject}")
    lines.append(" · ".join(meta_parts))

    if timetable:
        lines.append("")
        lines.append("## Subject-wise Timetable")
        lines.append("| Day | Subject | Focus | Hours | Priority |")
        lines.append("| --- | --- | --- | --- | --- |")
        for item in timetable:
            hrs = f"{item['duration_hours']}h" if item.get("duration_hours") is not None else "—"
            lines.append(
                f"| {item['day']} | {item['subject']} | {item['focus']} | {hrs} | {item['priority'].title()} |"
            )

    if tips:
        lines.append("")
        lines.append("## Revision & Exam Tips")
        for tip in tips:
            lines.append(f"- {tip}")

    return "\n".join(lines).strip()


def normalize_planner_output(parsed, subjects, exam_date, daily_hours, difficult_subject):
    if not isinstance(parsed, dict):
        return None
    strategy = parsed.get("strategy")
    strategy_clean = strategy.strip() if isinstance(strategy, str) else ""
    timetable = normalize_timetable(parsed.get("timetable"))
    raw_tips = parsed.get("tips")
    tips = (
        [str(t).strip() for t in raw_tips if isinstance(t, (str, int, float)) and str(t).strip()]
        if isinstance(raw_tips, list)
        else []
    )
    if not strategy_clean and not timetable:
        return None

    markdown_summary = parsed.get("markdown_summary")
    if isinstance(markdown_summary, str) and markdown_summary.strip():
        generated_plan = markdown_summary.strip()
    else:
        generated_plan = build_plan_markdown(
            subjects, exam_date, daily_hours, difficult_subject, strategy_clean, timetable, tips
        )

    return {
        "strategy": strategy_clean,
        "timetable": timetable,
        "tips": tips,
        "generated_plan": generated_plan,
    }


def extract_planner_metadata(prompt, metadata):
    subjects = None
    exam_date = None
    daily_hours = None
    difficult_subject = ""

    if isinstance(metadata, dict):
        raw_subjects = metadata.get("subjects")
        if isinstance(raw_subjects, str) and raw_subjects.strip():
            subjects = raw_subjects.strip()[:300]

        parsed_date, date_err = validate_date_str(metadata.get("exam_date"))
        if not date_err:
            exam_date = parsed_date

        raw_hours = metadata.get("daily_hours")
        if is_strict_int(raw_hours) and 1 <= raw_hours <= 16:
            daily_hours = raw_hours

        raw_difficult = metadata.get("difficult_subject")
        if isinstance(raw_difficult, str) and raw_difficult.strip():
            difficult_subject = raw_difficult.strip()[:120]

    if subjects is None:
        m = re.search(r"^Subjects:\s*(.+)$", prompt, flags=re.MULTILINE)
        subjects = (m.group(1).strip() if m else prompt.splitlines()[0].strip())[:300] or "Study Plan"

    if exam_date is None:
        m = re.search(r"^Exam date:\s*(.+)$", prompt, flags=re.MULTILINE)
        if m:
            parsed_date, date_err = validate_date_str(m.group(1))
            if not date_err:
                exam_date = parsed_date

    if daily_hours is None:
        m = re.search(r"^Available hours per day:\s*(\d+)", prompt, flags=re.MULTILINE)
        if m:
            val = int(m.group(1))
            if 1 <= val <= 16:
                daily_hours = val
        if daily_hours is None:
            daily_hours = 1

    if not difficult_subject:
        m = re.search(r"^Most difficult subject:\s*(.+)$", prompt, flags=re.MULTILINE)
        if m:
            val = m.group(1).strip()
            if val and val.lower() != "not specified":
                difficult_subject = val[:120]

    return subjects, exam_date, daily_hours, difficult_subject


def extract_quiz_topic(prompt, metadata):
    if isinstance(metadata, dict):
        raw_topic = metadata.get("topic")
        if isinstance(raw_topic, str) and raw_topic.strip():
            return raw_topic.strip()[:MAX_TOPIC_LENGTH]

    m = re.search(r"multiple-choice questions about\s+(.+?)\.", prompt, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()[:MAX_TOPIC_LENGTH]
    return prompt.splitlines()[0].strip()[:MAX_TOPIC_LENGTH] or "Quiz"


# ---------------------------------------------------------------------------
# Pages & AI Endpoint
# ---------------------------------------------------------------------------

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/ai", methods=["POST"])
def ai_response():
    if client is None:
        return jsonify({
            "error": "Gemini API key is missing. Check your .env file."
        }), 500

    data, err = parse_json_object()
    if err:
        return err

    raw_prompt = data.get("prompt")
    if not isinstance(raw_prompt, str):
        return jsonify({"error": "Prompt must be a text string."}), 400

    prompt = raw_prompt.strip()
    if not prompt:
        return jsonify({"error": "Please enter some text."}), 400

    if len(prompt) > MAX_PROMPT_LENGTH:
        return jsonify({
            "error": (
                f"Prompt is too long. Please keep it under "
                f"{MAX_PROMPT_LENGTH:,} characters."
            )
        }), 400

    feature = data.get("feature", "tutor")
    if not isinstance(feature, str) or feature not in INSTRUCTIONS:
        return jsonify({"error": "Unknown AI feature."}), 400

    metadata = data.get("metadata")

    full_prompt = (
        f"{INSTRUCTIONS[feature]}\n\n"
        f"Student's request:\n{prompt}"
    )

    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=full_prompt,
        )

        answer = response.text
        if not isinstance(answer, str) or not answer.strip():
            return jsonify({
                "error": "The AI returned an empty response. Please try again."
            }), 502

    except Exception as exc:
        return handle_gemini_error(exc, feature)

    payload = {"answer": answer, "saved": True}

    try:
        history_entry = save_ai_history(db_path(), feature, prompt, answer)
        payload["history_id"] = history_entry["id"]

        if feature == "planner":
            subjects, exam_date, daily_hours, difficult_subject = extract_planner_metadata(prompt, metadata)
            parsed_plan = normalize_planner_output(
                extract_json_payload(answer), subjects, exam_date, daily_hours, difficult_subject
            )
            if parsed_plan:
                plan_entry = save_study_plan(
                    db_path(),
                    subjects,
                    exam_date,
                    daily_hours,
                    parsed_plan["generated_plan"],
                    difficult_subject=difficult_subject,
                    strategy=parsed_plan["strategy"],
                    timetable=parsed_plan["timetable"],
                )
                payload["answer"] = parsed_plan["generated_plan"]
                payload["tips"] = parsed_plan["tips"]
            else:
                plan_entry = save_study_plan(
                    db_path(),
                    subjects,
                    exam_date,
                    daily_hours,
                    answer,
                    difficult_subject=difficult_subject,
                )
            payload["plan_id"] = plan_entry["id"]
            payload["study_plan"] = plan_entry

        elif feature == "quiz":
            topic = extract_quiz_topic(prompt, metadata)
            parsed_json = extract_json_payload(answer)
            structured_questions = normalize_quiz_questions(parsed_json)
            if structured_questions:
                stored_payload = {
                    "topic": topic,
                    "questions": structured_questions,
                    "raw_text": answer,
                }
                payload["structured"] = True
                payload["question_count"] = len(structured_questions)
            else:
                stored_payload = {"topic": topic, "raw_text": answer}
                payload["structured"] = False
            quiz_entry = save_quiz(db_path(), topic, json.dumps(stored_payload), score=None)
            payload["quiz_id"] = quiz_entry["id"]
            payload["quiz"] = quiz_entry

        elif feature == "flashcards":
            cards = normalize_flashcards(extract_json_payload(answer))
            if cards:
                topic = (
                    metadata.get("topic").strip()[:MAX_TOPIC_LENGTH]
                    if isinstance(metadata, dict) and isinstance(metadata.get("topic"), str) and metadata.get("topic").strip()
                    else prompt.splitlines()[0].strip()[:MAX_TOPIC_LENGTH] or "Flashcards"
                )
                subject = (
                    metadata.get("subject").strip()[:MAX_SUBJECT_LENGTH]
                    if isinstance(metadata, dict) and isinstance(metadata.get("subject"), str)
                    else ""
                )
                deck, saved_cards = create_flashcard_deck(db_path(), topic, cards, subject=subject, source="ai")
                payload["deck_id"] = deck["id"]
                payload["deck"] = deck
                payload["flashcards"] = saved_cards

    except sqlite3.Error:
        app.logger.exception("Failed to persist AI output to SQLite")
        payload["saved"] = False

    return jsonify(payload)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@app.route("/api/dashboard", methods=["GET"])
def dashboard():
    try:
        return jsonify(get_dashboard_stats(db_path()))
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/analytics", methods=["GET"])
def api_analytics():
    try:
        return jsonify(get_analytics_data(db_path()))
    except sqlite3.Error:
        return db_error_response()


# ---------------------------------------------------------------------------
# Tasks CRUD
# ---------------------------------------------------------------------------

@app.route("/api/tasks", methods=["GET"])
def api_list_tasks():
    try:
        return jsonify({"tasks": list_tasks(db_path())})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/tasks", methods=["POST"])
def api_create_task():
    data, err = parse_json_object()
    if err:
        return err

    raw_title = data.get("title")
    if not isinstance(raw_title, str):
        return jsonify({"error": "Task title must be a text string."}), 400
    title = raw_title.strip()
    if not title:
        return jsonify({"error": "Please enter a study task."}), 400
    if len(title) > MAX_TITLE_LENGTH:
        return jsonify({"error": f"Task title must be at most {MAX_TITLE_LENGTH} characters."}), 400

    raw_subject = data.get("subject", "")
    if raw_subject is None:
        raw_subject = ""
    if not isinstance(raw_subject, str):
        return jsonify({"error": "Subject must be a text string."}), 400
    subject = raw_subject.strip()
    if len(subject) > MAX_SUBJECT_LENGTH:
        return jsonify({"error": f"Subject must be at most {MAX_SUBJECT_LENGTH} characters."}), 400

    priority = data.get("priority", "medium")
    if priority is None or priority == "":
        priority = "medium"
    if not isinstance(priority, str) or priority.lower() not in VALID_PRIORITIES:
        return jsonify({"error": "Priority must be low, medium, or high."}), 400
    priority = priority.lower()

    due_date, date_err = validate_date_str(data.get("due_date"))
    if date_err:
        return jsonify({"error": date_err}), 400

    try:
        if find_duplicate_active_task(db_path(), title):
            return jsonify({
                "error": "This active task already exists in your checklist."
            }), 409

        task = create_task(db_path(), title, subject, priority, due_date)
        return jsonify({"task": task}), 201
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/tasks/<int:task_id>", methods=["PATCH", "PUT"])
def api_update_task(task_id):
    data, err = parse_json_object()
    if err:
        return err

    updates = {}

    if "title" in data:
        if not isinstance(data["title"], str):
            return jsonify({"error": "Task title must be a text string."}), 400
        title = data["title"].strip()
        if not title:
            return jsonify({"error": "Task title cannot be empty."}), 400
        if len(title) > MAX_TITLE_LENGTH:
            return jsonify({"error": f"Task title must be at most {MAX_TITLE_LENGTH} characters."}), 400
        updates["title"] = title

    if "completed" in data:
        if not isinstance(data["completed"], bool):
            return jsonify({"error": "Completed must be a boolean."}), 400
        updates["completed"] = data["completed"]

    if "subject" in data:
        raw_subject = "" if data["subject"] is None else data["subject"]
        if not isinstance(raw_subject, str):
            return jsonify({"error": "Subject must be a text string."}), 400
        subject = raw_subject.strip()
        if len(subject) > MAX_SUBJECT_LENGTH:
            return jsonify({"error": f"Subject must be at most {MAX_SUBJECT_LENGTH} characters."}), 400
        updates["subject"] = subject

    if "priority" in data:
        priority = data["priority"]
        if not isinstance(priority, str) or priority.lower() not in VALID_PRIORITIES:
            return jsonify({"error": "Priority must be low, medium, or high."}), 400
        updates["priority"] = priority.lower()

    if "due_date" in data:
        due_date, date_err = validate_date_str(data["due_date"])
        if date_err:
            return jsonify({"error": date_err}), 400
        updates["due_date"] = due_date

    if not updates:
        return jsonify({"error": "No valid fields provided for update."}), 400

    try:
        existing = get_task(db_path(), task_id)
        if not existing:
            return jsonify({"error": "Task not found."}), 404

        target_title = updates.get("title", existing["title"])
        target_completed = updates.get("completed", existing["completed"])
        if not target_completed and find_duplicate_active_task(db_path(), target_title, exclude_id=task_id):
            return jsonify({
                "error": "Another active task with this title already exists."
            }), 409

        task = update_task(db_path(), task_id, updates)
        return jsonify({"task": task})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
def api_delete_task(task_id):
    try:
        if not delete_task(db_path(), task_id):
            return jsonify({"error": "Task not found."}), 404
        return jsonify({"deleted": True, "id": task_id})
    except sqlite3.Error:
        return db_error_response()


# ---------------------------------------------------------------------------
# AI History
# ---------------------------------------------------------------------------

@app.route("/api/history", methods=["GET"])
def api_list_history():
    limit, err = parse_limit_arg(default=50, max_limit=100)
    if err:
        return err

    feature = request.args.get("feature")
    if feature is not None and feature != "":
        if feature not in INSTRUCTIONS:
            return jsonify({"error": "Unknown AI feature filter."}), 400
    else:
        feature = None

    try:
        return jsonify({"history": list_ai_history(db_path(), feature=feature, limit=limit)})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/history/<int:history_id>", methods=["GET"])
def api_get_history(history_id):
    try:
        entry = get_ai_history(db_path(), history_id)
        if not entry:
            return jsonify({"error": "History entry not found."}), 404
        return jsonify({"entry": entry})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/history/<int:history_id>", methods=["DELETE"])
def api_delete_history(history_id):
    try:
        if not delete_ai_history(db_path(), history_id):
            return jsonify({"error": "History entry not found."}), 404
        return jsonify({"deleted": True, "id": history_id})
    except sqlite3.Error:
        return db_error_response()


# ---------------------------------------------------------------------------
# Study Plans
# ---------------------------------------------------------------------------

@app.route("/api/study-plans", methods=["GET"])
def api_list_study_plans():
    limit, err = parse_limit_arg(default=50, max_limit=100)
    if err:
        return err
    try:
        return jsonify({"study_plans": list_study_plans(db_path(), limit=limit)})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/study-plans/<int:plan_id>", methods=["GET"])
def api_get_study_plan(plan_id):
    try:
        plan = get_study_plan(db_path(), plan_id)
        if not plan:
            return jsonify({"error": "Study plan not found."}), 404
        return jsonify({"study_plan": plan})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/study-plans", methods=["POST"])
def api_create_study_plan():
    data, err = parse_json_object()
    if err:
        return err

    raw_subjects = data.get("subjects")
    if not isinstance(raw_subjects, str) or not raw_subjects.strip():
        return jsonify({"error": "Subjects must be a non-empty string."}), 400
    subjects = raw_subjects.strip()[:300]

    exam_date, date_err = validate_date_str(data.get("exam_date"))
    if date_err:
        return jsonify({"error": date_err}), 400

    daily_hours = data.get("daily_hours")
    if not is_strict_int(daily_hours) or not (1 <= daily_hours <= 16):
        return jsonify({"error": "Daily hours must be a whole number between 1 and 16."}), 400

    raw_difficult = data.get("difficult_subject", "")
    if raw_difficult is None:
        raw_difficult = ""
    if not isinstance(raw_difficult, str):
        return jsonify({"error": "difficult_subject must be a text string."}), 400
    difficult_subject = raw_difficult.strip()[:120]

    raw_strategy = data.get("strategy", "")
    if raw_strategy is None:
        raw_strategy = ""
    if not isinstance(raw_strategy, str):
        return jsonify({"error": "strategy must be a text string."}), 400
    strategy = raw_strategy.strip()[:5_000]

    timetable = None
    if "timetable" in data and data["timetable"] is not None:
        timetable = normalize_timetable(data["timetable"])
        if timetable is None:
            return jsonify({"error": "timetable must be a non-empty list of schedule entries."}), 400

    raw_plan = data.get("generated_plan")
    if not isinstance(raw_plan, str) or not raw_plan.strip():
        return jsonify({"error": "Generated plan cannot be empty."}), 400
    generated_plan = raw_plan.strip()
    if len(generated_plan) > MAX_PLAN_LENGTH:
        return jsonify({"error": f"Generated plan exceeds {MAX_PLAN_LENGTH:,} characters."}), 400

    try:
        plan = save_study_plan(
            db_path(),
            subjects,
            exam_date,
            daily_hours,
            generated_plan,
            difficult_subject=difficult_subject,
            strategy=strategy,
            timetable=timetable,
        )
        return jsonify({"study_plan": plan}), 201
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/study-plans/<int:plan_id>", methods=["DELETE"])
def api_delete_study_plan(plan_id):
    try:
        if not delete_study_plan(db_path(), plan_id):
            return jsonify({"error": "Study plan not found."}), 404
        return jsonify({"deleted": True, "id": plan_id})
    except sqlite3.Error:
        return db_error_response()


# ---------------------------------------------------------------------------
# Quizzes
# ---------------------------------------------------------------------------

@app.route("/api/quizzes", methods=["GET"])
def api_list_quizzes():
    limit, err = parse_limit_arg(default=50, max_limit=100)
    if err:
        return err
    try:
        return jsonify({"quizzes": list_quizzes(db_path(), limit=limit)})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/quizzes", methods=["POST"])
def api_create_quiz():
    data, err = parse_json_object()
    if err:
        return err

    raw_topic = data.get("topic")
    if not isinstance(raw_topic, str) or not raw_topic.strip():
        return jsonify({"error": "Quiz topic must be a non-empty string."}), 400
    topic = raw_topic.strip()[:MAX_TOPIC_LENGTH]

    raw_questions = data.get("questions_json")
    if isinstance(raw_questions, (dict, list)):
        questions_json = json.dumps(raw_questions)
    elif isinstance(raw_questions, str) and raw_questions.strip():
        try:
            json.loads(raw_questions)
        except ValueError:
            return jsonify({"error": "questions_json must be valid JSON."}), 400
        questions_json = raw_questions
    else:
        return jsonify({"error": "questions_json must be valid JSON text, array, or object."}), 400

    score = data.get("score")
    if score is not None and (not is_strict_int(score) or score < 0 or score > 1000):
        return jsonify({"error": "Score must be a non-negative integer (0-1000) or null."}), 400

    try:
        quiz = save_quiz(db_path(), topic, questions_json, score=score)
        return jsonify({"quiz": quiz}), 201
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/quizzes/<int:quiz_id>", methods=["GET"])
def api_get_quiz(quiz_id):
    try:
        quiz = get_quiz(db_path(), quiz_id)
        if not quiz:
            return jsonify({"error": "Quiz not found."}), 404
        return jsonify({"quiz": quiz})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/quizzes/<int:quiz_id>", methods=["PATCH", "PUT"])
def api_update_quiz_score(quiz_id):
    data, err = parse_json_object()
    if err:
        return err

    if "score" not in data:
        return jsonify({"error": "Score field is required."}), 400

    score = data["score"]
    if score is not None and (not is_strict_int(score) or score < 0 or score > 1000):
        return jsonify({"error": "Score must be a non-negative integer (0-1000) or null."}), 400

    try:
        quiz = update_quiz_score(db_path(), quiz_id, score)
        if not quiz:
            return jsonify({"error": "Quiz not found."}), 404
        return jsonify({"quiz": quiz})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/quizzes/<int:quiz_id>", methods=["DELETE"])
def api_delete_quiz(quiz_id):
    try:
        if not delete_quiz(db_path(), quiz_id):
            return jsonify({"error": "Quiz not found."}), 404
        return jsonify({"deleted": True, "id": quiz_id})
    except sqlite3.Error:
        return db_error_response()


def _extract_structured_questions_from_quiz(quiz):
    parsed = quiz.get("questions")
    return normalize_quiz_questions(parsed)


@app.route("/api/quizzes/<int:quiz_id>/attempts", methods=["POST"])
def api_submit_quiz_attempt(quiz_id):
    data, err = parse_json_object()
    if err:
        return err

    raw_answers = data.get("answers")
    if not isinstance(raw_answers, list):
        return jsonify({"error": "answers must be a list of selected option indices."}), 400

    try:
        quiz = get_quiz(db_path(), quiz_id)
        if not quiz:
            return jsonify({"error": "Quiz not found."}), 404

        questions = _extract_structured_questions_from_quiz(quiz)
        if not questions:
            return jsonify({"error": "This quiz does not contain interactive multiple-choice questions."}), 400

        if len(raw_answers) != len(questions):
            return jsonify({
                "error": f"Expected {len(questions)} answers, received {len(raw_answers)}."
            }), 400

        score = 0
        detailed_answers = []
        for idx, (question, selected) in enumerate(zip(questions, raw_answers)):
            if selected is not None and (not is_strict_int(selected) or not (0 <= selected <= 3)):
                return jsonify({
                    "error": f"Answer for question {idx + 1} must be an integer (0-3) or null."
                }), 400

            correct_index = question["correct_index"]
            is_correct = selected == correct_index
            if is_correct:
                score += 1

            detailed_answers.append(
                {
                    "question_index": idx,
                    "question": question["question"],
                    "options": question["options"],
                    "selected_index": selected,
                    "correct_index": correct_index,
                    "is_correct": is_correct,
                    "explanation": question["explanation"],
                }
            )

        attempt = save_quiz_attempt(
            db_path(),
            quiz_id,
            quiz["topic"],
            score,
            len(questions),
            detailed_answers,
        )
        analysis = get_weak_topics_analysis(db_path())
        return jsonify({"attempt": attempt, "results": detailed_answers, "weak_topics": analysis}), 201
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/quizzes/<int:quiz_id>/attempts", methods=["GET"])
def api_list_quiz_attempts(quiz_id):
    limit, err = parse_limit_arg(default=50, max_limit=100)
    if err:
        return err
    try:
        if not get_quiz(db_path(), quiz_id):
            return jsonify({"error": "Quiz not found."}), 404
        return jsonify({"attempts": list_quiz_attempts(db_path(), quiz_id=quiz_id, limit=limit)})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/quiz-attempts", methods=["GET"])
def api_list_all_quiz_attempts():
    limit, err = parse_limit_arg(default=50, max_limit=100)
    if err:
        return err
    try:
        return jsonify({"attempts": list_quiz_attempts(db_path(), quiz_id=None, limit=limit)})
    except sqlite3.Error:
        return db_error_response()


# ---------------------------------------------------------------------------
# Weak Topic Detector & Study Streak
# ---------------------------------------------------------------------------

@app.route("/api/weak-topics", methods=["GET"])
def api_weak_topics():
    try:
        return jsonify(get_weak_topics_analysis(db_path()))
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/streak", methods=["GET"])
def api_study_streak():
    try:
        return jsonify(get_study_streak(db_path()))
    except sqlite3.Error:
        return db_error_response()


# ---------------------------------------------------------------------------
# Flashcards
# ---------------------------------------------------------------------------

@app.route("/api/flashcards/generate", methods=["POST"])
def api_generate_flashcards():
    if client is None:
        return jsonify({
            "error": "Gemini API key is missing. Check your .env file."
        }), 500

    data, err = parse_json_object()
    if err:
        return err

    raw_topic = data.get("topic")
    if not isinstance(raw_topic, str) or not raw_topic.strip():
        return jsonify({"error": "Please enter a subject or topic for flashcards."}), 400
    topic = raw_topic.strip()[:MAX_TOPIC_LENGTH]

    raw_subject = data.get("subject", "")
    if raw_subject is None:
        raw_subject = ""
    if not isinstance(raw_subject, str):
        return jsonify({"error": "Subject must be a text string."}), 400
    subject = raw_subject.strip()[:MAX_SUBJECT_LENGTH]

    count = data.get("count", 6)
    if not is_strict_int(count) or not (3 <= count <= 12):
        return jsonify({"error": "Card count must be a whole number between 3 and 12."}), 400

    prompt = (
        f"Create {count} study flashcards for revision.\n"
        f"Topic: {topic}\n"
        f"Subject: {subject or 'General'}\n"
        "Each flashcard must have one clear question and one concise answer."
    )
    full_prompt = f"{INSTRUCTIONS['flashcards']}\n\nStudent's request:\n{prompt}"

    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=full_prompt,
        )
        answer = response.text
        if not isinstance(answer, str) or not answer.strip():
            return jsonify({
                "error": "The AI returned an empty flashcard response. Please try again."
            }), 502
    except Exception as exc:
        return handle_gemini_error(exc, "flashcards")

    cards = normalize_flashcards(extract_json_payload(answer))
    if not cards:
        return jsonify({
            "error": "Could not parse flashcards from the AI response. Please try again."
        }), 502

    try:
        deck, saved_cards = create_flashcard_deck(db_path(), topic, cards, subject=subject, source="ai")
        history_entry = save_ai_history(db_path(), "flashcards", prompt, answer)
        return jsonify({
            "deck": deck,
            "flashcards": saved_cards,
            "history_id": history_entry["id"],
        }), 201
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/flashcards/decks", methods=["GET"])
def api_list_flashcard_decks():
    limit, err = parse_limit_arg(default=50, max_limit=100)
    if err:
        return err
    try:
        return jsonify({"decks": list_flashcard_decks(db_path(), limit=limit)})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/flashcards/decks", methods=["POST"])
def api_create_flashcard_deck():
    data, err = parse_json_object()
    if err:
        return err

    raw_topic = data.get("topic")
    if not isinstance(raw_topic, str) or not raw_topic.strip():
        return jsonify({"error": "Deck topic must be a non-empty string."}), 400
    topic = raw_topic.strip()[:MAX_TOPIC_LENGTH]

    raw_subject = data.get("subject", "")
    if raw_subject is None:
        raw_subject = ""
    if not isinstance(raw_subject, str):
        return jsonify({"error": "Subject must be a text string."}), 400
    subject = raw_subject.strip()[:MAX_SUBJECT_LENGTH]

    cards = normalize_flashcards(data.get("cards"))
    if not cards:
        return jsonify({"error": "cards must be a non-empty list of {question, answer} objects."}), 400

    source = data.get("source", "manual")
    if source not in ("ai", "manual"):
        return jsonify({"error": "source must be 'manual' or 'ai'."}), 400

    try:
        deck, saved_cards = create_flashcard_deck(db_path(), topic, cards, subject=subject, source=source)
        return jsonify({"deck": deck, "flashcards": saved_cards}), 201
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/flashcards/decks/<int:deck_id>", methods=["GET"])
def api_get_flashcard_deck(deck_id):
    try:
        deck, cards = get_flashcard_deck(db_path(), deck_id)
        if not deck:
            return jsonify({"error": "Flashcard deck not found."}), 404
        return jsonify({"deck": deck, "flashcards": cards})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/flashcards/decks/<int:deck_id>", methods=["DELETE"])
def api_delete_flashcard_deck(deck_id):
    try:
        if not delete_flashcard_deck(db_path(), deck_id):
            return jsonify({"error": "Flashcard deck not found."}), 404
        return jsonify({"deleted": True, "id": deck_id})
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/flashcards/<int:card_id>", methods=["PATCH", "PUT"])
def api_update_flashcard(card_id):
    data, err = parse_json_object()
    if err:
        return err

    status = data.get("status")
    if not isinstance(status, str) or status not in VALID_FLASHCARD_STATUSES:
        return jsonify({"error": "status must be 'unseen', 'known', or 'practice'."}), 400

    try:
        card = update_flashcard_status(db_path(), card_id, status)
        if not card:
            return jsonify({"error": "Flashcard not found."}), 404
        deck, _ = get_flashcard_deck(db_path(), card["deck_id"])
        return jsonify({"flashcard": card, "deck": deck})
    except sqlite3.Error:
        return db_error_response()


# ---------------------------------------------------------------------------
# Focus Sessions
# ---------------------------------------------------------------------------

@app.route("/api/focus-sessions", methods=["GET"])
def api_list_focus_sessions():
    limit, err = parse_limit_arg(default=50, max_limit=100)
    if err:
        return err

    raw_days = request.args.get("days")
    if raw_days is None or raw_days == "":
        days = 7
    else:
        try:
            days = int(raw_days)
        except ValueError:
            return jsonify({"error": "Query parameter 'days' must be an integer."}), 400
        if days < 1 or days > 90:
            return jsonify({"error": "Query parameter 'days' must be between 1 and 90."}), 400

    try:
        summary = get_focus_summary(db_path(), days=days)
        return jsonify({
            "focus_sessions": list_focus_sessions(db_path(), limit=limit),
            "summary": summary,
            "daily_activity": summary["daily_activity"],
        })
    except sqlite3.Error:
        return db_error_response()


@app.route("/api/focus-sessions", methods=["POST"])
def api_create_focus_session():
    data, err = parse_json_object()
    if err:
        return err

    duration = data.get("duration_minutes")
    if not is_strict_int(duration) or not (1 <= duration <= 240):
        return jsonify({"error": "duration_minutes must be a whole number between 1 and 240."}), 400

    session_type = data.get("session_type", "focus")
    if not isinstance(session_type, str) or session_type not in VALID_SESSION_TYPES:
        return jsonify({"error": "session_type must be 'focus' or 'break'."}), 400

    completed = data.get("completed", True)
    if not isinstance(completed, bool):
        return jsonify({"error": "completed must be a boolean."}), 400

    try:
        session = save_focus_session(db_path(), duration, session_type, completed=completed)
        return jsonify({"focus_session": session}), 201
    except sqlite3.Error:
        return db_error_response()


if __name__ == "__main__":
    app.run(debug=True)
