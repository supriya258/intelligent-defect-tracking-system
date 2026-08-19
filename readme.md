# Intelligent Software Defect Tracking System with Resolution Assistance

An AI-powered defect/bug tracking system that combines traditional issue tracking with AI-powered assistance. It helps teams write clearer bug reports, detect duplicate issues, and get AI-suggested resolutions — reducing the time spent on manual triage and analysis.

---

## Features

- **Authentication & Security** — Secure login using JWT (JSON Web Tokens)
- **Role-Based Access Control** — Three roles: Admin, Developer, and Tester, each with different permissions
- **Project Management** — Create and manage multiple software projects
- **Defect / Issue Management** — Create, update, and track issues through a status workflow (Reported → In Progress → Resolved)
- **AI-Powered Features** (via Google Gemini API):
  - **Expand with AI** — Turns a vague bug description into a structured report (title, steps to reproduce, expected/actual behavior, suggested severity & priority)
  - **Find Duplicate** — Compares a new issue against existing issues to flag possible duplicates
  - **Suggest Resolution** — Analyzes defect details and suggests a possible fix
- **Recent Activity Feed** — Shows the latest 5 activities across the system, visible to all roles

---

## Tech Stack

| Layer          | Technology                     |
|----------------|---------------------------------|
| Backend        | Python, Flask                  |
| Database       | SQLite, SQLAlchemy (ORM)       |
| Authentication | JWT (JSON Web Tokens)          |
| Frontend       | HTML, CSS, JavaScript          |
| AI Integration | Google Gemini API              |

---

## Project Structure

```
project/
├── app.py                 # Main Flask application (routes, API endpoints)
├── init_db.py              # Script to initialize the database schema
├── requirements.txt        # Python dependencies
├── .env.example             # Template for required environment variables
├── static/                 # CSS, JS, images
├── scripts/                 # Setup / utility scripts
└── templates/
    ├── welcome.html
    ├── login.html
    ├── register.html
    ├── dashboard.html
    ├── projects.html
    └── issues.html
```

---

## Setup Instructions

### 1. Clone the repository
```bash
git clone <your-repo-url>
cd <your-project-folder>
```

### 2. Create a virtual environment
```bash
python -m venv venv
source venv/bin/activate      # On Windows: venv\Scripts\activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Set up environment variables
Copy the example file and fill in your own values:
```bash
cp .env.example .env
```
Then open `.env` and add your own:
- `GEMINI_API_KEY` — your Google Gemini API key
- `JWT_SECRET_KEY` — any secure random string
- `DATABASE_URL` — defaults to `sqlite:///bugflow.db`

### 5. Initialize the database
```bash
python init_db.py
```

### 6. Run the application
```bash
python app.py
```

The app will be available at `http://localhost:5000` (or the port shown in your terminal).

---

## User Roles

| Role      | Example User | Permissions                                                    |
|-----------|--------------|------------------------------------------------------------------|
| Admin     | Arun         | Manage users, create/manage projects, monitor & update all issues |
| Developer | David        | View and work on issues, use AI resolution assistance, resolve issues |
| Tester    | Tharun       | Report defects, use Expand with AI, view/check issues            |

---

## Notes

- This project was built as part of a final-year / capstone project review.
- The AI features are powered by the Google Gemini API — a valid API key is required in `.env` for them to work.
- `.env` and the local SQLite database are intentionally excluded from version control for security reasons (see `.gitignore`).