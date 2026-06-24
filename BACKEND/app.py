from flask import Flask, request, jsonify
from flask_cors import CORS
import pandas as pd
import sqlite3
import os
from datetime import datetime, timedelta

app = Flask(__name__)
CORS(app)

DB_PATH = os.path.join(os.path.dirname(__file__), "database.db")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn, conn.cursor()

def init_db():
    conn, cur = get_db()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee TEXT NOT NULL,
            department TEXT NOT NULL,
            task TEXT NOT NULL,
            start_date TEXT,
            end_date TEXT,
            deadline TEXT,
            progress REAL DEFAULT 0,
            UNIQUE(employee, task)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            username TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            department TEXT DEFAULT ''
        )
    """)
    cur.execute("SELECT COUNT(*) AS c FROM users")
    if cur.fetchone()["c"] == 0:
        cur.execute("""
            INSERT INTO users (name, username, password, role, department)
            VALUES (?, ?, ?, ?, ?)
        """, ("Owner", "owner", "owner123", "owner", "Admin"))
    conn.commit()
    conn.close()

def parse_date(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (int, float)):
        try:
            epoch = datetime(1899, 12, 30)
            return (epoch + timedelta(days=int(value))).strftime("%Y-%m-%d")
        except Exception:
            return None
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.strftime("%Y-%m-%d")
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d %b %Y"):
        try:
            return datetime.strptime(str(value).strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return str(value)

def add_delay_fields(records):
    out = []
    for r in records:
        rec = dict(r)
        delay_days = None
        delay_label = "On Time"
        try:
            end = datetime.strptime(rec["end_date"], "%Y-%m-%d").date()
            dead = datetime.strptime(rec["deadline"], "%Y-%m-%d").date()
            diff = (end - dead).days
            if diff > 0:
                delay_days = diff
                delay_label = f"{diff} day{'s' if diff != 1 else ''} late"
        except Exception:
            pass
        rec["delay_days"] = delay_days
        rec["delay_label"] = delay_label
        out.append(rec)
    return out

@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(force=True)
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", "")).strip()
    conn, cur = get_db()
    user = cur.execute(
        "SELECT id, name, username, role, department FROM users WHERE username=? AND password=?",
        (username, password)
    ).fetchone()
    conn.close()
    if not user:
        return jsonify({"error": "Invalid username or password"}), 401
    return jsonify(dict(user)), 200

@app.route("/upload", methods=["POST"])
def upload():
    if "file" not in request.files:
        return jsonify({"error": "No file part in the request"}), 400
    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400
    if not file.filename.lower().endswith((".xlsx", ".xls")):
        return jsonify({"error": "Only Excel files (.xlsx, .xls) are accepted"}), 400

    try:
        df = pd.read_excel(file, engine="openpyxl")
    except Exception as exc:
        return jsonify({"error": f"Could not read Excel file: {exc}"}), 422

    df.columns = df.columns.str.strip().str.lower().str.replace(r"[\s\-]+", "_", regex=True)
    required = {"employee", "department", "task", "start_date", "end_date", "deadline", "progress"}
    missing = required - set(df.columns)
    if missing:
        return jsonify({"error": f"Missing columns: {', '.join(sorted(missing))}"}), 422

    conn, cur = get_db()
    inserted = updated = 0

    for _, row in df.iterrows():
        employee = str(row.get("employee", "")).strip()
        department = str(row.get("department", "")).strip()
        task = str(row.get("task", "")).strip()
        if not employee or not task:
            continue

        start_date = parse_date(row.get("start_date"))
        end_date = parse_date(row.get("end_date"))
        deadline = parse_date(row.get("deadline"))

        try:
            progress = float(row.get("progress", 0))
        except (ValueError, TypeError):
            progress = 0.0

        existing = cur.execute(
            "SELECT id FROM tasks WHERE employee=? AND task=?",
            (employee, task)
        ).fetchone()

        if existing:
            cur.execute("""
                UPDATE tasks
                   SET department=?, start_date=?, end_date=?, deadline=?, progress=?
                 WHERE employee=? AND task=?
            """, (department, start_date, end_date, deadline, progress, employee, task))
            updated += 1
        else:
            cur.execute("""
                INSERT INTO tasks (employee, department, task, start_date, end_date, deadline, progress)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (employee, department, task, start_date, end_date, deadline, progress))
            inserted += 1

    conn.commit()
    conn.close()
    return jsonify({"message": "Upload successful", "inserted": inserted, "updated": updated}), 200

@app.route("/data", methods=["GET"])
def get_data():
    dept_filter = request.args.get("department", "").strip()
    username = request.args.get("username", "").strip()
    role = request.args.get("role", "").strip().lower()

    conn, cur = get_db()

    if role == "employee" and username:
        rows = cur.execute(
            "SELECT * FROM tasks WHERE employee=? ORDER BY employee, start_date",
            (username,)
        ).fetchall()
    elif dept_filter:
        rows = cur.execute(
            "SELECT * FROM tasks WHERE department=? ORDER BY employee, start_date",
            (dept_filter,)
        ).fetchall()
    else:
        rows = cur.execute("SELECT * FROM tasks ORDER BY employee, start_date").fetchall()

    conn.close()
    return jsonify(add_delay_fields(rows)), 200

@app.route("/clear", methods=["DELETE"])
def clear_data():
    role = request.args.get("role", "").strip().lower()
    if role != "owner":
        return jsonify({"error": "Only owner can clear data"}), 403

    conn, cur = get_db()
    cur.execute("DELETE FROM tasks")
    conn.commit()
    conn.close()
    return jsonify({"message": "All data cleared"}), 200

@app.route("/users", methods=["GET"])
def list_users():
    conn, cur = get_db()
    users = cur.execute("SELECT id, name, username, role, department FROM users ORDER BY id").fetchall()
    conn.close()
    return jsonify([dict(u) for u in users]), 200

@app.route("/users", methods=["POST"])
def create_user():
    data = request.get_json(force=True)
    name = str(data.get("name", "")).strip()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", "")).strip()
    role = str(data.get("role", "")).strip()
    department = str(data.get("department", "")).strip()

    if not name or not username or not password or not role:
        return jsonify({"error": "Missing required fields"}), 400

    conn, cur = get_db()
    try:
        cur.execute("""
            INSERT INTO users (name, username, password, role, department)
            VALUES (?, ?, ?, ?, ?)
        """, (name, username, password, role, department))
        conn.commit()
        user_id = cur.lastrowid
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": "Username already exists"}), 409
    conn.close()
    return jsonify({"message": "User created", "id": user_id}), 201

@app.route("/users/<int:user_id>", methods=["DELETE"])
def delete_user(user_id):
    conn, cur = get_db()
    cur.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "User deleted"}), 200

if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)