import os
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
DB_NAME = os.getenv("DB_NAME", "smart_attendance_db")

SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "").strip()
if not SECRET_KEY or SECRET_KEY == "dev-secret-key":
    raise RuntimeError("Set a strong FLASK_SECRET_KEY in .env before starting the server.")

client = MongoClient(MONGO_URI)
db = client[DB_NAME]

users_col = db["users"]
admins_col = db["admins"]
sessions_col = db["sessions"]
attendance_col = db["attendance"]
email_otps_col = db["email_otps"]

users_col.create_index("email", unique=True)
admins_col.create_index("user_id", unique=True)
attendance_col.create_index([("session_id", 1), ("student_id", 1)], unique=True)
email_otps_col.create_index("expires_at", expireAfterSeconds=0)