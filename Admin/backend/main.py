import hashlib
import hmac
import secrets
import time

from datetime import date, datetime

from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from database import get_db_connection


app = FastAPI(
    title="CampHire Admin API",
    description="Backend API for the CampHire Admin Module",
    version="1.2.0"
)


# --------------------------------------------------
# CORS
# --------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost",
        "http://127.0.0.1",
        "http://localhost:80",
        "http://127.0.0.1:80",
        "http://localhost:5500",
        "http://127.0.0.1:5500"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


# --------------------------------------------------
# ADMIN SESSIONS
# --------------------------------------------------

sessions = {}


# --------------------------------------------------
# REQUEST MODELS
# --------------------------------------------------

class LoginRequest(BaseModel):
    username: str
    password: str


# --------------------------------------------------
# PASSWORD VERIFICATION
# --------------------------------------------------

def verify_password(password, stored_hash):
    try:
        algorithm, iterations, salt, expected_hash = stored_hash.split("$")

        if algorithm != "pbkdf2_sha256":
            return False

        calculated_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            int(iterations)
        ).hex()

        return hmac.compare_digest(calculated_hash, expected_hash)

    except (ValueError, TypeError):
        return False


# --------------------------------------------------
# ADMIN AUTHENTICATION
# --------------------------------------------------

def get_current_admin(authorization: str = Header(None)):

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Authentication required"
        )

    token = authorization.replace("Bearer ", "", 1).strip()

    admin = sessions.get(token)

    if not admin:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired admin session"
        )

    return admin


# --------------------------------------------------
# DATETIME SERIALIZATION
# --------------------------------------------------

def serialize_datetime(value):

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    return value


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.get("/")
def home():

    return {
        "message": "Welcome to CampHire Admin API",
        "module": "Admin",
        "status": "running"
    }


# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.get("/admin/health")
def health_check():

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("SELECT 1")
            cursor.fetchone()

        return {
            "status": "healthy",
            "module": "CampHire Admin",
            "database": "connected"
        }

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Database connection failed"
        )

    finally:
        connection.close()


# --------------------------------------------------
# ADMIN LOGIN
# --------------------------------------------------

@app.post("/admin/login")
def admin_login(request: LoginRequest):

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT admin_id, username, password_hash
                FROM admin_users
                WHERE username = %s
                """,
                (request.username.strip(),)
            )

            admin = cursor.fetchone()

        if not admin:
            raise HTTPException(
                status_code=401,
                detail="Invalid username or password"
            )

        if not verify_password(
            request.password,
            admin["password_hash"]
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid username or password"
            )

        token = secrets.token_urlsafe(32)

        sessions[token] = {
            "admin_id": admin["admin_id"],
            "username": admin["username"],
            "created_at": time.time()
        }

        return {
            "message": "Login successful",
            "token": token,
            "username": admin["username"]
        }

    finally:
        connection.close()


# --------------------------------------------------
# FETCH INTERVIEW ATTEMPTS WITH STUDENT DETAILS
# --------------------------------------------------

@app.get("/admin/interview-attempts")
def get_interview_attempts(
    admin: dict = Depends(get_current_admin)
):

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT
                    ia.id,
                    ia.student_id,
                    ia.department_id,
                    ia.specialization_id,
                    ia.interview_mode,
                    ia.phase_number,
                    ia.current_phase,
                    ia.status,
                    ia.total_score,
                    ia.started_at,
                    ia.completed_at,

                    s.student_name AS name,
                    s.registration_number AS reg_no,
                    s.campus_id AS campus_id,
                    s.department AS student_department,
                    s.specialization AS student_specialization,

                    (
                        SELECT COUNT(*)
                        FROM interview_answers ans
                        WHERE ans.attempt_id = ia.id
                    ) AS answer_count

                FROM interview_attempts ia

                LEFT JOIN students s
                    ON s.registration_number = ia.student_id

                ORDER BY ia.id DESC
                """
            )

            rows = cursor.fetchall()

        attempts = []

        for row in rows:

            report_available = (
                row["status"] in ("completed", "failed")
                and row["answer_count"] > 0
            )

            attempts.append({

                "report_id": row["id"],
                "attempt_id": row["id"],

                "student_id": row["student_id"],

                "name": row["name"],
                "reg_no": row["reg_no"],
                "campus_id": row["campus_id"],

                "department": (
                    row["student_department"]
                    or row["department_id"]
                ),

                "specialization": (
                    row["student_specialization"]
                    or row["specialization_id"]
                ),

                "interview_type": row["interview_mode"],
                "phase_number": row["phase_number"],
                "current_phase": row["current_phase"],
                "status": row["status"],
                "total_score": row["total_score"],

                "started_at": serialize_datetime(row["started_at"]),
                "completed_at": serialize_datetime(row["completed_at"]),

                "report_available": report_available,
                "admin_decision": None

            })

        return {
            "success": True,
            "total_attempts": len(attempts),
            "attempts": attempts
        }

    except Exception as error:

        print("INTERVIEW ATTEMPTS ERROR:", error)

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve interview attempts"
        )

    finally:
        connection.close()


# --------------------------------------------------
# GENERATE AND FETCH INTERVIEW REPORT
# --------------------------------------------------

@app.get("/admin/reports/{attempt_id}")
def get_interview_report(
    attempt_id: int,
    admin: dict = Depends(get_current_admin)
):

    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:

            # ------------------------------------------
            # FETCH STUDENT AND ATTEMPT DETAILS
            # ------------------------------------------

            cursor.execute(
                """
                SELECT
                    ia.id,
                    ia.student_id,
                    ia.interview_mode,
                    ia.phase_number,
                    ia.current_phase,
                    ia.status,
                    ia.total_score,
                    ia.started_at,
                    ia.completed_at,

                    s.student_name,
                    s.registration_number,
                    s.campus_id,
                    s.department,
                    s.specialization

                FROM interview_attempts ia

                LEFT JOIN students s
                    ON s.registration_number = ia.student_id

                WHERE ia.id = %s
                LIMIT 1
                """,
                (attempt_id,)
            )

            attempt = cursor.fetchone()

            if not attempt:

                raise HTTPException(
                    status_code=404,
                    detail="Interview attempt not found."
                )

            # ------------------------------------------
            # FETCH QUESTIONS AND ANSWERS
            # ------------------------------------------

            cursor.execute(
                """
                SELECT
                    ans.id AS answer_id,
                    ans.question_id,
                    ans.answer_text,
                    ans.score,
                    ans.feedback,

                    q.question_text,
                    q.expected_answer,
                    q.correct_answer,
                    q.marks,
                    q.question_type,
                    q.phase_number

                FROM interview_answers ans

                LEFT JOIN questions q
                    ON q.id = ans.question_id

                WHERE ans.attempt_id = %s

                ORDER BY q.phase_number, ans.question_id
                """,
                (attempt_id,)
            )

            answer_rows = cursor.fetchall()

        # ------------------------------------------
        # PROCESS ANSWERS
        # ------------------------------------------

        answers = []

        total_marks = 0
        obtained_marks = 0
        manual_evaluation_count = 0

        for row in answer_rows:

            maximum_marks = row["marks"] or 0
            obtained = row["score"] or 0

            total_marks += maximum_marks
            obtained_marks += obtained

            feedback = row["feedback"] or ""

            if "manual evaluation" in feedback.lower():
                manual_evaluation_count += 1

            answers.append({

                "question_id": row["question_id"],

                "phase_number": row["phase_number"],

                "question": row["question_text"],

                "question_type": row["question_type"],

                "student_answer": row["answer_text"] or "",

                "expected_answer": row["expected_answer"],

                "correct_answer": row["correct_answer"],

                "marks_obtained": obtained,

                "maximum_marks": maximum_marks,

                "feedback": feedback

            })

        # ------------------------------------------
        # REPORT SUMMARY
        # ------------------------------------------

        percentage = (
            round(
                (obtained_marks / total_marks) * 100,
                2
            )
            if total_marks > 0 else 0
        )

        if attempt["status"] == "ongoing":
            result = "In Progress"

        elif attempt["status"] == "completed":
            result = "Passed"

        elif attempt["status"] == "failed":
            result = "Failed"

        else:
            result = attempt["status"]

        # ------------------------------------------
        # FINAL REPORT RESPONSE
        # ------------------------------------------

        return {

            "success": True,

            "report": {

                "report_id": attempt["id"],

                "student": {

                    "name": attempt["student_name"],

                    "registration_number": (
                        attempt["registration_number"]
                    ),

                    "campus_id": attempt["campus_id"],

                    "department": attempt["department"],

                    "specialization": attempt["specialization"]

                },

                "interview": {

                    "type": attempt["interview_mode"],

                    "phase_number": attempt["phase_number"],

                    "current_phase": attempt["current_phase"],

                    "status": attempt["status"],

                    "started_at": serialize_datetime(
                        attempt["started_at"]
                    ),

                    "completed_at": serialize_datetime(
                        attempt["completed_at"]
                    )

                },

                "summary": {

                    "total_questions": len(answers),

                    "answered_questions": sum(
                        1 for answer in answers
                        if answer["student_answer"].strip()
                    ),

                    "total_marks": total_marks,

                    "obtained_marks": obtained_marks,

                    "percentage": percentage,

                    "result": result,

                    "manual_evaluation_pending": (
                        manual_evaluation_count
                    )

                },

                "answers": answers

            }

        }

    except HTTPException:
        raise

    except Exception as error:

        print("REPORT GENERATION ERROR:", error)

        raise HTTPException(
            status_code=500,
            detail="Unable to generate interview report."
        )

    finally:
        connection.close()
