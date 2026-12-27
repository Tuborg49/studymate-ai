# StudyMate AI

StudyMate AI is a web-based student productivity and learning companion built with **Python**, **Flask**, **SQLite**, **HTML/CSS/JavaScript**, and the **Google Gemini API**. It brings together task management, a Pomodoro focus timer, structured AI study tools, interactive quizzes, flashcards, weak-topic detection, an IST study streak tracker, and SVG learning analytics inside a single responsive workspace with light and dark modes.

## Project Objectives

- Centralize daily study planning, task tracking, focus timing, and exam revision in one distraction-free dashboard.
- Persist student progress reliably on the server using a lightweight, zero-setup **SQLite** database.
- Provide practical AI-assisted study workflows (exam prep schedules, concept tutoring, MCQ quizzes, flashcards, and note summaries) through the Google Gemini API.
- Surface actionable insights strictly from real database records — never hardcoded statistics or fabricated AI responses.
- Deliver an accessible, mobile-responsive interface that works smoothly across desktop, laptop, tablet, and smartphone screens in both light and dark themes.

## Complete Feature List

1. **Personalized Learning Dashboard & Sidebar Navigation**
   - Responsive left sidebar (`Dashboard`, `Analytics`, `AI Study Planner`, `Personal AI Tutor`, `Quiz Generator`, `Flashcards`, `Study History`, `Settings`) with mobile slide-over drawer (`#sidebarToggle`, `#sidebarClose`, backdrop, `Escape` key) and scroll-spy active states.
   - Time-aware IST welcome banner with live pending task/focus/streak summary and quick-access shortcuts.
   - Daily Study Summary strip (tasks done, focus minutes, quizzes taken, flashcards reviewed today in IST).
   - Core KPI cards (total tasks, completed tasks, completion %, focus sessions, focus minutes), progress bar, and 4 Learning Insights cards (study streak, quiz performance, weak topics, flashcard mastery).
   - **Upcoming Exams** card showing countdowns pulled from saved study plans with future exam dates.
2. **Task Manager (SQLite)**
   - Add, edit, complete/uncomplete, and delete study tasks with optional subject, priority (`low`, `medium`, `high`), and due date.
   - Active duplicate-title prevention and automatic migration check for legacy `localStorage` tasks.
3. **Pomodoro Focus Timer & Focus History**
   - Drift-free Focus (`25 min`) and Break (`5 min`) modes with Start, Pause, and Reset controls.
   - Saves completed sessions in SQLite and displays total focus sessions, total minutes, daily focus activity bars (UTC log), and recent session history.
4. **AI Exam Preparation Assistant (Study Planner)**
   - Accepts subjects, exam date, daily study hours (`1–16`), and most difficult subject.
   - Requests structured JSON from Gemini to render an Exam Preparation Strategy box, responsive Subject-wise Timetable table (with priority badges), and exam tips, saved in SQLite with open/delete support (plus markdown fallback for legacy text plans).
5. **Personal AI Tutor**
   - Explains concepts in simple English with examples and a practice question (`Ctrl + Enter` shortcut).
   - Includes a dedicated Tutor History panel showing saved full prompts, formatted responses, copy buttons, and delete actions.
6. **Interactive AI Quiz System**
   - Generates 4-option multiple-choice questions (`correct_index` 0–3 + simple explanation) with instant Correct/Incorrect visual feedback and progress bar.
   - Computes authoritative scores server-side, displays a circular SVG score ring summary screen with Retake and question-by-question review, and saves full attempt history in SQLite (legacy text-only quizzes remain viewable with manual scoring).
7. **AI Flashcard Generator**
   - Generates Q&A flashcard decks (`3–12` cards) via Gemini (`source="ai"`), and also supports manual deck creation (`Question | Answer` format, `source="manual"`).
   - Interactive 3D flip card (`Space` to flip, `←`/`→` to navigate), deck progress bar, `Known` / `Need Practice` tracking, saved deck collection with mastery bars, and cascade deletion.
8. **Weak Topic Detector**
   - Analyzes saved `quiz_attempts` and persists classification snapshots in `topic_progress`.
   - Requires **at least 2 attempts per topic** before classifying (`< 60%` Weak, `60–79%` Developing, `≥ 80%` Strong); single-attempt topics stay honestly labeled **Needs More Data**.
   - Displays revision recommendations, improvement deltas, and attempt-by-attempt trails.
9. **Study Streak Tracker (IST)**
   - Tracks consecutive days with completed study activity (completed focus sessions, completed tasks, quiz attempts / legacy scored quizzes, and reviewed flashcards) converted consistently to **Indian Standard Time (`Asia/Kolkata`, `UTC+05:30`)**.
   - Multiple activities on the same IST day count as **1** streak day; tracks current streak, longest streak, and a 7-day strip.
10. **Notes Summarizer**
    - Turns pasted lecture notes into a short summary, definitions, key revision points, and practice questions with a live character counter and copy button.
11. **Study Analytics (Pure Inline SVG Charts)**
    - **Weekly Study Activity** (7-day IST bar chart)
    - **Focus Time** (7-day IST focus minutes bar chart)
    - **Quiz Performance** (recent attempts percentage line/area chart)
    - **Task Completion** (donut ring + High/Medium/Low priority breakdown)
    - **Study Streak Calendar** (28-day IST heatmap grid with 4 intensity levels)
12. **Study History & Settings**
    - Global filterable AI history viewer (`All`, `AI Tutor`, `Study Planner`, `Quiz Generator`, `Flashcard Generator`, `Notes Summarizer`) showing full prompt + formatted response.
    - Light/Dark theme switcher persisted in `localStorage`, live reduced-motion detection, IST timezone info, and live SQLite record counts.
    - Accessible semantic HTML, skip-to-content link, explicit form `<label>` bindings, visible `:focus-visible` outlines, and `prefers-reduced-motion` support.

## Technology Stack

- **Backend:** Python 3.12, Flask `3.1.3`, `python-dotenv` `1.2.4`
- **AI Integration:** Google Gemini API via the official `google-genai` SDK `2.29.0` (configured model: `gemini-3.1-flash-lite`)
- **Database:** SQLite 3 (Python standard library `sqlite3`, WAL mode, foreign keys enabled)
- **Frontend:** Semantic HTML5, CSS3 (custom properties, CSS Grid, responsive breakpoints, dark/light themes), vanilla JavaScript (ES6+), pure inline SVG charts (zero external JS/CSS dependencies)
- **Testing:** Python standard library `unittest`

## Project Structure

```text
ai-student-planner/
├── app.py                  # Flask server, AI integration, and REST API routes
├── requirements.txt        # Pinned runtime Python dependencies
├── README.md               # Project documentation
├── .env.example            # Template for environment variables (safe to commit)
├── .gitignore              # Excludes .env, .venv/, caches, instance/, logs, DBs, backups/
├── database/
│   ├── __init__.py         # Database package initializer
│   ├── db.py               # SQLite schema, migrations, analytics, and CRUD helpers
│   └── studymate.db        # Local SQLite database (auto-created, gitignored)
├── static/
│   ├── script.js           # Tasks, timer, AI tools, quizzes, flashcards, SVG charts, nav
│   └── style.css           # Design tokens, sidebar shell, themes, responsive styles
├── templates/
│   └── index.html          # Semantic single-page dashboard template
└── tests/
    ├── test_phase3.py      # Phase 3 persistence, API, and server-restart regression tests
    ├── test_phase4.py      # Phase 4 migrations, flashcards, quizzes, weak topics, IST streak
    └── test_phase5.py      # Phase 5 analytics, upcoming exams, and HTML/a11y checks
```

## Installation

1. Open a terminal inside the project directory:

   ```powershell
   cd C:\project\ai-student-planner
   ```

2. Create and activate a Python virtual environment (skip creation if `.venv` already exists):

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   On macOS/Linux:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. Install runtime dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

## Environment Setup

1. Copy `.env.example` to `.env` (skip if `.env` already exists):

   ```powershell
   Copy-Item .env.example .env
   ```

   On macOS/Linux:

   ```bash
   cp .env.example .env
   ```

2. Open `.env` and set your Google Gemini API key:

   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   FLASK_DEBUG=1
   ```

   - **Never commit `.env`** or share your API key publicly. `.gitignore` excludes `.env` and `.env.*` while keeping `.env.example`.
   - `FLASK_DEBUG` is currently a placeholder in `.env.example`; `app.py` runs with `debug=True` when launched directly for local development.
   - An optional `DATABASE_PATH` environment variable can override the default SQLite file path (used automatically by the isolated test suites).

## Database Information

StudyMate AI stores data locally in **`database/studymate.db`** (gitignored). Tables are created and migrated non-destructively whenever `app.py` starts (`init_db()`).

| Table | Purpose |
|---|---|
| `tasks` | Study checklist items (`title`, `completed`, `subject`, `priority`, `due_date`, `completed_at`, `created_at`). |
| `ai_history` | Saved prompts and responses across `tutor`, `planner`, `quiz`, `summary`, and `flashcards`. |
| `study_plans` | Generated exam preparation plans including `difficult_subject`, `strategy`, `timetable_json`, and markdown summary. |
| `quizzes` | Saved quiz topics, structured MCQ or legacy text `questions_json`, and latest `score`. |
| `quiz_attempts` | Individual scored interactive attempts with per-question answer breakdown (`ON DELETE CASCADE` from `quizzes`). |
| `topic_progress` | Computed weak-topic analysis (`attempts_count`, `best_percentage`, `latest_percentage`, `average_percentage`, `improvement_delta`, `status`). |
| `flashcard_decks` | Flashcard deck metadata (`topic`, `subject`, `source` `'ai'` or `'manual'`). |
| `flashcards` | Individual Q&A cards with `status` (`unseen`, `known`, `practice`), `review_count`, and `last_reviewed_at` (`ON DELETE CASCADE`). |
| `focus_sessions` | Completed/incomplete Pomodoro focus and break session logs (`duration_minutes`, `session_type`, `completed`). |

> **Timezone Note:** All timestamps are stored in **UTC ISO-8601** (`YYYY-MM-DDTHH:MM:SSZ`). Study streaks, daily summaries, weekly analytics charts, 28-day heatmaps, and upcoming exam countdowns convert dates to **IST (`UTC+05:30`)**. The legacy Focus Timer `Daily Focus Activity` mini-bars remain grouped by **UTC** for Phase 3 compatibility (explicitly labeled in the UI).

## Running the Application

With the virtual environment activated:

```powershell
python app.py
```

Or run directly using the virtual environment interpreter on Windows:

```powershell
.\.venv\Scripts\python.exe app.py
```

Then open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser.

### Running Automated Tests

All tests run against isolated temporary SQLite databases with mocked Gemini responses — no live API key is required and `database/studymate.db` is never modified:

```powershell
.\.venv\Scripts\python.exe tests\test_phase3.py
.\.venv\Scripts\python.exe tests\test_phase4.py
.\.venv\Scripts\python.exe tests\test_phase5.py
```

## API Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Serves the StudyMate AI dashboard (`templates/index.html`). |
| `POST` | `/api/ai` | Accepts `{ "prompt": "...", "feature": "tutor" \| "planner" \| "quiz" \| "summary" \| "flashcards", "metadata": {...} }`; saves valid Gemini outputs to SQLite. |
| `GET` | `/api/dashboard` | Returns live task, focus, streak, quiz, weak-topic, flashcard, upcoming-exam, and daily-summary aggregates. |
| `GET` | `/api/analytics` | Returns SQLite data series for weekly activity, focus time, quiz trend, task completion by priority, 28-day IST streak calendar, and upcoming exams. |
| `GET` / `POST` | `/api/tasks` | Lists or creates study tasks. |
| `PATCH` / `PUT` / `DELETE` | `/api/tasks/<id>` | Updates or deletes a task. |
| `GET` / `POST` | `/api/study-plans` | Lists or saves study plans (supports optional `difficult_subject`, `strategy`, `timetable`). |
| `GET` / `DELETE` | `/api/study-plans/<id>` | Opens or deletes a saved study plan. |
| `GET` | `/api/history` | Lists AI history entries (optional `?feature=` and `?limit=`). |
| `GET` / `DELETE` | `/api/history/<id>` | Retrieves or deletes an AI history entry. |
| `GET` / `POST` | `/api/quizzes` | Lists or saves quizzes. |
| `GET` / `PATCH` / `PUT` / `DELETE` | `/api/quizzes/<id>` | Retrieves, updates manual score for, or deletes a quiz. |
| `GET` / `POST` | `/api/quizzes/<id>/attempts` | Lists previous interactive attempts or submits/scores a new attempt server-side. |
| `GET` | `/api/quiz-attempts` | Lists recent attempts across all quizzes. |
| `GET` | `/api/weak-topics` | Returns weak/developing/strong/insufficient-data topic classifications (`≥2` attempts required). |
| `GET` | `/api/streak` | Returns current/longest study streak and recent 7-day activity in IST (`UTC+05:30`). |
| `POST` | `/api/flashcards/generate` | Generates and saves a flashcard deck via Gemini (`source="ai"`). |
| `GET` / `POST` | `/api/flashcards/decks` | Lists saved decks with mastery stats, or creates a manual deck (`source="manual"`). |
| `GET` / `DELETE` | `/api/flashcards/decks/<id>` | Opens or deletes a flashcard deck (cascading to cards). |
| `PATCH` / `PUT` | `/api/flashcards/<id>` | Updates flashcard status (`unseen`, `known`, `practice`). |
| `GET` / `POST` | `/api/focus-sessions` | Lists recent sessions with summary & daily focus activity (`?days=`, `?limit=`), or records a session. |

## Screenshots

No committed screenshots are included yet. To add screenshots before sharing the repository:

1. Start the app locally (`python app.py`) and capture PNGs into a `docs/screenshots/` folder.
2. Replace the placeholders below with Markdown image links (for example, `![Dashboard Light](docs/screenshots/dashboard-light.png)`).

| View | Status |
|---|---|
| Dashboard (Desktop · Light Mode) | *Add screenshot* |
| Study Analytics & Heatmap (Desktop · Dark Mode) | *Add screenshot* |
| Flashcards & Interactive Quiz | *Add screenshot* |
| Mobile View (Sidebar Drawer & Cards) | *Add screenshot* |

## Future Improvements

- Complete live Google Gemini API key verification and end-to-end testing of all AI generation flows.
- Wire `FLASK_DEBUG` from `.env` into `app.py` and configure a production WSGI server for deployment.
- Unify the legacy Focus Timer UTC mini-bars with IST (`UTC+05:30`) so all focus views share one timezone.
- Add optional data export (CSV/JSON) and backup/restore controls from Settings.
- Add multi-user authentication if hosting publicly beyond single-student local usage.
