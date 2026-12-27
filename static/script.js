"use strict";

// ========================================
// STUDYMATE AI - HELPER FUNCTIONS
// ========================================

function getElement(id) {
    return document.getElementById(id);
}

function showMessage(element, message, type = "") {
    if (!element) {
        return;
    }

    element.classList.remove("success-message", "error-message");

    if (type === "success") {
        element.classList.add("success-message");
    } else if (type === "error") {
        element.classList.add("error-message");
    }

    element.textContent = message;
}

function formatDateTime(isoString) {
    if (!isoString) {
        return "";
    }

    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) {
        return isoString;
    }

    return parsed.toLocaleString();
}

async function apiRequest(url, options = {}) {
    const response = await fetch(url, options);
    const contentType = response.headers.get("content-type") || "";
    let data = null;

    if (contentType.includes("application/json")) {
        try {
            data = await response.json();
        } catch {
            data = null;
        }
    } else {
        await response.text().catch(() => "");
    }

    if (!response.ok) {
        if (data && typeof data.error === "string" && data.error.trim()) {
            throw new Error(data.error.trim());
        }

        if (response.status >= 500) {
            throw new Error(
                `The server encountered an unexpected error (HTTP ${response.status}). Please try again.`
            );
        }

        throw new Error(
            `Request failed (HTTP ${response.status}). Please check your input and try again.`
        );
    }

    if (data === null) {
        throw new Error("The server returned an unexpected response. Please try again.");
    }

    return data;
}


// ========================================
// 0. DASHBOARD STATS (SQLITE)
// ========================================

function applyDashboardStats(stats) {
    if (!stats) {
        return;
    }

    const total = Number(stats.total_tasks) || 0;
    const completed = Number(stats.completed_tasks) || 0;
    const percent = Number(stats.progress_percent) || 0;
    const focusSessions = Number(stats.focus_sessions_completed) || 0;
    const focusMinutes = Number(stats.total_focus_minutes) || 0;

    getElement("totalTasks").textContent = total;
    getElement("completedTasks").textContent = completed;
    getElement("progressPercent").textContent = percent + "%";
    getElement("progressBar").style.width = percent + "%";

    const sessionsEl = getElement("focusSessions");
    const minutesEl = getElement("focusMinutes");
    if (sessionsEl) {
        sessionsEl.textContent = focusSessions;
    }
    if (minutesEl) {
        minutesEl.textContent = focusMinutes;
    }

    updateFocusSummaryStrip(
        focusSessions,
        focusMinutes,
        Number(stats.today_focus_minutes) || 0
    );

    if (Array.isArray(stats.daily_focus_activity)) {
        renderDailyFocusActivity(stats.daily_focus_activity, stats.today_focus_date);
    }

    if (stats.streak) {
        applyStreakStats(stats.streak);
    }
    if (stats.quiz_performance) {
        applyQuizPerformanceStats(stats.quiz_performance);
    }
    if (stats.weak_topics_summary) {
        applyWeakTopicsSummaryStats(stats.weak_topics_summary);
    }
    if (stats.flashcard_progress) {
        applyFlashcardProgressStats(stats.flashcard_progress);
    }
    if (stats.today_summary) {
        applyTodaySummaryStats(stats.today_summary);
    }
    if (Array.isArray(stats.upcoming_exams)) {
        renderUpcomingExams(stats.upcoming_exams);
    }

    updateWelcomeBanner(stats);
    updateSettingsDbSummary(stats);
}

function getCurrentISTHour() {
    const nowUtcMs = Date.now();
    const istDate = new Date(nowUtcMs + (5.5 * 60 * 60 * 1000));
    return istDate.getUTCHours();
}

function updateWelcomeBanner(stats) {
    const greetingEl = getElement("welcomeGreeting");
    const subtitleEl = getElement("welcomeSubtitle");
    const dateEl = getElement("topbarDate");

    const hour = getCurrentISTHour();
    const timeGreeting = hour < 12 ? "Good morning" : (hour < 17 ? "Good afternoon" : "Good evening");
    if (greetingEl) {
        greetingEl.textContent = `${timeGreeting}! Ready to study?`;
    }
    if (subtitleEl) {
        const pending = Math.max(0, (Number(stats.total_tasks) || 0) - (Number(stats.completed_tasks) || 0));
        const streakCount = stats.streak ? Number(stats.streak.current_streak) || 0 : 0;
        const todayMins = stats.today_summary ? Number(stats.today_summary.focus_minutes) || 0 : 0;
        const parts = [];
        parts.push(pending === 0 ? "All tasks completed" : `${pending} pending ${pending === 1 ? "task" : "tasks"}`);
        if (todayMins > 0) parts.push(`${todayMins} min focused today`);
        if (streakCount > 0) parts.push(`${streakCount}-day streak`);
        subtitleEl.textContent = parts.join(" · ") + ".";
    }
    if (dateEl && stats.streak && stats.streak.today_ist) {
        dateEl.textContent = `IST · ${stats.streak.today_ist}`;
    }
}

function applyTodaySummaryStats(summary) {
    const tasksEl = getElement("todayTasksCompleted");
    const focusEl = getElement("todayFocusMinutes");
    const quizEl = getElement("todayQuizAttempts");
    const cardsEl = getElement("todayFlashcardsReviewed");

    if (tasksEl) tasksEl.textContent = Number(summary.tasks_completed) || 0;
    if (focusEl) focusEl.textContent = `${Number(summary.focus_minutes) || 0} min`;
    if (quizEl) quizEl.textContent = Number(summary.quiz_attempts) || 0;
    if (cardsEl) cardsEl.textContent = Number(summary.flashcards_reviewed) || 0;
}

function renderUpcomingExams(exams) {
    const listEl = getElement("upcomingExamsList");
    if (!listEl) {
        return;
    }
    listEl.replaceChildren();

    if (!exams || exams.length === 0) {
        const empty = document.createElement("div");
        empty.className = "empty-state";
        const icon = document.createElement("span");
        icon.className = "empty-state-icon";
        icon.setAttribute("aria-hidden", "true");
        icon.textContent = "🗓️";
        const text = document.createElement("p");
        text.textContent = "No upcoming exam dates saved yet. Add an exam date in the AI Exam Preparation Assistant.";
        const link = document.createElement("a");
        link.href = "#planner-section";
        link.className = "secondary-button";
        link.textContent = "Create Study Plan";
        empty.append(icon, text, link);
        listEl.appendChild(empty);
        return;
    }

    exams.forEach(exam => {
        const row = document.createElement("div");
        row.className = "exam-item";

        const info = document.createElement("div");
        const title = document.createElement("div");
        title.className = "exam-item-title";
        title.textContent = exam.subjects;
        const meta = document.createElement("div");
        meta.className = "saved-item-meta";
        const parts = [`Exam: ${exam.exam_date}`, `${exam.daily_hours}h/day`];
        if (exam.difficult_subject) parts.push(`Focus: ${exam.difficult_subject}`);
        meta.textContent = parts.join(" · ");
        info.append(title, meta);

        const badge = document.createElement("span");
        const days = exam.days_remaining;
        badge.className = days !== null && days <= 7 ? "exam-countdown soon" : "exam-countdown";
        badge.textContent = days === 0 ? "Today!" : (days === 1 ? "Tomorrow" : `${days} days left`);

        row.append(info, badge);
        listEl.appendChild(row);
    });
}

function updateSettingsDbSummary(stats) {
    const el = getElement("settingsDbSummary");
    if (!el) return;
    const decks = stats.flashcard_progress ? Number(stats.flashcard_progress.total_decks) || 0 : 0;
    const parts = [
        `${Number(stats.total_tasks) || 0} tasks`,
        `${Number(stats.saved_plans) || 0} plans`,
        `${Number(stats.saved_quizzes) || 0} quizzes`,
        `${decks} decks`,
        `${Number(stats.focus_sessions_completed) || 0} focus sessions`,
        `${Number(stats.ai_history_count) || 0} AI entries`
    ];
    el.textContent = parts.join(" · ");
}

function applyStreakStats(streak) {
    const currentEl = getElement("streakCurrent");
    const longestEl = getElement("streakLongest");
    const stripEl = getElement("streakDaysStrip");
    const sidebarStreakEl = getElement("sidebarStreakText");

    const current = Number(streak.current_streak) || 0;
    const longest = Number(streak.longest_streak) || 0;

    if (currentEl) {
        currentEl.textContent = `${current} ${current === 1 ? "day" : "days"}`;
    }
    if (sidebarStreakEl) {
        sidebarStreakEl.textContent = `${current} ${current === 1 ? "day" : "days"} streak`;
    }
    if (longestEl) {
        longestEl.textContent = `Longest: ${longest} ${longest === 1 ? "day" : "days"}`;
    }
    if (stripEl) {
        stripEl.replaceChildren();
        const days = Array.isArray(streak.recent_days) ? streak.recent_days : [];
        days.forEach(day => {
            const box = document.createElement("span");
            box.className = day.active ? "streak-day active" : "streak-day";
            const dayNum = typeof day.date === "string" ? day.date.slice(8, 10) : "?";
            box.textContent = dayNum;
            const actWord = day.activities === 1 ? "activity" : "activities";
            box.title = `${day.date} (IST): ${day.activities || 0} completed ${actWord}`;
            stripEl.appendChild(box);
        });
    }
}

function applyQuizPerformanceStats(perf) {
    const avgEl = getElement("dashQuizAvg");
    const metaEl = getElement("dashQuizMeta");
    const attempts = Number(perf.total_attempts) || 0;

    if (avgEl) {
        avgEl.textContent = perf.average_percentage !== null && perf.average_percentage !== undefined
            ? `${perf.average_percentage}%`
            : "—";
    }
    if (metaEl) {
        const bestText = perf.best_percentage !== null && perf.best_percentage !== undefined
            ? `${perf.best_percentage}%`
            : "—";
        const attemptWord = attempts === 1 ? "attempt" : "attempts";
        metaEl.textContent = `${attempts} ${attemptWord} · Best: ${bestText}`;
    }
}

function applyWeakTopicsSummaryStats(summary) {
    const countEl = getElement("dashWeakCount");
    const metaEl = getElement("dashWeakMeta");
    const weakCount = Number(summary.weak_count) || 0;
    const insufCount = Number(summary.insufficient_data_count) || 0;

    if (countEl) {
        countEl.textContent = weakCount;
    }
    if (metaEl) {
        if (weakCount > 0 && Array.isArray(summary.top_weak_topics) && summary.top_weak_topics.length > 0) {
            metaEl.textContent = "Revise: " + summary.top_weak_topics.map(t => t.topic).join(", ");
        } else if (insufCount > 0) {
            metaEl.textContent = `${insufCount} topic(s) need ≥2 attempts`;
        } else {
            metaEl.textContent = "No weak topics detected";
        }
    }
}

function applyFlashcardProgressStats(progress) {
    const masteryEl = getElement("dashFlashcardsMastery");
    const metaEl = getElement("dashFlashcardsMeta");
    const barEl = getElement("dashFlashcardsBar");

    const total = Number(progress.total_cards) || 0;
    const known = Number(progress.known_cards) || 0;
    const practice = Number(progress.practice_cards) || 0;
    const decks = Number(progress.total_decks) || 0;
    const pct = Number(progress.mastery_percent) || 0;

    if (masteryEl) {
        masteryEl.textContent = `${known} / ${total}`;
    }
    if (metaEl) {
        const deckWord = decks === 1 ? "deck" : "decks";
        metaEl.textContent = `${practice} need practice · ${decks} ${deckWord}`;
    }
    if (barEl) {
        barEl.style.width = `${pct}%`;
    }
}

function updateFocusSummaryStrip(totalSessions, totalMinutes, todayMinutes) {
    const totalSessionsEl = getElement("focusSummaryTotalSessions");
    const totalMinutesEl = getElement("focusSummaryTotalMinutes");
    const todayMinutesEl = getElement("focusSummaryTodayMinutes");

    if (totalSessionsEl) {
        totalSessionsEl.textContent = totalSessions;
    }
    if (totalMinutesEl) {
        totalMinutesEl.textContent = `${totalMinutes} min`;
    }
    if (todayMinutesEl) {
        todayMinutesEl.textContent = `${todayMinutes} min`;
    }
}

function renderDailyFocusActivity(dailyActivity, todayDateStr) {
    const chartEl = getElement("dailyFocusChart");
    if (!chartEl) {
        return;
    }

    chartEl.replaceChildren();
    const activityList = Array.isArray(dailyActivity) ? dailyActivity : [];

    if (activityList.length === 0) {
        const empty = document.createElement("p");
        empty.className = "empty-message";
        empty.textContent = "No completed focus sessions yet. Finish a focus timer to track daily activity.";
        chartEl.appendChild(empty);
        return;
    }

    const byDate = new Map();
    activityList.forEach(item => {
        if (item && item.date) {
            byDate.set(item.date, {
                date: item.date,
                sessions: Number(item.sessions) || 0,
                minutes: Number(item.minutes) || 0
            });
        }
    });

    const baseDate = todayDateStr ? new Date(todayDateStr + "T00:00:00Z") : new Date();
    const rows = [];
    const seen = new Set();

    for (let offset = 0; offset < 7; offset += 1) {
        const d = new Date(baseDate);
        d.setUTCDate(baseDate.getUTCDate() - offset);
        const key = d.toISOString().slice(0, 10);
        seen.add(key);
        rows.push(byDate.get(key) || { date: key, sessions: 0, minutes: 0 });
    }

    activityList.forEach(item => {
        if (item && item.date && !seen.has(item.date)) {
            rows.push({
                date: item.date,
                sessions: Number(item.sessions) || 0,
                minutes: Number(item.minutes) || 0
            });
        }
    });

    const maxMinutes = Math.max(1, ...rows.map(row => row.minutes));

    rows.forEach(entry => {
        const row = document.createElement("div");
        row.className = "daily-focus-row";

        const dateLabel = document.createElement("span");
        dateLabel.className = "daily-focus-date";
        dateLabel.textContent = entry.date;

        const track = document.createElement("div");
        track.className = "daily-focus-track";

        const fill = document.createElement("div");
        fill.className = "daily-focus-fill";
        fill.style.width = entry.minutes > 0
            ? `${Math.max(6, Math.round((entry.minutes / maxMinutes) * 100))}%`
            : "0%";
        track.appendChild(fill);

        const valueLabel = document.createElement("span");
        valueLabel.className = "daily-focus-value";
        const sessionWord = entry.sessions === 1 ? "session" : "sessions";
        valueLabel.textContent = `${entry.minutes} min · ${entry.sessions} ${sessionWord}`;

        row.append(dateLabel, track, valueLabel);
        chartEl.appendChild(row);
    });
}

async function refreshDashboard() {
    try {
        const stats = await apiRequest("/api/dashboard");
        applyDashboardStats(stats);
    } catch (error) {
        console.error("Could not load dashboard stats:", error);
    }
    if (typeof loadAnalytics === "function") {
        loadAnalytics();
    }
}


// ========================================
// 1. DAILY STUDY TASKS (SQLITE)
// ========================================

const taskForm = getElement("taskForm");
const taskInput = getElement("taskInput");
const taskSubject = getElement("taskSubject");
const taskPriority = getElement("taskPriority");
const taskDueDate = getElement("taskDueDate");
const addTaskButton = getElement("addTaskButton");
const taskList = getElement("taskList");
const taskMessage = getElement("taskMessage");

let studyTasks = [];
let editingTaskId = null;
let taskCreateInFlight = false;

function updateTaskProgressLocal() {
    const total = studyTasks.length;
    const completed = studyTasks.filter(task => task.completed).length;
    const percentage = total > 0 ? Math.round((completed / total) * 100) : 0;

    getElement("totalTasks").textContent = total;
    getElement("completedTasks").textContent = completed;
    getElement("progressPercent").textContent = percentage + "%";
    getElement("progressBar").style.width = percentage + "%";
}

function createTaskBadge(text, extraClass = "") {
    const badge = document.createElement("span");
    badge.className = extraClass ? `task-badge ${extraClass}` : "task-badge";
    badge.textContent = text;
    return badge;
}

function buildTaskEditRow(task) {
    const form = document.createElement("form");
    form.className = "task-edit-form";

    const titleEdit = document.createElement("input");
    titleEdit.type = "text";
    titleEdit.value = task.title;
    titleEdit.maxLength = 150;
    titleEdit.required = true;
    titleEdit.setAttribute("aria-label", "Edit task title");

    const metaRow = document.createElement("div");
    metaRow.className = "task-edit-meta";

    const subjectEdit = document.createElement("input");
    subjectEdit.type = "text";
    subjectEdit.value = task.subject || "";
    subjectEdit.maxLength = 80;
    subjectEdit.placeholder = "Subject (optional)";
    subjectEdit.setAttribute("aria-label", "Edit task subject");

    const priorityEdit = document.createElement("select");
    priorityEdit.setAttribute("aria-label", "Edit task priority");
    [
        ["low", "Low Priority"],
        ["medium", "Medium Priority"],
        ["high", "High Priority"]
    ].forEach(([val, labelText]) => {
        const option = document.createElement("option");
        option.value = val;
        option.textContent = labelText;
        if (task.priority === val) {
            option.selected = true;
        }
        priorityEdit.appendChild(option);
    });

    const dueEdit = document.createElement("input");
    dueEdit.type = "date";
    dueEdit.value = task.due_date || "";
    dueEdit.setAttribute("aria-label", "Edit task due date");

    metaRow.append(subjectEdit, priorityEdit, dueEdit);

    const buttons = document.createElement("div");
    buttons.className = "task-edit-buttons";

    const saveBtn = document.createElement("button");
    saveBtn.type = "submit";
    saveBtn.className = "primary-button";
    saveBtn.textContent = "Save";

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "secondary-button";
    cancelBtn.textContent = "Cancel";
    cancelBtn.addEventListener("click", () => {
        editingTaskId = null;
        renderTasks();
    });

    buttons.append(saveBtn, cancelBtn);
    form.append(titleEdit, metaRow, buttons);

    form.addEventListener("submit", async event => {
        event.preventDefault();
        const nextTitle = titleEdit.value.trim();
        if (!nextTitle) {
            showMessage(taskMessage, "Task title cannot be empty.", "error");
            titleEdit.focus();
            return;
        }

        saveBtn.disabled = true;
        try {
            const data = await apiRequest(`/api/tasks/${task.id}`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    title: nextTitle,
                    subject: subjectEdit.value.trim(),
                    priority: priorityEdit.value,
                    due_date: dueEdit.value || null
                })
            });

            studyTasks = studyTasks.map(item =>
                item.id === task.id ? data.task : item
            );
            editingTaskId = null;
            renderTasks();
            showMessage(taskMessage, "Task updated.", "success");
            refreshDashboard();
        } catch (error) {
            showMessage(taskMessage, error.message, "error");
        } finally {
            saveBtn.disabled = false;
        }
    });

    return form;
}

function renderTasks() {
    taskList.replaceChildren();

    if (studyTasks.length === 0) {
        const empty = document.createElement("p");
        empty.className = "empty-message";
        empty.textContent = "No tasks yet. Add your first study goal above!";
        taskList.appendChild(empty);
    }

    studyTasks.forEach(task => {
        const row = document.createElement("div");
        row.className = "study-task";

        if (task.completed) {
            row.classList.add("completed");
        }

        if (editingTaskId === task.id) {
            row.appendChild(buildTaskEditRow(task));
            taskList.appendChild(row);
            return;
        }

        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.checked = task.completed;
        checkbox.setAttribute("aria-label", "Mark " + task.title + " as completed");

        checkbox.addEventListener("change", async () => {
            const nextCompleted = checkbox.checked;
            checkbox.disabled = true;
            try {
                const data = await apiRequest(`/api/tasks/${task.id}`, {
                    method: "PATCH",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ completed: nextCompleted })
                });

                studyTasks = studyTasks.map(item =>
                    item.id === task.id ? data.task : item
                );
                row.classList.toggle("completed", data.task.completed);
                updateTaskProgressLocal();
                refreshDashboard();
            } catch (error) {
                checkbox.checked = !nextCompleted;
                showMessage(taskMessage, error.message, "error");
            } finally {
                checkbox.disabled = false;
            }
        });

        const content = document.createElement("div");
        content.className = "task-content";

        const titleSpan = document.createElement("span");
        titleSpan.className = "task-title-text";
        titleSpan.textContent = task.title;
        content.appendChild(titleSpan);

        if (task.subject || (task.priority && task.priority !== "medium") || task.due_date) {
            const badges = document.createElement("div");
            badges.className = "task-badges";

            if (task.subject) {
                badges.appendChild(createTaskBadge(task.subject));
            }
            if (task.priority === "high") {
                badges.appendChild(createTaskBadge("High", "priority-high"));
            } else if (task.priority === "low") {
                badges.appendChild(createTaskBadge("Low", "priority-low"));
            }
            if (task.due_date) {
                badges.appendChild(createTaskBadge("Due " + task.due_date));
            }

            content.appendChild(badges);
        }

        const actions = document.createElement("div");
        actions.className = "task-actions";

        const editButton = document.createElement("button");
        editButton.type = "button";
        editButton.className = "edit-task";
        editButton.textContent = "✎";
        editButton.setAttribute("aria-label", "Edit " + task.title);
        editButton.addEventListener("click", () => {
            editingTaskId = task.id;
            renderTasks();
        });

        const deleteButton = document.createElement("button");
        deleteButton.type = "button";
        deleteButton.className = "delete-task";
        deleteButton.textContent = "✕";
        deleteButton.setAttribute("aria-label", "Delete " + task.title);
        deleteButton.addEventListener("click", async () => {
            deleteButton.disabled = true;
            try {
                await apiRequest(`/api/tasks/${task.id}`, { method: "DELETE" });
                studyTasks = studyTasks.filter(item => item.id !== task.id);
                renderTasks();
                showMessage(taskMessage, "Task deleted.", "success");
                refreshDashboard();
            } catch (error) {
                showMessage(taskMessage, error.message, "error");
            } finally {
                deleteButton.disabled = false;
            }
        });

        actions.append(editButton, deleteButton);
        row.append(checkbox, content, actions);
        taskList.appendChild(row);
    });

    updateTaskProgressLocal();
}

async function migrateLegacyLocalTasksIfNeeded() {
    try {
        if (localStorage.getItem("studymateTasksMigrated") === "true") {
            return false;
        }
        const raw = localStorage.getItem("studymateTasks");
        if (!raw) {
            return false;
        }
        const stored = JSON.parse(raw);
        if (!Array.isArray(stored) || stored.length === 0) {
            return false;
        }

        for (const item of stored) {
            if (!item || typeof item.text !== "string" || !item.text.trim()) {
                continue;
            }
            try {
                const created = await apiRequest("/api/tasks", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ title: item.text.trim().slice(0, 150) })
                });
                if (item.completed === true && created.task) {
                    await apiRequest(`/api/tasks/${created.task.id}`, {
                        method: "PATCH",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ completed: true })
                    });
                }
            } catch (err) {
                console.warn("Skipping legacy task migration item:", err);
            }
        }

        localStorage.setItem("studymateTasksMigrated", "true");
        return true;
    } catch (error) {
        console.warn("Could not migrate legacy tasks:", error);
        return false;
    }
}

async function loadTasks() {
    try {
        let data = await apiRequest("/api/tasks");
        studyTasks = Array.isArray(data.tasks) ? data.tasks : [];

        if (studyTasks.length === 0) {
            const migrated = await migrateLegacyLocalTasksIfNeeded();
            if (migrated) {
                data = await apiRequest("/api/tasks");
                studyTasks = Array.isArray(data.tasks) ? data.tasks : [];
            }
        }

        renderTasks();
        refreshDashboard();
    } catch (error) {
        console.error("Could not load tasks:", error);
        showMessage(taskMessage, "Unable to load saved tasks. " + error.message, "error");
        renderTasks();
    }
}

taskForm.addEventListener("submit", async function (event) {
    event.preventDefault();

    if (taskCreateInFlight) {
        return;
    }

    const title = taskInput.value.trim();

    if (!title) {
        showMessage(taskMessage, "Please enter a study task.", "error");
        taskInput.focus();
        return;
    }

    taskCreateInFlight = true;
    if (addTaskButton) {
        addTaskButton.disabled = true;
    }

    try {
        const data = await apiRequest("/api/tasks", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                title: title,
                subject: taskSubject ? taskSubject.value.trim() : "",
                priority: taskPriority ? taskPriority.value : "medium",
                due_date: taskDueDate && taskDueDate.value ? taskDueDate.value : null
            })
        });

        studyTasks.push(data.task);
        renderTasks();

        taskInput.value = "";
        if (taskSubject) {
            taskSubject.value = "";
        }
        if (taskPriority) {
            taskPriority.value = "medium";
        }
        if (taskDueDate) {
            taskDueDate.value = "";
        }

        showMessage(taskMessage, "✅ Task saved successfully!", "success");
        refreshDashboard();
        taskInput.focus();
    } catch (error) {
        showMessage(taskMessage, error.message, "error");
    } finally {
        taskCreateInFlight = false;
        if (addTaskButton) {
            addTaskButton.disabled = false;
        }
    }
});

loadTasks();
refreshDashboard();


// ========================================
// 2. DARK MODE
// ========================================

const themeButton = getElement("themeButton");
const settingsLightBtn = getElement("settingsLightBtn");
const settingsDarkBtn = getElement("settingsDarkBtn");

function applyTheme(isDark) {
    document.body.classList.toggle("dark-mode", isDark);

    if (themeButton) {
        themeButton.textContent = isDark ? "☀️ Light Mode" : "🌙 Dark Mode";
        themeButton.setAttribute("aria-pressed", String(isDark));
    }
    if (settingsLightBtn) {
        settingsLightBtn.setAttribute("aria-pressed", String(!isDark));
    }
    if (settingsDarkBtn) {
        settingsDarkBtn.setAttribute("aria-pressed", String(isDark));
    }

    try {
        localStorage.setItem("studymateDarkMode", String(isDark));
    } catch (error) {
        console.warn("Theme preference could not be saved.");
    }
}

let initialDarkMode = false;

try {
    initialDarkMode = localStorage.getItem("studymateDarkMode") === "true";
} catch (error) {
    initialDarkMode = false;
}

applyTheme(initialDarkMode);

if (themeButton) {
    themeButton.addEventListener("click", () => {
        const isDark = document.body.classList.contains("dark-mode");
        applyTheme(!isDark);
    });
}
if (settingsLightBtn) {
    settingsLightBtn.addEventListener("click", () => applyTheme(false));
}
if (settingsDarkBtn) {
    settingsDarkBtn.addEventListener("click", () => applyTheme(true));
}

const motionStatusEl = getElement("settingsMotionStatus");
if (motionStatusEl && window.matchMedia) {
    const prefersReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    motionStatusEl.textContent = prefersReduced ? "Reduced motion active" : "Standard motion";
}


// ========================================
// 3. POMODORO TIMER (SQLITE RECORDING)
// ========================================

const timerDisplay = getElement("timerDisplay");
const timerMessage = getElement("timerMessage");

let selectedMode = "focus";
let selectedMinutes = 25;
let remainingSeconds = 25 * 60;
let timerInterval = null;
let timerEndTime = null;

function setTimerMessage(message, isComplete = false) {
    timerMessage.classList.toggle("timer-complete", isComplete);
    timerMessage.textContent = message;
}

function updateTimerDisplay() {
    const minutes = Math.floor(remainingSeconds / 60);
    const seconds = remainingSeconds % 60;

    timerDisplay.textContent =
        String(minutes).padStart(2, "0") +
        ":" +
        String(seconds).padStart(2, "0");
}

function stopTimer() {
    if (timerInterval !== null) {
        clearInterval(timerInterval);
        timerInterval = null;
    }

    timerEndTime = null;
}

async function recordFocusSession(durationMinutes, sessionType) {
    try {
        await apiRequest("/api/focus-sessions", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                duration_minutes: durationMinutes,
                session_type: sessionType,
                completed: true
            })
        });
        await refreshDashboard();
        await loadFocusHistory();
        return true;
    } catch (error) {
        console.error("Could not save focus session:", error);
        return false;
    }
}

async function loadFocusHistory() {
    const listEl = getElement("focusHistoryList");
    const msgEl = getElement("focusHistoryMessage");
    const panelEl = getElement("focusHistoryPanel");

    try {
        const data = await apiRequest("/api/focus-sessions?days=7&limit=50");
        const sessions = Array.isArray(data.focus_sessions) ? data.focus_sessions : [];
        const summary = data.summary || {};

        updateFocusSummaryStrip(
            Number(summary.total_sessions) || 0,
            Number(summary.total_minutes) || 0,
            Number(summary.today_minutes) || 0
        );
        renderDailyFocusActivity(
            data.daily_activity || summary.daily_activity || [],
            summary.today_date
        );

        if (!listEl || !msgEl || (panelEl && panelEl.hidden)) {
            return;
        }

        listEl.replaceChildren();
        if (sessions.length === 0) {
            showMessage(msgEl, "No focus or break sessions recorded yet.");
            return;
        }

        showMessage(msgEl, "");
        sessions.forEach(session => {
            const item = document.createElement("div");
            item.className = "saved-item";

            const header = document.createElement("div");
            header.className = "saved-item-header";

            const info = document.createElement("div");
            const title = document.createElement("div");
            title.className = "saved-item-title";
            const typeLabel = session.session_type === "focus" ? "🎯 Focus Session" : "☕ Break Session";
            title.textContent = `${typeLabel} · ${session.duration_minutes} min`;

            const meta = document.createElement("div");
            meta.className = "saved-item-meta";
            const statusText = session.completed ? "Completed" : "Incomplete";
            meta.textContent = `${statusText} · ${formatDateTime(session.created_at)}`;

            info.append(title, meta);

            const badge = document.createElement("span");
            badge.className = session.session_type === "focus"
                ? "task-badge"
                : "task-badge priority-low";
            badge.textContent = session.session_type === "focus" ? "Focus" : "Break";

            header.append(info, badge);
            item.appendChild(header);
            listEl.appendChild(item);
        });
    } catch (error) {
        if (msgEl && panelEl && !panelEl.hidden) {
            showMessage(msgEl, "Unable to load focus history. " + error.message, "error");
        }
        console.error("Could not load focus history:", error);
    }
}

const toggleFocusHistoryButton = getElement("toggleFocusHistoryButton");
if (toggleFocusHistoryButton) {
    toggleFocusHistoryButton.addEventListener("click", () => {
        const panel = getElement("focusHistoryPanel");
        const willShow = panel.hidden;
        panel.hidden = !willShow;
        toggleFocusHistoryButton.textContent = willShow ? "Hide Focus History" : "🕒 View Focus History";
        if (willShow) {
            loadFocusHistory();
        }
    });
}

function tickTimer() {
    if (timerEndTime === null) {
        return;
    }

    remainingSeconds = Math.max(
        0,
        Math.ceil((timerEndTime - Date.now()) / 1000)
    );

    updateTimerDisplay();

    if (remainingSeconds <= 0) {
        const finishedMode = selectedMode;
        const finishedMinutes = selectedMinutes;

        stopTimer();

        if (finishedMode === "focus") {
            setTimerMessage(
                "🎉 Focus session complete! Great work — take a short break and recharge.",
                true
            );
        } else {
            setTimerMessage(
                "⏰ Break is over! Ready to jump back into a focus session?",
                true
            );
        }

        recordFocusSession(finishedMinutes, finishedMode).then(saved => {
            if (!timerMessage.classList.contains("timer-complete")) {
                return;
            }
            if (saved && finishedMode === "focus") {
                timerMessage.textContent =
                    "🎉 Focus session complete and saved to your dashboard! Take a short break.";
            } else if (!saved) {
                timerMessage.textContent +=
                    " (Could not save this session to the database.)";
            }
        });
    }
}

function startTimer() {
    if (timerInterval !== null) {
        return;
    }

    if (remainingSeconds <= 0) {
        remainingSeconds = selectedMinutes * 60;
    }

    timerEndTime = Date.now() + remainingSeconds * 1000;

    setTimerMessage(
        selectedMode === "focus"
            ? "Stay focused. You can do this!"
            : "Break time — step back and relax."
    );

    timerInterval = setInterval(tickTimer, 250);
    tickTimer();
}

function pauseTimer() {
    if (timerInterval === null) {
        return;
    }

    tickTimer();

    if (timerInterval !== null) {
        stopTimer();
        setTimerMessage("Timer paused. Resume when you are ready.");
    }
}

function resetTimer() {
    stopTimer();
    remainingSeconds = selectedMinutes * 60;
    updateTimerDisplay();
    setTimerMessage("Timer reset. Ready to begin?");
}

getElement("startTimer").addEventListener("click", startTimer);
getElement("pauseTimer").addEventListener("click", pauseTimer);
getElement("resetTimer").addEventListener("click", resetTimer);

document.querySelectorAll(".timer-mode").forEach(button => {
    button.addEventListener("click", () => {
        stopTimer();

        document.querySelectorAll(".timer-mode").forEach(mode => {
            mode.classList.remove("active");
        });

        button.classList.add("active");

        selectedMinutes = Number(button.dataset.minutes);
        selectedMode = button.dataset.mode || (selectedMinutes === 25 ? "focus" : "break");
        remainingSeconds = selectedMinutes * 60;

        updateTimerDisplay();

        setTimerMessage(
            selectedMode === "focus"
                ? "Focus session selected. Ready to study?"
                : "Break selected. Relax and recharge!"
        );
    });
});

updateTimerDisplay();


// ========================================
// 4. BASIC MARKDOWN RESPONSE FORMATTER
// ========================================

function renderAIResponse(container, markdown) {
    container.classList.remove("success-message", "error-message");
    container.replaceChildren();

    const content = document.createElement("div");
    content.className = "ai-response-content";

    const toolbar = document.createElement("div");
    toolbar.className = "ai-response-toolbar";
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "copy-response-btn";
    copyBtn.textContent = "📋 Copy";
    copyBtn.addEventListener("click", async () => {
        try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
                await navigator.clipboard.writeText(markdown);
                copyBtn.textContent = "✓ Copied";
            } else {
                copyBtn.textContent = "Copy unavailable";
            }
        } catch {
            copyBtn.textContent = "Copy failed";
        }
        setTimeout(() => { copyBtn.textContent = "📋 Copy"; }, 1800);
    });
    toolbar.appendChild(copyBtn);
    content.appendChild(toolbar);

    const lines = markdown.split("\n");

    let list = null;
    let table = null;
    let tableBody = null;

    function closeList() {
        if (list) {
            content.appendChild(list);
            list = null;
        }
    }

    function closeTable() {
        if (table) {
            const wrapper = document.createElement("div");
            wrapper.className = "ai-table-wrapper";
            wrapper.appendChild(table);
            content.appendChild(wrapper);

            table = null;
            tableBody = null;
        }
    }

    function inlineFormat(text) {
        const fragment = document.createDocumentFragment();
        const pattern = /(\*\*.+?\*\*|\*.+?\*|`.+?`)/g;
        let lastIndex = 0;

        for (const match of text.matchAll(pattern)) {
            fragment.appendChild(
                document.createTextNode(text.slice(lastIndex, match.index))
            );

            const token = match[0];
            let element;

            if (token.startsWith("**")) {
                element = document.createElement("strong");
                element.textContent = token.slice(2, -2);
            } else if (token.startsWith("`")) {
                element = document.createElement("code");
                element.textContent = token.slice(1, -1);
            } else {
                element = document.createElement("em");
                element.textContent = token.slice(1, -1);
            }

            fragment.appendChild(element);
            lastIndex = match.index + token.length;
        }

        fragment.appendChild(document.createTextNode(text.slice(lastIndex)));
        return fragment;
    }

    function addFormattedText(element, text) {
        element.appendChild(inlineFormat(text));
    }

    for (const rawLine of lines) {
        const line = rawLine.trim();

        if (!line) {
            closeList();
            closeTable();
            continue;
        }

        if (/^[-*_]{3,}$/.test(line)) {
            closeList();
            closeTable();
            continue;
        }

        const headingMatch = line.match(/^(#{1,3})\s+(.+)$/);

        if (headingMatch) {
            closeList();
            closeTable();

            const level = headingMatch[1].length;
            const heading = document.createElement(
                level === 1 ? "h2" :
                level === 2 ? "h3" : "h4"
            );

            addFormattedText(heading, headingMatch[2]);
            content.appendChild(heading);
            continue;
        }

        if (line.includes("|")) {
            closeList();

            const cells = line
                .split("|")
                .map(cell => cell.trim())
                .filter(Boolean);

            if (
                cells.length > 0 &&
                cells.every(cell => /^:?-{2,}:?$/.test(cell))
            ) {
                continue;
            }

            if (!table) {
                table = document.createElement("table");
                table.className = "ai-table";

                const head = document.createElement("thead");
                const row = document.createElement("tr");

                cells.forEach(cell => {
                    const th = document.createElement("th");
                    addFormattedText(th, cell);
                    row.appendChild(th);
                });

                head.appendChild(row);
                table.appendChild(head);

                tableBody = document.createElement("tbody");
                table.appendChild(tableBody);
            } else {
                const row = document.createElement("tr");

                cells.forEach(cell => {
                    const td = document.createElement("td");
                    addFormattedText(td, cell);
                    row.appendChild(td);
                });

                tableBody.appendChild(row);
            }

            continue;
        }

        closeTable();

        const bullet = line.match(/^[-*•]\s+(.+)$/);
        const numbered = line.match(/^\d+[.)]\s+(.+)$/);

        if (bullet || numbered) {
            const type = bullet ? "ul" : "ol";

            if (list && list.tagName.toLowerCase() !== type) {
                closeList();
            }

            if (!list) {
                list = document.createElement(type);
            }

            const li = document.createElement("li");
            addFormattedText(li, (bullet || numbered)[1]);
            list.appendChild(li);
            continue;
        }

        closeList();

        const paragraph = document.createElement("p");
        addFormattedText(paragraph, line);
        content.appendChild(paragraph);
    }

    closeList();
    closeTable();
    container.appendChild(content);
}


// ========================================
// 5. GEMINI API CONNECTION
// ========================================

const MAX_PROMPT_LENGTH = 20000;
const AI_BUTTON_IDS = ["planButton", "askButton", "quizButton", "summaryButton", "generateFlashcardsButton"];
let aiRequestInFlight = false;
let currentQuizId = null;
let activeInteractiveQuiz = null;
let activeQuizSelections = [];
let activeQuizSubmitted = false;

function setAIButtonsDisabled(disabled) {
    AI_BUTTON_IDS.forEach(id => {
        const btn = getElement(id);
        if (btn) {
            btn.disabled = disabled;
        }
    });
}

async function askGemini(prompt, feature, resultElement, button, metadata = null) {
    if (aiRequestInFlight) {
        return null;
    }

    const trimmedPrompt = typeof prompt === "string" ? prompt.trim() : "";

    if (!trimmedPrompt) {
        showMessage(resultElement, "Please enter some information first.", "error");
        return null;
    }

    if (trimmedPrompt.length > MAX_PROMPT_LENGTH) {
        showMessage(
            resultElement,
            `Your input is too long. Please keep it under ${MAX_PROMPT_LENGTH.toLocaleString()} characters.`,
            "error"
        );
        return null;
    }

    const originalText = button.textContent;

    aiRequestInFlight = true;
    setAIButtonsDisabled(true);
    button.classList.add("is-loading");
    button.textContent = "Generating...";

    showMessage(resultElement, "✨ StudyMate AI is preparing your answer...");

    try {
        const body = { prompt: trimmedPrompt, feature: feature };
        if (metadata) {
            body.metadata = metadata;
        }

        const data = await apiRequest("/api/ai", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body)
        });

        if (!data || typeof data.answer !== "string" || !data.answer.trim()) {
            throw new Error(
                "The server returned an unexpected or empty response. Please try again."
            );
        }

        renderAIResponse(resultElement, data.answer);
        refreshDashboard();

        const historyPanel = getElement("historyPanel");
        if (historyPanel && !historyPanel.hidden) {
            loadAIHistory();
        }

        if (feature === "tutor") {
            const tutorHistoryPanel = getElement("tutorHistoryPanel");
            if (tutorHistoryPanel && !tutorHistoryPanel.hidden) {
                loadTutorHistory();
            }
        }

        return data;

    } catch (error) {
        console.error("StudyMate AI error:", error);

        const friendlyMessage = error instanceof TypeError
            ? "Could not reach the server. Check that StudyMate AI is running and try again."
            : error.message;

        showMessage(
            resultElement,
            "Unable to generate an answer. " + friendlyMessage,
            "error"
        );
        return null;

    } finally {
        aiRequestInFlight = false;
        setAIButtonsDisabled(false);
        button.classList.remove("is-loading");
        button.textContent = originalText;
    }
}


// Study Planner
getElement("planButton").addEventListener("click", async () => {
    const subjectsInput = getElement("subjects");
    const hoursInput = getElement("hours");
    const planResult = getElement("planResult");

    const subjects = subjectsInput.value.trim();
    const examDate = getElement("examDate").value;
    const hoursRaw = hoursInput.value.trim();
    const hours = Number(hoursRaw);
    const difficult = getElement("difficult").value.trim();

    if (!subjects) {
        showMessage(planResult, "Please enter your subjects first.", "error");
        subjectsInput.focus();
        return;
    }

    if (
        hoursRaw === "" ||
        !Number.isFinite(hours) ||
        !Number.isInteger(hours) ||
        hours < 1 ||
        hours > 16
    ) {
        showMessage(
            planResult,
            "Please enter whole study hours between 1 and 16.",
            "error"
        );
        hoursInput.focus();
        return;
    }

    const prompt = `
Create a personalized study plan.

Subjects: ${subjects}
Exam date: ${examDate || "Not specified"}
Available hours per day: ${hours}
Most difficult subject: ${difficult || "Not specified"}

Provide:
1. A practical daily study schedule.
2. Study periods and breaks.
3. Priority topics.
4. Revision sessions.
5. Exam preparation tips.

Use simple English and a readable timetable.
`;

    const data = await askGemini(
        prompt,
        "planner",
        planResult,
        getElement("planButton"),
        {
            subjects,
            exam_date: examDate || null,
            daily_hours: hours,
            difficult_subject: difficult
        }
    );

    if (data && data.study_plan) {
        renderStudyPlanResult(planResult, data.study_plan, data.tips || null);
    }

    const savedPlansPanel = getElement("savedPlansPanel");
    if (data && savedPlansPanel && !savedPlansPanel.hidden) {
        loadSavedPlans();
    }
});


// AI Exam Prep Structured Plan Renderer
function renderStudyPlanResult(container, plan, tips = null) {
    if (!container || !plan) {
        return;
    }

    const hasStructured = Boolean(
        (plan.strategy && plan.strategy.trim()) ||
        (Array.isArray(plan.timetable) && plan.timetable.length > 0)
    );

    if (!hasStructured) {
        renderAIResponse(container, plan.generated_plan || "");
        return;
    }

    container.classList.remove("success-message", "error-message");
    container.replaceChildren();

    const wrapper = document.createElement("div");
    wrapper.className = "ai-response-content";

    const heading = document.createElement("h3");
    heading.textContent = "Exam Preparation Strategy";
    wrapper.appendChild(heading);

    const metaRow = document.createElement("div");
    metaRow.className = "plan-meta-row";
    metaRow.appendChild(createTaskBadge(plan.subjects));
    metaRow.appendChild(createTaskBadge(`${plan.daily_hours}h/day`));
    if (plan.exam_date) {
        metaRow.appendChild(createTaskBadge(`Exam: ${plan.exam_date}`));
    }
    if (plan.difficult_subject) {
        metaRow.appendChild(createTaskBadge(`Priority: ${plan.difficult_subject}`, "priority-high"));
    }
    wrapper.appendChild(metaRow);

    if (plan.strategy && plan.strategy.trim()) {
        const stratBox = document.createElement("div");
        stratBox.className = "plan-strategy-box";
        const strong = document.createElement("strong");
        strong.textContent = "Strategy: ";
        stratBox.append(strong, document.createTextNode(plan.strategy));
        wrapper.appendChild(stratBox);
    }

    if (Array.isArray(plan.timetable) && plan.timetable.length > 0) {
        const tableHeading = document.createElement("h3");
        tableHeading.textContent = "Subject-wise Timetable";
        wrapper.appendChild(tableHeading);

        const tableWrap = document.createElement("div");
        tableWrap.className = "ai-table-wrapper";

        const table = document.createElement("table");
        table.className = "ai-table";

        const thead = document.createElement("thead");
        const headRow = document.createElement("tr");
        ["Day", "Subject", "Focus", "Hours", "Priority"].forEach(label => {
            const th = document.createElement("th");
            th.textContent = label;
            headRow.appendChild(th);
        });
        thead.appendChild(headRow);
        table.appendChild(thead);

        const tbody = document.createElement("tbody");
        plan.timetable.forEach(item => {
            const tr = document.createElement("tr");
            const tdDay = document.createElement("td");
            tdDay.textContent = item.day || "—";
            const tdSubject = document.createElement("td");
            tdSubject.textContent = item.subject || "—";
            const tdFocus = document.createElement("td");
            tdFocus.textContent = item.focus || "—";
            const tdHours = document.createElement("td");
            tdHours.textContent = item.duration_hours !== null && item.duration_hours !== undefined
                ? `${item.duration_hours}h`
                : "—";
            const tdPriority = document.createElement("td");
            const p = (item.priority || "medium").toLowerCase();
            const badge = createTaskBadge(
                p.charAt(0).toUpperCase() + p.slice(1),
                p === "high" ? "priority-high" : (p === "low" ? "priority-low" : "")
            );
            tdPriority.appendChild(badge);
            tr.append(tdDay, tdSubject, tdFocus, tdHours, tdPriority);
            tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        tableWrap.appendChild(table);
        wrapper.appendChild(tableWrap);
    }

    if (Array.isArray(tips) && tips.length > 0) {
        const tipsHeading = document.createElement("h3");
        tipsHeading.textContent = "Exam Tips";
        wrapper.appendChild(tipsHeading);
        const ul = document.createElement("ul");
        tips.forEach(tip => {
            const li = document.createElement("li");
            li.textContent = String(tip);
            ul.appendChild(li);
        });
        wrapper.appendChild(ul);
    }

    container.appendChild(wrapper);
}


// AI Tutor
getElement("askButton").addEventListener("click", () => {
    const questionInput = getElement("question");
    const question = questionInput.value.trim();
    const tutorResult = getElement("tutorResult");

    if (!question) {
        showMessage(tutorResult, "Please enter a question for the AI tutor.", "error");
        questionInput.focus();
        return;
    }

    askGemini(question, "tutor", tutorResult, getElement("askButton"));
});


// Quiz Generator
getElement("quizButton").addEventListener("click", async () => {
    const topicInput = getElement("quizTopic");
    const topic = topicInput.value.trim();
    const quizResult = getElement("quizResult");
    const scoreBar = getElement("quizScoreBar");

    if (!topic) {
        showMessage(quizResult, "Please enter a quiz topic first.", "error");
        topicInput.focus();
        return;
    }

    const prompt = `
Create five multiple-choice questions about ${topic}.

For each question:
- Provide four options.
- Identify the correct answer.
- Give a short explanation.

Use simple language appropriate for a college student.
`;

    const data = await askGemini(
        prompt,
        "quiz",
        quizResult,
        getElement("quizButton"),
        { topic }
    );

    if (data && data.quiz_id) {
        currentQuizId = data.quiz_id;
        const quizObj = data.quiz || null;
        const interactiveQs = quizObj ? extractInteractiveQuestions(quizObj) : null;

        if (interactiveQs) {
            startInteractiveQuiz(quizObj);
        } else {
            const interactiveContainer = getElement("interactiveQuizContainer");
            if (interactiveContainer) {
                interactiveContainer.hidden = true;
                interactiveContainer.replaceChildren();
            }
            if (scoreBar) {
                scoreBar.hidden = false;
                getElement("quizScoreInput").value = "";
                showMessage(getElement("quizScoreMessage"), "");
            }
        }

        const savedQuizzesPanel = getElement("savedQuizzesPanel");
        if (savedQuizzesPanel && !savedQuizzesPanel.hidden) {
            loadSavedQuizzes();
        }
    }
});


// Notes Summarizer
getElement("summaryButton").addEventListener("click", () => {
    const notesInput = getElement("notes");
    const notes = notesInput.value.trim();
    const summaryResult = getElement("summaryResult");

    if (!notes) {
        showMessage(summaryResult, "Please paste your study notes first.", "error");
        notesInput.focus();
        return;
    }

    const prompt = `
Summarize these study notes for exam revision.

Include:
1. A short summary.
2. Important concepts and definitions.
3. Key revision points.
4. A few practice questions.

Use only information supported by the supplied notes.

NOTES:
${notes}
`;

    askGemini(prompt, "summary", summaryResult, getElement("summaryButton"));
});


// ========================================
// 6. SAVED STUDY PLANS, QUIZZES & AI HISTORY
// ========================================

async function loadSavedPlans() {
    const listEl = getElement("savedPlansList");
    const msgEl = getElement("savedPlansMessage");
    if (!listEl || !msgEl) {
        return;
    }

    listEl.replaceChildren();
    showMessage(msgEl, "Loading saved study plans...");

    try {
        const data = await apiRequest("/api/study-plans");
        const plans = Array.isArray(data.study_plans) ? data.study_plans : [];

        if (plans.length === 0) {
            showMessage(msgEl, "No saved study plans yet. Generate one above!");
            return;
        }

        showMessage(msgEl, "");
        plans.forEach(plan => {
            const item = document.createElement("div");
            item.className = "saved-item";

            const header = document.createElement("div");
            header.className = "saved-item-header";

            const info = document.createElement("div");
            const title = document.createElement("div");
            title.className = "saved-item-title";
            title.textContent = plan.subjects;

            const meta = document.createElement("div");
            meta.className = "saved-item-meta";
            const parts = [`${plan.daily_hours}h/day`];
            if (plan.exam_date) {
                parts.push(`Exam: ${plan.exam_date}`);
            }
            parts.push(formatDateTime(plan.created_at));
            meta.textContent = parts.join(" · ");

            info.append(title, meta);

            const actions = document.createElement("div");
            actions.className = "saved-item-actions";

            const viewBtn = document.createElement("button");
            viewBtn.type = "button";
            viewBtn.className = "secondary-button";
            viewBtn.textContent = "Open";
            viewBtn.addEventListener("click", async () => {
                viewBtn.disabled = true;
                try {
                    const detail = await apiRequest(`/api/study-plans/${plan.id}`);
                    const savedPlan = detail.study_plan;
                    const planResult = getElement("planResult");
                    renderStudyPlanResult(planResult, savedPlan);
                    showMessage(msgEl, `Opened saved plan for ${savedPlan.subjects}.`, "success");
                    planResult.scrollIntoView({ behavior: "smooth", block: "nearest" });
                } catch (error) {
                    showMessage(msgEl, "Unable to open study plan. " + error.message, "error");
                } finally {
                    viewBtn.disabled = false;
                }
            });

            const delBtn = document.createElement("button");
            delBtn.type = "button";
            delBtn.className = "delete-task";
            delBtn.textContent = "✕";
            delBtn.setAttribute("aria-label", "Delete study plan");
            delBtn.addEventListener("click", async () => {
                delBtn.disabled = true;
                try {
                    await apiRequest(`/api/study-plans/${plan.id}`, { method: "DELETE" });
                    await loadSavedPlans();
                    showMessage(msgEl, "Study plan deleted.", "success");
                    refreshDashboard();
                } catch (error) {
                    showMessage(msgEl, error.message, "error");
                    delBtn.disabled = false;
                }
            });

            actions.append(viewBtn, delBtn);
            header.append(info, actions);
            item.appendChild(header);
            listEl.appendChild(item);
        });
    } catch (error) {
        showMessage(msgEl, "Unable to load study plans. " + error.message, "error");
    }
}

const togglePlansButton = getElement("togglePlansButton");
if (togglePlansButton) {
    togglePlansButton.addEventListener("click", () => {
        const panel = getElement("savedPlansPanel");
        const willShow = panel.hidden;
        panel.hidden = !willShow;
        togglePlansButton.textContent = willShow ? "Hide Saved Plans" : "📚 View Saved Plans";
        if (willShow) {
            loadSavedPlans();
        }
    });
}

function extractInteractiveQuestions(quiz) {
    if (!quiz || !quiz.questions) {
        return null;
    }
    const rawList = Array.isArray(quiz.questions)
        ? quiz.questions
        : (Array.isArray(quiz.questions.questions) ? quiz.questions.questions : null);

    if (!rawList || rawList.length === 0) {
        return null;
    }

    const valid = rawList.filter(q =>
        q &&
        typeof q.question === "string" &&
        q.question.trim() &&
        Array.isArray(q.options) &&
        q.options.length === 4 &&
        Number.isInteger(q.correct_index) &&
        q.correct_index >= 0 &&
        q.correct_index <= 3
    );
    return valid.length === rawList.length ? valid : null;
}

function renderQuizReviewView(container, titleText, score, totalQuestions, percentage, results, onRetake = null) {
    container.hidden = false;
    container.replaceChildren();

    const summary = document.createElement("div");
    summary.className = "quiz-final-summary";

    const heading = document.createElement("h3");
    heading.textContent = titleText;

    const scoreRingWrap = document.createElement("div");
    scoreRingWrap.className = "quiz-score-ring-wrap";
    scoreRingWrap.appendChild(createDonutSvg(percentage, 112, 11, `${Math.round(percentage)}%`));

    const scoreEl = document.createElement("div");
    scoreEl.className = "quiz-final-score";
    scoreEl.textContent = `${score} / ${totalQuestions} correct`;

    const verdict = document.createElement("p");
    verdict.className = "saved-item-meta";
    if (percentage >= 80) {
        verdict.textContent = "Excellent work! You have a strong grasp of this topic.";
    } else if (percentage >= 60) {
        verdict.textContent = "Good effort! Review the highlighted explanations below to improve further.";
    } else {
        verdict.textContent = "Keep practicing! Review the answers below and revisit this topic.";
    }

    summary.append(heading, scoreRingWrap, scoreEl, verdict);

    const actions = document.createElement("div");
    actions.className = "quiz-actions-row";
    actions.style.justifyContent = "center";

    if (typeof onRetake === "function") {
        const retakeBtn = document.createElement("button");
        retakeBtn.type = "button";
        retakeBtn.className = "primary-button";
        retakeBtn.textContent = "↻ Retake Quiz";
        retakeBtn.addEventListener("click", onRetake);
        actions.appendChild(retakeBtn);
    }

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "secondary-button";
    closeBtn.textContent = "Close Result";
    closeBtn.addEventListener("click", () => {
        container.hidden = true;
    });
    actions.appendChild(closeBtn);
    summary.appendChild(actions);

    container.appendChild(summary);

    const letters = ["A", "B", "C", "D"];
    results.forEach((item, idx) => {
        const card = document.createElement("div");
        card.className = "quiz-question-card";

        const qTitle = document.createElement("p");
        qTitle.className = "quiz-question-title";
        qTitle.textContent = `${idx + 1}. ${item.question}`;
        card.appendChild(qTitle);

        const optsGrid = document.createElement("div");
        optsGrid.className = "quiz-options-grid";
        item.options.forEach((opt, optIdx) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.disabled = true;
            btn.className = "quiz-option-btn";
            if (optIdx === item.correct_index) {
                btn.classList.add("reveal-correct");
            } else if (optIdx === item.selected_index && !item.is_correct) {
                btn.classList.add("selected-wrong");
            }
            btn.textContent = `${letters[optIdx]}. ${opt}`;
            optsGrid.appendChild(btn);
        });
        card.appendChild(optsGrid);

        const feedback = document.createElement("div");
        feedback.className = item.is_correct ? "quiz-feedback-box correct" : "quiz-feedback-box wrong";
        const statusPrefix = item.is_correct
            ? "✓ Correct! "
            : (item.selected_index === null || item.selected_index === undefined
                ? `Skipped. Correct answer: ${letters[item.correct_index]}. `
                : `✗ Incorrect. Correct answer: ${letters[item.correct_index]}. `);
        feedback.textContent = `${statusPrefix}${item.explanation || ""}`;
        card.appendChild(feedback);

        container.appendChild(card);
    });
}

function startInteractiveQuiz(quiz) {
    const container = getElement("interactiveQuizContainer");
    const quizResult = getElement("quizResult");
    const scoreBar = getElement("quizScoreBar");
    const questions = extractInteractiveQuestions(quiz);
    if (!container || !questions) {
        return;
    }

    activeInteractiveQuiz = quiz;
    activeQuizSelections = new Array(questions.length).fill(null);
    activeQuizSubmitted = false;
    currentQuizId = quiz.id;

    if (quizResult) {
        quizResult.replaceChildren();
    }
    if (scoreBar) {
        scoreBar.hidden = true;
    }

    container.hidden = false;
    container.replaceChildren();

    const header = document.createElement("div");
    header.className = "quiz-header-row";
    const title = document.createElement("strong");
    title.textContent = quiz.topic;
    const progress = document.createElement("span");
    progress.className = "task-badge";
    progress.textContent = `0 / ${questions.length} answered`;
    header.append(title, progress);
    container.appendChild(header);

    const progressTrack = document.createElement("div");
    progressTrack.className = "progress-track quiz-progress-track";
    const progressFill = document.createElement("div");
    progressFill.className = "progress-fill";
    progressFill.style.width = "0%";
    progressTrack.appendChild(progressFill);
    container.appendChild(progressTrack);

    const statusMsg = document.createElement("p");
    statusMsg.className = "message";
    statusMsg.setAttribute("role", "status");
    statusMsg.setAttribute("aria-live", "polite");

    const letters = ["A", "B", "C", "D"];
    const submitBtn = document.createElement("button");
    submitBtn.type = "button";
    submitBtn.className = "primary-button";
    submitBtn.textContent = "Finish & Save Quiz Result";

    function updateProgressBadge() {
        const answeredCount = activeQuizSelections.filter(val => val !== null).length;
        progress.textContent = `${answeredCount} / ${questions.length} answered`;
        progressFill.style.width = `${Math.round((answeredCount / questions.length) * 100)}%`;
    }

    questions.forEach((q, qIdx) => {
        const card = document.createElement("div");
        card.className = "quiz-question-card";

        const qTitle = document.createElement("p");
        qTitle.className = "quiz-question-title";
        qTitle.textContent = `${qIdx + 1}. ${q.question}`;
        card.appendChild(qTitle);

        const optsGrid = document.createElement("div");
        optsGrid.className = "quiz-options-grid";
        const feedback = document.createElement("div");
        feedback.hidden = true;

        const optionButtons = [];
        q.options.forEach((optText, optIdx) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "quiz-option-btn";
            btn.textContent = `${letters[optIdx]}. ${optText}`;

            btn.addEventListener("click", () => {
                if (activeQuizSelections[qIdx] !== null || activeQuizSubmitted) {
                    return;
                }
                activeQuizSelections[qIdx] = optIdx;
                updateProgressBadge();

                optionButtons.forEach((otherBtn, idx) => {
                    otherBtn.disabled = true;
                    if (idx === q.correct_index) {
                        otherBtn.classList.add(optIdx === q.correct_index ? "selected-correct" : "reveal-correct");
                    } else if (idx === optIdx) {
                        otherBtn.classList.add("selected-wrong");
                    }
                });

                const isRight = optIdx === q.correct_index;
                feedback.hidden = false;
                feedback.className = isRight ? "quiz-feedback-box correct" : "quiz-feedback-box wrong";
                feedback.textContent = isRight
                    ? `✓ Correct! ${q.explanation || ""}`
                    : `✗ Incorrect. Correct answer: ${letters[q.correct_index]}. ${q.options[q.correct_index]}. ${q.explanation || ""}`;
            });

            optionButtons.push(btn);
            optsGrid.appendChild(btn);
        });

        card.append(optsGrid, feedback);
        container.appendChild(card);
    });

    submitBtn.addEventListener("click", async () => {
        if (activeQuizSubmitted) {
            return;
        }
        submitBtn.disabled = true;
        showMessage(statusMsg, "Calculating and saving quiz result...");

        try {
            const res = await apiRequest(`/api/quizzes/${quiz.id}/attempts`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ answers: activeQuizSelections })
            });
            activeQuizSubmitted = true;

            renderQuizReviewView(
                container,
                `Quiz Complete · ${quiz.topic}`,
                res.attempt.score,
                res.attempt.total_questions,
                res.attempt.percentage,
                res.results,
                () => startInteractiveQuiz(quiz)
            );
            refreshDashboard();
            loadWeakTopics();

            const savedQuizzesPanel = getElement("savedQuizzesPanel");
            if (savedQuizzesPanel && !savedQuizzesPanel.hidden) {
                loadSavedQuizzes();
            }
            container.scrollIntoView({ behavior: "smooth", block: "nearest" });
        } catch (error) {
            showMessage(statusMsg, error.message, "error");
            submitBtn.disabled = false;
        }
    });

    const footerActions = document.createElement("div");
    footerActions.className = "quiz-actions-row";
    footerActions.appendChild(submitBtn);
    container.append(statusMsg, footerActions);
    container.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function formatQuizContent(quiz) {
    if (quiz.questions && typeof quiz.questions.raw_text === "string") {
        return quiz.questions.raw_text;
    }

    if (Array.isArray(quiz.questions)) {
        return quiz.questions.map((q, index) => {
            if (!q || typeof q !== "object") {
                return `${index + 1}. ${String(q)}`;
            }
            const lines = [`### Question ${index + 1}: ${q.question || q.prompt || "Untitled"}`];
            if (Array.isArray(q.options)) {
                q.options.forEach(opt => lines.push(`- ${String(opt)}`));
            }
            if (q.answer !== undefined && q.answer !== null) {
                lines.push(`**Answer:** ${String(q.answer)}`);
            }
            if (q.explanation) {
                lines.push(`**Explanation:** ${String(q.explanation)}`);
            }
            return lines.join("\n");
        }).join("\n\n");
    }

    if (quiz.questions && typeof quiz.questions === "object") {
        return JSON.stringify(quiz.questions, null, 2);
    }

    return quiz.questions_json || "";
}

async function loadSavedQuizzes() {
    const listEl = getElement("savedQuizzesList");
    const msgEl = getElement("savedQuizzesMessage");
    const summaryEl = getElement("quizStatsSummary");
    if (!listEl || !msgEl) {
        return;
    }

    listEl.replaceChildren();
    if (summaryEl) {
        summaryEl.textContent = "";
    }
    showMessage(msgEl, "Loading saved quizzes...");

    try {
        const data = await apiRequest("/api/quizzes");
        const quizzes = Array.isArray(data.quizzes) ? data.quizzes : [];

        if (quizzes.length === 0) {
            showMessage(msgEl, "No saved quizzes yet. Generate one above!");
            return;
        }

        if (summaryEl) {
            const scored = quizzes.filter(q => q.score !== null && q.score !== undefined);
            if (scored.length > 0) {
                const avg = (scored.reduce((sum, q) => sum + Number(q.score), 0) / scored.length).toFixed(1);
                summaryEl.textContent = `Attempts: ${quizzes.length} · Scored: ${scored.length} · Average score: ${avg}`;
            } else {
                summaryEl.textContent = `Attempts: ${quizzes.length} · Scored: 0`;
            }
        }

        showMessage(msgEl, "");
        quizzes.forEach(quiz => {
            const item = document.createElement("div");
            item.className = "saved-item";

            const header = document.createElement("div");
            header.className = "saved-item-header";

            const info = document.createElement("div");
            const title = document.createElement("div");
            title.className = "saved-item-title";
            title.textContent = quiz.topic;

            const meta = document.createElement("div");
            meta.className = "saved-item-meta";
            const scoreText = quiz.score !== null && quiz.score !== undefined
                ? `Score: ${quiz.score}`
                : "No score saved";
            meta.textContent = `${scoreText} · ${formatDateTime(quiz.created_at)}`;

            info.append(title, meta);

            const actions = document.createElement("div");
            actions.className = "saved-item-actions";

            const viewBtn = document.createElement("button");
            viewBtn.type = "button";
            viewBtn.className = "secondary-button";
            viewBtn.textContent = "Open";
            viewBtn.addEventListener("click", async () => {
                viewBtn.disabled = true;
                try {
                    const detail = await apiRequest(`/api/quizzes/${quiz.id}`);
                    const savedQuiz = detail.quiz;
                    currentQuizId = savedQuiz.id;
                    const interactiveQs = extractInteractiveQuestions(savedQuiz);

                    if (interactiveQs) {
                        startInteractiveQuiz(savedQuiz);
                    } else {
                        const interactiveContainer = getElement("interactiveQuizContainer");
                        if (interactiveContainer) {
                            interactiveContainer.hidden = true;
                            interactiveContainer.replaceChildren();
                        }
                        const quizResult = getElement("quizResult");
                        renderAIResponse(quizResult, formatQuizContent(savedQuiz));
                        const scoreBar = getElement("quizScoreBar");
                        if (scoreBar) {
                            scoreBar.hidden = false;
                            getElement("quizScoreInput").value =
                                savedQuiz.score !== null && savedQuiz.score !== undefined ? String(savedQuiz.score) : "";
                            showMessage(getElement("quizScoreMessage"), "");
                        }
                        quizResult.scrollIntoView({ behavior: "smooth", block: "nearest" });
                    }
                } catch (error) {
                    showMessage(msgEl, "Unable to open quiz. " + error.message, "error");
                } finally {
                    viewBtn.disabled = false;
                }
            });

            const attemptsContainer = document.createElement("div");
            attemptsContainer.className = "saved-item-body";
            attemptsContainer.hidden = true;

            const attemptsBtn = document.createElement("button");
            attemptsBtn.type = "button";
            attemptsBtn.className = "secondary-button";
            attemptsBtn.textContent = "Attempts";
            attemptsBtn.addEventListener("click", async () => {
                const opening = attemptsContainer.hidden;
                attemptsContainer.hidden = !opening;
                attemptsBtn.textContent = opening ? "Hide Attempts" : "Attempts";
                if (!opening) {
                    return;
                }

                attemptsContainer.replaceChildren();
                const loading = document.createElement("p");
                loading.className = "saved-item-meta";
                loading.textContent = "Loading attempts...";
                attemptsContainer.appendChild(loading);

                try {
                    const attData = await apiRequest(`/api/quizzes/${quiz.id}/attempts`);
                    const attempts = Array.isArray(attData.attempts) ? attData.attempts : [];
                    attemptsContainer.replaceChildren();

                    if (attempts.length === 0) {
                        const none = document.createElement("p");
                        none.className = "saved-item-meta";
                        none.textContent = "No interactive attempts recorded yet.";
                        attemptsContainer.appendChild(none);
                        return;
                    }

                    attempts.forEach(attempt => {
                        const row = document.createElement("div");
                        row.className = "saved-item-header";
                        row.style.marginTop = "6px";

                        const label = document.createElement("span");
                        label.className = "saved-item-meta";
                        label.textContent = `Score: ${attempt.score}/${attempt.total_questions} (${attempt.percentage}%) · ${formatDateTime(attempt.created_at)}`;

                        const reviewBtn = document.createElement("button");
                        reviewBtn.type = "button";
                        reviewBtn.className = "secondary-button";
                        reviewBtn.textContent = "Review";
                        reviewBtn.addEventListener("click", () => {
                            const container = getElement("interactiveQuizContainer");
                            renderQuizReviewView(
                                container,
                                `Attempt Review · ${quiz.topic}`,
                                attempt.score,
                                attempt.total_questions,
                                attempt.percentage,
                                Array.isArray(attempt.answers) ? attempt.answers : []
                            );
                            container.scrollIntoView({ behavior: "smooth", block: "nearest" });
                        });

                        row.append(label, reviewBtn);
                        attemptsContainer.appendChild(row);
                    });
                } catch (error) {
                    attemptsContainer.replaceChildren();
                    const errEl = document.createElement("p");
                    errEl.className = "error-message";
                    errEl.textContent = error.message;
                    attemptsContainer.appendChild(errEl);
                }
            });

            const delBtn = document.createElement("button");
            delBtn.type = "button";
            delBtn.className = "delete-task";
            delBtn.textContent = "✕";
            delBtn.setAttribute("aria-label", "Delete saved quiz");
            delBtn.addEventListener("click", async () => {
                delBtn.disabled = true;
                try {
                    await apiRequest(`/api/quizzes/${quiz.id}`, { method: "DELETE" });
                    if (currentQuizId === quiz.id) {
                        currentQuizId = null;
                        const scoreBar = getElement("quizScoreBar");
                        if (scoreBar) {
                            scoreBar.hidden = true;
                        }
                        const interactiveContainer = getElement("interactiveQuizContainer");
                        if (interactiveContainer) {
                            interactiveContainer.hidden = true;
                            interactiveContainer.replaceChildren();
                        }
                    }
                    await loadSavedQuizzes();
                    showMessage(msgEl, "Quiz deleted.", "success");
                    refreshDashboard();
                    loadWeakTopics();
                } catch (error) {
                    showMessage(msgEl, error.message, "error");
                    delBtn.disabled = false;
                }
            });

            actions.append(viewBtn, attemptsBtn, delBtn);
            header.append(info, actions);
            item.append(header, attemptsContainer);
            listEl.appendChild(item);
        });
    } catch (error) {
        showMessage(msgEl, "Unable to load quizzes. " + error.message, "error");
    }
}

const toggleQuizzesButton = getElement("toggleQuizzesButton");
if (toggleQuizzesButton) {
    toggleQuizzesButton.addEventListener("click", () => {
        const panel = getElement("savedQuizzesPanel");
        const willShow = panel.hidden;
        panel.hidden = !willShow;
        toggleQuizzesButton.textContent = willShow ? "Hide Saved Quizzes" : "🗂️ View Saved Quizzes";
        if (willShow) {
            loadSavedQuizzes();
        }
    });
}

const saveQuizScoreButton = getElement("saveQuizScoreButton");
if (saveQuizScoreButton) {
    saveQuizScoreButton.addEventListener("click", async () => {
        const msgEl = getElement("quizScoreMessage");
        if (!currentQuizId) {
            showMessage(msgEl, "Generate or select a quiz first.", "error");
            return;
        }

        const rawScore = getElement("quizScoreInput").value.trim();
        const score = Number(rawScore);
        if (
            rawScore === "" ||
            !Number.isFinite(score) ||
            !Number.isInteger(score) ||
            score < 0 ||
            score > 1000
        ) {
            showMessage(msgEl, "Please enter a valid whole score (0 or higher).", "error");
            return;
        }

        saveQuizScoreButton.disabled = true;
        try {
            await apiRequest(`/api/quizzes/${currentQuizId}`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ score })
            });
            showMessage(msgEl, "✅ Score saved!", "success");
            const savedQuizzesPanel = getElement("savedQuizzesPanel");
            if (savedQuizzesPanel && !savedQuizzesPanel.hidden) {
                loadSavedQuizzes();
            }
        } catch (error) {
            showMessage(msgEl, error.message, "error");
        } finally {
            saveQuizScoreButton.disabled = false;
        }
    });
}

function buildHistoryItemElement(entry, msgEl, onDeleted) {
    const featureLabels = {
        tutor: "AI Tutor",
        planner: "Study Planner",
        quiz: "Quiz Generator",
        flashcards: "Flashcard Generator",
        summary: "Notes Summarizer"
    };

    const item = document.createElement("div");
    item.className = "saved-item";

    const header = document.createElement("div");
    header.className = "saved-item-header";

    const info = document.createElement("div");
    const title = document.createElement("div");
    title.className = "saved-item-title";
    title.textContent = featureLabels[entry.feature] || entry.feature;

    const meta = document.createElement("div");
    meta.className = "saved-item-meta";
    meta.textContent = formatDateTime(entry.created_at);

    info.append(title, meta);

    const bodyContainer = document.createElement("div");
    bodyContainer.className = "saved-item-body";
    bodyContainer.hidden = true;

    const actions = document.createElement("div");
    actions.className = "saved-item-actions";

    const viewBtn = document.createElement("button");
    viewBtn.type = "button";
    viewBtn.className = "secondary-button";
    viewBtn.textContent = "Show Response";
    viewBtn.addEventListener("click", () => {
        const opening = bodyContainer.hidden;
        bodyContainer.hidden = !opening;
        viewBtn.textContent = opening ? "Hide Response" : "Show Response";
        if (opening && bodyContainer.children.length === 0) {
            const promptLabel = document.createElement("span");
            promptLabel.className = "saved-item-section-label";
            promptLabel.textContent = "Prompt";

            const fullPrompt = document.createElement("div");
            fullPrompt.className = "saved-item-prompt-full";
            fullPrompt.textContent = entry.prompt;

            const responseLabel = document.createElement("span");
            responseLabel.className = "saved-item-section-label";
            responseLabel.textContent = "Response";

            const responseBox = document.createElement("div");
            renderAIResponse(responseBox, entry.response);

            bodyContainer.append(promptLabel, fullPrompt, responseLabel, responseBox);
        }
    });

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "delete-task";
    delBtn.textContent = "✕";
    delBtn.setAttribute("aria-label", "Delete history entry");
    delBtn.addEventListener("click", async () => {
        delBtn.disabled = true;
        try {
            await apiRequest(`/api/history/${entry.id}`, { method: "DELETE" });
            await onDeleted();
            showMessage(msgEl, "History entry deleted.", "success");
            refreshDashboard();
        } catch (error) {
            showMessage(msgEl, error.message, "error");
            delBtn.disabled = false;
        }
    });

    actions.append(viewBtn, delBtn);
    header.append(info, actions);

    const promptPreview = document.createElement("p");
    promptPreview.className = "saved-item-prompt";
    promptPreview.textContent =
        entry.prompt.length > 160
            ? entry.prompt.slice(0, 160) + "…"
            : entry.prompt;

    item.append(header, promptPreview, bodyContainer);
    return item;
}

async function loadTutorHistory() {
    const listEl = getElement("tutorHistoryList");
    const msgEl = getElement("tutorHistoryMessage");
    if (!listEl || !msgEl) {
        return;
    }

    listEl.replaceChildren();
    showMessage(msgEl, "Loading tutor chat history...");

    try {
        const data = await apiRequest("/api/history?feature=tutor&limit=50");
        const entries = Array.isArray(data.history) ? data.history : [];

        if (entries.length === 0) {
            showMessage(msgEl, "No saved tutor chats yet. Ask a question above once Gemini is configured!");
            return;
        }

        showMessage(msgEl, "");
        entries.forEach(entry => {
            listEl.appendChild(buildHistoryItemElement(entry, msgEl, async () => {
                await loadTutorHistory();
                const globalPanel = getElement("historyPanel");
                if (globalPanel && !globalPanel.hidden) {
                    loadAIHistory();
                }
            }));
        });
    } catch (error) {
        showMessage(msgEl, "Unable to load tutor history. " + error.message, "error");
    }
}

const toggleTutorHistoryButton = getElement("toggleTutorHistoryButton");
if (toggleTutorHistoryButton) {
    toggleTutorHistoryButton.addEventListener("click", () => {
        const panel = getElement("tutorHistoryPanel");
        const willShow = panel.hidden;
        panel.hidden = !willShow;
        toggleTutorHistoryButton.textContent = willShow ? "Hide Tutor History" : "💬 View Tutor History";
        if (willShow) {
            loadTutorHistory();
        }
    });
}

async function loadAIHistory() {
    const listEl = getElement("historyList");
    const msgEl = getElement("historyMessage");
    const filterEl = getElement("historyFilter");
    if (!listEl || !msgEl) {
        return;
    }

    listEl.replaceChildren();
    showMessage(msgEl, "Loading AI history...");

    const feature = filterEl ? filterEl.value : "";
    const url = feature
        ? `/api/history?feature=${encodeURIComponent(feature)}`
        : "/api/history";

    try {
        const data = await apiRequest(url);
        const entries = Array.isArray(data.history) ? data.history : [];

        if (entries.length === 0) {
            showMessage(msgEl, "No saved AI history yet.");
            return;
        }

        showMessage(msgEl, "");
        entries.forEach(entry => {
            listEl.appendChild(buildHistoryItemElement(entry, msgEl, async () => {
                await loadAIHistory();
                const tutorPanel = getElement("tutorHistoryPanel");
                if (tutorPanel && !tutorPanel.hidden) {
                    loadTutorHistory();
                }
            }));
        });
    } catch (error) {
        showMessage(msgEl, "Unable to load AI history. " + error.message, "error");
    }
}

const toggleHistoryButton = getElement("toggleHistoryButton");
if (toggleHistoryButton) {
    toggleHistoryButton.addEventListener("click", () => {
        const panel = getElement("historyPanel");
        const willShow = panel.hidden;
        panel.hidden = !willShow;
        toggleHistoryButton.textContent = willShow ? "Hide History" : "Show History";
        if (willShow) {
            loadAIHistory();
        }
    });
}

const historyFilter = getElement("historyFilter");
if (historyFilter) {
    historyFilter.addEventListener("change", () => {
        const panel = getElement("historyPanel");
        if (panel && !panel.hidden) {
            loadAIHistory();
        }
    });
}

// ========================================
// 7. AI FLASHCARD GENERATOR
// ========================================

let activeDeck = null;
let activeFlashcards = [];
let activeCardIndex = 0;

function setFlashcardFlipped(isFlipped) {
    const cardBtn = getElement("flashcardCard");
    if (!cardBtn) {
        return;
    }
    cardBtn.classList.toggle("is-flipped", isFlipped);
    cardBtn.setAttribute("aria-pressed", String(isFlipped));
}

function updateActiveDeckHeader() {
    if (!activeDeck) {
        return;
    }
    const titleEl = getElement("activeDeckTitle");
    const metaEl = getElement("activeDeckMeta");

    const known = activeFlashcards.filter(c => c.status === "known").length;
    const practice = activeFlashcards.filter(c => c.status === "practice").length;
    const unseen = activeFlashcards.length - known - practice;
    const sourceLabel = activeDeck.source === "ai" ? "AI Generated" : "Manual Deck";
    const subjectPart = activeDeck.subject ? `${activeDeck.subject} · ` : "";

    if (titleEl) {
        titleEl.textContent = activeDeck.topic;
    }
    if (metaEl) {
        metaEl.textContent = `${subjectPart}${sourceLabel} · Known: ${known} · Need Practice: ${practice} · Unseen: ${unseen}`;
    }
}

function renderActiveFlashcard() {
    const stage = getElement("flashcardStage");
    if (!stage) {
        return;
    }
    if (!activeDeck || activeFlashcards.length === 0) {
        stage.hidden = true;
        return;
    }

    stage.hidden = false;
    activeCardIndex = Math.max(0, Math.min(activeCardIndex, activeFlashcards.length - 1));
    const card = activeFlashcards[activeCardIndex];

    updateActiveDeckHeader();
    setFlashcardFlipped(false);

    const qEl = getElement("flashcardQuestionText");
    const aEl = getElement("flashcardAnswerText");
    const counterEl = getElement("flashcardCounter");
    const statusBadge = getElement("flashcardStatusBadge");
    const prevBtn = getElement("prevFlashcardButton");
    const nextBtn = getElement("nextFlashcardButton");

    if (qEl) {
        qEl.textContent = card.question;
    }
    if (aEl) {
        aEl.textContent = card.answer;
    }
    if (counterEl) {
        counterEl.textContent = `Card ${activeCardIndex + 1} of ${activeFlashcards.length}`;
    }
    const cardProgBar = getElement("flashcardProgressBar");
    if (cardProgBar) {
        cardProgBar.style.width = `${Math.round(((activeCardIndex + 1) / activeFlashcards.length) * 100)}%`;
    }
    const knownBtn = getElement("markKnownButton");
    const practiceBtn = getElement("markPracticeButton");
    if (knownBtn) knownBtn.classList.toggle("is-active-mark", card.status === "known");
    if (practiceBtn) practiceBtn.classList.toggle("is-active-mark", card.status === "practice");
    if (statusBadge) {
        statusBadge.className = "task-badge";
        if (card.status === "known") {
            statusBadge.classList.add("priority-low");
            statusBadge.textContent = "Known";
        } else if (card.status === "practice") {
            statusBadge.classList.add("priority-high");
            statusBadge.textContent = "Need Practice";
        } else {
            statusBadge.textContent = "Unseen";
        }
    }
    if (prevBtn) {
        prevBtn.disabled = activeCardIndex === 0;
    }
    if (nextBtn) {
        nextBtn.disabled = activeCardIndex === activeFlashcards.length - 1;
    }
}

function openDeckInStage(deck, cards) {
    activeDeck = deck;
    activeFlashcards = Array.isArray(cards) ? cards : [];
    activeCardIndex = 0;
    renderActiveFlashcard();
    const stage = getElement("flashcardStage");
    if (stage && !stage.hidden) {
        stage.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
}

async function markActiveFlashcard(status) {
    if (!activeFlashcards.length) {
        return;
    }
    const card = activeFlashcards[activeCardIndex];
    const msgEl = getElement("flashcardMessage");
    const knownBtn = getElement("markKnownButton");
    const practiceBtn = getElement("markPracticeButton");

    if (knownBtn) knownBtn.disabled = true;
    if (practiceBtn) practiceBtn.disabled = true;

    try {
        const res = await apiRequest(`/api/flashcards/${card.id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ status })
        });
        activeFlashcards[activeCardIndex] = res.flashcard;
        if (res.deck) {
            activeDeck = res.deck;
        }
        renderActiveFlashcard();
        showMessage(
            msgEl,
            status === "known" ? "Marked card as Known." : "Marked card for Need Practice.",
            "success"
        );
        refreshDashboard();

        const decksPanel = getElement("savedDecksPanel");
        if (decksPanel && !decksPanel.hidden) {
            loadSavedDecks();
        }
    } catch (error) {
        showMessage(msgEl, error.message, "error");
    } finally {
        if (knownBtn) knownBtn.disabled = false;
        if (practiceBtn) practiceBtn.disabled = false;
    }
}

async function loadSavedDecks() {
    const listEl = getElement("savedDecksList");
    const msgEl = getElement("savedDecksMessage");
    if (!listEl || !msgEl) {
        return;
    }

    listEl.replaceChildren();
    showMessage(msgEl, "Loading saved flashcard decks...");

    try {
        const data = await apiRequest("/api/flashcards/decks");
        const decks = Array.isArray(data.decks) ? data.decks : [];

        if (decks.length === 0) {
            showMessage(msgEl, "No saved flashcard decks yet. Generate or create one above!");
            return;
        }

        showMessage(msgEl, "");
        decks.forEach(deck => {
            const item = document.createElement("div");
            item.className = "saved-item";

            const header = document.createElement("div");
            header.className = "saved-item-header";

            const info = document.createElement("div");
            const title = document.createElement("div");
            title.className = "saved-item-title";
            title.textContent = deck.topic;

            const meta = document.createElement("div");
            meta.className = "saved-item-meta";
            const parts = [deck.source === "ai" ? "AI" : "Manual"];
            if (deck.subject) parts.push(deck.subject);
            parts.push(`${deck.known_count}/${deck.total_cards} known (${deck.mastery_percent}%)`);
            if (deck.practice_count > 0) parts.push(`${deck.practice_count} need practice`);
            parts.push(formatDateTime(deck.created_at));
            meta.textContent = parts.join(" · ");

            info.append(title, meta);

            const miniBar = document.createElement("div");
            miniBar.className = "deck-mini-bar";
            const miniFill = document.createElement("div");
            miniFill.className = "progress-fill";
            miniFill.style.width = `${deck.mastery_percent}%`;
            miniBar.appendChild(miniFill);
            info.appendChild(miniBar);

            const actions = document.createElement("div");
            actions.className = "saved-item-actions";

            const studyBtn = document.createElement("button");
            studyBtn.type = "button";
            studyBtn.className = "secondary-button";
            studyBtn.textContent = "Study";
            studyBtn.addEventListener("click", async () => {
                studyBtn.disabled = true;
                try {
                    const detail = await apiRequest(`/api/flashcards/decks/${deck.id}`);
                    openDeckInStage(detail.deck, detail.flashcards);
                } catch (error) {
                    showMessage(msgEl, error.message, "error");
                } finally {
                    studyBtn.disabled = false;
                }
            });

            const delBtn = document.createElement("button");
            delBtn.type = "button";
            delBtn.className = "delete-task";
            delBtn.textContent = "✕";
            delBtn.setAttribute("aria-label", "Delete flashcard deck");
            delBtn.addEventListener("click", async () => {
                delBtn.disabled = true;
                try {
                    await apiRequest(`/api/flashcards/decks/${deck.id}`, { method: "DELETE" });
                    if (activeDeck && activeDeck.id === deck.id) {
                        activeDeck = null;
                        activeFlashcards = [];
                        renderActiveFlashcard();
                    }
                    await loadSavedDecks();
                    showMessage(msgEl, "Flashcard deck deleted.", "success");
                    refreshDashboard();
                } catch (error) {
                    showMessage(msgEl, error.message, "error");
                    delBtn.disabled = false;
                }
            });

            actions.append(studyBtn, delBtn);
            header.append(info, actions);
            item.appendChild(header);
            listEl.appendChild(item);
        });
    } catch (error) {
        showMessage(msgEl, "Unable to load flashcard decks. " + error.message, "error");
    }
}

const generateFlashcardsButton = getElement("generateFlashcardsButton");
if (generateFlashcardsButton) {
    generateFlashcardsButton.addEventListener("click", async () => {
        if (aiRequestInFlight) {
            return;
        }
        const topicEl = getElement("flashcardTopic");
        const subjectEl = getElement("flashcardSubject");
        const countEl = getElement("flashcardCount");
        const msgEl = getElement("flashcardMessage");

        const topic = topicEl ? topicEl.value.trim() : "";
        const subject = subjectEl ? subjectEl.value.trim() : "";
        const count = Number(countEl ? countEl.value : 6);

        if (!topic) {
            showMessage(msgEl, "Please enter a topic for flashcards.", "error");
            if (topicEl) topicEl.focus();
            return;
        }
        if (!Number.isInteger(count) || count < 3 || count > 12) {
            showMessage(msgEl, "Card count must be a whole number between 3 and 12.", "error");
            if (countEl) countEl.focus();
            return;
        }

        const originalText = generateFlashcardsButton.textContent;
        aiRequestInFlight = true;
        setAIButtonsDisabled(true);
        generateFlashcardsButton.classList.add("is-loading");
        generateFlashcardsButton.textContent = "Generating...";
        showMessage(msgEl, "✨ Generating flashcards...");

        try {
            const data = await apiRequest("/api/flashcards/generate", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ topic, subject, count })
            });
            openDeckInStage(data.deck, data.flashcards);
            showMessage(msgEl, `✅ Saved ${data.flashcards.length} flashcards for "${data.deck.topic}".`, "success");
            refreshDashboard();

            const decksPanel = getElement("savedDecksPanel");
            if (decksPanel && !decksPanel.hidden) {
                loadSavedDecks();
            }
            const historyPanel = getElement("historyPanel");
            if (historyPanel && !historyPanel.hidden) {
                loadAIHistory();
            }
        } catch (error) {
            showMessage(msgEl, "Unable to generate flashcards. " + error.message, "error");
        } finally {
            aiRequestInFlight = false;
            setAIButtonsDisabled(false);
            generateFlashcardsButton.classList.remove("is-loading");
            generateFlashcardsButton.textContent = originalText;
        }
    });
}

const manualDeckForm = getElement("manualDeckForm");
if (manualDeckForm) {
    manualDeckForm.addEventListener("submit", async event => {
        event.preventDefault();
        const topicEl = getElement("manualDeckTopic");
        const subjectEl = getElement("manualDeckSubject");
        const cardsEl = getElement("manualDeckCardsInput");
        const msgEl = getElement("flashcardMessage");

        const topic = topicEl.value.trim();
        const subject = subjectEl.value.trim();
        const rawLines = cardsEl.value.split("\n").map(line => line.trim()).filter(Boolean);

        if (!topic) {
            showMessage(msgEl, "Please enter a deck topic.", "error");
            topicEl.focus();
            return;
        }

        const cards = [];
        for (const line of rawLines) {
            const parts = line.split("|");
            if (parts.length < 2) {
                continue;
            }
            const question = parts[0].trim();
            const answer = parts.slice(1).join("|").trim();
            if (question && answer) {
                cards.push({ question, answer });
            }
        }

        if (cards.length === 0) {
            showMessage(msgEl, "Enter at least one card using 'Question | Answer' format.", "error");
            cardsEl.focus();
            return;
        }

        const saveBtn = getElement("saveManualDeckButton");
        if (saveBtn) saveBtn.disabled = true;
        try {
            const data = await apiRequest("/api/flashcards/decks", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ topic, subject, cards, source: "manual" })
            });
            topicEl.value = "";
            subjectEl.value = "";
            cardsEl.value = "";
            openDeckInStage(data.deck, data.flashcards);
            showMessage(msgEl, `✅ Saved manual deck with ${data.flashcards.length} flashcards.`, "success");
            refreshDashboard();

            const decksPanel = getElement("savedDecksPanel");
            if (decksPanel && !decksPanel.hidden) {
                loadSavedDecks();
            }
        } catch (error) {
            showMessage(msgEl, error.message, "error");
        } finally {
            if (saveBtn) saveBtn.disabled = false;
        }
    });
}

const flashcardCardBtn = getElement("flashcardCard");
const flipFlashcardButton = getElement("flipFlashcardButton");
function toggleFlip() {
    if (!flashcardCardBtn) return;
    setFlashcardFlipped(!flashcardCardBtn.classList.contains("is-flipped"));
}
if (flashcardCardBtn) flashcardCardBtn.addEventListener("click", toggleFlip);
if (flipFlashcardButton) flipFlashcardButton.addEventListener("click", toggleFlip);

const prevFlashcardButton = getElement("prevFlashcardButton");
const nextFlashcardButton = getElement("nextFlashcardButton");
if (prevFlashcardButton) {
    prevFlashcardButton.addEventListener("click", () => {
        if (activeCardIndex > 0) {
            activeCardIndex -= 1;
            renderActiveFlashcard();
        }
    });
}
if (nextFlashcardButton) {
    nextFlashcardButton.addEventListener("click", () => {
        if (activeCardIndex < activeFlashcards.length - 1) {
            activeCardIndex += 1;
            renderActiveFlashcard();
        }
    });
}

const markKnownButton = getElement("markKnownButton");
const markPracticeButton = getElement("markPracticeButton");
if (markKnownButton) markKnownButton.addEventListener("click", () => markActiveFlashcard("known"));
if (markPracticeButton) markPracticeButton.addEventListener("click", () => markActiveFlashcard("practice"));

const toggleSavedDecksButton = getElement("toggleSavedDecksButton");
if (toggleSavedDecksButton) {
    toggleSavedDecksButton.addEventListener("click", () => {
        const panel = getElement("savedDecksPanel");
        const willShow = panel.hidden;
        panel.hidden = !willShow;
        toggleSavedDecksButton.textContent = willShow ? "Hide Saved Decks" : "📚 View Saved Decks";
        if (willShow) {
            loadSavedDecks();
        }
    });
}


// ========================================
// 8. WEAK TOPIC DETECTOR
// ========================================

function buildTopicBucket(title, topics, emptyText) {
    const bucket = document.createElement("div");
    bucket.className = "topic-bucket";

    const heading = document.createElement("h3");
    heading.textContent = `${title} (${topics.length})`;
    bucket.appendChild(heading);

    if (topics.length === 0) {
        const empty = document.createElement("p");
        empty.className = "empty-message";
        empty.textContent = emptyText;
        bucket.appendChild(empty);
        return bucket;
    }

    const list = document.createElement("div");
    list.className = "topic-bucket-list";

    topics.forEach(item => {
        const card = document.createElement("div");
        card.className = "topic-item";

        const head = document.createElement("div");
        head.className = "topic-item-head";

        const name = document.createElement("span");
        name.className = "topic-item-name";
        name.textContent = item.topic;
        head.appendChild(name);

        if (item.improvement_delta !== null && item.improvement_delta !== undefined) {
            const delta = document.createElement("span");
            const val = Number(item.improvement_delta);
            delta.className = val > 0 ? "topic-delta up" : (val < 0 ? "topic-delta down" : "topic-delta flat");
            delta.textContent = val > 0 ? `+${val}%` : `${val}%`;
            delta.title = "Change from first to latest attempt";
            head.appendChild(delta);
        }

        const meta = document.createElement("div");
        meta.className = "saved-item-meta";
        const attemptWord = item.attempts_count === 1 ? "attempt" : "attempts";
        meta.textContent = `Avg: ${item.average_percentage}% · Best: ${item.best_percentage}% · ${item.attempts_count} ${attemptWord}`;

        card.append(head, meta);

        if (Array.isArray(item.history) && item.history.length > 0) {
            const trail = document.createElement("div");
            trail.className = "topic-attempts-trail";
            item.history.forEach((h, idx) => {
                const chip = document.createElement("span");
                chip.className = "attempt-chip";
                chip.textContent = `#${idx + 1}: ${h.percentage}%`;
                chip.title = `${h.score}/${h.total_questions} on ${formatDateTime(h.created_at)}`;
                trail.appendChild(chip);
            });
            card.appendChild(trail);
        }

        list.appendChild(card);
    });

    bucket.appendChild(list);
    return bucket;
}

async function loadWeakTopics() {
    const recBox = getElement("weakTopicsRecommendations");
    const grid = getElement("weakTopicsGrid");
    if (!recBox || !grid) {
        return;
    }

    try {
        const data = await apiRequest("/api/weak-topics");
        recBox.replaceChildren();
        grid.replaceChildren();

        const recTitle = document.createElement("strong");
        recTitle.textContent = "Revision Recommendations";
        recBox.appendChild(recTitle);

        const recs = Array.isArray(data.recommendations) ? data.recommendations : [];
        if (recs.length > 0) {
            const ul = document.createElement("ul");
            recs.forEach(text => {
                const li = document.createElement("li");
                li.textContent = text;
                ul.appendChild(li);
            });
            recBox.appendChild(ul);
        }

        grid.append(
            buildTopicBucket(
                "⚠️ Weak Topics (< 60%)",
                data.weak_topics || [],
                "No weak topics detected (requires ≥2 attempts below 60%)."
            ),
            buildTopicBucket(
                "✅ Strong Topics (≥ 80%)",
                data.strong_topics || [],
                "No strong topics classified yet."
            ),
            buildTopicBucket(
                "📈 Developing Topics (60–79%)",
                data.developing_topics || [],
                "No developing topics yet."
            ),
            buildTopicBucket(
                "📊 Needs More Data (< 2 attempts)",
                data.insufficient_data_topics || [],
                "All attempted topics have enough data for classification."
            )
        );
    } catch (error) {
        recBox.replaceChildren();
        const err = document.createElement("p");
        err.className = "error-message";
        err.textContent = "Unable to load weak topic analysis. " + error.message;
        recBox.appendChild(err);
    }
}

const refreshWeakTopicsButton = getElement("refreshWeakTopicsButton");
if (refreshWeakTopicsButton) {
    refreshWeakTopicsButton.addEventListener("click", () => {
        loadWeakTopics();
        refreshDashboard();
    });
}

loadWeakTopics();


// ========================================
// 9. PHASE 5: SIDEBAR NAV, UX POLISH & SVG ANALYTICS
// ========================================

const appSidebar = getElement("appSidebar");
const sidebarToggle = getElement("sidebarToggle");
const sidebarClose = getElement("sidebarClose");
const sidebarBackdrop = getElement("sidebarBackdrop");
const topbarSectionTitle = getElement("topbarSectionTitle");
const navLinks = Array.from(document.querySelectorAll(".sidebar-nav .nav-link"));

function closeSidebar() {
    if (!appSidebar) return;
    appSidebar.classList.remove("is-open");
    if (sidebarBackdrop) sidebarBackdrop.hidden = true;
    if (sidebarToggle) sidebarToggle.setAttribute("aria-expanded", "false");
}

function openSidebar() {
    if (!appSidebar) return;
    appSidebar.classList.add("is-open");
    if (sidebarBackdrop) sidebarBackdrop.hidden = false;
    if (sidebarToggle) sidebarToggle.setAttribute("aria-expanded", "true");
}

function setActiveNavLink(targetId) {
    navLinks.forEach(link => {
        const isActive = link.dataset.navTarget === targetId;
        link.classList.toggle("active", isActive);
        if (isActive) {
            link.setAttribute("aria-current", "page");
            if (topbarSectionTitle && link.dataset.navTitle) {
                topbarSectionTitle.textContent = link.dataset.navTitle;
            }
        } else {
            link.removeAttribute("aria-current");
        }
    });
}

if (sidebarToggle) {
    sidebarToggle.addEventListener("click", () => {
        if (appSidebar && appSidebar.classList.contains("is-open")) {
            closeSidebar();
        } else {
            openSidebar();
        }
    });
}
if (sidebarClose) {
    sidebarClose.addEventListener("click", () => {
        closeSidebar();
        if (sidebarToggle) sidebarToggle.focus();
    });
}
if (sidebarBackdrop) {
    sidebarBackdrop.addEventListener("click", closeSidebar);
}
document.addEventListener("keydown", event => {
    if (event.key === "Escape" && appSidebar && appSidebar.classList.contains("is-open")) {
        closeSidebar();
        if (sidebarToggle) sidebarToggle.focus();
    }
});

navLinks.forEach(link => {
    link.addEventListener("click", () => {
        if (link.dataset.navTarget) {
            setActiveNavLink(link.dataset.navTarget);
        }
        closeSidebar();
    });
});

if ("IntersectionObserver" in window) {
    const observedTargets = navLinks
        .map(link => getElement(link.dataset.navTarget))
        .filter(Boolean);
    const navObserver = new IntersectionObserver(entries => {
        const visible = entries
            .filter(entry => entry.isIntersecting)
            .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible.length > 0) {
            setActiveNavLink(visible[0].target.id);
        }
    }, { rootMargin: "-18% 0px -65% 0px", threshold: 0.01 });
    observedTargets.forEach(el => navObserver.observe(el));
}

// Quick-action focus shortcuts
document.querySelectorAll("[data-quick-focus]").forEach(btn => {
    btn.addEventListener("click", () => {
        const focusId = btn.dataset.quickFocus;
        setTimeout(() => {
            const target = getElement(focusId);
            if (target && typeof target.focus === "function") {
                target.focus({ preventScroll: true });
            }
        }, 350);
    });
});

// Tutor Ctrl+Enter shortcut & Notes char counter
const tutorQuestionEl = getElement("question");
if (tutorQuestionEl) {
    tutorQuestionEl.addEventListener("keydown", event => {
        if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
            event.preventDefault();
            const askBtn = getElement("askButton");
            if (askBtn && !askBtn.disabled) askBtn.click();
        }
    });
}

const notesTextarea = getElement("notes");
const notesCountHint = getElement("notesCountHint");
if (notesTextarea && notesCountHint) {
    notesTextarea.addEventListener("input", () => {
        const len = notesTextarea.value.length;
        notesCountHint.textContent = `${len.toLocaleString()} character${len === 1 ? "" : "s"}`;
    });
}

// Flashcard keyboard shortcuts (Space to flip, Arrows to navigate)
const flashcardStageEl = getElement("flashcardStage");
if (flashcardStageEl) {
    flashcardStageEl.addEventListener("keydown", event => {
        if (event.target.tagName === "INPUT" || event.target.tagName === "TEXTAREA") return;
        if (event.key === "ArrowRight" && activeCardIndex < activeFlashcards.length - 1) {
            event.preventDefault();
            activeCardIndex += 1;
            renderActiveFlashcard();
        } else if (event.key === "ArrowLeft" && activeCardIndex > 0) {
            event.preventDefault();
            activeCardIndex -= 1;
            renderActiveFlashcard();
        } else if (event.key === " " && event.target === flashcardStageEl) {
            event.preventDefault();
            toggleFlip();
        }
    });
}

// Pure SVG Helpers (Zero External Chart Libraries)
const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs = {}, text = "") {
    const node = document.createElementNS(SVG_NS, tag);
    Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, String(v)));
    if (text) node.textContent = text;
    return node;
}

function createChartEmptyState(iconChar, messageText) {
    const box = document.createElement("div");
    box.className = "empty-state";
    const icon = document.createElement("span");
    icon.className = "empty-state-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = iconChar;
    const p = document.createElement("p");
    p.textContent = messageText;
    p.style.margin = "0";
    box.append(icon, p);
    return box;
}

function createDonutSvg(percentage, size = 138, strokeWidth = 13, centerLabel = null) {
    const r = (size - strokeWidth) / 2;
    const cx = size / 2;
    const cy = size / 2;
    const circumference = 2 * Math.PI * r;
    const clamped = Math.max(0, Math.min(100, Number(percentage) || 0));
    const offset = circumference * (1 - clamped / 100);

    const svg = svgEl("svg", {
        viewBox: `0 0 ${size} ${size}`,
        class: "chart-svg",
        role: "img",
        "aria-label": `${clamped}%`
    });
    svg.appendChild(svgEl("circle", {
        cx, cy, r,
        fill: "none",
        stroke: "var(--heat-0)",
        "stroke-width": strokeWidth
    }));
    svg.appendChild(svgEl("circle", {
        cx, cy, r,
        fill: "none",
        stroke: "var(--primary)",
        "stroke-width": strokeWidth,
        "stroke-linecap": "round",
        "stroke-dasharray": circumference.toFixed(2),
        "stroke-dashoffset": offset.toFixed(2),
        transform: `rotate(-90 ${cx} ${cy})`
    }));
    svg.appendChild(svgEl("text", {
        x: cx,
        y: cy + 6,
        "text-anchor": "middle",
        fill: "var(--text)",
        "font-size": size > 120 ? 24 : 20,
        "font-weight": 800
    }, centerLabel !== null ? centerLabel : `${Math.round(clamped)}%`));
    return svg;
}

function renderBarChartSvg(items, valueKey, unitLabel, barColor = "var(--primary)") {
    const width = 420;
    const height = 175;
    const padLeft = 28;
    const padRight = 10;
    const padTop = 20;
    const padBottom = 30;
    const plotW = width - padLeft - padRight;
    const plotH = height - padTop - padBottom;
    const maxVal = Math.max(1, ...items.map(i => Number(i[valueKey]) || 0));

    const svg = svgEl("svg", {
        viewBox: `0 0 ${width} ${height}`,
        class: "chart-svg",
        role: "img",
        "aria-label": `${unitLabel} bar chart`
    });

    [0, 0.5, 1].forEach(ratio => {
        const y = padTop + plotH * (1 - ratio);
        svg.appendChild(svgEl("line", { x1: padLeft, y1: y, x2: width - padRight, y2: y, class: "chart-grid-line" }));
        svg.appendChild(svgEl("text", {
            x: padLeft - 6, y: y + 4,
            "text-anchor": "end",
            class: "chart-axis-text"
        }, String(Math.round(maxVal * ratio))));
    });

    const slotW = plotW / items.length;
    const barW = Math.min(34, slotW * 0.58);

    items.forEach((item, idx) => {
        const val = Number(item[valueKey]) || 0;
        const barH = val > 0 ? Math.max(4, (val / maxVal) * plotH) : 0;
        const x = padLeft + idx * slotW + (slotW - barW) / 2;
        const y = padTop + plotH - barH;

        const g = svgEl("g");
        g.appendChild(svgEl("title", {}, `${item.date} (IST): ${val} ${unitLabel}`));
        if (barH > 0) {
            g.appendChild(svgEl("rect", {
                x, y, width: barW, height: barH, rx: 6, fill: barColor
            }));
            g.appendChild(svgEl("text", {
                x: x + barW / 2, y: y - 5,
                "text-anchor": "middle",
                class: "chart-value-text"
            }, String(val)));
        }
        g.appendChild(svgEl("text", {
            x: x + barW / 2, y: height - 10,
            "text-anchor": "middle",
            class: "chart-axis-text"
        }, item.label || item.date.slice(5)));
        svg.appendChild(g);
    });

    return svg;
}

function renderWeeklyActivityChart(series) {
    const el = getElement("weeklyActivityChart");
    if (!el) return;
    el.replaceChildren();
    const hasActivity = Array.isArray(series) && series.some(item => (Number(item.total_activities) || 0) > 0);
    if (!hasActivity) {
        el.appendChild(createChartEmptyState("📊", "No completed study activity in the last 7 IST days yet."));
        return;
    }
    el.appendChild(renderBarChartSvg(series, "total_activities", "activities", "var(--primary)"));
}

function renderFocusTimeChart(series) {
    const el = getElement("focusTimeChart");
    if (!el) return;
    el.replaceChildren();
    const hasFocus = Array.isArray(series) && series.some(item => (Number(item.minutes) || 0) > 0);
    if (!hasFocus) {
        el.appendChild(createChartEmptyState("⏱️", "Complete a Pomodoro focus session to visualize daily focus minutes."));
        return;
    }
    el.appendChild(renderBarChartSvg(series, "minutes", "min", "var(--primary-accent)"));
}

function renderQuizPerformanceChart(series) {
    const el = getElement("quizPerformanceChart");
    if (!el) return;
    el.replaceChildren();
    if (!Array.isArray(series) || series.length === 0) {
        el.appendChild(createChartEmptyState("📝", "Complete an interactive quiz to track your score trend over time."));
        return;
    }

    const width = 420;
    const height = 175;
    const padLeft = 34;
    const padRight = 18;
    const padTop = 20;
    const padBottom = 30;
    const plotW = width - padLeft - padRight;
    const plotH = height - padTop - padBottom;

    const svg = svgEl("svg", {
        viewBox: `0 0 ${width} ${height}`,
        class: "chart-svg",
        role: "img",
        "aria-label": "Quiz score percentage trend chart"
    });

    [0, 50, 100].forEach(val => {
        const y = padTop + plotH * (1 - val / 100);
        svg.appendChild(svgEl("line", { x1: padLeft, y1: y, x2: width - padRight, y2: y, class: "chart-grid-line" }));
        svg.appendChild(svgEl("text", { x: padLeft - 6, y: y + 4, "text-anchor": "end", class: "chart-axis-text" }, `${val}%`));
    });

    const stepX = series.length > 1 ? plotW / (series.length - 1) : 0;
    const points = series.map((item, idx) => {
        const x = series.length > 1 ? padLeft + idx * stepX : padLeft + plotW / 2;
        const pct = Math.max(0, Math.min(100, Number(item.percentage) || 0));
        const y = padTop + plotH * (1 - pct / 100);
        return { x, y, item, pct, idx };
    });

    if (points.length > 1) {
        const linePath = points.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
        const areaPath = `${linePath} L${points[points.length - 1].x.toFixed(1)},${(padTop + plotH).toFixed(1)} L${points[0].x.toFixed(1)},${(padTop + plotH).toFixed(1)} Z`;
        svg.appendChild(svgEl("path", { d: areaPath, fill: "var(--soft-primary)", opacity: "0.75" }));
        svg.appendChild(svgEl("path", { d: linePath, fill: "none", stroke: "var(--primary)", "stroke-width": 2.6, "stroke-linejoin": "round", "stroke-linecap": "round" }));
    }

    points.forEach(p => {
        const g = svgEl("g");
        g.appendChild(svgEl("title", {}, `${p.item.topic}: ${p.item.score}/${p.item.total_questions} (${p.pct}%)`));
        g.appendChild(svgEl("circle", { cx: p.x, cy: p.y, r: 5, fill: "var(--surface)", stroke: "var(--primary)", "stroke-width": 2.5 }));
        g.appendChild(svgEl("text", { x: p.x, y: p.y - 9, "text-anchor": "middle", class: "chart-value-text" }, `${Math.round(p.pct)}%`));
        g.appendChild(svgEl("text", { x: p.x, y: height - 10, "text-anchor": "middle", class: "chart-axis-text" }, `#${p.idx + 1}`));
        svg.appendChild(g);
    });

    el.appendChild(svg);
}

function renderTaskCompletionChart(taskData) {
    const el = getElement("taskCompletionChart");
    if (!el) return;
    el.replaceChildren();
    if (!taskData || (Number(taskData.total) || 0) === 0) {
        el.appendChild(createChartEmptyState("✅", "Add study tasks to view completion ratio and priority breakdown."));
        return;
    }

    const layout = document.createElement("div");
    layout.className = "donut-layout";

    const donutWrap = document.createElement("div");
    donutWrap.className = "donut-svg-wrap";
    donutWrap.appendChild(createDonutSvg(taskData.percentage, 138, 13));

    const side = document.createElement("div");
    side.className = "priority-breakdown";

    const overview = document.createElement("div");
    overview.className = "saved-item-meta";
    overview.textContent = `${taskData.completed} completed · ${taskData.pending} pending (${taskData.total} total)`;
    side.appendChild(overview);

    const byPriority = taskData.by_priority || {};
    [["high", "High Priority"], ["medium", "Medium Priority"], ["low", "Low Priority"]].forEach(([key, label]) => {
        const entry = byPriority[key] || { total: 0, completed: 0 };
        const pct = entry.total > 0 ? Math.round((entry.completed / entry.total) * 100) : 0;

        const row = document.createElement("div");
        const head = document.createElement("div");
        head.className = "priority-row-head";
        const lbl = document.createElement("span");
        lbl.textContent = label;
        const val = document.createElement("span");
        val.textContent = `${entry.completed}/${entry.total}`;
        head.append(lbl, val);

        const track = document.createElement("div");
        track.className = "progress-track mini-progress-track";
        track.style.marginTop = "0";
        const fill = document.createElement("div");
        fill.className = "progress-fill";
        fill.style.width = `${pct}%`;
        track.appendChild(fill);

        row.append(head, track);
        side.appendChild(row);
    });

    layout.append(donutWrap, side);
    el.appendChild(layout);
}

function renderStreakCalendar(calendarDays, todayIst) {
    const grid = getElement("streakCalendarGrid");
    const summaryEl = getElement("streakCalendarSummary");
    if (!grid) return;
    grid.replaceChildren();

    const days = Array.isArray(calendarDays) ? calendarDays : [];
    const activeCount = days.filter(d => d.active).length;
    if (summaryEl) {
        summaryEl.textContent = `${activeCount} active ${activeCount === 1 ? "day" : "days"} in the last 28 days · IST (UTC+05:30)`;
    }

    days.forEach(day => {
        const cell = document.createElement("div");
        cell.className = `calendar-cell level-${day.level || 0}`;
        if (day.date === todayIst) cell.classList.add("is-today");
        cell.title = `${day.date} (IST): ${day.activities || 0} completed ${day.activities === 1 ? "activity" : "activities"}`;

        const dayNum = document.createElement("strong");
        dayNum.textContent = day.date.slice(8, 10);
        const sub = document.createElement("span");
        sub.textContent = day.activities > 0 ? `${day.activities}` : day.label.slice(3);
        cell.append(dayNum, sub);
        grid.appendChild(cell);
    });
}

async function loadAnalytics() {
    try {
        const data = await apiRequest("/api/analytics");
        renderWeeklyActivityChart(data.weekly_study_activity);
        renderFocusTimeChart(data.focus_time_series);
        renderQuizPerformanceChart(data.quiz_performance_series);
        renderTaskCompletionChart(data.task_completion);
        renderStreakCalendar(data.streak_calendar, data.today_ist);
        if (data.today_summary) applyTodaySummaryStats(data.today_summary);
        if (Array.isArray(data.upcoming_exams)) renderUpcomingExams(data.upcoming_exams);
    } catch (error) {
        console.error("Could not load analytics:", error);
    }
}

const refreshAnalyticsButton = getElement("refreshAnalyticsButton");
if (refreshAnalyticsButton) {
    refreshAnalyticsButton.addEventListener("click", () => {
        loadAnalytics();
        loadWeakTopics();
        refreshDashboard();
    });
}

loadAnalytics();

console.log("StudyMate AI loaded successfully!");
