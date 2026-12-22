from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import re
import hashlib
import hmac
import secrets
import time

import pymysql

from database import get_connection


app = FastAPI(title="CampHire AI Interview")


# Temporary in-memory student sessions. Sessions reset when the API restarts.
student_sessions = {}




# --------------------------------------------------
# CORS
# --------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost",
        "http://127.0.0.1",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------
# CONSTANTS
# --------------------------------------------------

ACTIVE_PHASES = [1, 2, 3]

PHASE_PASS_PERCENTAGE = 2 / 3


# --------------------------------------------------
# REQUEST MODELS
# --------------------------------------------------

class StudentRegisterRequest(BaseModel):
    student_name: str
    campus_id: str
    registration_number: str
    department: str
    specialization: str
    password: str


class StudentLoginRequest(BaseModel):
    registration_number: str
    password: str


class StartInterviewRequest(BaseModel):
    student_id: str
    department: str = "Computer Science"
    specialization: str = "ALL"
    phase_number: int


class AnswerSubmission(BaseModel):
    question_id: int
    answer_text: Optional[str] = ""


class SubmitInterviewRequest(BaseModel):
    answers: list[AnswerSubmission]


# --------------------------------------------------
# DATABASE HELPER FUNCTIONS
# --------------------------------------------------

def convert_row(cursor, row):
    """
    Convert database rows into dictionaries.

    Supports both dictionary cursors and tuple cursors.
    """

    if row is None:
        return None

    if isinstance(row, dict):
        return row

    columns = [column[0] for column in cursor.description]

    return dict(zip(columns, row))


def convert_rows(cursor, rows):
    return [
        convert_row(cursor, row)
        for row in rows
    ]


def public_question(question):
    """Return a question without its answer key for the frontend."""
    safe_question = question.copy()
    safe_question.pop("correct_answer", None)
    return safe_question


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "CampHire backend is running!"
    }


# --------------------------------------------------
# STUDENT AUTHENTICATION
# --------------------------------------------------

PASSWORD_ITERATIONS = 310000


def hash_student_password(password: str) -> str:
    salt = secrets.token_hex(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PASSWORD_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt}${password_hash}"


def verify_student_password(password: str, stored_hash: str) -> bool:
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
    except (ValueError, TypeError, AttributeError):
        return False


def get_current_student(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Student authentication required")

    token = authorization[len("Bearer "):].strip()
    student = student_sessions.get(token)
    if not student:
        raise HTTPException(status_code=401, detail="Invalid or expired student session")
    return student


@app.post("/student/register")
def register_student(request: StudentRegisterRequest):
    student_name = request.student_name.strip()
    campus_id = request.campus_id.strip()
    registration_number = request.registration_number.strip()
    department = request.department.strip()
    specialization = request.specialization.strip()
    password = request.password

    if not all([student_name, campus_id, registration_number, department, specialization]):
        raise HTTPException(status_code=400, detail="All registration fields are required")

    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must contain at least 8 characters")

    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT registration_number, campus_id FROM students "
                "WHERE registration_number = %s OR campus_id = %s LIMIT 1",
                (registration_number, campus_id)
            )
            existing = cursor.fetchone()
            if existing:
                if existing.get("registration_number") == registration_number:
                    raise HTTPException(status_code=409, detail="Registration number is already registered")
                raise HTTPException(status_code=409, detail="Campus ID is already registered")

            cursor.execute(
                """INSERT INTO students
                   (student_name, campus_id, registration_number, department,
                    specialization, password_hash)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (
                    student_name,
                    campus_id,
                    registration_number,
                    department,
                    specialization,
                    hash_student_password(password)
                )
            )
        connection.commit()
        return {
            "success": True,
            "message": "Student registered successfully. You can now log in using your registration number and password.",
            "registration_number": registration_number
        }
    except pymysql.err.IntegrityError:
        connection.rollback()
        raise HTTPException(status_code=409, detail="Registration number or Campus ID is already registered")
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.post("/student/login")
def login_student(request: StudentLoginRequest):
    registration_number = request.registration_number.strip()
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT student_name, campus_id, registration_number,
                          department, specialization, password_hash
                   FROM students WHERE registration_number = %s LIMIT 1""",
                (registration_number,)
            )
            student = cursor.fetchone()

        if not student or not verify_student_password(request.password, student["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid registration number or password")

        token = secrets.token_urlsafe(32)
        student_sessions[token] = {
            "student_name": student["student_name"],
            "campus_id": student["campus_id"],
            "registration_number": student["registration_number"],
            "department": student["department"],
            "specialization": student["specialization"],
            "created_at": time.time()
        }
        return {
            "success": True,
            "message": "Login successful",
            "token": token,
            "student": {key: value for key, value in student.items() if key != "password_hash"}
        }
    finally:
        connection.close()


@app.get("/student/profile")
def get_student_profile(student: dict = Depends(get_current_student)):
    return {"success": True, "student": {key: value for key, value in student.items() if key != "created_at"}}


# --------------------------------------------------
# DATABASE TEST
# --------------------------------------------------

@app.get("/db-test")
def test_database():

    connection = get_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT *
                FROM interview_config
            """)

            result = cursor.fetchone()

            result = convert_row(cursor, result)

        return {
            "message": "Database connected successfully!",
            "config": result
        }

    finally:
        connection.close()


# --------------------------------------------------
# GET INTERVIEW PHASES
# --------------------------------------------------

@app.get("/phases")
def get_phases():

    connection = get_connection()

    try:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT
                    phase_number,
                    phase_name,
                    focus_scope,
                    individual_enabled
                FROM phase_settings
                WHERE department_name = 'Computer Science'
                ORDER BY phase_number
            """)

            rows = cursor.fetchall()

            phases = convert_rows(cursor, rows)

        # Phase 4 and 5 are deferred for next semester.
        for phase in phases:

            if phase["phase_number"] not in ACTIVE_PHASES:
                phase["individual_enabled"] = 0

        return {
            "phases": phases
        }

    finally:
        connection.close()


# --------------------------------------------------
# GET QUESTIONS FOR A PHASE
# --------------------------------------------------

def fetch_phase_questions(
    cursor,
    phase_number: int,
    department: str,
    specialization: str
):
    """
    Fetch questions for Phases 1, 2 and 3.

    Phase 1:
        30 communication questions

    Phase 2:
        30 analytical reasoning questions

    Phase 3:
        22 common technical questions
        8 specialization questions
    """

    if phase_number not in ACTIVE_PHASES:

        raise HTTPException(
            status_code=403,
            detail="This phase is scheduled for next semester."
        )

    # --------------------------------------------------
    # PHASE 3: COMMON + SPECIALIZATION QUESTIONS
    # --------------------------------------------------

    if phase_number == 3 and specialization != "ALL":

        # Fetch 22 common technical questions.
        cursor.execute("""
            SELECT
                id,
                phase_number,
                question_text,
                correct_answer,
                marks,
                difficulty,
                question_type,
                option_a,
                option_b,
                option_c,
                option_d,
                sample_input,
                expected_output,
                test_cases
            FROM questions
            WHERE department_id = %s
              AND phase_number = 3
              AND specialization_id = 'ALL'
              AND active = 1
            ORDER BY id
            LIMIT 22
        """, (department,))

        common_questions = convert_rows(
            cursor,
            cursor.fetchall()
        )

        # Fetch 8 specialization questions.
        cursor.execute("""
            SELECT
                id,
                phase_number,
                question_text,
                correct_answer,
                marks,
                difficulty,
                question_type,
                option_a,
                option_b,
                option_c,
                option_d,
                sample_input,
                expected_output,
                test_cases
            FROM questions
            WHERE department_id = %s
              AND phase_number = 3
              AND specialization_id = %s
              AND active = 1
            ORDER BY id
            LIMIT 8
        """, (department, specialization))

        specialization_questions = convert_rows(
            cursor,
            cursor.fetchall()
        )

        questions = (
            common_questions
            + specialization_questions
        )

    else:

        # Phase 1, Phase 2 and Phase 3 with ALL specialization.
        cursor.execute("""
            SELECT
                id,
                phase_number,
                question_text,
                correct_answer,
                marks,
                difficulty,
                question_type,
                option_a,
                option_b,
                option_c,
                option_d,
                sample_input,
                expected_output,
                test_cases
            FROM questions
            WHERE department_id = %s
              AND phase_number = %s
              AND specialization_id = 'ALL'
              AND active = 1
            ORDER BY id
            LIMIT 30
        """, (department, phase_number))

        questions = convert_rows(
            cursor,
            cursor.fetchall()
        )

    return questions


# --------------------------------------------------
# GET QUESTIONS API
# --------------------------------------------------

@app.get("/questions/{phase_number}")
def get_questions(
    phase_number: int,
    specialization: str = "ALL",
    department: str = "Computer Science"
):

    if phase_number not in ACTIVE_PHASES:

        raise HTTPException(
            status_code=403,
            detail="Only Phases 1, 2 and 3 are currently available."
        )

    connection = get_connection()

    try:
        with connection.cursor() as cursor:

            questions = fetch_phase_questions(
                cursor,
                phase_number,
                department,
                specialization
            )

        safe_questions = [
            public_question(question)
            for question in questions
        ]

        return {
            "phase_number": phase_number,
            "specialization": specialization,
            "total_questions": len(safe_questions),
            "questions": safe_questions
        }

    finally:
        connection.close()


# --------------------------------------------------
# START INTERVIEW
# --------------------------------------------------

@app.post("/interview/start")
def start_interview(
    request: StartInterviewRequest
):

    phase_number = request.phase_number

    if phase_number not in ACTIVE_PHASES:

        raise HTTPException(
            status_code=403,
            detail="Only Phases 1, 2 and 3 are currently available."
        )

    connection = get_connection()

    try:
        with connection.cursor() as cursor:

            # Check whether the phase is enabled.
            cursor.execute("""
                SELECT individual_enabled
                FROM phase_settings
                WHERE department_name = %s
                  AND phase_number = %s
                  AND specialization_code = 'ALL'
                LIMIT 1
            """, (
                request.department,
                phase_number
            ))

            phase_row = cursor.fetchone()

            if not phase_row:

                raise HTTPException(
                    status_code=404,
                    detail="Interview phase not found."
                )

            phase_row = convert_row(
                cursor,
                phase_row
            )

            if not phase_row["individual_enabled"]:

                raise HTTPException(
                    status_code=403,
                    detail="This phase is currently disabled."
                )

            # Check whether questions are available.
            questions = fetch_phase_questions(
                cursor,
                phase_number,
                request.department,
                request.specialization
            )

            if not questions:

                raise HTTPException(
                    status_code=404,
                    detail="No questions are available for this phase."
                )

            # Create interview attempt.
            cursor.execute("""
                INSERT INTO interview_attempts (
                    student_id,
                    department_id,
                    specialization_id,
                    interview_mode,
                    phase_number,
                    current_phase,
                    status,
                    total_score
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    'individual',
                    %s,
                    %s,
                    'ongoing',
                    0
                )
            """, (
                request.student_id,
                request.department,
                request.specialization,
                phase_number,
                phase_number
            ))

            attempt_id = cursor.lastrowid

        connection.commit()

        safe_questions = [
            public_question(question)
            for question in questions
        ]

        return {
            "message": "Interview started successfully.",
            "attempt_id": attempt_id,
            "phase_number": phase_number,
            "specialization": request.specialization,
            "total_questions": len(safe_questions),
            "questions": safe_questions
        }

    finally:
        connection.close()


# --------------------------------------------------
# ANSWER NORMALIZATION
# --------------------------------------------------

def normalize_answer(answer):

    if answer is None:
        return ""

    answer = str(answer).strip().lower()

    answer = re.sub(
        r"[^a-z0-9]+",
        " ",
        answer
    )

    return answer.strip()


def get_option_key(answer):

    normalized = normalize_answer(answer)

    option_patterns = {
        "a": ["a", "option a", "choice a"],
        "b": ["b", "option b", "choice b"],
        "c": ["c", "option c", "choice c"],
        "d": ["d", "option d", "choice d"],
    }

    for key, patterns in option_patterns.items():

        if normalized in patterns:
            return key

    return None


# --------------------------------------------------
# CHECK OBJECTIVE ANSWER
# --------------------------------------------------

def check_objective_answer(
    submitted_answer,
    correct_answer,
    question
):

    if not submitted_answer or not correct_answer:
        return False

    submitted_key = get_option_key(
        submitted_answer
    )

    correct_key = get_option_key(
        correct_answer
    )

    options = {
        "a": question.get("option_a"),
        "b": question.get("option_b"),
        "c": question.get("option_c"),
        "d": question.get("option_d"),
    }

    # If correct answer is Option B, compare its actual text.
    if correct_key:

        correct_answer = options.get(
            correct_key
        )

    # If student submitted Option B, compare its actual text.
    if submitted_key:

        submitted_answer = options.get(
            submitted_key
        )

    return (
        normalize_answer(submitted_answer)
        == normalize_answer(correct_answer)
    )


# --------------------------------------------------
# SUBMIT INTERVIEW ANSWERS
# --------------------------------------------------

@app.post("/interview/{attempt_id}/submit")
def submit_interview(
    attempt_id: int,
    request: SubmitInterviewRequest
):

    connection = get_connection()

    try:
        with connection.cursor() as cursor:

            # --------------------------------------------------
            # GET ATTEMPT
            # --------------------------------------------------

            cursor.execute("""
                SELECT
                    id,
                    student_id,
                    department_id,
                    specialization_id,
                    phase_number,
                    status
                FROM interview_attempts
                WHERE id = %s
            """, (attempt_id,))

            attempt = cursor.fetchone()

            if not attempt:

                raise HTTPException(
                    status_code=404,
                    detail="Interview attempt not found."
                )

            attempt = convert_row(
                cursor,
                attempt
            )

            if attempt["status"] != "ongoing":

                raise HTTPException(
                    status_code=400,
                    detail="This interview has already been submitted."
                )

            phase_number = attempt["phase_number"]

            department = attempt["department_id"]

            specialization = (
                attempt["specialization_id"]
                or "ALL"
            )

            # --------------------------------------------------
            # FETCH QUESTIONS
            # --------------------------------------------------

            questions = fetch_phase_questions(
                cursor,
                phase_number,
                department,
                specialization
            )

            question_map = {
                question["id"]: question
                for question in questions
            }

            # --------------------------------------------------
            # CHECK DUPLICATE ANSWERS
            # --------------------------------------------------

            submitted_ids = [
                answer.question_id
                for answer in request.answers
            ]

            if len(submitted_ids) != len(set(submitted_ids)):

                raise HTTPException(
                    status_code=400,
                    detail="Duplicate question IDs were submitted."
                )

            # --------------------------------------------------
            # CHECK QUESTION IDs
            # --------------------------------------------------

            for answer in request.answers:

                if answer.question_id not in question_map:

                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Question ID {answer.question_id} "
                            "does not belong to this interview."
                        )
                    )

            answer_map = {
                answer.question_id: answer.answer_text or ""
                for answer in request.answers
            }

            # --------------------------------------------------
            # SCORE ANSWERS
            # --------------------------------------------------

            total_score = 0
            total_marks = 0
            answered_count = 0

            for question in questions:

                question_id = question["id"]

                submitted_answer = answer_map.get(
                    question_id,
                    ""
                )

                marks = question.get("marks") or 1

                total_marks += marks

                if submitted_answer.strip():
                    answered_count += 1

                correct_answer = question.get(
                    "correct_answer"
                )

                options_available = any([
                    question.get("option_a"),
                    question.get("option_b"),
                    question.get("option_c"),
                    question.get("option_d"),
                ])

                # Objective questions can be scored automatically.
                if options_available and correct_answer:

                    is_correct = check_objective_answer(
                        submitted_answer,
                        correct_answer,
                        question
                    )

                    if is_correct:

                        score = marks
                        feedback = "Correct answer."

                    else:

                        score = 0

                        if submitted_answer.strip():
                            feedback = "Incorrect answer."
                        else:
                            feedback = "Not answered."

                else:

                    # Subjective answers will be evaluated later.
                    score = 0
                    feedback = (
                        "This question requires manual evaluation."
                    )

                total_score += score

                # --------------------------------------------------
                # SAVE ANSWER
                # --------------------------------------------------

                cursor.execute("""
                    SELECT id
                    FROM interview_answers
                    WHERE attempt_id = %s
                      AND question_id = %s
                    LIMIT 1
                """, (
                    attempt_id,
                    question_id
                ))

                existing_answer = cursor.fetchone()

                if existing_answer:

                    cursor.execute("""
                        UPDATE interview_answers
                        SET
                            answer_text = %s,
                            score = %s,
                            feedback = %s
                        WHERE attempt_id = %s
                          AND question_id = %s
                    """, (
                        submitted_answer,
                        score,
                        feedback,
                        attempt_id,
                        question_id
                    ))

                else:

                    cursor.execute("""
                        INSERT INTO interview_answers (
                            attempt_id,
                            question_id,
                            answer_text,
                            score,
                            feedback
                        )
                        VALUES (
                            %s,
                            %s,
                            %s,
                            %s,
                            %s
                        )
                    """, (
                        attempt_id,
                        question_id,
                        submitted_answer,
                        score,
                        feedback
                    ))

            # --------------------------------------------------
            # PASS / FAIL
            # --------------------------------------------------

            passing_score = round(
                total_marks * PHASE_PASS_PERCENTAGE
            )

            passed = total_score >= passing_score

            if passed:
                final_status = "completed"
            else:
                final_status = "failed"

            # --------------------------------------------------
            # UPDATE INTERVIEW ATTEMPT
            # --------------------------------------------------

            cursor.execute("""
                UPDATE interview_attempts
                SET
                    total_score = %s,
                    status = %s,
                    completed_at = NOW()
                WHERE id = %s
            """, (
                total_score,
                final_status,
                attempt_id
            ))

        connection.commit()

        return {
            "message": "Interview submitted successfully.",
            "attempt_id": attempt_id,
            "phase_number": phase_number,
            "total_questions": len(questions),
            "answered_questions": answered_count,
            "total_marks": total_marks,
            "score": total_score,
            "passing_score": passing_score,
            "percentage": round(
                (total_score / total_marks) * 100,
                2
            ) if total_marks else 0,
            "passed": passed,
            "status": final_status
        }

    finally:
        connection.close()