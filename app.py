# ============================================================
# AI STUDYMATE - FUTURISTIC AI LEARNING PLATFORM (POLISHED UI)
# ============================================================

import os
import re
import json
import math
import hmac
import random
import html
import sqlite3
import hashlib
import secrets
import streamlit as st

from io import BytesIO
from datetime import datetime, date, timedelta
from collections import Counter
from dotenv import load_dotenv
from pypdf import PdfReader
from google import genai
from google.genai import types


# Render custom HTML with Streamlit's dedicated HTML renderer.
# Markdown can treat indented lines after blank lines as code blocks,
# which prevents literal HTML tags from appearing on screen.
_original_st_markdown = st.markdown

def _render_markdown_with_html_fix(body, *args, **kwargs):
    if kwargs.get("unsafe_allow_html", False) and isinstance(body, str):
        if hasattr(st, "html"):
            st.html(body)
            return None

        body = "\n".join(
            line.strip() for line in body.splitlines() if line.strip()
        )
        kwargs.pop("unsafe_allow_html", None)
    return _original_st_markdown(body, *args, **kwargs)

st.markdown = _render_markdown_with_html_fix


# ============================================================
# 1. PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="AI StudyMate",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded"
)


# ============================================================
# 2. GEMINI CONFIGURATION
# ============================================================

load_dotenv(override=True)

api_key = os.getenv("GEMINI_API_KEY", "").strip()
MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
REQUEST_TIMEOUT_MS = 35000  # 35 seconds in milliseconds
client = None

if api_key:
    try:
        http_kwargs = {"timeout": REQUEST_TIMEOUT_MS}

        # Fail fast (1 attempt) so Streamlit never hangs inside hidden retry loops
        # or wastes free-tier quota on repeated retries.
        if hasattr(types, "HttpRetryOptions"):
            http_kwargs["retry_options"] = types.HttpRetryOptions(attempts=1)

        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(**http_kwargs)
        )

    except Exception as e:
        st.error(f"Gemini configuration error: {e}")


def generate_ai_response(prompt, max_output_tokens=2048):
    if client is None:
        raise RuntimeError(
            "Gemini API is not configured. Check GEMINI_API_KEY in your .env file."
        )

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            max_output_tokens=max_output_tokens
        )
    )

    text = getattr(response, "text", None)
    if not text or not text.strip():
        raise RuntimeError("Gemini returned an empty response.")

    return text


def show_ai_error(error):
    error_message = str(error)
    error_type = type(error).__name__
    lowered = error_message.lower()

    if "429" in error_message or "resource_exhausted" in lowered:
        st.error("Gemini free-tier quota has been reached.")
        st.info(
            "Wait until the free quota resets before trying again. "
            "Repeated clicks will not restore the quota."
        )
    elif "503" in error_message or "unavailable" in lowered:
        st.error("The Gemini model is temporarily busy (high demand).")
        st.info(
            "Wait a few seconds and try again. If this keeps happening, "
            "you can switch GEMINI_MODEL in your .env file."
        )
    elif "timeout" in lowered or "timed out" in lowered or "deadline" in lowered:
        st.error("The Gemini request timed out after 35 seconds.")
        st.info(
            "Try a shorter question or smaller PDF, or check your internet connection."
        )
    elif (
        "403" in error_message
        or "permission_denied" in lowered
        or "api_key_invalid" in lowered
    ):
        st.error("Gemini rejected the request. Check that your API key is valid and enabled.")
    elif "404" in error_message or "not_found" in lowered:
        st.error(f"The model '{MODEL_NAME}' was not found. Check your model name.")
    else:
        st.error("Gemini is temporarily unavailable. Please try again later.")

    with st.expander("Technical details"):
        st.code(f"Model: {MODEL_NAME}\nType: {error_type}\n{error_message}")


# ============================================================
# 2B. SQLITE AUTH, STREAKS & SAVED LIBRARY DATABASE
# ============================================================

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "studymate.db")


def get_timestamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def get_today_str():
    return date.today().strftime("%Y-%m-%d")


def get_initials(full_name):
    parts = [p for p in (full_name or "").strip().split() if p]
    if not parts:
        return "S"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def hash_password(password):
    """Hash password using PBKDF2-HMAC-SHA256 with a unique random salt."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        120000
    ).hex()
    return f"{salt}${digest}"


def verify_password(password, stored_hash):
    """Safely compare password against stored salt$digest hash."""
    try:
        salt_hex, expected_hex = stored_hash.split("$", 1)
        computed_hex = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            120000
        ).hex()
        return hmac.compare_digest(computed_hex, expected_hex)
    except Exception:
        return False


def _ensure_column(conn, table_name, column_name, column_def):
    cols = [row[1] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()]
    if column_name not in cols:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_def}")


def init_db():
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                course TEXT NOT NULL DEFAULT '',
                daily_goal INTEGER NOT NULL DEFAULT 3,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS quiz_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 0,
                score INTEGER NOT NULL,
                total INTEGER NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS weak_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 0,
                topic TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 0,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS study_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 0,
                event_type TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS saved_summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                pdf_name TEXT NOT NULL,
                style TEXT NOT NULL,
                content TEXT NOT NULL,
                is_partial INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS saved_chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                pdf_name TEXT NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                sources_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            )
        """)

        for tbl in ("quiz_results", "weak_topics", "activities", "study_events"):
            _ensure_column(conn, tbl, "user_id", "INTEGER NOT NULL DEFAULT 0")

        conn.commit()


def db_create_user(raw_username, full_name, course, password, confirm_password):
    username = raw_username.strip().lower()
    full_name = full_name.strip()
    course = course.strip()

    if not re.match(r"^[a-z0-9_.]{3,24}$", username):
        return None, "Username must be 3–24 characters using lowercase letters, numbers, '_' or '.' only."
    if not full_name:
        return None, "Please enter your name."
    if len(password) < 6:
        return None, "Password must be at least 6 characters long."
    if password != confirm_password:
        return None, "Passwords do not match."

    pw_hash = hash_password(password)
    ts = get_timestamp()

    try:
        with sqlite3.connect(DB_PATH, timeout=10) as conn:
            cur = conn.execute(
                """
                INSERT INTO users (username, full_name, course, daily_goal, password_hash, created_at)
                VALUES (?, ?, ?, 3, ?, ?)
                """,
                (username, full_name, course, pw_hash, ts)
            )
            user_id = cur.lastrowid
            conn.commit()
    except sqlite3.IntegrityError:
        return None, "That username is already taken. Please choose another one."
    except Exception as e:
        return None, f"Could not create account: {e}"

    return {
        "id": user_id,
        "username": username,
        "full_name": full_name,
        "course": course,
        "daily_goal": 3,
        "created_at": ts
    }, None


def db_authenticate_user(raw_username, password):
    username = raw_username.strip().lower()
    if not username or not password:
        return None, "Please enter both username and password."

    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        row = conn.execute(
            """
            SELECT id, username, full_name, course, daily_goal, password_hash, created_at
            FROM users WHERE username = ?
            """,
            (username,)
        ).fetchone()

    if not row or not verify_password(password, row[5]):
        return None, "Invalid username or password."

    return {
        "id": row[0],
        "username": row[1],
        "full_name": row[2],
        "course": row[3],
        "daily_goal": row[4],
        "created_at": row[6]
    }, None


def db_update_user_profile(user_id, full_name, course, daily_goal):
    full_name = full_name.strip()
    course = course.strip()
    daily_goal = max(1, min(20, int(daily_goal)))

    if not full_name:
        return False, "Name cannot be empty."

    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(
            "UPDATE users SET full_name = ?, course = ?, daily_goal = ? WHERE id = ?",
            (full_name, course, daily_goal, user_id)
        )
        conn.commit()
    return True, None


def db_add_quiz_result(user_id, score, total, source, incorrect_topics):
    ts = get_timestamp()
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(
            "INSERT INTO quiz_results (user_id, score, total, source, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, score, total, source, ts)
        )
        for topic in incorrect_topics:
            conn.execute(
                "INSERT INTO weak_topics (user_id, topic, source, created_at) VALUES (?, ?, ?, ?)",
                (user_id, topic, source, ts)
            )
        conn.commit()
    return ts


def db_add_activity(user_id, message):
    ts = get_timestamp()
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(
            "INSERT INTO activities (user_id, message, created_at) VALUES (?, ?, ?)",
            (user_id, message, ts)
        )
        conn.commit()
    return ts


def db_add_event(user_id, event_type, detail):
    ts = get_timestamp()
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(
            "INSERT INTO study_events (user_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
            (user_id, event_type, detail, ts)
        )
        conn.commit()


def db_save_summary(user_id, pdf_name, style, content, is_partial=False):
    ts = get_timestamp()
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(
            """
            INSERT INTO saved_summaries (user_id, pdf_name, style, content, is_partial, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, pdf_name, style, content, 1 if is_partial else 0, ts)
        )
        conn.commit()
    return ts


def db_list_summaries(user_id, search_query=""):
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        if search_query.strip():
            like = f"%{search_query.strip()}%"
            rows = conn.execute(
                """
                SELECT id, pdf_name, style, content, is_partial, created_at
                FROM saved_summaries
                WHERE user_id = ? AND (pdf_name LIKE ? OR content LIKE ? OR style LIKE ?)
                ORDER BY id DESC
                """,
                (user_id, like, like, like)
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, pdf_name, style, content, is_partial, created_at
                FROM saved_summaries
                WHERE user_id = ?
                ORDER BY id DESC
                """,
                (user_id,)
            ).fetchall()
    return [
        {
            "id": r[0],
            "pdf_name": r[1],
            "style": r[2],
            "content": r[3],
            "is_partial": bool(r[4]),
            "created_at": r[5]
        }
        for r in rows
    ]


def db_delete_summary(user_id, summary_id):
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(
            "DELETE FROM saved_summaries WHERE id = ? AND user_id = ?",
            (summary_id, user_id)
        )
        conn.commit()


def db_save_chat(user_id, pdf_name, question, answer, sources):
    ts = get_timestamp()
    sources_json = json.dumps(sources or [])
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(
            """
            INSERT INTO saved_chats (user_id, pdf_name, question, answer, sources_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, pdf_name, question, answer, sources_json, ts)
        )
        conn.commit()
    return ts


def db_list_chats(user_id, search_query=""):
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        if search_query.strip():
            like = f"%{search_query.strip()}%"
            rows = conn.execute(
                """
                SELECT id, pdf_name, question, answer, sources_json, created_at
                FROM saved_chats
                WHERE user_id = ? AND (pdf_name LIKE ? OR question LIKE ? OR answer LIKE ?)
                ORDER BY id DESC
                """,
                (user_id, like, like, like)
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, pdf_name, question, answer, sources_json, created_at
                FROM saved_chats
                WHERE user_id = ?
                ORDER BY id DESC
                """,
                (user_id,)
            ).fetchall()

    items = []
    for r in rows:
        try:
            parsed_sources = json.loads(r[4]) if r[4] else []
        except Exception:
            parsed_sources = []
        items.append({
            "id": r[0],
            "pdf_name": r[1],
            "question": r[2],
            "answer": r[3],
            "sources": parsed_sources,
            "created_at": r[5]
        })
    return items


def db_delete_chat(user_id, chat_id):
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(
            "DELETE FROM saved_chats WHERE id = ? AND user_id = ?",
            (chat_id, user_id)
        )
        conn.commit()


def compute_streaks(date_strings):
    parsed = set()
    for ds in date_strings:
        try:
            parsed.add(datetime.strptime(ds[:10], "%Y-%m-%d").date())
        except Exception:
            continue

    if not parsed:
        return 0, 0

    today = date.today()
    current_streak = 0
    cursor = today if today in parsed else (today - timedelta(days=1))
    while cursor in parsed:
        current_streak += 1
        cursor -= timedelta(days=1)

    sorted_days = sorted(parsed)
    best_streak = 1
    run = 1
    for i in range(1, len(sorted_days)):
        if (sorted_days[i] - sorted_days[i - 1]).days == 1:
            run += 1
            if run > best_streak:
                best_streak = run
        else:
            run = 1

    return current_streak, best_streak


def db_get_streak_and_goal(user_id):
    today_prefix = get_today_str()
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        event_dates = [
            r[0] for r in conn.execute(
                "SELECT SUBSTR(created_at, 1, 10) FROM study_events WHERE user_id = ?",
                (user_id,)
            ).fetchall()
        ]
        quiz_dates = [
            r[0] for r in conn.execute(
                "SELECT SUBSTR(created_at, 1, 10) FROM quiz_results WHERE user_id = ?",
                (user_id,)
            ).fetchall()
        ]
        activity_dates = [
            r[0] for r in conn.execute(
                "SELECT SUBSTR(created_at, 1, 10) FROM activities WHERE user_id = ?",
                (user_id,)
            ).fetchall()
        ]

    today_actions = sum(1 for d in event_dates if d == today_prefix) + sum(
        1 for d in quiz_dates if d == today_prefix
    )
    all_dates = event_dates + quiz_dates + activity_dates
    current_streak, best_streak = compute_streaks(all_dates)

    return {
        "today_actions": today_actions,
        "current_streak": current_streak,
        "best_streak": best_streak,
        "active_days": len({d for d in all_dates if d})
    }


def db_load_progress(user_id):
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        quiz_rows = conn.execute(
            "SELECT score, total, source, created_at FROM quiz_results WHERE user_id = ? ORDER BY id ASC",
            (user_id,)
        ).fetchall()
        topic_rows = conn.execute(
            "SELECT topic FROM weak_topics WHERE user_id = ? ORDER BY id ASC",
            (user_id,)
        ).fetchall()
        activity_rows = conn.execute(
            "SELECT message, created_at FROM activities WHERE user_id = ? ORDER BY id DESC LIMIT 10",
            (user_id,)
        ).fetchall()
        event_rows = conn.execute(
            "SELECT event_type, COUNT(*) FROM study_events WHERE user_id = ? GROUP BY event_type",
            (user_id,)
        ).fetchall()

    counts = {row[0]: row[1] for row in event_rows}
    return {
        "quiz_history": [
            {
                "score": row[0],
                "total": row[1],
                "source": row[2],
                "created_at": row[3]
            }
            for row in quiz_rows
        ],
        "wrong_topics": [row[0] for row in topic_rows],
        "activity": [f"{row[1]} • {row[0]}" for row in activity_rows],
        "total_docs_saved": counts.get("pdf_processed", 0),
        "total_questions_saved": counts.get("question_asked", 0),
        "total_summaries_saved": counts.get("summary_generated", 0)
    }


def db_reset_user_progress(user_id):
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        for tbl in (
            "quiz_results",
            "weak_topics",
            "activities",
            "study_events",
            "saved_summaries",
            "saved_chats"
        ):
            conn.execute(f"DELETE FROM {tbl} WHERE user_id = ?", (user_id,))
        conn.commit()


try:
    init_db()
except Exception as db_init_error:
    st.warning(f"Local database could not be initialized: {db_init_error}")


# ============================================================
# 3. SESSION STATE
# ============================================================

defaults = {
    "user": None,
    "pdf_text": [],
    "pdf_chunks": [],
    "pdf_tfidf": None,
    "pdf_stats": {},
    "pdf_name": "",
    "processed": False,

    "chat_history": [],
    "summary_text": "",
    "summary_meta": {},
    "summary_cache": {},

    "quiz_questions": [],
    "quiz_user_answers": [],
    "quiz_source": "Sample Quiz",
    "quiz_attempt_id": 1,
    "quiz_history": [],
    "quiz_submitted": False,
    "quiz_seen": [],
    "quiz_score": 0,
    "wrong_topics": [],

    "activity": [],
    "total_docs_saved": 0,
    "total_questions_saved": 0,
    "total_summaries_saved": 0,
    "db_loaded": False,

    "navigation": "Dashboard"
}

for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value


def reset_user_session():
    for key, value in defaults.items():
        if isinstance(value, list):
            st.session_state[key] = []
        elif isinstance(value, dict):
            st.session_state[key] = {}
        else:
            st.session_state[key] = value


def add_activity(message):
    user = st.session_state.user
    if not user:
        return
    try:
        ts = db_add_activity(user["id"], message)
        entry = f"{ts} • {message}"
    except Exception:
        entry = f"{get_timestamp()} • {message}"

    st.session_state.activity.insert(0, entry)
    st.session_state.activity = st.session_state.activity[:10]


def record_study_event(event_type, detail):
    user = st.session_state.user
    if not user:
        return
    try:
        db_add_event(user["id"], event_type, detail)
    except Exception:
        pass

    if event_type == "pdf_processed":
        st.session_state.total_docs_saved += 1
    elif event_type == "question_asked":
        st.session_state.total_questions_saved += 1
    elif event_type == "summary_generated":
        st.session_state.total_summaries_saved += 1


# ============================================================
# 4. POLISHED FUTURISTIC UI DESIGN SYSTEM
# ============================================================

st.markdown("""
<style>

/* ---------------------------------------------------------
   FONTS & CUSTOM DARK SCROLLBAR
--------------------------------------------------------- */

@import url(
'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap'
);

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
}

::-webkit-scrollbar {
    width: 8px;
    height: 8px;
}

::-webkit-scrollbar-track {
    background: #080A12;
}

::-webkit-scrollbar-thumb {
    background: #272E4B;
    border-radius: 10px;
}

::-webkit-scrollbar-thumb:hover {
    background: #6E4EFF;
}


/* ---------------------------------------------------------
   APP BACKGROUND & LAYOUT (LAPTOP-FRIENDLY RHYTHM)
--------------------------------------------------------- */

.stApp {
    background:
        radial-gradient(circle at 8% 4%, rgba(124, 77, 255, 0.14), transparent 32%),
        radial-gradient(circle at 92% 10%, rgba(37, 137, 255, 0.11), transparent 30%),
        radial-gradient(circle at 50% 100%, rgba(90, 52, 180, 0.06), transparent 40%),
        #070911;
    color: #F4F6FF;
}

.block-container {
    max-width: 1380px;
    padding-top: 1.15rem;
    padding-bottom: 2.5rem;
}

/* Hide default Streamlit chrome clutter slightly for cleaner demo */
#MainMenu {
    visibility: hidden;
}

footer {
    visibility: hidden;
}


/* ---------------------------------------------------------
   TYPOGRAPHY & CONTRAST
--------------------------------------------------------- */

h1, h2, h3, h4 {
    color: #F5F7FF !important;
    font-weight: 750 !important;
    letter-spacing: -0.02em;
}

p, label, li {
    color: #C6CEE3;
}

small, [data-testid="stCaptionContainer"] p {
    color: #96A2C2 !important;
}


/* ---------------------------------------------------------
   SIDEBAR NAVIGATION (ACTIVE NEON BAR, NO RADIO DOTS)
--------------------------------------------------------- */

section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0B0E18 0%, #090C15 100%);
    border-right: 1px solid rgba(148, 163, 224, 0.12);
}

section[data-testid="stSidebar"] * {
    color: #E7EAFA;
}

.sidebar-brand {
    padding: 4px 2px 10px 2px;
}

.sidebar-brand-title {
    font-size: 24px;
    font-weight: 800;
    letter-spacing: -0.03em;
    color: #FFFFFF;
}

.sidebar-brand-sub {
    font-size: 10px;
    font-weight: 600;
    color: #8C98BA;
    letter-spacing: 0.14em;
    margin-top: 3px;
}

.sidebar-user-card {
    display: flex;
    align-items: center;
    gap: 11px;
    background: rgba(22, 27, 46, 0.85);
    border: 1px solid rgba(148, 163, 224, 0.14);
    border-radius: 13px;
    padding: 10px 12px;
    margin-top: 8px;
}

.avatar-circle {
    width: 36px;
    height: 36px;
    border-radius: 11px;
    background: linear-gradient(135deg, #7C4DFF, #2589FF);
    color: #FFFFFF !important;
    font-size: 13px;
    font-weight: 800;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    box-shadow: 0 4px 14px rgba(100, 72, 255, 0.35);
}

.sidebar-user-name {
    font-size: 13px;
    font-weight: 700;
    color: #F4F6FF !important;
    line-height: 1.2;
}

.sidebar-user-sub {
    font-size: 11px;
    color: #8E9BBE !important;
    margin-top: 2px;
}

.sidebar-menu-label {
    font-size: 10px;
    font-weight: 700;
    color: #7985A8 !important;
    letter-spacing: 0.14em;
    margin-bottom: 6px;
}

/* Hide radio dots in sidebar */
section[data-testid="stSidebar"] .stRadio div[role="radiogroup"] {
    gap: 5px;
}

section[data-testid="stSidebar"] .stRadio div[role="radiogroup"] label > div:first-child {
    display: none !important;
}

section[data-testid="stSidebar"] .stRadio label {
    background: rgba(20, 24, 41, 0.55);
    border: 1px solid rgba(148, 163, 224, 0.08);
    border-left: 3px solid transparent;
    border-radius: 11px;
    padding: 9px 13px;
    margin: 0;
    width: 100%;
    transition: all 0.2s ease;
    cursor: pointer;
}

section[data-testid="stSidebar"] .stRadio label:hover {
    background: rgba(34, 38, 66, 0.9);
    border-color: rgba(138, 104, 255, 0.35);
    transform: translateX(2px);
}

/* Active item highlight */
section[data-testid="stSidebar"] .stRadio label:has(input:checked) {
    background: linear-gradient(90deg, rgba(124, 77, 255, 0.24) 0%, rgba(37, 137, 255, 0.10) 100%) !important;
    border: 1px solid rgba(155, 123, 255, 0.48) !important;
    border-left: 3px solid #A78BFA !important;
    box-shadow: 0 4px 16px rgba(96, 68, 255, 0.18);
}

section[data-testid="stSidebar"] .stRadio label:has(input:checked) p {
    color: #FFFFFF !important;
    font-weight: 700 !important;
}

.doc-chip-ready {
    background: rgba(52, 211, 153, 0.08);
    border: 1px solid rgba(52, 211, 153, 0.28);
    border-radius: 12px;
    padding: 11px 12px;
}

.doc-chip-empty {
    background: rgba(251, 191, 36, 0.07);
    border: 1px solid rgba(251, 191, 36, 0.25);
    border-radius: 12px;
    padding: 11px 12px;
}

.doc-chip-title {
    font-size: 12px;
    font-weight: 700;
    color: #F4F6FF !important;
    word-break: break-word;
}

.doc-chip-meta {
    font-size: 11px;
    color: #9CA9CA !important;
    margin-top: 3px;
}


/* ---------------------------------------------------------
   TOP HEADER & COMPACT INNER PAGE HEADER
--------------------------------------------------------- */

.top-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: rgba(16, 20, 35, 0.86);
    backdrop-filter: blur(10px);
    border: 1px solid rgba(148, 163, 224, 0.14);
    border-radius: 14px;
    padding: 11px 18px;
    margin-bottom: 18px;
}

.brand-name {
    font-size: 16px;
    font-weight: 800;
    color: #FFFFFF;
}

.brand-highlight {
    color: #A98AFF;
}

.header-subtitle {
    color: #8E9BBE;
    font-size: 11px;
    margin-top: 1px;
}

.header-status {
    color: #5BE9B9;
    font-size: 12px;
    font-weight: 600;
    background: rgba(52, 211, 153, 0.09);
    border: 1px solid rgba(52, 211, 153, 0.25);
    border-radius: 20px;
    padding: 5px 12px;
}

.page-head {
    padding-bottom: 10px;
    margin-bottom: 16px;
    border-bottom: 1px solid rgba(148, 163, 224, 0.12);
}

.page-eyebrow {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.14em;
    color: #A98AFF;
    text-transform: uppercase;
    margin-bottom: 4px;
}

.page-title {
    font-size: 27px;
    font-weight: 800;
    color: #FFFFFF;
    letter-spacing: -0.025em;
    line-height: 1.2;
}

.page-sub {
    font-size: 13px;
    color: #97A4C6;
    margin-top: 5px;
}


/* ---------------------------------------------------------
   HERO BANNER (LOGIN & DASHBOARD ONLY)
--------------------------------------------------------- */

.hero-card {
    position: relative;
    overflow: hidden;
    background: linear-gradient(120deg, #16132E 0%, #241954 52%, #0F2B56 100%);
    border: 1px solid rgba(140, 108, 255, 0.36);
    border-radius: 20px;
    padding: 26px 30px;
    margin-bottom: 18px;
    box-shadow: 0 12px 36px rgba(72, 46, 175, 0.18);
    animation: fadeIn 0.45s ease;
}

.hero-card:after {
    content: "";
    position: absolute;
    width: 240px;
    height: 240px;
    right: -65px;
    top: -90px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(56, 189, 248, 0.20), transparent 68%);
}

.hero-tag {
    display: inline-block;
    color: #C7B6FF;
    background: rgba(155, 123, 255, 0.14);
    border: 1px solid rgba(155, 123, 255, 0.35);
    border-radius: 20px;
    padding: 5px 12px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.1em;
    margin-bottom: 11px;
}

.hero-title {
    font-size: 30px;
    font-weight: 800;
    color: #FFFFFF;
    letter-spacing: -0.03em;
    line-height: 1.18;
    margin-bottom: 9px;
}

.hero-description {
    color: #C2CBE6;
    font-size: 13.5px;
    max-width: 660px;
    line-height: 1.65;
}

.login-pills {
    display: flex;
    justify-content: center;
    gap: 10px;
    flex-wrap: wrap;
    margin-top: 16px;
}

.login-pill {
    font-size: 11px;
    font-weight: 600;
    color: #C7D0EB;
    background: rgba(20, 25, 45, 0.85);
    border: 1px solid rgba(148, 163, 224, 0.18);
    border-radius: 20px;
    padding: 6px 12px;
}


/* ---------------------------------------------------------
   STREAK & DAILY GOAL COMPACT BAR
--------------------------------------------------------- */

.streak-strip {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 14px;
    background: rgba(17, 21, 37, 0.92);
    border: 1px solid rgba(148, 163, 224, 0.15);
    border-radius: 15px;
    padding: 14px 20px;
    margin-bottom: 10px;
}

.streak-item {
    display: flex;
    align-items: center;
    gap: 11px;
}

.streak-value {
    font-size: 18px;
    font-weight: 800;
    color: #FFFFFF;
    font-variant-numeric: tabular-nums;
    line-height: 1.1;
}

.streak-label {
    font-size: 11px;
    color: #93A0C2;
    font-weight: 500;
}


/* ---------------------------------------------------------
   SECTION HEADERS
--------------------------------------------------------- */

.section-heading {
    font-size: 18px;
    font-weight: 750;
    color: #F4F6FF;
    margin-top: 22px;
    margin-bottom: 3px;
    letter-spacing: -0.015em;
}

.section-description {
    color: #8F9CBE;
    font-size: 12.5px;
    margin-bottom: 14px;
}


/* ---------------------------------------------------------
   METRIC, PANEL, FEATURE & ICON BADGE CARDS
--------------------------------------------------------- */

.icon-badge {
    width: 38px;
    height: 38px;
    border-radius: 11px;
    background: rgba(124, 77, 255, 0.14);
    border: 1px solid rgba(148, 118, 255, 0.25);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 18px;
    flex-shrink: 0;
}

.icon-badge-blue {
    background: rgba(37, 137, 255, 0.13);
    border-color: rgba(56, 189, 248, 0.28);
}

.icon-badge-amber {
    background: rgba(251, 191, 36, 0.12);
    border-color: rgba(251, 191, 36, 0.28);
}

.icon-badge-mint {
    background: rgba(52, 211, 153, 0.12);
    border-color: rgba(52, 211, 153, 0.28);
}

.metric-card {
    background: linear-gradient(155deg, rgba(22, 27, 45, 0.96), rgba(14, 18, 31, 0.96));
    border: 1px solid rgba(148, 163, 224, 0.14);
    border-radius: 16px;
    padding: 18px;
    min-height: 118px;
    transition: transform 0.22s ease, border-color 0.22s ease, box-shadow 0.22s ease;
}

.metric-card:hover {
    transform: translateY(-3px);
    border-color: rgba(138, 104, 255, 0.45);
    box-shadow: 0 10px 26px rgba(96, 68, 255, 0.14);
}

.metric-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;
}

.metric-label {
    color: #99A6C8;
    font-size: 12px;
    font-weight: 600;
}

.metric-value {
    color: #FFFFFF;
    font-size: 28px;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.02em;
}

.panel {
    background: rgba(18, 22, 38, 0.92);
    border: 1px solid rgba(148, 163, 224, 0.14);
    border-radius: 16px;
    padding: 18px 20px;
    margin-bottom: 14px;
    transition: border-color 0.2s ease;
}

.panel:hover {
    border-color: rgba(138, 104, 255, 0.34);
}

.feature-card {
    background: rgba(19, 24, 41, 0.92);
    border: 1px solid rgba(148, 163, 224, 0.14);
    border-radius: 16px;
    padding: 18px;
    min-height: 142px;
    margin-bottom: 8px;
    transition: transform 0.22s ease, border-color 0.22s ease, background 0.22s ease;
}

.feature-card:hover {
    transform: translateY(-3px);
    border-color: rgba(138, 104, 255, 0.5);
    background: rgba(25, 31, 54, 0.96);
}

.feature-title {
    color: #F5F7FF;
    font-size: 15px;
    font-weight: 700;
    margin-top: 12px;
    margin-bottom: 5px;
}

.feature-description {
    color: #9AA7C9;
    font-size: 12.5px;
    line-height: 1.55;
}

.empty-state {
    background: rgba(17, 21, 37, 0.85);
    border: 1px dashed rgba(148, 163, 224, 0.26);
    border-radius: 18px;
    padding: 36px 24px;
    text-align: center;
    margin: 14px 0 18px 0;
}

.empty-state-icon {
    font-size: 38px;
    margin-bottom: 10px;
}

.empty-state-title {
    font-size: 17px;
    font-weight: 700;
    color: #F4F6FF;
    margin-bottom: 6px;
}

.empty-state-desc {
    font-size: 13px;
    color: #97A4C6;
    max-width: 460px;
    margin: 0 auto;
    line-height: 1.6;
}


/* ---------------------------------------------------------
   BUTTON HIERARCHY (PRIMARY GRADIENT vs SECONDARY GLASS)
--------------------------------------------------------- */

/* Primary CTA */
.stButton > button[kind="primary"],
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-primaryFormSubmit"] {
    background: linear-gradient(100deg, #7C4DFF 0%, #2589FF 100%) !important;
    color: #FFFFFF !important;
    border: 1px solid rgba(167, 139, 250, 0.45) !important;
    border-radius: 11px !important;
    min-height: 42px;
    font-weight: 700 !important;
    box-shadow: 0 5px 18px rgba(90, 72, 255, 0.28);
    transition: all 0.2s ease !important;
}

.stButton > button[kind="primary"]:hover,
[data-testid="stBaseButton-primary"]:hover,
[data-testid="stBaseButton-primaryFormSubmit"]:hover {
    transform: translateY(-2px);
    box-shadow: 0 8px 26px rgba(90, 72, 255, 0.42) !important;
    border-color: #C4B5FD !important;
}

/* Secondary Glass Buttons */
.stButton > button[kind="secondary"],
[data-testid="stBaseButton-secondary"],
[data-testid="stBaseButton-secondaryFormSubmit"],
[data-testid="stDownloadButton"] > button {
    background: rgba(21, 27, 46, 0.92) !important;
    color: #E5E9F9 !important;
    border: 1px solid rgba(148, 163, 224, 0.22) !important;
    border-radius: 11px !important;
    min-height: 40px;
    font-weight: 600 !important;
    box-shadow: none !important;
    transition: all 0.2s ease !important;
}

.stButton > button[kind="secondary"]:hover,
[data-testid="stBaseButton-secondary"]:hover,
[data-testid="stBaseButton-secondaryFormSubmit"]:hover,
[data-testid="stDownloadButton"] > button:hover {
    background: rgba(34, 41, 70, 0.98) !important;
    border-color: rgba(155, 123, 255, 0.58) !important;
    color: #FFFFFF !important;
    transform: translateY(-1px);
}


/* ---------------------------------------------------------
   INPUTS, TABS, EXPANDERS & FILE UPLOADER
--------------------------------------------------------- */

.stTextInput input,
.stTextArea textarea,
.stNumberInput input,
[data-baseweb="select"] > div {
    background: #101526 !important;
    color: #F4F6FF !important;
    border: 1px solid rgba(148, 163, 224, 0.22) !important;
    border-radius: 11px !important;
}

.stTextInput input:focus,
.stTextArea textarea:focus {
    border-color: #8B64FF !important;
    box-shadow: 0 0 0 1px rgba(139, 100, 255, 0.6) !important;
}

[data-testid="stFileUploader"] {
    background: rgba(18, 23, 40, 0.92);
    border: 1.5px dashed rgba(139, 100, 255, 0.45);
    border-radius: 16px;
    padding: 18px;
}

/* Styled tabs with glowing active underline */
.stTabs [data-baseweb="tab-list"] {
    gap: 8px;
    border-bottom: 1px solid rgba(148, 163, 224, 0.14);
}

.stTabs [data-baseweb="tab"] {
    background: transparent !important;
    color: #96A3C6 !important;
    font-weight: 600 !important;
    padding: 10px 16px !important;
    border-radius: 10px 10px 0 0;
}

.stTabs [aria-selected="true"] {
    color: #FFFFFF !important;
    background: rgba(124, 77, 255, 0.12) !important;
    border-bottom: 2px solid #9B7BFF !important;
}

/* Styled expanders */
[data-testid="stExpander"] {
    background: rgba(17, 21, 37, 0.85) !important;
    border: 1px solid rgba(148, 163, 224, 0.14) !important;
    border-radius: 14px !important;
    overflow: hidden;
    margin-bottom: 10px;
}


/* ---------------------------------------------------------
   CHAT BUBBLES & CITATION PILLS
--------------------------------------------------------- */

[data-testid="stChatMessage"] {
    background: rgba(19, 24, 42, 0.95);
    border: 1px solid rgba(148, 163, 224, 0.15);
    border-left: 3px solid #38BDF8;
    border-radius: 14px;
    padding: 14px 16px;
    margin-bottom: 11px;
}

[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {
    background: rgba(41, 29, 82, 0.55);
    border-color: rgba(155, 123, 255, 0.28);
    border-left: 3px solid #A78BFA;
}

.cite-pill {
    display: inline-block;
    font-size: 11px;
    font-weight: 600;
    color: #93C5FD;
    background: rgba(37, 137, 255, 0.12);
    border: 1px solid rgba(56, 189, 248, 0.28);
    border-radius: 20px;
    padding: 3px 10px;
    margin-right: 6px;
    margin-bottom: 5px;
}


/* ---------------------------------------------------------
   QUIZ CARDS & COLOR-CODED ANSWER REVIEW
--------------------------------------------------------- */

.quiz-card {
    background: linear-gradient(140deg, rgba(25, 22, 54, 0.95), rgba(16, 26, 48, 0.95));
    border: 1px solid rgba(139, 100, 255, 0.34);
    border-radius: 16px;
    padding: 20px 22px;
    margin-bottom: 12px;
}

.score-banner {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 16px;
    background: linear-gradient(120deg, #1A163B 0%, #102B52 100%);
    border: 1px solid rgba(155, 123, 255, 0.42);
    border-radius: 18px;
    padding: 22px 26px;
    margin-bottom: 16px;
}

.score-big {
    font-size: 42px;
    font-weight: 800;
    color: #FFFFFF;
    font-variant-numeric: tabular-nums;
    line-height: 1;
}

.review-card-correct {
    background: rgba(16, 46, 39, 0.45);
    border: 1px solid rgba(52, 211, 153, 0.28);
    border-left: 4px solid #34D399;
    border-radius: 14px;
    padding: 16px 18px;
    margin-bottom: 12px;
}

.review-card-wrong {
    background: rgba(58, 22, 34, 0.48);
    border: 1px solid rgba(251, 113, 133, 0.28);
    border-left: 4px solid #FB7185;
    border-radius: 14px;
    padding: 16px 18px;
    margin-bottom: 12px;
}

.review-title {
    font-size: 15px;
    font-weight: 700;
    color: #F4F6FF;
    margin-bottom: 6px;
}

.review-meta {
    font-size: 12.5px;
    color: #CBD5EE;
    line-height: 1.55;
}

.review-badge-ok {
    font-size: 11px;
    font-weight: 700;
    color: #6EE7B7;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    margin-bottom: 5px;
}

.review-badge-no {
    font-size: 11px;
    font-weight: 700;
    color: #FDA4AF;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    margin-bottom: 5px;
}


/* ---------------------------------------------------------
   PROGRESS, DIVIDERS, ANIMATIONS & FOOTER
--------------------------------------------------------- */

.stProgress > div > div > div {
    background: linear-gradient(90deg, #8B5CF6, #22D3EE);
    border-radius: 20px;
}

hr {
    border-color: rgba(148, 163, 224, 0.14) !important;
}

@keyframes fadeIn {
    from { opacity: 0; transform: translateY(8px); }
    to { opacity: 1; transform: translateY(0); }
}

.footer {
    text-align: center;
    color: #7D89AC;
    font-size: 12px;
    border-top: 1px solid rgba(148, 163, 224, 0.12);
    padding-top: 18px;
    margin-top: 34px;
}

@media (max-width: 768px) {
    .hero-card { padding: 20px; }
    .hero-title { font-size: 24px; }
    .page-title { font-size: 22px; }
    .metric-value { font-size: 23px; }
    .score-big { font-size: 32px; }
}

</style>
""", unsafe_allow_html=True)


# ============================================================
# 4B. UI HELPER COMPONENTS
# ============================================================

def render_page_header(eyebrow, title, subtitle):
    st.markdown(f"""
    <div class="page-head">
        <div class="page-eyebrow">{html.escape(eyebrow)}</div>
        <div class="page-title">{html.escape(title)}</div>
        <div class="page-sub">{html.escape(subtitle)}</div>
    </div>
    """, unsafe_allow_html=True)


def render_empty_state(icon, title, description):
    st.markdown(f"""
    <div class="empty-state">
        <div class="empty-state-icon">{icon}</div>
        <div class="empty-state-title">{html.escape(title)}</div>
        <div class="empty-state-desc">{html.escape(description)}</div>
    </div>
    """, unsafe_allow_html=True)


# ============================================================
# 4C. LOGIN / SIGN UP GATE (POLISHED GLASS CARD)
# ============================================================

if st.session_state.user is None:

    _, center_col, _ = st.columns([1.1, 1.8, 1.1])

    with center_col:

        st.markdown("""
        <div class="hero-card" style="text-align:center; padding: 28px 26px;">
            <div class="hero-tag">✦ AI STUDYMATE • STUDENT WORKSPACE</div>
            <div class="hero-title">Learn Smarter with Your PDFs</div>
            <div class="hero-description" style="margin: 0 auto;">
                Sign in to access your private study library, saved notes,
                RAG chat history, quizzes, and daily learning streaks.
            </div>
        </div>
        """, unsafe_allow_html=True)

        tab_login, tab_signup = st.tabs(["Sign In", "Create Account"])

        with tab_login:
            with st.form("login_form"):
                login_username = st.text_input("Username", placeholder="e.g. ananya.it")
                login_password = st.text_input("Password", type="password")
                login_submit = st.form_submit_button(
                    "🚀 Sign In to Workspace",
                    type="primary",
                    use_container_width=True
                )

            if login_submit:
                user, err = db_authenticate_user(login_username, login_password)
                if err:
                    st.error(err)
                else:
                    reset_user_session()
                    st.session_state.user = user
                    st.session_state.db_loaded = False
                    st.rerun()

        with tab_signup:
            with st.form("signup_form"):
                reg_name = st.text_input("Full Name", placeholder="e.g. Ananya Sharma")
                reg_course = st.text_input("Course / Branch (optional)", placeholder="e.g. B.Tech IT")
                reg_username = st.text_input("Username", placeholder="3–24 chars: letters, numbers, _ or .")
                reg_password = st.text_input("Password", type="password", placeholder="Minimum 6 characters")
                reg_confirm = st.text_input("Confirm Password", type="password")
                signup_submit = st.form_submit_button(
                    "✨ Create My Account",
                    type="primary",
                    use_container_width=True
                )

            if signup_submit:
                user, err = db_create_user(
                    reg_username,
                    reg_name,
                    reg_course,
                    reg_password,
                    reg_confirm
                )
                if err:
                    st.error(err)
                else:
                    reset_user_session()
                    st.session_state.user = user
                    st.session_state.db_loaded = False
                    st.success("Account created! Loading your workspace...")
                    st.rerun()

        st.markdown("""
        <div class="login-pills">
            <span class="login-pill">⚡ TF-IDF RAG Q&amp;A</span>
            <span class="login-pill">📚 Saved Study Library</span>
            <span class="login-pill">🔥 Streaks &amp; Quizzes</span>
        </div>
        """, unsafe_allow_html=True)

        st.caption(
            "Secured locally with salted PBKDF2-SHA256 hashing inside studymate.db."
        )

    st.stop()


# Logged-in user is guaranteed from this point onward
current_user = st.session_state.user
current_user_id = current_user["id"]

if not st.session_state.db_loaded:
    try:
        saved = db_load_progress(current_user_id)
        st.session_state.quiz_history = saved["quiz_history"]
        st.session_state.wrong_topics = saved["wrong_topics"]
        st.session_state.activity = saved["activity"]
        st.session_state.total_docs_saved = saved["total_docs_saved"]
        st.session_state.total_questions_saved = saved["total_questions_saved"]
        st.session_state.total_summaries_saved = saved["total_summaries_saved"]
    except Exception:
        pass
    st.session_state.db_loaded = True

if "pending_navigation" in st.session_state:
    st.session_state["navigation"] = st.session_state.pop("pending_navigation")


# ============================================================
# 5. PDF PROCESSING & LIGHTWEIGHT TF-IDF RAG ENGINE
# ============================================================

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "by", "can", "did",
    "do", "does", "for", "from", "give", "had", "has", "have", "how", "i",
    "in", "into", "is", "it", "its", "me", "more", "my", "no", "not", "of",
    "on", "or", "our", "out", "please", "tell", "that", "the", "their",
    "them", "then", "there", "these", "they", "this", "to", "us", "was",
    "we", "were", "what", "when", "where", "which", "who", "why", "will",
    "with", "would", "you", "your", "about", "explain", "define", "describe",
    "list", "mention", "state", "show", "find", "pdf", "document", "page"
}

OVERVIEW_HINTS = {
    "overview", "summarize", "summary", "about", "topic", "topics",
    "introduction", "intro", "main", "purpose", "agenda", "contents",
    "chapters", "headings", "objective", "objectives"
}


def clean_pdf_text(text):
    if not text:
        return ""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk_pdf_pages(pages, chunk_size=900, overlap=150):
    chunks = []
    chunk_counter = 1
    non_empty_pages = 0
    empty_pages = 0
    total_words = 0

    for page_num, page_text in enumerate(pages, start=1):
        cleaned = clean_pdf_text(page_text)
        if not cleaned:
            empty_pages += 1
            continue

        non_empty_pages += 1
        total_words += len(cleaned.split())
        text_len = len(cleaned)
        start = 0

        while start < text_len:
            end = min(start + chunk_size, text_len)

            if end < text_len:
                split_pos = cleaned.rfind(". ", start + chunk_size // 2, end)
                if split_pos == -1:
                    split_pos = cleaned.rfind("\n", start + chunk_size // 2, end)
                if split_pos == -1:
                    split_pos = cleaned.rfind(" ", start + chunk_size // 2, end)
                if split_pos != -1:
                    end = split_pos + 1

            piece = cleaned[start:end].strip()
            if piece:
                chunks.append({
                    "chunk_id": chunk_counter,
                    "page": page_num,
                    "text": piece
                })
                chunk_counter += 1

            if end >= text_len:
                break

            start = max(end - overlap, start + 1)

    stats = {
        "total_pages": len(pages),
        "non_empty_pages": non_empty_pages,
        "empty_pages": empty_pages,
        "total_chunks": len(chunks),
        "total_words": total_words
    }
    return chunks, stats


def tokenize(text):
    words = re.findall(r"[a-zA-Z0-9]{2,}", text.lower())
    return [w for w in words if w not in STOPWORDS]


def build_tfidf_index(chunks):
    num_docs = len(chunks)
    if num_docs == 0:
        return {"idf": {}, "chunk_vectors": [], "chunk_norms": []}

    doc_freq = Counter()
    chunk_term_counts = []

    for chunk in chunks:
        tokens = tokenize(chunk["text"])
        counts = Counter(tokens)
        chunk_term_counts.append(counts)
        for term in counts:
            doc_freq[term] += 1

    idf = {
        term: math.log((num_docs + 1) / (df + 1)) + 1.0
        for term, df in doc_freq.items()
    }

    chunk_vectors = []
    chunk_norms = []

    for counts in chunk_term_counts:
        total_terms = sum(counts.values()) or 1
        vec = {
            term: (count / total_terms) * idf[term]
            for term, count in counts.items()
        }
        norm = math.sqrt(sum(val * val for val in vec.values()))
        chunk_vectors.append(vec)
        chunk_norms.append(norm)

    return {
        "idf": idf,
        "chunk_vectors": chunk_vectors,
        "chunk_norms": chunk_norms
    }


def retrieve_relevant_chunks(question, chunks=None, tfidf_index=None, top_k=5):
    if chunks is None:
        chunks = st.session_state.pdf_chunks
    if tfidf_index is None:
        tfidf_index = st.session_state.pdf_tfidf

    if not chunks or not tfidf_index:
        return [], False

    q_tokens = tokenize(question)
    idf = tfidf_index["idf"]
    chunk_vectors = tfidf_index["chunk_vectors"]
    chunk_norms = tfidf_index["chunk_norms"]

    scored = []

    if q_tokens:
        q_counts = Counter(q_tokens)
        q_total = sum(q_counts.values()) or 1
        q_vec = {
            term: (count / q_total) * idf[term]
            for term, count in q_counts.items()
            if term in idf
        }
        q_norm = math.sqrt(sum(val * val for val in q_vec.values()))

        if q_norm > 0:
            for idx, c_vec in enumerate(chunk_vectors):
                c_norm = chunk_norms[idx]
                if c_norm == 0:
                    continue
                dot = sum(val * c_vec[term] for term, val in q_vec.items() if term in c_vec)
                if dot > 0:
                    score = dot / (q_norm * c_norm)
                    scored.append((score, idx))

    scored.sort(key=lambda item: item[0], reverse=True)

    if scored:
        top_items = scored[:top_k]
        selected = [
            {
                "chunk_id": chunks[idx]["chunk_id"],
                "page": chunks[idx]["page"],
                "text": chunks[idx]["text"],
                "score": round(score, 3)
            }
            for score, idx in top_items
        ]
        selected.sort(key=lambda item: (item["page"], item["chunk_id"]))
        return selected, False

    raw_words = set(re.findall(r"[a-zA-Z]+", question.lower()))
    if raw_words.intersection(OVERVIEW_HINTS):
        selected = [
            {
                "chunk_id": chunk["chunk_id"],
                "page": chunk["page"],
                "text": chunk["text"],
                "score": 0.0
            }
            for chunk in chunks[:min(top_k, len(chunks))]
        ]
        return selected, True

    return [], False


def process_chat_question(user_question):
    """Shared handler used by both the chat input form and starter prompt chips."""
    relevant_chunks, used_overview = retrieve_relevant_chunks(user_question, top_k=5)

    if not relevant_chunks:
        reply = (
            "I could not find relevant content for that question in the "
            "uploaded PDF. Try using specific keywords or terms that appear "
            "in your document."
        )
        st.session_state.chat_history.append({"role": "user", "content": user_question})
        st.session_state.chat_history.append({
            "role": "assistant",
            "content": reply,
            "sources": []
        })
        try:
            db_save_chat(current_user_id, st.session_state.pdf_name, user_question, reply, [])
        except Exception:
            pass
        record_study_event("question_asked", st.session_state.pdf_name)
        add_activity("Asked a question (no matching PDF chunk found)")
        st.rerun()
        return

    context = "\n\n".join(
        f"[Page {chunk['page']} | Chunk {chunk['chunk_id']}]\n{chunk['text']}"
        for chunk in relevant_chunks
    )
    prompt = f"""
You are an AI study assistant helping a student understand their uploaded PDF.

Answer the student's question using ONLY the retrieved PDF chunks below.

Rules:
1. Do NOT use outside knowledge.
2. If the answer is not present in the chunks, clearly say:
   "This information is not available in the uploaded PDF."
3. Explain in simple, beginner-friendly English.
4. Always cite exact page numbers in brackets, for example: [Page 2].
5. Do NOT invent facts, numbers, or page citations.

RETRIEVED PDF CHUNKS:
{context}

STUDENT QUESTION:
{user_question}
"""
    with st.spinner("Searching PDF chunks and preparing your answer..."):
        try:
            answer = generate_ai_response(prompt)
            source_meta = [
                {
                    "page": chunk["page"],
                    "chunk_id": chunk["chunk_id"],
                    "score": chunk["score"],
                    "preview": (
                        chunk["text"][:220] + "..."
                        if len(chunk["text"]) > 220
                        else chunk["text"]
                    )
                }
                for chunk in relevant_chunks
            ]

            st.session_state.chat_history.append({"role": "user", "content": user_question})
            st.session_state.chat_history.append({
                "role": "assistant",
                "content": answer,
                "sources": source_meta
            })

            try:
                db_save_chat(
                    current_user_id,
                    st.session_state.pdf_name,
                    user_question,
                    answer,
                    source_meta
                )
            except Exception:
                pass

            record_study_event("question_asked", st.session_state.pdf_name)
            if used_overview:
                add_activity("Asked an overview question about the PDF")
            else:
                add_activity("Asked a question about the PDF")
            st.rerun()
        except Exception as e:
            show_ai_error(e)


# ============================================================
# 5B. MULTI-CHUNK MAP-REDUCE SUMMARY ENGINE
# ============================================================

def group_chunks_for_summary(chunks, max_chars=8000, max_groups=5):
    if not chunks:
        return [], 0

    all_groups = []
    current_lines = []
    current_chars = 0
    start_page = None
    end_page = None

    for chunk in chunks:
        entry = f"[Page {chunk['page']}]\n{chunk['text']}"
        entry_len = len(entry)

        if current_lines and (current_chars + entry_len > max_chars):
            all_groups.append({
                "start_page": start_page,
                "end_page": end_page,
                "text": "\n\n".join(current_lines)
            })
            current_lines = []
            current_chars = 0
            start_page = None
            end_page = None

        if start_page is None:
            start_page = chunk["page"]
        end_page = chunk["page"]
        current_lines.append(entry)
        current_chars += entry_len

    if current_lines:
        all_groups.append({
            "start_page": start_page,
            "end_page": end_page,
            "text": "\n\n".join(current_lines)
        })

    if len(all_groups) > max_groups:
        kept_groups = all_groups[:max_groups]
        covered_end = kept_groups[-1]["end_page"]
        last_page = all_groups[-1]["end_page"]
        skipped_pages = max(0, last_page - covered_end)
        return kept_groups, skipped_pages

    return all_groups, 0


def build_final_summary_prompt(content, style_label, is_combined=False):
    if style_label == "Quick Revision Bullets":
        format_rules = (
            "1. Use very simple English.\n"
            "2. Format as short bullet points grouped under clear headings.\n"
            "3. Focus only on the most important facts, terms, and takeaways.\n"
            "4. Keep the summary concise and fast to revise before an exam."
        )
    else:
        format_rules = (
            "1. Use simple, beginner-friendly English.\n"
            "2. Organize with these clear sections:\n"
            "   - Overview\n"
            "   - Main Topics & Key Concepts\n"
            "   - Important Definitions, Facts & Formulas (only if present)\n"
            "   - Quick Exam Revision Notes\n"
            "3. Use headings and bullet points.\n"
            "4. Include page references like [Page 2] when available."
        )

    source_note = (
        "combined section summaries from the uploaded PDF"
        if is_combined
        else "uploaded PDF content"
    )

    return f"""
You are an expert AI study assistant helping a student revise for exams.

Create a clear, accurate study summary from the {source_note} below.

Formatting requirements:
{format_rules}

Strict grounding rules:
- Do NOT invent facts, numbers, formulas, or page citations.
- Do NOT add outside knowledge not present in the provided text.

CONTENT:
{content}
"""


def run_chunked_summary(groups, style_label, progress_bar, status_box):
    total_groups = len(groups)

    if total_groups == 1:
        status_box.info(
            f"Summarizing document (Pages {groups[0]['start_page']}-{groups[0]['end_page']})..."
        )
        progress_bar.progress(0.4)
        try:
            prompt = build_final_summary_prompt(
                groups[0]["text"],
                style_label,
                is_combined=False
            )
            result = generate_ai_response(prompt, max_output_tokens=2500)
            progress_bar.progress(1.0)
            status_box.empty()
            return result, None, False
        except Exception as e:
            progress_bar.empty()
            status_box.empty()
            return "", e, False

    total_steps = total_groups + 1
    section_summaries = []

    for idx, group in enumerate(groups, start=1):
        status_box.info(
            f"Step {idx}/{total_steps}: Summarizing section {idx} of {total_groups} "
            f"(Pages {group['start_page']}-{group['end_page']})..."
        )
        progress_bar.progress((idx - 1) / total_steps)

        section_prompt = f"""
You are summarizing part {idx} of {total_groups} of a student's PDF
(Pages {group['start_page']} to {group['end_page']}).

Extract the key concepts, main points, definitions, facts, and formulas in simple English.
Include page references like [Page X] where shown.
Use bullet points only. Do NOT add outside information.

SECTION TEXT:
{group['text']}
"""
        try:
            part_summary = generate_ai_response(section_prompt, max_output_tokens=1500)
            section_summaries.append(
                f"### Pages {group['start_page']}-{group['end_page']}\n{part_summary}"
            )
        except Exception as e:
            progress_bar.empty()
            status_box.empty()
            if section_summaries:
                partial_output = (
                    "## Partial Summary (stopped early due to an API error)\n\n"
                    + "\n\n".join(section_summaries)
                )
                return partial_output, e, True
            return "", e, False

    status_box.info(
        f"Step {total_steps}/{total_steps}: Combining all sections into your final study guide..."
    )
    progress_bar.progress(total_groups / total_steps)

    combined_notes = "\n\n".join(section_summaries)
    try:
        final_prompt = build_final_summary_prompt(
            combined_notes,
            style_label,
            is_combined=True
        )
        final_summary = generate_ai_response(final_prompt, max_output_tokens=3072)
        progress_bar.progress(1.0)
        status_box.empty()
        return final_summary, None, False
    except Exception as e:
        progress_bar.empty()
        status_box.empty()
        fallback_output = (
            "## Section Summaries (final merge step could not complete)\n\n"
            + combined_notes
        )
        return fallback_output, e, True


# ============================================================
# 5C. PDF-BASED MCQ QUIZ GENERATOR
# ============================================================

def select_quiz_context(chunks, max_chars=7500):
    if not chunks:
        return ""

    entries = [f"[Page {c['page']}]\n{c['text']}" for c in chunks]
    full_len = sum(len(e) + 2 for e in entries)

    if full_len <= max_chars:
        return "\n\n".join(entries)

    target_count = max(3, max_chars // 950)
    total = len(entries)
    step = (total - 1) / max(1, target_count - 1)
    picked_indices = sorted({round(i * step) for i in range(target_count)})

    selected = []
    used_chars = 0
    for idx in picked_indices:
        entry = entries[idx]
        if used_chars + len(entry) > max_chars and selected:
            break
        selected.append(entry)
        used_chars += len(entry) + 2

    return "\n\n".join(selected)


def parse_quiz_json(raw_text):
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    start_idx = cleaned.find("[")
    end_idx = cleaned.rfind("]")
    if start_idx == -1 or end_idx == -1 or end_idx <= start_idx:
        raise ValueError("AI response did not contain a valid JSON list of questions.")

    data = json.loads(cleaned[start_idx:end_idx + 1])
    if not isinstance(data, list):
        raise ValueError("Parsed quiz data is not a list.")

    valid_questions = []
    letter_map = {"a": 0, "b": 1, "c": 2, "d": 3}

    for item in data:
        if not isinstance(item, dict):
            continue

        q_text = str(item.get("question", "")).strip()
        raw_options = item.get("options", [])
        raw_answer = str(item.get("answer", "")).strip()
        topic = str(item.get("topic", "General")).strip() or "General"
        explanation = str(item.get("explanation", "")).strip()
        page_ref = str(item.get("page", "")).strip()

        if not q_text or not isinstance(raw_options, list):
            continue

        options = []
        for opt in raw_options:
            opt_text = str(opt).strip()
            if opt_text and opt_text not in options:
                options.append(opt_text)

        if len(options) != 4:
            continue

        matched_answer = None
        if raw_answer in options:
            matched_answer = raw_answer
        else:
            for opt in options:
                if opt.lower() == raw_answer.lower():
                    matched_answer = opt
                    break
            if matched_answer is None and raw_answer.lower() in letter_map:
                matched_answer = options[letter_map[raw_answer.lower()]]

        if matched_answer is None:
            continue

        valid_questions.append({
            "question": q_text,
            "options": options,
            "answer": matched_answer,
            "topic": topic,
            "explanation": explanation or "Review the referenced page in your PDF for details.",
            "page": page_ref
        })

    if not valid_questions:
        raise ValueError("No valid 4-option MCQs could be parsed from the AI response.")

    return valid_questions


def generate_pdf_quiz(chunks, num_questions=5):
    context = select_quiz_context(chunks, max_chars=7500)
    if not context.strip():
        raise ValueError("No PDF content is available to generate quiz questions.")

    prompt = f"""
You are a teacher creating a multiple-choice quiz from a student's uploaded PDF.

Create exactly {num_questions} multiple-choice questions based ONLY on the PDF text below.

Rules:
1. Every question must be directly supported by the PDF text. Do NOT use outside knowledge.
2. Each question must have exactly 4 distinct options.
3. The "answer" field must match one of the 4 options EXACTLY (same spelling).
4. Include a short "topic" name (2-4 words) for tracking weak areas.
5. Include a clear 1-2 sentence "explanation" in simple English explaining why the answer is correct.
6. Include the "page" number as shown in the text (e.g., "Page 3").
7. Return ONLY a valid JSON array. No extra commentary before or after.

JSON format:
[
  {{
    "question": "Question text here?",
    "options": ["Option 1", "Option 2", "Option 3", "Option 4"],
    "answer": "Option 2",
    "topic": "Key Topic",
    "explanation": "Simple explanation based on the PDF.",
    "page": "Page 1"
  }}
]

PDF TEXT:
{context}
"""
    raw_response = generate_ai_response(prompt, max_output_tokens=2500)
    return parse_quiz_json(raw_response)


# ============================================================
# 6. QUIZ QUESTION BANK (OFFLINE FALLBACK)
# ============================================================

question_bank = [
    {
        "question": "What does AI stand for?",
        "options": [
            "Artificial Intelligence",
            "Automatic Internet",
            "Advanced Information",
            "Applied Interface"
        ],
        "answer": "Artificial Intelligence",
        "topic": "Artificial Intelligence",
        "explanation": "AI stands for Artificial Intelligence, the field of building smart computer systems.",
        "page": "Sample"
    },
    {
        "question": "Which programming language is used in this project?",
        "options": ["Java", "Python", "C++", "PHP"],
        "answer": "Python",
        "topic": "Python",
        "explanation": "AI StudyMate's backend and Streamlit app are written in Python.",
        "page": "Sample"
    },
    {
        "question": "Which library extracts text from PDFs?",
        "options": ["NumPy", "Pandas", "pypdf", "Matplotlib"],
        "answer": "pypdf",
        "topic": "PDF Processing",
        "explanation": "pypdf reads PDF files and extracts selectable text page by page.",
        "page": "Sample"
    },
    {
        "question": "What is the purpose of Streamlit?",
        "options": [
            "Building web applications",
            "Editing videos",
            "Creating databases",
            "Designing hardware"
        ],
        "answer": "Building web applications",
        "topic": "Streamlit",
        "explanation": "Streamlit lets Python developers build interactive web apps quickly.",
        "page": "Sample"
    },
    {
        "question": "What does an API allow?",
        "options": [
            "Communication between software",
            "Deleting files",
            "Formatting a computer",
            "Increasing screen brightness"
        ],
        "answer": "Communication between software",
        "topic": "API",
        "explanation": "An API allows one program (like StudyMate) to communicate with another service (like Gemini).",
        "page": "Sample"
    },
    {
        "question": "What is the purpose of a vector database?",
        "options": [
            "Store and search vector embeddings",
            "Edit images",
            "Create presentations",
            "Run operating systems"
        ],
        "answer": "Store and search vector embeddings",
        "topic": "RAG",
        "explanation": "Vector databases store numerical text vectors so similar content can be retrieved fast.",
        "page": "Sample"
    },
    {
        "question": "What does RAG stand for?",
        "options": [
            "Retrieval-Augmented Generation",
            "Random Answer Generator",
            "Rapid Application Gateway",
            "Registered AI Group"
        ],
        "answer": "Retrieval-Augmented Generation",
        "topic": "RAG",
        "explanation": "RAG retrieves relevant document chunks first, then asks the AI model to answer using them.",
        "page": "Sample"
    },
    {
        "question": "What is Python's main file extension?",
        "options": [".java", ".py", ".html", ".cpp"],
        "answer": ".py",
        "topic": "Python",
        "explanation": "Python source files end with the .py extension (for example, app.py).",
        "page": "Sample"
    },
    {
        "question": "What is the purpose of embeddings?",
        "options": [
            "Represent text as numerical vectors",
            "Delete duplicate files",
            "Create web pages",
            "Compress videos"
        ],
        "answer": "Represent text as numerical vectors",
        "topic": "RAG",
        "explanation": "Embeddings turn words or sentences into numbers so computers can compare meaning.",
        "page": "Sample"
    }
]


# ============================================================
# 7. SIDEBAR NAVIGATION
# ============================================================

safe_user_name = html.escape(current_user["full_name"])
safe_course_short = html.escape(current_user["course"] or f"@{current_user['username']}")
user_initials = html.escape(get_initials(current_user["full_name"]))

with st.sidebar:

    st.markdown(f"""
    <div class="sidebar-brand">
        <div class="sidebar-brand-title">
            ✦ AI <span style="color:#A98AFF;">StudyMate</span>
        </div>
        <div class="sidebar-brand-sub">YOUR AI LEARNING SPACE</div>
        <div class="sidebar-user-card">
            <div class="avatar-circle">{user_initials}</div>
            <div>
                <div class="sidebar-user-name">{safe_user_name}</div>
                <div class="sidebar-user-sub">{safe_course_short}</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.divider()

    st.markdown('<div class="sidebar-menu-label">WORKSPACE</div>', unsafe_allow_html=True)

    navigation_options = [
        "Dashboard",
        "Upload PDF",
        "Chat with PDF",
        "Smart Summary",
        "Study Library",
        "Quiz & Practice",
        "My Progress",
        "My Profile"
    ]

    selected_page = st.radio(
        "Navigation",
        navigation_options,
        key="navigation",
        label_visibility="collapsed"
    )

    st.divider()

    st.markdown('<div class="sidebar-menu-label">ACTIVE DOCUMENT</div>', unsafe_allow_html=True)

    if st.session_state.processed:
        safe_doc = html.escape(st.session_state.pdf_name)
        st.markdown(f"""
        <div class="doc-chip-ready">
            <div class="doc-chip-title">● {safe_doc}</div>
            <div class="doc-chip-meta">
                {len(st.session_state.pdf_text)} pages • {len(st.session_state.pdf_chunks)} chunks indexed
            </div>
        </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown("""
        <div class="doc-chip-empty">
            <div class="doc-chip-title">○ No PDF loaded</div>
            <div class="doc-chip-meta">Upload a PDF to enable Q&amp;A and summaries.</div>
        </div>
        """, unsafe_allow_html=True)

    st.divider()

    if st.button("Sign Out", use_container_width=True, key="sidebar_sign_out", type="secondary"):
        reset_user_session()
        st.rerun()

    st.markdown(
        """
        <div style="margin-top:14px;color:#667294;font-size:10px;text-align:center;">
            AI STUDYMATE • V3.0
        </div>
        """,
        unsafe_allow_html=True
    )


# ============================================================
# 8. COMPACT TOP HEADER
# ============================================================

st.markdown(f"""
<div class="top-header">
    <div>
        <div class="brand-name">AI <span class="brand-highlight">StudyMate</span></div>
        <div class="header-subtitle">Intelligent document learning workspace</div>
    </div>
    <div class="header-status">● {safe_user_name}</div>
</div>
""", unsafe_allow_html=True)


# ============================================================
# 9. DASHBOARD
# ============================================================

if selected_page == "Dashboard":

    streak_info = db_get_streak_and_goal(current_user_id)
    daily_goal = current_user.get("daily_goal", 3)
    today_actions = streak_info["today_actions"]
    goal_ratio = min(1.0, today_actions / daily_goal) if daily_goal else 0.0

    st.markdown(f"""
    <div class="hero-card">
        <div class="hero-tag">✦ WELCOME BACK, {safe_user_name.upper()}</div>
        <div class="hero-title">Learn Smarter. Revise Faster.</div>
        <div class="hero-description">
            Upload your PDFs, ask cited questions with TF-IDF RAG, save structured
            summaries, practice MCQs, and grow your daily study streak.
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Compact horizontal Streak & Daily Goal bar
    goal_status = "Goal hit!" if today_actions >= daily_goal else f"{daily_goal - today_actions} left today"
    st.markdown(f"""
    <div class="streak-strip">
        <div class="streak-item">
            <div class="icon-badge icon-badge-amber">🔥</div>
            <div>
                <div class="streak-value">{streak_info['current_streak']} day(s)</div>
                <div class="streak-label">Current Streak</div>
            </div>
        </div>
        <div class="streak-item">
            <div class="icon-badge icon-badge-mint">🏆</div>
            <div>
                <div class="streak-value">{streak_info['best_streak']} day(s)</div>
                <div class="streak-label">Best Streak</div>
            </div>
        </div>
        <div class="streak-item">
            <div class="icon-badge icon-badge-blue">🎯</div>
            <div>
                <div class="streak-value">{today_actions} / {daily_goal}</div>
                <div class="streak-label">Daily Goal • {goal_status}</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)
    st.progress(goal_ratio)

    questions_count = st.session_state.total_questions_saved
    pages_count = len(st.session_state.pdf_text)
    quiz_count = len(st.session_state.quiz_history)
    total_correct = sum(item["score"] for item in st.session_state.quiz_history)
    total_questions = sum(item["total"] for item in st.session_state.quiz_history)
    average_score = round(total_correct / total_questions * 100) if total_questions else 0

    st.markdown('<div class="section-heading">Learning Overview</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-description">Your active document and lifetime progress.</div>',
        unsafe_allow_html=True
    )

    c1, c2, c3, c4 = st.columns(4)
    metrics = [
        (c1, "📄", "icon-badge", "PDF Pages (Active)", pages_count),
        (c2, "💬", "icon-badge icon-badge-blue", "Questions Asked", questions_count),
        (c3, "🎯", "icon-badge icon-badge-amber", "Quizzes Completed", quiz_count),
        (c4, "⚡", "icon-badge icon-badge-mint", "Average Score", f"{average_score}%")
    ]

    for col, icon, badge_cls, label, value in metrics:
        with col:
            st.markdown(f"""
            <div class="metric-card">
                <div class="metric-top">
                    <div class="metric-label">{label}</div>
                    <div class="{badge_cls}">{icon}</div>
                </div>
                <div class="metric-value">{value}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown('<div class="section-heading">Workspace Tools</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-description">Jump directly into any learning tool.</div>',
        unsafe_allow_html=True
    )

    feature_data = [
        ("📄", "icon-badge", "Upload PDF", "Extract, clean, chunk, and index study notes."),
        ("💬", "icon-badge icon-badge-blue", "Chat with PDF", "Ask questions with exact page citations."),
        ("📝", "icon-badge icon-badge-mint", "Smart Summary", "Generate structured exam revision guides."),
        ("📚", "icon-badge icon-badge-amber", "Study Library", "Re-open saved summaries & Q&A anytime."),
        ("🎯", "icon-badge", "Quiz & Practice", "Practice AI-generated PDF or sample MCQs."),
        ("📊", "icon-badge icon-badge-blue", "My Progress", "Track scores, charts, and weak topics.")
    ]

    for start in range(0, len(feature_data), 3):
        columns = st.columns(3)
        for index, column in enumerate(columns):
            item_index = start + index
            if item_index >= len(feature_data):
                continue
            icon, badge_cls, title, description = feature_data[item_index]
            with column:
                st.markdown(f"""
                <div class="feature-card">
                    <div class="{badge_cls}">{icon}</div>
                    <div class="feature-title">{title}</div>
                    <div class="feature-description">{description}</div>
                </div>
                """, unsafe_allow_html=True)
                if st.button(
                    f"Open {title}",
                    key=f"dashboard_{item_index}",
                    use_container_width=True,
                    type="secondary"
                ):
                    st.session_state.pending_navigation = title
                    st.rerun()

    st.markdown('<div class="section-heading">Recent Activity</div>', unsafe_allow_html=True)

    if st.session_state.activity:
        for activity in st.session_state.activity[:5]:
            st.markdown(f"""
            <div class="panel" style="padding: 13px 16px; margin-bottom: 8px;">
                <span style="color:#A98AFF; font-weight:700; margin-right:8px;">✦</span>
                <span style="color:#E4E7F5; font-size:13px;">{html.escape(activity)}</span>
            </div>
            """, unsafe_allow_html=True)
    else:
        render_empty_state(
            "✨",
            "No activity yet",
            "Upload your first PDF or try a sample quiz to start tracking your study streak."
        )

    if not st.session_state.processed:
        if st.button("🚀 Upload Your First PDF", type="primary"):
            st.session_state.pending_navigation = "Upload PDF"
            st.rerun()


# ============================================================
# 10. UPLOAD PDF
# ============================================================

elif selected_page == "Upload PDF":

    render_page_header(
        "Document Processing",
        "Upload Study Material",
        "AI StudyMate extracts, cleans, splits into overlapping chunks, and builds a TF-IDF index."
    )

    uploaded_file = st.file_uploader(
        "Choose a PDF document (selectable text)",
        type=["pdf"],
        key="main_pdf_uploader"
    )

    if uploaded_file:
        st.markdown(f"""
        <div class="panel" style="padding: 14px 18px;">
            <div style="color:#F4F6FF; font-weight:700; font-size:14px;">
                📎 {html.escape(uploaded_file.name)}
            </div>
            <div style="color:#96A3C6; font-size:12px; margin-top:3px;">
                File size: {uploaded_file.size / 1024:.1f} KB
            </div>
        </div>
        """, unsafe_allow_html=True)

        if st.button("⚡ Process & Index My PDF", type="primary", use_container_width=True):
            try:
                with st.spinner("Extracting, cleaning, and indexing your PDF..."):
                    reader = PdfReader(BytesIO(uploaded_file.getvalue()))
                    extracted_pages = [
                        clean_pdf_text(page.extract_text() or "")
                        for page in reader.pages
                    ]
                    chunks, stats = chunk_pdf_pages(extracted_pages)

                if not chunks:
                    st.error(
                        "No selectable text was found. "
                        "This may be a scanned/image-only PDF requiring OCR."
                    )
                else:
                    tfidf_index = build_tfidf_index(chunks)
                    st.session_state.pdf_text = extracted_pages
                    st.session_state.pdf_chunks = chunks
                    st.session_state.pdf_tfidf = tfidf_index
                    st.session_state.pdf_stats = stats
                    st.session_state.pdf_name = uploaded_file.name
                    st.session_state.processed = True

                    st.session_state.chat_history = []
                    st.session_state.summary_text = ""
                    st.session_state.summary_meta = {}

                    record_study_event("pdf_processed", uploaded_file.name)
                    add_activity(
                        f"Processed PDF: {uploaded_file.name} ({len(chunks)} chunks)"
                    )
                    st.success("PDF processed and TF-IDF indexed successfully!")
                    st.rerun()

            except Exception as e:
                st.error(f"PDF processing failed: {e}")

    if st.session_state.processed:
        stats = st.session_state.pdf_stats
        chunk_count = stats.get("total_chunks", len(st.session_state.pdf_chunks))
        word_count = stats.get("total_words", 0)
        empty_pages = stats.get("empty_pages", 0)

        st.markdown('<div class="section-heading">Active Document</div>', unsafe_allow_html=True)
        st.markdown(f"""
        <div class="panel">
            <div style="display:flex;align-items:center;gap:14px;">
                <div class="icon-badge icon-badge-mint">📘</div>
                <div>
                    <div style="color:#FFFFFF;font-size:16px;font-weight:700;">
                        {html.escape(st.session_state.pdf_name)}
                    </div>
                    <div style="color:#9CA9CA;font-size:12.5px;margin-top:3px;">
                        {len(st.session_state.pdf_text)} pages • {chunk_count} searchable chunks • {word_count:,} words
                    </div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        q1, q2, q3 = st.columns(3)
        with q1:
            if st.button("💬 Ask Questions", use_container_width=True, type="secondary"):
                st.session_state.pending_navigation = "Chat with PDF"
                st.rerun()
        with q2:
            if st.button("📝 Generate Summary", use_container_width=True, type="secondary"):
                st.session_state.pending_navigation = "Smart Summary"
                st.rerun()
        with q3:
            if st.button("🎯 Create PDF Quiz", use_container_width=True, type="secondary"):
                st.session_state.pending_navigation = "Quiz & Practice"
                st.rerun()

        if empty_pages > 0:
            st.warning(
                f"{empty_pages} page(s) had no selectable text (likely images/scanned pages) and were skipped."
            )
    else:
        render_empty_state(
            "📄",
            "Ready for your study material",
            "Select a PDF above and click Process & Index to unlock cited Q&A, summaries, and AI quizzes."
        )

    st.caption("Note: Selectable PDF text is supported. Scanned-image OCR is not included in this version.")


# ============================================================
# 11. CHAT WITH PDF (STARTER CHIPS + CITATION PILLS)
# ============================================================

elif selected_page == "Chat with PDF":

    render_page_header(
        "TF-IDF RAG Q&A",
        "Chat with Your PDF",
        "Answers are grounded strictly in retrieved document chunks and auto-saved to your Study Library."
    )

    if not st.session_state.processed:
        render_empty_state(
            "💬",
            "No PDF loaded yet",
            "Upload and process a study PDF first so AI StudyMate can search and cite its pages."
        )
        if st.button("📄 Go to Upload PDF", type="primary"):
            st.session_state.pending_navigation = "Upload PDF"
            st.rerun()
    else:
        st.markdown(f"""
        <div class="panel" style="padding:12px 16px;">
            <span class="cite-pill">📄 {html.escape(st.session_state.pdf_name)}</span>
            <span class="cite-pill">{len(st.session_state.pdf_text)} pages</span>
            <span class="cite-pill">{len(st.session_state.pdf_chunks)} indexed chunks</span>
        </div>
        """, unsafe_allow_html=True)

        # Starter prompt chips when chat is empty
        if not st.session_state.chat_history:
            st.caption("Quick starter questions:")
            sc1, sc2, sc3 = st.columns(3)
            starters = [
                (sc1, "Main topics & overview", "What are the main topics covered in this PDF?", "starter_1"),
                (sc2, "Key definitions simply", "Explain the key definitions from this PDF in simple English.", "starter_2"),
                (sc3, "Important exam points", "List the most important exam points, facts, or formulas.", "starter_3")
            ]
            for col, label, q_text, key_name in starters:
                with col:
                    if st.button(f"✦ {label}", key=key_name, use_container_width=True, type="secondary"):
                        process_chat_question(q_text)

        for message in st.session_state.chat_history:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])
                sources = message.get("sources")
                if sources:
                    with st.expander("Sources used (retrieved PDF chunks)"):
                        pills_html = "".join(
                            f'<span class="cite-pill">Page {src["page"]} • Chunk {src["chunk_id"]}</span>'
                            for src in sources
                        )
                        st.markdown(pills_html, unsafe_allow_html=True)
                        for src in sources:
                            score_label = (
                                f"relevance {src['score']:.2f}"
                                if src.get("score", 0) > 0
                                else "opening context"
                            )
                            st.caption(f"Page {src['page']} ({score_label}): {src['preview']}")

        with st.form("chat_question_form", clear_on_submit=True):
            user_question = st.text_input(
                "Ask a question",
                placeholder="Ask anything about your uploaded PDF..."
            )
            ask_button = st.form_submit_button(
                "🚀 Ask AI StudyMate",
                type="primary",
                use_container_width=True
            )

        if ask_button:
            if not user_question.strip():
                st.warning("Please enter your question.")
            else:
                process_chat_question(user_question.strip())


# ============================================================
# 12. SMART SUMMARY (MULTI-CHUNK MAP-REDUCE)
# ============================================================

elif selected_page == "Smart Summary":

    render_page_header(
        "Map-Reduce Summarizer",
        "Smart PDF Summary",
        "Convert short or long PDFs into structured exam notes, automatically saved to your Study Library."
    )

    if not st.session_state.processed:
        render_empty_state(
            "📝",
            "No PDF loaded yet",
            "Upload and process a study PDF first to generate structured revision notes."
        )
        if st.button("📄 Go to Upload PDF", type="primary"):
            st.session_state.pending_navigation = "Upload PDF"
            st.rerun()
    else:
        groups, skipped_pages = group_chunks_for_summary(
            st.session_state.pdf_chunks,
            max_chars=8000,
            max_groups=5
        )
        est_calls = 1 if len(groups) == 1 else (len(groups) + 1)
        word_count = st.session_state.pdf_stats.get("total_words", 0)

        st.markdown(f"""
        <div class="panel" style="padding: 14px 18px;">
            <div style="color:#FFFFFF;font-size:15px;font-weight:700;margin-bottom:6px;">
                📘 {html.escape(st.session_state.pdf_name)}
            </div>
            <span class="cite-pill">{len(st.session_state.pdf_text)} pages</span>
            <span class="cite-pill">{word_count:,} words</span>
            <span class="cite-pill">{len(groups)} section(s)</span>
            <span class="cite-pill">~{est_calls} Gemini call(s)</span>
        </div>
        """, unsafe_allow_html=True)

        if skipped_pages > 0:
            covered_end = groups[-1]["end_page"] if groups else 0
            st.info(
                f"To protect your free-tier quota, this summary covers pages 1–{covered_end} "
                f"(first 5 sections). {skipped_pages} remaining page(s) are skipped."
            )

        opt_col1, opt_col2 = st.columns([2, 1])
        with opt_col1:
            summary_style = st.selectbox(
                "Summary style",
                ["Detailed Exam Notes", "Quick Revision Bullets"],
                key="summary_style_select"
            )

        cache_key = (st.session_state.pdf_name, word_count, summary_style)
        cached_entry = st.session_state.summary_cache.get(cache_key)

        if cached_entry and st.session_state.summary_meta.get("cache_key") != cache_key:
            st.session_state.summary_text = cached_entry["text"]
            st.session_state.summary_meta = {
                "cache_key": cache_key,
                "style": summary_style,
                "partial": cached_entry.get("partial", False),
                "from_cache": True
            }

        button_label = "🔄 Regenerate Summary" if cached_entry else "✨ Generate Smart Summary"
        with opt_col2:
            st.markdown("<div style='height:27px;'></div>", unsafe_allow_html=True)
            trigger_summary = st.button(
                button_label,
                type="primary",
                key="summary_generate_btn",
                use_container_width=True
            )

        if trigger_summary:
            if not groups:
                st.warning("No PDF text is available.")
            else:
                progress_bar = st.progress(0.0)
                status_box = st.empty()

                summary_output, err, is_partial = run_chunked_summary(
                    groups,
                    summary_style,
                    progress_bar,
                    status_box
                )

                if summary_output:
                    st.session_state.summary_text = summary_output
                    st.session_state.summary_meta = {
                        "cache_key": cache_key,
                        "style": summary_style,
                        "partial": is_partial,
                        "from_cache": False
                    }

                    try:
                        db_save_summary(
                            current_user_id,
                            st.session_state.pdf_name,
                            summary_style,
                            summary_output,
                            is_partial=is_partial
                        )
                    except Exception:
                        pass

                    if not is_partial:
                        st.session_state.summary_cache[cache_key] = {
                            "text": summary_output,
                            "partial": False
                        }
                        record_study_event("summary_generated", st.session_state.pdf_name)
                        add_activity(
                            f"Generated {summary_style} summary ({len(groups)} section(s))"
                        )
                    else:
                        add_activity("Generated a partial PDF summary")

                if err is not None:
                    if is_partial:
                        st.warning(
                            "Stopped early due to an API error. Showing and saving completed sections."
                        )
                    show_ai_error(err)
                else:
                    st.success("Study summary generated and saved to your Study Library!")

        if st.session_state.summary_text:
            meta = st.session_state.summary_meta
            badge_note = " • Cached (0 API calls)" if meta.get("from_cache") else ""
            if meta.get("partial"):
                badge_note = " • Partial notes"

            st.markdown(f"""
            <div class="panel" style="padding:12px 16px;">
                <span style="color:#A98AFF;font-size:11px;font-weight:700;letter-spacing:0.08em;">
                    ✦ STUDY NOTES • {html.escape(meta.get('style', summary_style)).upper()}{badge_note}
                </span>
            </div>
            """, unsafe_allow_html=True)

            st.markdown(st.session_state.summary_text)

            base_name = os.path.splitext(st.session_state.pdf_name)[0]
            safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", base_name).strip("_") or "AI_StudyMate"

            st.download_button(
                "⬇ Download Summary (.txt)",
                data=st.session_state.summary_text,
                file_name=f"{safe_name}_Summary.txt",
                mime="text/plain",
                use_container_width=True
            )


# ============================================================
# 12B. STUDY LIBRARY (SAVED SUMMARIES & Q&A — 0 API CALLS)
# ============================================================

elif selected_page == "Study Library":

    render_page_header(
        "Saved Notes",
        "Study Library",
        "Search and re-open your saved summaries and Q&A history anytime with zero API calls."
    )

    tab_sums, tab_chats = st.tabs(["📘 Saved Summaries", "💬 Saved Q&A History"])

    with tab_sums:
        sum_search = st.text_input(
            "Search saved summaries",
            placeholder="Filter by PDF name, style, or keyword...",
            key="library_summary_search"
        )
        summaries = db_list_summaries(current_user_id, sum_search)

        if not summaries:
            render_empty_state(
                "📘",
                "No saved summaries yet",
                "Generate notes in Smart Summary and they will be stored here permanently."
            )
        else:
            st.caption(f"Showing {len(summaries)} saved summary note(s).")
            for item in summaries:
                partial_badge = " • Partial" if item["is_partial"] else ""
                title_text = f"📘 {item['pdf_name']} — {item['style']}{partial_badge} ({item['created_at']})"
                with st.expander(title_text):
                    st.markdown(item["content"])
                    base_name = os.path.splitext(item["pdf_name"])[0]
                    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", base_name).strip("_") or "Summary"
                    b1, b2 = st.columns([3, 1])
                    with b1:
                        st.download_button(
                            "⬇ Download .txt",
                            data=item["content"],
                            file_name=f"{safe_name}_{item['id']}_Summary.txt",
                            mime="text/plain",
                            key=f"lib_dl_sum_{item['id']}",
                            use_container_width=True
                        )
                    with b2:
                        if st.button(
                            "🗑 Delete",
                            key=f"lib_del_sum_{item['id']}",
                            use_container_width=True,
                            type="secondary"
                        ):
                            db_delete_summary(current_user_id, item["id"])
                            st.rerun()

    with tab_chats:
        chat_search = st.text_input(
            "Search saved Q&A",
            placeholder="Filter by question, answer, or PDF name...",
            key="library_chat_search"
        )
        chats = db_list_chats(current_user_id, chat_search)

        if not chats:
            render_empty_state(
                "💬",
                "No saved Q&A history yet",
                "Ask a question in Chat with PDF and every Q&A pair will be saved here for revision."
            )
        else:
            st.caption(f"Showing {len(chats)} saved Q&A entry(ies).")
            for item in chats:
                short_q = item["question"][:75] + ("..." if len(item["question"]) > 75 else "")
                title_text = f"💬 {short_q}  [{item['pdf_name']} • {item['created_at']}]"
                with st.expander(title_text):
                    st.markdown(f"**Question:** {item['question']}")
                    st.markdown("**Answer:**")
                    st.markdown(item["answer"])
                    if item["sources"]:
                        pills_html = "".join(
                            f'<span class="cite-pill">Page {s.get("page", "?")}</span>'
                            for s in item["sources"]
                        )
                        st.markdown(pills_html, unsafe_allow_html=True)
                    if st.button(
                        "🗑 Delete Q&A",
                        key=f"lib_del_chat_{item['id']}",
                        type="secondary"
                    ):
                        db_delete_chat(current_user_id, item["id"])
                        st.rerun()


# ============================================================
# 13. QUIZ & PRACTICE (COLOR-CODED REVIEW)
# ============================================================

elif selected_page == "Quiz & Practice":

    render_page_header(
        "Knowledge Check",
        "Quiz & Practice",
        "Generate MCQs from your uploaded PDF or practice offline using the built-in question bank."
    )

    ctrl_col1, ctrl_col2 = st.columns([2.2, 1])

    with ctrl_col1:
        quiz_mode = st.radio(
            "Quiz source",
            ["Generate from My PDF (AI)", "Practice Sample Quiz (Offline)"],
            horizontal=True,
            key="quiz_mode_choice"
        )

    with ctrl_col2:
        if quiz_mode == "Generate from My PDF (AI)":
            desired_count = st.selectbox("Questions", [3, 5], index=1, key="pdf_quiz_count")
        else:
            desired_count = 3

    if quiz_mode == "Generate from My PDF (AI)":
        if not st.session_state.processed:
            render_empty_state(
                "🎯",
                "Upload a PDF for AI quizzes",
                "Process a study PDF first, or switch to Practice Sample Quiz (Offline) above."
            )
        else:
            st.caption(
                f"Active PDF: **{st.session_state.pdf_name}** • 1 Gemini call per generated quiz."
            )
            if st.button(
                f"✨ Generate {desired_count}-Question PDF Quiz",
                type="primary",
                use_container_width=True,
                key="btn_generate_pdf_quiz"
            ):
                with st.spinner("Creating MCQs from your PDF..."):
                    try:
                        new_questions = generate_pdf_quiz(
                            st.session_state.pdf_chunks,
                            num_questions=desired_count
                        )
                        st.session_state.quiz_questions = new_questions
                        st.session_state.quiz_user_answers = []
                        st.session_state.quiz_source = f"PDF Quiz ({st.session_state.pdf_name})"
                        st.session_state.quiz_submitted = False
                        st.session_state.quiz_attempt_id += 1
                        add_activity(
                            f"Generated {len(new_questions)} quiz question(s) from {st.session_state.pdf_name}"
                        )
                        st.rerun()
                    except Exception as e:
                        show_ai_error(e)
                        st.info("You can switch to Practice Sample Quiz (Offline) anytime with 0 API calls.")
    else:
        if (
            not st.session_state.quiz_questions
            or st.session_state.quiz_source != "Sample Quiz"
        ):
            st.session_state.quiz_questions = random.sample(question_bank, 3)
            st.session_state.quiz_user_answers = []
            st.session_state.quiz_source = "Sample Quiz"
            st.session_state.quiz_submitted = False
            st.session_state.quiz_attempt_id += 1

    questions = st.session_state.quiz_questions
    total_q = len(questions)

    if total_q > 0:
        st.markdown(
            f'<div class="section-heading">{html.escape(st.session_state.quiz_source)} '
            f'— Set {len(st.session_state.quiz_history) + 1}</div>',
            unsafe_allow_html=True
        )

        if not st.session_state.quiz_submitted:
            with st.form("study_quiz_form"):
                answers = []
                attempt_id = st.session_state.quiz_attempt_id

                for index, question in enumerate(questions):
                    page_tag = question.get("page", "")
                    topic_tag = question.get("topic", "General")
                    meta_line = f"QUESTION {index + 1} • {html.escape(topic_tag)}"
                    if page_tag:
                        meta_line += f" • {html.escape(page_tag)}"

                    st.markdown(f"""
                    <div class="quiz-card">
                        <div style="color:#A98AFF;font-size:11px;font-weight:700;letter-spacing:0.08em;">
                            {meta_line}
                        </div>
                        <div style="color:#FFFFFF;font-size:16.5px;font-weight:700;margin-top:8px;line-height:1.45;">
                            {html.escape(question["question"])}
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

                    selected = st.radio(
                        "Select your answer:",
                        question["options"],
                        key=f"quiz_answer_{attempt_id}_{index}"
                    )
                    answers.append(selected)
                    st.divider()

                submitted = st.form_submit_button(
                    "✓ Submit My Answers",
                    type="primary",
                    use_container_width=True
                )

            if submitted:
                score = 0
                incorrect_topics = []
                for index, question in enumerate(questions):
                    if answers[index] == question["answer"]:
                        score += 1
                    else:
                        incorrect_topics.append(question.get("topic", "General"))

                st.session_state.quiz_score = score
                st.session_state.quiz_user_answers = answers

                try:
                    ts = db_add_quiz_result(
                        current_user_id,
                        score,
                        total_q,
                        st.session_state.quiz_source,
                        incorrect_topics
                    )
                except Exception:
                    ts = get_timestamp()

                st.session_state.quiz_history.append({
                    "score": score,
                    "total": total_q,
                    "source": st.session_state.quiz_source,
                    "created_at": ts
                })
                st.session_state.wrong_topics.extend(incorrect_topics)

                if st.session_state.quiz_source == "Sample Quiz":
                    st.session_state.quiz_seen.extend(q["question"] for q in questions)

                st.session_state.quiz_submitted = True
                add_activity(
                    f"Completed {st.session_state.quiz_source}: {score}/{total_q}"
                )
                st.rerun()

        else:
            score = st.session_state.quiz_score
            user_answers = st.session_state.quiz_user_answers
            accuracy = round(score / total_q * 100) if total_q else 0

            if score == total_q:
                verdict = "Excellent! Perfect score."
            elif accuracy >= 60:
                verdict = "Good job! Review the explanations to hit 100%."
            else:
                verdict = "Keep practicing — focus on the highlighted weak topics."

            st.markdown(f"""
            <div class="score-banner">
                <div>
                    <div class="hero-tag" style="margin-bottom:8px;">QUIZ RESULT SAVED</div>
                    <div style="font-size:22px;font-weight:800;color:#FFFFFF;">{html.escape(verdict)}</div>
                    <div style="font-size:13px;color:#B8C4E3;margin-top:5px;">
                        Score: {score} out of {total_q} correct
                    </div>
                </div>
                <div style="text-align:right;">
                    <div class="score-big">{accuracy}%</div>
                    <div style="font-size:11px;color:#9CA9CA;letter-spacing:0.1em;margin-top:4px;">ACCURACY</div>
                </div>
            </div>
            """, unsafe_allow_html=True)

            st.progress(score / total_q if total_q else 0.0)

            st.markdown('<div class="section-heading">Answer Review</div>', unsafe_allow_html=True)

            for index, question in enumerate(questions):
                chosen = user_answers[index] if index < len(user_answers) else "No answer"
                correct = question["answer"]
                is_right = (chosen == correct)
                card_cls = "review-card-correct" if is_right else "review-card-wrong"
                badge_cls = "review-badge-ok" if is_right else "review-badge-no"
                badge_txt = "✓ Correct" if is_right else "✕ Incorrect"

                safe_q = html.escape(question["question"])
                safe_chosen = html.escape(chosen)
                safe_correct = html.escape(correct)
                safe_topic = html.escape(question.get("topic", "General"))
                safe_page = html.escape(question.get("page", ""))
                safe_exp = html.escape(question.get("explanation", ""))
                page_part = f" • {safe_page}" if safe_page else ""
                correct_line = "" if is_right else f"<div><b>Correct answer:</b> {safe_correct}</div>"
                exp_line = (
                    f"<div style='margin-top:7px;color:#DCE4F7;'><b>Explanation ({safe_topic}{page_part}):</b> {safe_exp}</div>"
                    if safe_exp
                    else ""
                )

                st.markdown(f"""
                <div class="{card_cls}">
                    <div class="{badge_cls}">{badge_txt} • {safe_topic}{page_part}</div>
                    <div class="review-title">Q{index + 1}. {safe_q}</div>
                    <div class="review-meta">
                        <div><b>Your answer:</b> {safe_chosen}</div>
                        {correct_line}
                        {exp_line}
                    </div>
                </div>
                """, unsafe_allow_html=True)

            if st.session_state.quiz_source == "Sample Quiz":
                if st.button(
                    "🔄 Try Another Sample Question Set",
                    type="primary",
                    use_container_width=True
                ):
                    available_questions = [
                        q for q in question_bank
                        if q["question"] not in st.session_state.quiz_seen
                    ]
                    if len(available_questions) < 3:
                        st.session_state.quiz_seen = []
                        available_questions = question_bank
                    st.session_state.quiz_questions = random.sample(available_questions, 3)
                    st.session_state.quiz_user_answers = []
                    st.session_state.quiz_submitted = False
                    st.session_state.quiz_attempt_id += 1
                    st.rerun()
            else:
                if st.button("🔄 Retake This PDF Quiz", use_container_width=True, type="secondary"):
                    st.session_state.quiz_user_answers = []
                    st.session_state.quiz_submitted = False
                    st.session_state.quiz_attempt_id += 1
                    st.rerun()


# ============================================================
# 14. MY PROGRESS
# ============================================================

elif selected_page == "My Progress":

    render_page_header(
        "Analytics",
        "My Learning Progress",
        f"Saved performance history and weak topics for {current_user['full_name']}."
    )

    streak_info = db_get_streak_and_goal(current_user_id)
    docs_processed = st.session_state.total_docs_saved
    questions_asked = st.session_state.total_questions_saved
    quizzes_completed = len(st.session_state.quiz_history)

    total_correct = sum(item["score"] for item in st.session_state.quiz_history)
    total_questions = sum(item["total"] for item in st.session_state.quiz_history)
    average_score = round(total_correct / total_questions * 100) if total_questions else 0

    c1, c2, c3, c4 = st.columns(4)
    progress_metrics = [
        (c1, "📄", "icon-badge", "PDFs Processed", docs_processed),
        (c2, "💬", "icon-badge icon-badge-blue", "Questions Asked", questions_asked),
        (c3, "🎯", "icon-badge icon-badge-amber", "Quizzes Completed", quizzes_completed),
        (c4, "📅", "icon-badge icon-badge-mint", "Active Days", streak_info["active_days"])
    ]

    for col, icon, badge_cls, label, value in progress_metrics:
        with col:
            st.markdown(f"""
            <div class="metric-card">
                <div class="metric-top">
                    <div class="metric-label">{label}</div>
                    <div class="{badge_cls}">{icon}</div>
                </div>
                <div class="metric-value">{value}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown('<div class="section-heading">Quiz Performance</div>', unsafe_allow_html=True)
    st.markdown(f"#### Average Score: {average_score}%")
    st.progress(average_score / 100)

    if quizzes_completed:
        chart_data = {
            "Quiz": [f"Quiz {index}" for index in range(1, quizzes_completed + 1)],
            "Score (%)": [
                round(item["score"] / item["total"] * 100) if item["total"] else 0
                for item in st.session_state.quiz_history
            ]
        }
        st.bar_chart(chart_data, x="Quiz", y="Score (%)")

        for index, result in enumerate(st.session_state.quiz_history, start=1):
            src_label = html.escape(result.get("source", "Quiz"))
            created_at = html.escape(result.get("created_at", ""))
            pct = round(result["score"] / result["total"] * 100) if result["total"] else 0
            meta = f"QUIZ {index} • {src_label}"
            if created_at:
                meta += f" • {created_at}"
            st.markdown(f"""
            <div class="panel" style="display:flex;justify-content:space-between;align-items:center;padding:14px 18px;margin-bottom:8px;">
                <span style="color:#A98AFF;font-size:12px;font-weight:700;">{meta}</span>
                <span style="color:#FFFFFF;font-size:18px;font-weight:800;font-variant-numeric:tabular-nums;">
                    {result["score"]}/{result["total"]} ({pct}%)
                </span>
            </div>
            """, unsafe_allow_html=True)
    else:
        render_empty_state(
            "📊",
            "No quiz scores yet",
            "Complete a PDF or sample quiz to unlock your score history chart."
        )

    st.markdown('<div class="section-heading">Topics to Improve</div>', unsafe_allow_html=True)

    if st.session_state.wrong_topics:
        topic_counts = Counter(st.session_state.wrong_topics)
        for topic, count in topic_counts.most_common():
            st.warning(f"{topic} — {count} incorrect answer(s). Revise this topic.")
    elif quizzes_completed:
        st.success("Great work! No incorrect answers recorded so far.")
    else:
        st.caption("Your weak areas will appear automatically after completing quizzes.")

    st.divider()
    with st.expander("Data Management (Reset My Saved Data)"):
        st.caption(
            "Deletes ONLY your own saved quiz scores, weak topics, summaries, chats, and activity history."
        )
        confirm_reset = st.checkbox(
            "I want to reset all my saved progress and library",
            key="confirm_progress_reset"
        )
        if st.button("Clear My Saved Data", disabled=not confirm_reset, type="secondary"):
            try:
                db_reset_user_progress(current_user_id)
                st.session_state.quiz_history = []
                st.session_state.wrong_topics = []
                st.session_state.activity = []
                st.session_state.total_docs_saved = 0
                st.session_state.total_questions_saved = 0
                st.session_state.total_summaries_saved = 0
                st.session_state.summary_cache = {}
                st.session_state.summary_text = ""
                st.session_state.chat_history = []
                st.success("Your saved progress and library have been cleared.")
                st.rerun()
            except Exception as reset_err:
                st.error(f"Could not reset progress: {reset_err}")


# ============================================================
# 15. MY PROFILE
# ============================================================

elif selected_page == "My Profile":

    render_page_header(
        "Account",
        "My Profile",
        "Manage your student profile, course details, and daily study goal."
    )

    safe_course = html.escape(current_user["course"] or "Student Learner")
    safe_username = html.escape(current_user["username"])

    st.markdown(f"""
    <div class="panel" style="display:flex;align-items:center;gap:18px;padding:22px;">
        <div class="avatar-circle" style="width:58px;height:58px;font-size:20px;border-radius:16px;">
            {user_initials}
        </div>
        <div>
            <div style="font-size:22px;font-weight:800;color:#FFFFFF;">{safe_user_name}</div>
            <div style="font-size:13px;color:#9CA9CA;margin-top:3px;">
                @{safe_username} • {safe_course}
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    streak_info = db_get_streak_and_goal(current_user_id)

    left_col, right_col = st.columns([1.2, 1])

    with left_col:
        st.markdown('<div class="section-heading" style="margin-top:6px;">Lifetime Stats</div>', unsafe_allow_html=True)
        profile_data = [
            ("🔥", "Current study streak", f"{streak_info['current_streak']} day(s)"),
            ("🏆", "Best study streak", f"{streak_info['best_streak']} day(s)"),
            ("📄", "Documents processed", st.session_state.total_docs_saved),
            ("💬", "Questions asked", st.session_state.total_questions_saved),
            ("🎯", "Quizzes completed", len(st.session_state.quiz_history)),
            ("📝", "Summaries generated", st.session_state.total_summaries_saved)
        ]

        for icon, label, value in profile_data:
            st.markdown(f"""
            <div class="panel" style="display:flex;justify-content:space-between;align-items:center;padding:12px 16px;margin-bottom:8px;">
                <span style="color:#CFD6EC;font-size:13px;">{icon}&nbsp;&nbsp;{label}</span>
                <span style="color:#A98AFF;font-weight:800;font-variant-numeric:tabular-nums;">{value}</span>
            </div>
            """, unsafe_allow_html=True)

    with right_col:
        st.markdown('<div class="section-heading" style="margin-top:6px;">Edit Profile &amp; Daily Goal</div>', unsafe_allow_html=True)
        with st.form("edit_profile_form"):
            new_name = st.text_input("Full Name", value=current_user["full_name"])
            new_course = st.text_input("Course / Branch", value=current_user["course"])
            new_goal = st.number_input(
                "Daily study goal (actions per day)",
                min_value=1,
                max_value=20,
                value=int(current_user.get("daily_goal", 3))
            )
            save_profile = st.form_submit_button(
                "Save Profile Settings",
                type="primary",
                use_container_width=True
            )

        if save_profile:
            ok, err = db_update_user_profile(current_user_id, new_name, new_course, new_goal)
            if not ok:
                st.error(err)
            else:
                st.session_state.user["full_name"] = new_name.strip()
                st.session_state.user["course"] = new_course.strip()
                st.session_state.user["daily_goal"] = int(new_goal)
                st.success("Profile updated!")
                st.rerun()


# ============================================================
# 16. FOOTER
# ============================================================

st.markdown("""
<div class="footer">
    <span style="color:#A98AFF;font-weight:700;">✦ AI StudyMate</span>
    &nbsp;•&nbsp; Learn • Understand • Practice • Improve
</div>
""", unsafe_allow_html=True)
