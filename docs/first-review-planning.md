# AI StudyMate – Project Review Report

**Project Title:** AI StudyMate – Document Q&A and Learning Companion

## 1. Problem and Scope

**Problem Statement:**
Students spend significant time searching through long PDF notes and struggle to understand difficult topics, revise efficiently, and track their exam preparation.

**Proposed Solution:**
AI StudyMate is an AI-powered learning application that processes students' uploaded PDFs to generate cited answers, structured summaries, practice quizzes, and persistent learning analytics inside private student accounts.

**Implemented Features:**
- **User Accounts & Privacy:** Sign Up, Sign In, Sign Out with salted PBKDF2-SHA256 password hashing and per-user data isolation in SQLite.
- **PDF Processing:** Text extraction, cleaning, empty/scanned page detection, and overlapping page-tagged chunking (`pypdf`).
- **Document Q&A (TF-IDF RAG):** Pure-Python TF-IDF + cosine similarity retrieval, page citations, collapsible source previews, starter questions, and out-of-scope protection.
- **Smart Summary (Map-Reduce):** Single-call summaries for short PDFs and section-by-section Map-Reduce summaries for longer PDFs, with caching, download, and partial-summary recovery.
- **Saved Study Library:** Auto-saves generated summaries and Q&A history in SQLite for searching, re-opening, downloading, and deleting (0 API calls).
- **Quiz & Practice:** AI-generated 3 or 5 question PDF-based MCQs with JSON validation, color-coded review cards, explanations, page references, plus a 9-question offline sample bank.
- **Progress, Streaks & Daily Goals:** Quiz score bar chart, weak-topic identification, active days, current/best study streaks, and editable daily study goals.

## 2. Tools and Technologies

| Technology | Purpose |
|---|---|
| Python | Backend logic, TF-IDF retrieval, and authentication |
| Streamlit | Interactive futuristic web user interface |
| Google Gemini API (`google-genai`) | AI generation (`gemini-3.5-flash-lite`) |
| `pypdf` | Page-by-page selectable PDF text extraction |
| `python-dotenv` | Secure environment variable loading (`.env`) |
| SQLite (`sqlite3`) | Persistent users, library, quizzes, streaks, and progress |
| GitHub | Source code management |

## 3. Approach and Architecture

**Implementation Workflow:**
1. **Authentication:** Student signs in or creates an account; passwords are stored as salted PBKDF2-SHA256 hashes.
2. **PDF Processing:** Upload PDF and extract selectable text page by page using `pypdf`, then clean whitespace and control characters.
3. **Text Chunking:** Split cleaned text into overlapping ~900-character chunks while preserving page numbers.
4. **TF-IDF Indexing:** Build a lightweight pure-Python TF-IDF index (stopword filtering + smooth IDF).
5. **RAG Q&A:** Retrieve top matching chunks via cosine similarity, send grounded context to Gemini with strict citation rules, and save Q&A to SQLite.
6. **Map-Reduce Summarization:** Group chunks into ~8,000-character sections, summarize each section, and merge into a structured study guide.
7. **Quiz Generation & Evaluation:** Generate validated JSON MCQs from evenly sampled PDF chunks, grade answers, show explanations, and record weak topics.
8. **Persistence & Analytics:** Track scores, weak topics, saved notes, streaks, and daily goals per user in `studymate.db`.

### Architecture Flow
`Login / Sign Up (SQLite Auth)` → `PDF Upload (pypdf)` → `Clean & Chunk` → `TF-IDF Index` → `Cosine Similarity Retrieval` → `Gemini API (gemini-3.5-flash-lite)` → `Q&A / Map-Reduce Summary / AI Quiz` → `Study Library, Streaks & Progress (SQLite)`

## 4. Data and Testing

**Sample Data:**
- College lecture notes and study PDFs.
- Technical documentation and textbooks with selectable text.

**Testing Performed:**
- Independent Gemini API diagnostics (`test_gemini.py`): `.env` loading, model listing, latency comparison (`gemini-3.5-flash-lite` selected at ~3.9s), timeout and retry checks.
- PDF extraction, empty/scanned PDF detection, and overlapping chunk validation.
- TF-IDF retrieval accuracy and unrelated-question handling (no hallucination / no wasted quota).
- Map-Reduce summarization progress bar, caching, partial recovery, and download.
- PDF MCQ JSON parsing, score accuracy, explanations, and offline sample quiz fallback.
- Error handling validation (`429`, `503`, `403`, `404`, and 35s timeout).
- SQLite persistence across app restarts and multi-user account isolation.

## 5. Team and Development Timeline

**Team:** Individual project (requirement analysis, development, AI integration, testing, debugging, documentation, and GitHub version control).

| Phase | Completed Activities |
|---|---|
| 1 | Requirement analysis, project setup, and Gemini API diagnostics |
| 2 | Futuristic Streamlit UI and PDF upload/extraction (`pypdf`) |
| 3 | Text cleaning, overlapping chunking, and TF-IDF RAG retrieval |
| 4 | Multi-chunk Map-Reduce summarization with caching |
| 5 | PDF-based MCQ quiz generation and offline sample bank |
| 6 | SQLite persistence, user login, Study Library, streaks, and daily goals |
| 7 | UI/UX polish (hierarchy, active sidebar, chat chips, color-coded reviews) |
| 8 | End-to-end testing, `.gitignore` security checks, and GitHub upload |

## 6. Limitations & Future Scope
- **Current limitation:** Supports selectable PDF text only (scanned PDFs require OCR).
- **Future enhancements:** OCR support (Tesseract/EasyOCR), semantic vector search (Sentence Transformers + ChromaDB), AI flashcard generation, multi-PDF library search, and cloud deployment with hosted authentication.
