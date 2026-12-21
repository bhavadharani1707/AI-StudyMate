# AI StudyMate – Document Q&A and Learning Companion

AI StudyMate is an AI-based learning application that helps students study using their own PDF documents. Students can upload study materials, ask questions and get help with their learning.

## 🎯 Project Objective

The main aim of AI StudyMate is to make learning easier by helping students understand their study materials and prepare for exams.

## ✨ Features

### Currently Completed
- Upload PDF documents.
- Extract text from PDF files.
- Display extracted text with page numbers.
- Connect and test the Google Gemini API.
- Upload and view PDFs using Streamlit.

### Planned Features
- Ask questions from uploaded PDFs.
- Get answers using AI.
- Generate short summaries.
- Create quizzes and flashcards.
- Show source references with page numbers.
- Track quiz scores and learning progress.

## 🛠️ Technologies Used

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| Streamlit | Create the application page |
| Google Gemini API | Generate AI responses |
| pypdf | Extract text from PDF files |
| Sentence Transformers | Convert text into embeddings |
| ChromaDB | Store and search document embeddings |
| SQLite | Store quiz scores and progress |
| python-dotenv | Manage API keys |
| GitHub | Store and manage project files |

## 🏗️ Architecture

![AI StudyMate Architecture Flow](docs/AI%20StudyMate%20Architecture%20Flow.png)

The project uses RAG (Retrieval-Augmented Generation). It searches the uploaded PDF content and uses the relevant information to help the AI generate answers.

## ⚙️ How to Run the Project

### Step 1: Clone the repository

```bash
git clone https://github.com/bhavadharani1707/AI-StudyMate.git
cd AI-StudyMate
```

### Step 2: Create a virtual environment

```bash
py -m venv .venv
```

### Step 3: Activate the environment

```powershell
.venv\Scripts\Activate.ps1
```

### Step 4: Install the required packages

```bash
py -m pip install -r requirements.txt
```

### Step 5: Add your Gemini API key

Create a `.env` file and add:

```env
GEMINI_API_KEY=your_api_key_here
```

Do not upload your `.env` file to GitHub.

### Step 6: Run the application

```bash
py -m streamlit run app.py
```

### Step 7: Test the Gemini API

```bash
py test_gemini.py
```

## 📁 Project Structure

```text
AI-StudyMate/
│
├── docs/
│   ├── AI StudyMate Architecture Flow.png
│   └── first-review-planning.md
│
├── app.py
├── test_gemini.py
├── requirements.txt
├── .gitignore
└── README.md
```

## 📌 Project Status

**Project is currently under development.**

Completed work:
- Project setup.
- Python virtual environment.
- Gemini API connection.
- Streamlit application.
- PDF upload and text extraction using pypdf.

More AI learning features will be added in the next stages.

## 🔗 GitHub Repository

https://github.com/bhavadharani1707/AI-StudyMate
