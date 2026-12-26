from datetime import datetime, timedelta, timezone
import os
import random
import smtplib
from email.message import EmailMessage
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from pymongo.errors import DuplicateKeyError
from bson import ObjectId
from config import SECRET_KEY, users_col, admins_col, sessions_col, attendance_col, email_otps_col

app = Flask(__name__)
app.secret_key = SECRET_KEY


def now_utc():
    return datetime.now(timezone.utc)


def log_terminal(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[ATTENDANCE {ts}] {msg}", flush=True)


def parse_oid(val):
    try:
        return ObjectId(val)
    except Exception:
        return None


def send_otp_email(to_email: str, otp: str) -> bool:
    host = os.getenv("SMTP_HOST", "").strip()
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASS", "").strip()
    sender = os.getenv("SMTP_FROM", user).strip()
    port = int(os.getenv("SMTP_PORT", "587"))

    if not host or not user or not password:
        log_terminal(f"DEV EMAIL OTP -> {to_email} : {otp}")
        return False

    msg = EmailMessage()
    msg["Subject"] = "Smart Attendance - Email Verification OTP"
    msg["From"] = sender
    msg["To"] = to_email
    msg.set_content(f"Your verification OTP is {otp}. It expires in 10 minutes.")

    with smtplib.SMTP(host, port, timeout=10) as smtp:
        smtp.starttls()
        smtp.login(user, password)
        smtp.send_message(msg)
    return True


# --- PAGE ROUTES ---
@app.get("/")
def index():
    role = session.get("role")
    if role == "admin":
        return redirect(url_for("admin_page"))
    if role == "student":
        return redirect(url_for("student_page"))
    return render_template("login.html")


@app.get("/admin")
def admin_page():
    if session.get("role") != "admin":
        return redirect(url_for("index"))
    return render_template("admin_dashboard.html", name=session.get("name"))


@app.get("/student")
def student_page():
    if session.get("role") != "student":
        return redirect(url_for("index"))
    return render_template("student_dashboard.html", name=session.get("name"))


# --- AUTH APIs ---
@app.post("/api/auth/send-otp")
def send_register_otp():
    data = request.get_json(force=True)
    email = (data.get("email") or "").strip().lower()
    if not email:
        return jsonify({"error": "Email required"}), 400
    if users_col.find_one({"email": email}):
        return jsonify({"error": "Email already registered"}), 409

    otp = f"{random.randint(100000, 999999)}"
    email_otps_col.update_one(
        {"email": email},
        {"$set": {
            "email": email,
            "otp_hash": generate_password_hash(otp),
            "expires_at": now_utc() + timedelta(minutes=10),
        }},
        upsert=True,
    )
    sent = send_otp_email(email, otp)
    return jsonify({
        "message": "OTP sent to email" if sent else "OTP generated (check VS Code terminal in dev mode)",
        "dev_mode": not sent,
    })
@app.post("/api/auth/forgot-password/send-otp")
def forgot_password_send_otp():
    data = request.get_json(force=True)
    email = (data.get("email") or "").strip().lower()
    if not email:
        return jsonify({"error": "Email required"}), 400

    user = users_col.find_one({"email": email})
    if not user:
        return jsonify({"error": "No account found with this email"}), 404

    otp = f"{random.randint(100000, 999999)}"
    email_otps_col.update_one(
        {"email": email, "purpose": "reset"},
        {"$set": {
            "email": email,
            "purpose": "reset",
            "otp_hash": generate_password_hash(otp),
            "expires_at": now_utc() + timedelta(minutes=10),
        }},
        upsert=True,
    )
    sent = send_otp_email(email, otp)
    return jsonify({
        "message": "Reset OTP sent to email" if sent else "Reset OTP generated (check VS Code terminal in dev mode)",
        "dev_mode": not sent,
    })


@app.post("/api/auth/forgot-password/reset")
def forgot_password_reset():
    data = request.get_json(force=True)
    email = (data.get("email") or "").strip().lower()
    otp = (data.get("otp") or "").strip()
    new_password = data.get("new_password") or ""

    if not email or not otp or len(new_password) < 6:
        return jsonify({"error": "Email, OTP, and new password (min 6 chars) are required"}), 400

    otp_doc = email_otps_col.find_one({"email": email, "purpose": "reset"})
    if not otp_doc:
        return jsonify({"error": "Please request a reset OTP first"}), 400

    exp = otp_doc["expires_at"]
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if now_utc() > exp or not check_password_hash(otp_doc["otp_hash"], otp):
        return jsonify({"error": "Invalid or expired OTP"}), 400

    result = users_col.update_one(
        {"email": email},
        {"$set": {"password_hash": generate_password_hash(new_password), "updated_at": now_utc()}},
    )
    if result.matched_count == 0:
        return jsonify({"error": "User not found"}), 404

    email_otps_col.delete_one({"_id": otp_doc["_id"]})
    log_terminal(f"PASSWORD RESET -> {email}")
    return jsonify({"message": "Password updated successfully. Please sign in."})


@app.post("/api/auth/register")
def register():
    data = request.get_json(force=True)
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    name = (data.get("name") or "").strip()
    otp = (data.get("otp") or "").strip()
    role = data.get("role", "student")
    roll_no = "" if role == "admin" else (data.get("roll_no") or "").strip()

    if not email or not password or not name:
        return jsonify({"error": "Name, email, and password required"}), 400
    if role not in ("admin", "student"):
        return jsonify({"error": "Invalid role"}), 400
    if role == "student" and not roll_no:
        return jsonify({"error": "Roll No is required for students"}), 400

    otp_doc = email_otps_col.find_one({"email": email})
    if not otp_doc:
        return jsonify({"error": "Please request an OTP first"}), 400
    exp = otp_doc["expires_at"]
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if now_utc() > exp or not check_password_hash(otp_doc["otp_hash"], otp):
        return jsonify({"error": "Invalid or expired OTP"}), 400

    doc = {
        "roll_no": roll_no,
        "name": name,
        "email": email,
        "password_hash": generate_password_hash(password),
        "role": role,
        "is_verified": True,
        "created_at": now_utc()
    }
    try:
        res = users_col.insert_one(doc)
        email_otps_col.delete_one({"email": email})
        if role == "admin":
            admins_col.insert_one({
                "user_id": str(res.inserted_id),
                "email": email,
                "name": name,
                "department": (data.get("department") or "General").strip(),
                "created_at": now_utc()
            })
        log_terminal(f"REGISTER -> {role.upper()} | {name} ({email})")
        return jsonify({"id": str(res.inserted_id), "role": role}), 201
    except DuplicateKeyError:
        return jsonify({"error": "Email already registered"}), 409


@app.post("/api/auth/login")
def login():
    data = request.get_json(force=True)
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    user = users_col.find_one({"email": email})
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid email or password"}), 401

    session["user_id"] = str(user["_id"])
    session["role"] = user["role"]
    session["name"] = user["name"]
    log_terminal(f"LOGIN -> {user['role'].upper()} | {user['name']}")
    return jsonify({"role": user["role"], "name": user["name"]})


@app.post("/api/auth/logout")
def logout():
    session.clear()
    return jsonify({"message": "Logged out"})


# --- ADMIN: SESSIONS CRUD ---
@app.post("/api/admin/sessions")
def create_session():
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403

    data = request.get_json(force=True)
    subject = (data.get("subject") or "").strip()
    ttl_min = max(1, min(120, int(data.get("ttl_minutes", 5))))
    if not subject:
        return jsonify({"error": "Subject is required"}), 400

    otp = f"{random.randint(100000, 999999)}"
    doc = {
        "subject": subject,
        "admin_id": session["user_id"],
        "otp_code": otp,
        "created_at": now_utc(),
        "expires_at": now_utc() + timedelta(minutes=ttl_min),
        "is_active": True
    }
    res = sessions_col.insert_one(doc)
    sid = str(res.inserted_id)
    log_terminal(f"SESSION CREATED -> {subject} | ID={sid} | OTP={otp}")
    return jsonify({"session_id": sid, "subject": subject, "otp_code": otp, "expires_in_min": ttl_min}), 201


@app.get("/api/admin/sessions")
def list_sessions():
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403

    rows = []
    for s in sessions_col.find().sort("created_at", -1).limit(30):
        sid = str(s["_id"])
        present_cnt = attendance_col.count_documents({"session_id": sid, "status": "present"})
        rows.append({
            "session_id": sid,
            "subject": s["subject"],
            "otp_code": s["otp_code"],
            "is_active": s.get("is_active", True),
            "present_count": present_cnt
        })
    return jsonify({"sessions": rows})


@app.put("/api/admin/sessions/<session_id>")
def update_session(session_id):
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    oid = parse_oid(session_id)
    if not oid:
        return jsonify({"error": "Invalid session ID"}), 400

    data = request.get_json(force=True)
    update_fields = {}
    if "subject" in data and (data["subject"] or "").strip():
        update_fields["subject"] = data["subject"].strip()
    if "is_active" in data:
        update_fields["is_active"] = bool(data["is_active"])
    if data.get("rotate_otp"):
        update_fields["otp_code"] = f"{random.randint(100000, 999999)}"
        update_fields["expires_at"] = now_utc() + timedelta(minutes=int(data.get("ttl_minutes", 5)))

    if not update_fields:
        return jsonify({"error": "Nothing to update"}), 400
    sessions_col.update_one({"_id": oid}, {"$set": update_fields})
    log_terminal(f"SESSION UPDATED -> ID={session_id} | {update_fields}")
    return jsonify({"message": "Session updated"})


@app.delete("/api/admin/sessions/<session_id>")
def delete_session(session_id):
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    oid = parse_oid(session_id)
    if not oid:
        return jsonify({"error": "Invalid session ID"}), 400

    sessions_col.delete_one({"_id": oid})
    attendance_col.delete_many({"session_id": session_id})
    log_terminal(f"SESSION DELETED -> ID={session_id}")
    return jsonify({"message": "Session and its attendance deleted"})


# --- ADMIN: STUDENTS CRUD ---
@app.get("/api/admin/students")
def list_students():
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    students = []
    for u in users_col.find({"role": "student"}).sort("roll_no", 1):
        students.append({
            "id": str(u["_id"]),
            "roll_no": u.get("roll_no", ""),
            "name": u["name"],
            "email": u["email"]
        })
    return jsonify({"students": students})


@app.put("/api/admin/students/<student_id>")
def update_student(student_id):
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    oid = parse_oid(student_id)
    if not oid:
        return jsonify({"error": "Invalid student ID"}), 400
    data = request.get_json(force=True)
    fields = {}
    if (data.get("name") or "").strip():
        fields["name"] = data["name"].strip()
    if (data.get("roll_no") or "").strip():
        fields["roll_no"] = data["roll_no"].strip()
    if not fields:
        return jsonify({"error": "No valid fields"}), 400
    users_col.update_one({"_id": oid, "role": "student"}, {"$set": fields})
    return jsonify({"message": "Student updated"})


@app.delete("/api/admin/students/<student_id>")
def delete_student(student_id):
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    oid = parse_oid(student_id)
    if not oid:
        return jsonify({"error": "Invalid student ID"}), 400
    users_col.delete_one({"_id": oid, "role": "student"})
    attendance_col.delete_many({"student_id": student_id})
    log_terminal(f"STUDENT DELETED -> ID={student_id}")
    return jsonify({"message": "Student deleted"})


# --- ADMIN: ATTENDANCE CRUD & REPORT ---
@app.get("/api/admin/report/<session_id>")
def session_report(session_id):
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403

    records = []
    for r in attendance_col.find({"session_id": session_id}).sort("marked_at", -1):
        student = users_col.find_one({"_id": ObjectId(r["student_id"])}) if parse_oid(r["student_id"]) else None
        records.append({
            "id": str(r["_id"]),
            "student_id": r["student_id"],
            "student_name": student["name"] if student else "Unknown",
            "roll_no": student.get("roll_no", "") if student else "",
            "status": r.get("status", "present"),
            "marked_at": r["marked_at"].strftime("%H:%M:%S") if r.get("marked_at") else ""
        })
    return jsonify({"total_present": sum(1 for x in records if x["status"] == "present"), "records": records})


@app.post("/api/admin/attendance")
def admin_add_attendance():
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(force=True)
    session_id = (data.get("session_id") or "").strip()
    student_id = (data.get("student_id") or "").strip()
    status = data.get("status", "present")
    if status not in ("present", "absent"):
        return jsonify({"error": "Invalid status"}), 400
    try:
        res = attendance_col.insert_one({
            "session_id": session_id,
            "student_id": student_id,
            "status": status,
            "marked_at": now_utc(),
            "marked_by": "admin"
        })
        log_terminal(f"ADMIN ADD ATTENDANCE -> Session={session_id} | Student={student_id} | {status}")
        return jsonify({"id": str(res.inserted_id)}), 201
    except DuplicateKeyError:
        return jsonify({"error": "Record already exists; use edit"}), 409


@app.put("/api/admin/attendance/<record_id>")
def admin_update_attendance(record_id):
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    oid = parse_oid(record_id)
    if not oid:
        return jsonify({"error": "Invalid record ID"}), 400
    data = request.get_json(force=True)
    status = data.get("status")
    if status not in ("present", "absent"):
        return jsonify({"error": "Status must be present or absent"}), 400
    attendance_col.update_one({"_id": oid}, {"$set": {"status": status, "updated_at": now_utc()}})
    log_terminal(f"ADMIN EDIT ATTENDANCE -> Record={record_id} | status={status}")
    return jsonify({"message": "Attendance updated"})


@app.delete("/api/admin/attendance/<record_id>")
def admin_delete_attendance(record_id):
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    oid = parse_oid(record_id)
    if not oid:
        return jsonify({"error": "Invalid record ID"}), 400
    attendance_col.delete_one({"_id": oid})
    log_terminal(f"ADMIN DELETE ATTENDANCE -> Record={record_id}")
    return jsonify({"message": "Attendance deleted"})


# --- STUDENT APIs ---
@app.post("/api/student/mark")
def mark_attendance():
    if session.get("role") != "student":
        return jsonify({"error": "Student access required"}), 403

    data = request.get_json(force=True)
    sid_raw = (data.get("session_id") or "").strip()
    otp = (data.get("otp") or "").strip()
    oid = parse_oid(sid_raw)
    if not oid:
        return jsonify({"error": "Invalid Session ID"}), 400

    sess = sessions_col.find_one({"_id": oid, "is_active": True})
    if not sess:
        return jsonify({"error": "Session not found or inactive"}), 404

    expires_at = sess["expires_at"]
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if now_utc() > expires_at:
        return jsonify({"error": "OTP / Attendance window expired"}), 400
    if otp != sess["otp_code"]:
        return jsonify({"error": "Wrong OTP"}), 400

    doc = {
        "session_id": str(sess["_id"]),
        "student_id": session["user_id"],
        "status": "present",
        "marked_at": now_utc(),
        "ip": request.remote_addr or ""
    }
    try:
        attendance_col.insert_one(doc)
    except DuplicateKeyError:
        return jsonify({"error": "Attendance already marked for this session"}), 409

    log_terminal(f"MARKED -> Student={session['name']} ({session['user_id']}) | Subject={sess['subject']} | Session={sid_raw}")
    return jsonify({"message": f"Attendance marked for {sess['subject']}!"}), 201


@app.get("/api/student/summary")
def student_summary():
    if session.get("role") != "student":
        return jsonify({"error": "Student access required"}), 403

    sid = session["user_id"]
    sessions_map = {str(s["_id"]): s["subject"] for s in sessions_col.find()}
    total_sessions = len(sessions_map)
    logs = list(attendance_col.find({"student_id": sid}).sort("marked_at", -1))
    present_count = sum(1 for r in logs if r.get("status") == "present")
    pct = round((present_count / total_sessions) * 100, 2) if total_sessions else 0.0

    history = [{
        "id": str(r["_id"]),
        "subject": sessions_map.get(r["session_id"], "Session"),
        "session_id": r["session_id"],
        "status": r.get("status", "present"),
        "marked_at": r["marked_at"].strftime("%d %b %H:%M") if r.get("marked_at") else ""
    } for r in logs]

    return jsonify({
        "attended": present_count,
        "total_sessions": total_sessions,
        "percentage": pct,
        "history": history
    })


if __name__ == "__main__":
    log_terminal("Server starting on http://127.0.0.1:5000")
    app.run(debug=True, port=5000)