import os
from datetime import datetime, timezone
from functools import wraps
#from flasgger import Swagger
from dotenv import load_dotenv

from flask import Flask, request, jsonify, render_template
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from flask_jwt_extended import (
    JWTManager, create_access_token, jwt_required,
    get_jwt_identity, get_jwt
)

load_dotenv()

# ------------------ APP CONFIG ------------------
app = Flask(__name__)
#swagger = Swagger(app)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///bugflow.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# In production, load this from an environment variable, never hardcode it.
app.config["JWT_SECRET_KEY"] = os.environ.get("JWT_SECRET_KEY", "dev-only-change-me")



db = SQLAlchemy(app)
jwt = JWTManager(app)

#swagger = Swagger(app)

VALID_ROLES = ("Admin", "Developer", "Tester")
ADMIN_ROLE, DEVELOPER_ROLE, TESTER_ROLE = VALID_ROLES


def normalize_role(role):
    if role is None:
        return "Tester"

    value = str(role).strip()
    if not value:
        return "Tester"

    canonical = value.title()
    if canonical == "User":
        return "Tester"
    if canonical in VALID_ROLES:
        return canonical
    return "Tester"


def normalize_user_role(user):
    if user is None:
        return None

    normalized = normalize_role(user.role)
    if normalized != user.role:
        user.role = normalized
    return user


def migrate_legacy_roles():
    for user in User.query.all():
        user.role = normalize_role(user.role)
    db.session.commit()


# ------------------ MODELS ------------------
# Users <1-to-many> Projects (owner)
# Users <1-to-many> Issues (reporter)
# Users <1-to-many> Issues (assignee)
# Projects <1-to-many> Issues

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="Tester")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    projects = db.relationship("Project", backref="owner", lazy=True)
    reported_issues = db.relationship(
        "Issue", foreign_keys="Issue.reporter_id", backref="reporter", lazy=True
    )
    assigned_issues = db.relationship(
        "Issue", foreign_keys="Issue.assignee_id", backref="assignee", lazy=True
    )

    def set_password(self, raw_password):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password):
        return check_password_hash(self.password_hash, raw_password)

    def to_dict(self):
        return {"id": self.id, "username": self.username, "email": self.email, "role": normalize_role(self.role)}


class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(500))
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    issues = db.relationship("Issue", backref="project", lazy=True, cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "owner_id": self.owner_id,
        }


class Issue(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text)
    priority = db.Column(db.String(10))     # P1 / P2 / P3
    severity = db.Column(db.String(20))     # Critical / Major / Minor
    status = db.Column(db.String(20), nullable=False, default="Reported")
    project_id = db.Column(db.Integer, db.ForeignKey("project.id"), nullable=False)
    reporter_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    assignee_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    resolved_at = db.Column(db.DateTime, nullable=True)
    resolution = db.Column(db.Text, nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "priority": self.priority,
            "severity": self.severity,
            "status": self.status,
            "project_id": self.project_id,
            "reporter_id": self.reporter_id,
            "assignee_id": self.assignee_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "resolution": self.resolution,
        }


class Activity(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    username = db.Column(db.String(80), nullable=False)  # Store username for quick access
    user_role = db.Column(db.String(20), nullable=False)  # Admin, Developer, Tester
    activity_type = db.Column(db.String(50), nullable=False)  # created_project, reported_issue, updated_issue, resolved_issue, saved_resolution
    activity_message = db.Column(db.String(255), nullable=False)  # Human-readable message
    project_id = db.Column(db.Integer, db.ForeignKey("project.id"), nullable=True)
    issue_id = db.Column(db.Integer, db.ForeignKey("issue.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "username": self.username,
            "user_role": self.user_role,
            "activity_type": self.activity_type,
            "activity_message": self.activity_message,
            "project_id": self.project_id,
            "issue_id": self.issue_id,
            #"created_at": self.created_at.isoformat() if self.created_at else None,
            "created_at": self.created_at.replace(tzinfo=timezone.utc).isoformat() if self.created_at else None,
        }


# ------------------ HELPERS ------------------
def current_user_id():
    # JWT identity is stored as a string (flask-jwt-extended requirement) - cast back to int.
    return int(get_jwt_identity())


def current_role():
    return normalize_role(get_jwt().get("role", "Tester"))


def is_role(role_name):
    return current_role() == normalize_role(role_name)


def is_admin():
    return is_role(ADMIN_ROLE)


def is_developer():
    return is_role(DEVELOPER_ROLE)


def is_tester():
    return is_role(TESTER_ROLE)


def role_required(*roles):
    allowed = {normalize_role(role) for role in roles}

    def decorator(fn):
        @wraps(fn)
        @jwt_required()
        def wrapper(*args, **kwargs):
            if current_role() not in allowed:
                return {"error": "Forbidden"}, 403
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def can_manage_users_and_roles():
    return is_admin()


def can_manage_projects():
    return is_admin()


def user_can_access_project(project, user_id=None):
    # All authenticated users can view any project
    # Only owner/admin can edit/delete (checked separately)
    if project is None:
        return False
    return True


def user_can_access_issue(issue, user_id=None):
    if issue is None:
        return False
    uid = current_user_id() if user_id is None else user_id
    if is_admin():
        return True
    if issue.reporter_id == uid or issue.assignee_id == uid:
        return True
    return user_can_access_project(issue.project, uid)


def can_update_issue(issue, user_id=None):
    if issue is None:
        return False
    uid = current_user_id() if user_id is None else user_id
    if is_admin():
        return True
    if current_role() == DEVELOPER_ROLE:
        return issue.assignee_id == uid or issue.reporter_id == uid or user_can_access_project(issue.project, uid)
    if current_role() == TESTER_ROLE:
        return issue.reporter_id == uid or issue.assignee_id == uid
    return issue.reporter_id == uid or issue.assignee_id == uid or user_can_access_project(issue.project, uid)


def can_resolve_issue(issue, user_id=None):
    if issue is None:
        return False
    uid = current_user_id() if user_id is None else user_id
    if is_admin():
        return True
    if current_role() == DEVELOPER_ROLE:
        return issue.assignee_id == uid or user_can_access_project(issue.project, uid)
    return False


def can_delete_issue(issue, user_id=None):
    if issue is None:
        return False
    uid = current_user_id() if user_id is None else user_id
    if is_admin():
        return True
    return issue.reporter_id == uid or issue.assignee_id == uid or user_can_access_project(issue.project, uid)


def record_activity(activity_type, activity_message, project_id=None, issue_id=None, user_id=None):
    """Record a user activity for the Recent Activity log"""
    try:
        uid = user_id if user_id is not None else current_user_id()
        user = User.query.get(uid)
        if not user:
            return
        
        username = user.username
        user_role = current_role() if user_id is None else normalize_role(user.role)
        
        activity = Activity(
            user_id=uid,
            username=username,
            user_role=user_role,
            activity_type=activity_type,
            activity_message=activity_message,
            project_id=project_id,
            issue_id=issue_id,
        )
        db.session.add(activity)
        db.session.commit()
    except Exception as e:
        # Write error to file for debugging
        import traceback
        with open("d:\\bug_flow 6\\activity_error.log", "a") as f:
            f.write(f"\n[{datetime.now()}] Error recording activity: {e}\n")
            f.write(traceback.format_exc())
        db.session.rollback()


# ------------------ PAGE ROUTES ------------------
@app.route("/")
def welcome():
    return render_template("welcome.html")


@app.route("/login")
def login_page():
    return render_template("login.html")


@app.route("/register")
def register_page():
    return render_template("register.html")


@app.route("/dashboard")
def dashboard():
    return render_template("dashboard.html")


# ------------------ AUTH ------------------
@app.route("/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not username or not password:
        return {"error": "Username and password are required"}, 400
    if len(password) < 8:
        return {"error": "Password must be at least 8 characters"}, 400
    # email is optional in the UI today; fall back to a placeholder so the
    # unique/not-null constraint still holds if the caller omits it.
    if not email:
        email = f"{username}@example.local"

    if User.query.filter_by(username=username).first():
        return {"error": "Username already taken"}, 409
    if User.query.filter_by(email=email).first():
        return {"error": "Email already registered"}, 409

    user = User(username=username, email=email, role="Tester")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return {"message": "User registered successfully"}, 201


@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    user = User.query.filter_by(username=username).first()
    if not user or not user.check_password(password):
        return {"error": "Invalid credentials"}, 401

    user = normalize_user_role(user)
    if user.role != normalize_role(user.role):
        db.session.commit()

    token_role = normalize_role(user.role)
    token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": token_role},
    )
    return jsonify(access_token=token, user=user.to_dict())


# ------------------ PROJECTS API ------------------
@app.route("/api/projects", methods=["GET", "POST"])
@jwt_required()
def api_projects():
    if request.method == "POST":
        try:
            # Only Admin can create projects
            if not is_admin():
                return {"error": "Forbidden"}, 403
            data = request.get_json(silent=True) or {}
            if not data.get("name"):
                return {"error": "Project name is required"}, 400
            project = Project(
                name=data["name"],
                description=data.get("description"),
                owner_id=current_user_id(),
            )
            db.session.add(project)
            db.session.commit()
            
            # Try to record activity - but don't let it block if it fails
            try:
                record_activity(
                    activity_type="created_project",
                    activity_message=f"created project: {project.name}",
                    project_id=project.id
                )
            except:
                pass  # Activity logging failed, but don't block project creation
            
            result = project.to_dict()
            return jsonify(result), 201
        except Exception as e:
            db.session.rollback()
            # Return simple error message
            return {"error": "Failed to create project"}, 500

    # All authenticated users can see all projects
    try:
        projects = [p.to_dict() for p in Project.query.all()]
        return jsonify(projects)
    except:
        return {"error": "Failed to fetch projects"}, 500


@app.route("/api/projects/<int:project_id>", methods=["GET", "PUT", "DELETE"])
@jwt_required()
def api_project_detail(project_id):
    project = Project.query.get(project_id)
    if not project:
        return {"error": "Project not found"}, 404
    if not user_can_access_project(project):
        return {"error": "Forbidden"}, 403

    if request.method == "GET":
        return jsonify(project.to_dict())

    if request.method == "PUT":
        print(f"DEBUG: PUT handler called for project {project_id}", flush=True)
        if not can_manage_projects():
            return {"error": "Forbidden"}, 403
        data = request.get_json(silent=True) or {}
        project.name = data.get("name", project.name)
        project.description = data.get("description", project.description)
        db.session.commit()
        
        # Record activity for project update
        print(f"DEBUG: About to call record_activity", flush=True)
        record_activity(
            activity_type="updated_project",
            activity_message=f"updated project: {project.name}",
            project_id=project.id
        )
        print(f"DEBUG: record_activity call completed", flush=True)
        
        return jsonify(project.to_dict())

    if request.method == "DELETE":
        if not can_manage_projects():
            return {"error": "Forbidden"}, 403
        
        # Capture project name BEFORE deletion
        project_name = project.name
        
        # Record activity BEFORE deleting the project
        record_activity(
            activity_type="deleted_project",
            activity_message=f"deleted project: {project_name}",
            project_id=project.id
        )
        
        # Now delete the project
        db.session.delete(project)
        db.session.commit()
        return {"message": "Project deleted successfully"}


# ------------------ ISSUES API ------------------
@app.route("/api/issues", methods=["GET", "POST"])
@jwt_required()
def api_issues():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if not data.get("title") or not data.get("project_id"):
            return {"error": "title and project_id are required"}, 400

        project = Project.query.get(data["project_id"])
        if not project:
            return {"error": "Project not found"}, 404
        if not is_admin() and not user_can_access_project(project):
            return {"error": "You can only report issues on your own projects"}, 403

        issue = Issue(
            title=data["title"],
            description=data.get("description"),
            priority=data.get("priority"),
            severity=data.get("severity"),
            status=data.get("status", "Reported"),
            project_id=project.id,
            reporter_id=current_user_id(),
            assignee_id=data.get("assignee_id"),
        )
        if issue.status == "Resolved":
            issue.resolved_at = datetime.now(timezone.utc)
        db.session.add(issue)
        db.session.commit()
        # Record activity
        record_activity(
            activity_type="reported_issue",
            activity_message=f"reported issue: {issue.title}",
            project_id=project.id,
            issue_id=issue.id
        )
        return jsonify(issue.to_dict()), 201

    # All authenticated users can see all existing issues
    issues = Issue.query.all()
    return jsonify([i.to_dict() for i in issues])


@app.route("/api/issues/<int:issue_id>", methods=["GET", "PUT", "DELETE"])
@jwt_required()
def api_issue_detail(issue_id):
    issue = Issue.query.get(issue_id)
    if not issue:
        return {"error": "Issue not found"}, 404

    if not user_can_access_issue(issue):
        return {"error": "Forbidden"}, 403

    if request.method == "GET":
        return jsonify(issue.to_dict())

    if request.method == "PUT":
        data = request.get_json(silent=True) or {}
        new_status = data.get("status", issue.status)

        if not is_admin() and current_role() == TESTER_ROLE and new_status in {"Resolved", "Closed"}:
            return {"error": "Forbidden"}, 403

        if not is_admin() and new_status in {"Resolved", "Closed"} and not can_resolve_issue(issue):
            return {"error": "Forbidden"}, 403

        if not is_admin() and not can_update_issue(issue):
            return {"error": "Forbidden"}, 403

        issue.title = data.get("title", issue.title)
        issue.description = data.get("description", issue.description)
        issue.priority = data.get("priority", issue.priority)
        issue.severity = data.get("severity", issue.severity)
        issue.assignee_id = data.get("assignee_id", issue.assignee_id)

        # Track resolution time: stamp it the moment status becomes Resolved,
        # clear it if the issue gets reopened later.
        status_changed_to_resolved = new_status == "Resolved" and issue.status != "Resolved"
        if status_changed_to_resolved:
            issue.resolved_at = datetime.now(timezone.utc)
        elif new_status != "Resolved" and issue.status == "Resolved":
            issue.resolved_at = None

        issue.status = new_status
        db.session.commit()
        
        # Record activity - only record once per status change to Resolved
        if status_changed_to_resolved:
            record_activity(
                activity_type="resolved_issue",
                activity_message=f"resolved issue: {issue.title}",
                project_id=issue.project_id,
                issue_id=issue.id
            )
        else:
            record_activity(
                activity_type="updated_issue",
                activity_message=f"updated issue: {issue.title}",
                project_id=issue.project_id,
                issue_id=issue.id
            )
        return jsonify(issue.to_dict())

    if request.method == "DELETE":
        if not can_delete_issue(issue):
            return {"error": "Forbidden"}, 403
        
        # Capture issue title and project_id BEFORE deletion
        issue_title = issue.title
        issue_project_id = issue.project_id
        
        # Record activity BEFORE deleting the issue
        record_activity(
            activity_type="deleted_issue",
            activity_message=f"deleted issue: {issue_title}",
            project_id=issue_project_id,
            issue_id=issue.id
        )
        
        # Now delete the issue
        db.session.delete(issue)
        db.session.commit()
        return {"message": "Issue deleted successfully"}


def ensure_issue_resolution_column():
    with app.app_context():
        inspector = db.inspect(db.engine)
        columns = [col["name"] for col in inspector.get_columns("issue")]
        if "resolution" not in columns:
            db.session.execute(db.text("ALTER TABLE issue ADD COLUMN resolution TEXT"))
            db.session.commit()


with app.app_context():
    db.create_all()
    migrate_legacy_roles()
    ensure_issue_resolution_column()


def _extract_gemini_text(response):
    raw = ""
    if getattr(response, "text", None):
        raw = response.text.strip()
    elif getattr(response, "candidates", None):
        for candidate in response.candidates:
            if candidate.content and candidate.content.parts:
                for part in candidate.content.parts:
                    if hasattr(part, "text") and part.text:
                        raw += part.text
    raw = raw.strip()
    if raw.startswith("```json"):
        raw = raw[7:]
    if raw.startswith("```"):
        raw = raw[3:]
    if raw.endswith("```"):
        raw = raw[:-3]
    return raw.strip()


def _call_gemini(prompt):
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if not gemini_key:
        raise ValueError("Gemini API key is not configured.")

    from google.genai import Client as GeminiClient

    client = GeminiClient(api_key=gemini_key)
    response = client.models.generate_content(
        model="gemini-3.1-flash-lite",
        contents=prompt,
        config={"temperature": 0.3}
    )
    return _extract_gemini_text(response)


# ------------------ AI-ASSISTED BUG REPORTING ------------------
@app.route("/api/ai-bug-helper", methods=["POST"])
@jwt_required()
def ai_bug_helper():
    """
    Takes a vague bug description and expands it into a structured bug
    report using Gemini only.

    If Gemini is unavailable, the route gracefully returns a fallback
    template instead of breaking the UI.
    """
    data = request.get_json(silent=True) or {}
    description = (data.get("description") or "").strip()

    if not description:
        return {"error": "description is required"}, 400

    gemini_key = os.environ.get("GEMINI_API_KEY")

    print("GEMINI_API_KEY loaded in app:", bool(gemini_key))

    if not gemini_key:
        return jsonify(
            _fallback_bug_template(
                description,
                "Gemini API key is not configured."
            )
        ), 200

    try:
        system_prompt = (
            "You are an expert software bug analysis assistant. "
            "Convert the user's vague bug description into a structured "
            "bug report.\n\n"

            "Return ONLY valid JSON. Do not use markdown. "
            "Do not add explanations outside the JSON.\n\n"

            "The JSON must exactly follow this structure:\n"
            "{"
            '"title": string, '
            '"os": string, '
            '"browser": string, '
            '"steps_to_reproduce": string[], '
            '"expected_behavior": string, '
            '"actual_behavior": string, '
            '"suggested_severity": "Critical|Major|Minor", '
            '"suggested_priority": "P1|P2|P3"'
            "}\n\n"

            "Important rules:\n"
            "1. Do not invent information.\n"
            "2. If OS is unknown, use "
            '"Unknown - please confirm".\n'
            "3. If browser is unknown, use "
            '"Unknown - please confirm".\n'
            "4. Convert the user's description into clear reproduction "
            "steps when possible.\n"
            "5. Infer severity and priority from the described impact.\n"
            "6. Keep the response concise and useful for a bug tracker."
        )

        prompt = f"""
{system_prompt}

User's bug description:
{description}
"""

        raw = _call_gemini(prompt)
        if not raw:
            raise ValueError("Gemini returned an empty response.")

        import json

        structured = json.loads(raw)

        return jsonify(structured), 200

    except Exception as exc:
        app.logger.warning(
            "Gemini AI bug expansion failed: %s",
            exc,
            exc_info=True
        )

        return jsonify(
            _fallback_bug_template(
                description,
                f"Gemini API unavailable: {exc}"
            )
        ), 200


@app.route("/api/issues/<int:issue_id>/suggest-resolution", methods=["GET", "POST"])
@jwt_required()
def suggest_resolution(issue_id):
    issue = Issue.query.get(issue_id)
    if not issue:
        return jsonify({"error": "Issue not found"}), 404
    if not user_can_access_issue(issue):
        return jsonify({"error": "Forbidden"}), 403

    if issue.resolution:
        return jsonify({"resolution": issue.resolution, "saved": True, "source": "saved"})

    issue_text = issue.description or ""
    details = [
        f"Issue ID: {issue.id}",
        f"Title: {issue.title}",
        f"Description: {issue_text}",
        f"Priority: {issue.priority or 'Unspecified'}",
        f"Severity: {issue.severity or 'Unspecified'}",
        f"Status: {issue.status or 'Reported'}",
    ]

    prompt = (
        "You are an expert software triage assistant. "
        "Provide a clear, practical resolution recommendation for the bug below. "
        "Return only the resolution text, without markdown fences or JSON. "
        "Keep it concise but actionable, and mention how the team should verify the fix.\n\n"
        + "\n".join(details)
    )

    try:
        resolution = _call_gemini(prompt)
        if not resolution:
            raise ValueError("Gemini returned an empty response.")
        return jsonify({"resolution": resolution, "saved": False, "source": "generated"})
    except Exception as exc:
        app.logger.warning("Gemini suggestion generation failed for issue %s: %s", issue_id, exc, exc_info=True)
        fallback = (
            "Review the reported behavior and confirm the failing user flow. "
            "Trace the root cause in the affected code path, implement the targeted fix, "
            "and validate the scenario with a regression check before marking the issue resolved."
        )
        return jsonify({"resolution": fallback, "saved": False, "source": "fallback"})


@app.route("/api/issues/<int:issue_id>/resolution", methods=["GET", "PUT"])
@jwt_required()
def issue_resolution(issue_id):
    issue = Issue.query.get(issue_id)
    if not issue:
        return jsonify({"error": "Issue not found"}), 404
    if not user_can_access_issue(issue):
        return jsonify({"error": "Forbidden"}), 403

    if request.method == "GET":
        return jsonify({"issue_id": issue.id, "resolution": issue.resolution})

    data = request.get_json(silent=True) or {}
    resolution = (data.get("resolution") or "").strip()
    if not resolution:
        return jsonify({"error": "resolution is required"}), 400

    issue.resolution = resolution
    db.session.commit()
    # Record activity
    record_activity(
        activity_type="saved_resolution",
        activity_message=f"saved a resolution for: {issue.title}",
        project_id=issue.project_id,
        issue_id=issue.id
    )
    return jsonify({"issue_id": issue.id, "resolution": issue.resolution})


@app.route("/api/issues/<int:issue_id>/find-duplicate", methods=["GET", "POST"])
@jwt_required()
def find_duplicate(issue_id):
    issue = Issue.query.get(issue_id)
    if not issue:
        return jsonify({"error": "Issue not found"}), 404
    if not user_can_access_issue(issue):
        return jsonify({"error": "Forbidden"}), 403

    import re

    def normalize(text):
        tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
        return set(tokens)

    def similarity_score(left, right):
        left_tokens = normalize(left)
        right_tokens = normalize(right)
        if not left_tokens and not right_tokens:
            return 0.0
        if not left_tokens or not right_tokens:
            return 0.0
        overlap = len(left_tokens & right_tokens)
        union = len(left_tokens | right_tokens)
        if union == 0:
            return 0.0
        return overlap / union

    current_text = f"{issue.title} {issue.description or ''}"
    matches = []

    for candidate in Issue.query.filter(Issue.id != issue_id).all():
        if not user_can_access_issue(candidate):
            continue
        candidate_text = f"{candidate.title} {candidate.description or ''}"
        score = similarity_score(current_text, candidate_text)
        if score > 0.5:
            matches.append({
                "id": candidate.id,
                "title": candidate.title,
                "similarity": round(score * 100, 1),
            })

    matches.sort(key=lambda item: item["similarity"], reverse=True)
    return jsonify({"issue_id": issue.id, "matches": matches[:5]})

def _fallback_bug_template(description, error=None):
    note = "AI expansion unavailable - showing a blank template instead."
    if error:
        note += f" Error: {error}"
    return {
        "title": description[:80],
        "os": "Unknown - please confirm",
        "browser": "Unknown - please confirm",
        "steps_to_reproduce": [
            "1. (please fill in the exact steps you took)",
            "2. ...",
        ],
        "expected_behavior": "Describe what you expected to happen.",
        "actual_behavior": description,
        "suggested_severity": "Major",
        "suggested_priority": "P2",
        "note": note,
    }


@app.route('/debug-openai')
def debug_openai():
    return jsonify({
        'openai_key_present': bool(os.environ.get('OPENAI_API_KEY')),
        'openai_key_value': os.environ.get('OPENAI_API_KEY') or None,
    })


# ------------------ ACTIVITIES API ------------------
@app.route("/api/activities", methods=["GET"])
@jwt_required()
def get_activities():
    """Get the latest 5 activities, ordered by newest first"""
    activities = Activity.query.order_by(Activity.created_at.desc()).limit(5).all()
    return jsonify([a.to_dict() for a in activities])


@app.route("/api/admin/users", methods=["GET"])
@role_required("Admin")
def list_admin_users():
    allowed_usernames = {"admin", "david", "tharun"}
    users = User.query.filter(db.func.lower(User.username).in_(allowed_usernames)).order_by(User.id.asc()).all()
    payload = []
    for user in users:
        payload.append({
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "role": normalize_role(user.role),
            "created_at": user.created_at.isoformat() if user.created_at else None,
        })
    return jsonify(payload)


@app.route("/api/admin/users/<int:user_id>/role", methods=["PUT"])
@role_required("Admin")
def update_user_role(user_id):
    data = request.get_json(silent=True) or {}
    requested_role = (data.get("role") or "").strip()

    if requested_role not in VALID_ROLES:
        return {
            "error": "Invalid role. Allowed roles: Admin, Developer, Tester"
        }, 400

    target_user = User.query.get(user_id)
    if not target_user:
        return {"error": "User not found"}, 404

    if target_user.id == current_user_id() and requested_role != ADMIN_ROLE:
        return {"error": "You cannot change your own Admin role."}, 400

    target_user.role = requested_role
    db.session.commit()
    return jsonify({"message": "User role updated", "user": target_user.to_dict()})

def ensure_required_users():
    authorized = {
        "admin": {"email": "admin@bugflow.local", "role": "Admin"},
        "david": {"email": "david@bugflow.local", "role": "Developer"},
        "tharun": {"email": "tharun@bugflow.local", "role": "Tester"},
    }

    seen = set()
    for user in list(User.query.all()):
        key = (user.username or "").strip().lower()
        if key not in authorized:
            db.session.delete(user)
            continue
        if key in seen:
            db.session.delete(user)
            continue
        seen.add(key)

    db.session.commit()

    for user in list(User.query.all()):
        key = (user.username or "").strip().lower()
        if key in authorized:
            user.username = key
            user.email = authorized[key]["email"]
            user.role = authorized[key]["role"]

    admin = User.query.filter_by(username="admin").first()
    if admin is None:
        admin = User(username="admin", email="admin@bugflow.local", role="Admin")
        db.session.add(admin)
    admin.username = "admin"
    admin.email = "admin@bugflow.local"
    admin.role = "Admin"
    admin.set_password("admin@123")

    db.session.commit()
    print(">>> Allowed BugFlow accounts retained:", sorted(authorized.keys()))
# ------------------ INIT ------------------
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        ensure_required_users()
    app.run(port=8001, debug=False, use_reloader=False)