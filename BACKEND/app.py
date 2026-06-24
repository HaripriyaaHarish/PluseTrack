"""
Employee Dashboard Backend - Flask API
Handles Excel uploads, data storage in SQLite, and CRUD operations.
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
import pandas as pd
import sqlite3
import os
from datetime import datetime, timedelta

app = Flask(__name__)
CORS(app)  # Allow cross-origin requests from frontend

# ── Database path ──────────────────────────────────────────────────────────────
DB_PATH = os.path.join(os.path.dirname(__file__), "database.db")


# ── Database helpers ───────────────────────────────────────────────────────────
def get_db():
    """Open a database connection and return (conn, cursor)."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row          # rows behave like dicts
    return conn, conn.cursor()


def init_db():
    """Create the tasks table if it doesn't exist yet."""
    conn, cur = get_db()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            employee   TEXT    NOT NULL,
            department TEXT    NOT NULL,
            task       TEXT    NOT NULL,
            start_date TEXT,
            end_date   TEXT,
            deadline   TEXT,
            progress   REAL    DEFAULT 0,
            UNIQUE(employee, task)          -- prevent exact duplicates
        )
    """)
    conn.commit()
    conn.close()


# ── Date conversion ────────────────────────────────────────────────────────────
def parse_date(value):
    """
    Accept Excel serial integers (e.g. 46193), datetime objects, or
    date strings and return a 'YYYY-MM-DD' string.
    Returns None when parsing fails.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None

    # Excel serial date → Python date
    if isinstance(value, (int, float)):
        try:
            epoch = datetime(1899, 12, 30)
            return (epoch + timedelta(days=int(value))).strftime("%Y-%m-%d")
        except Exception:
            return None

    # Already a datetime / Timestamp
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.strftime("%Y-%m-%d")

    # Plain string  – try common formats
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d %b %Y"):
        try:
            return datetime.strptime(str(value).strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    return str(value)  # fallback – keep raw string


# ── Routes ─────────────────────────────────────────────────────────────────────
@app.route("/upload", methods=["POST"])
def upload():
    """
    POST /upload
    Accept a multipart/form-data Excel file, parse it, and
    insert-or-update each row in the database.
    """
    if "file" not in request.files:
        return jsonify({"error": "No file part in the request"}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    # Accept .xlsx and .xls
    if not file.filename.lower().endswith((".xlsx", ".xls")):
        return jsonify({"error": "Only Excel files (.xlsx, .xls) are accepted"}), 400

    try:
        df = pd.read_excel(file, engine="openpyxl")
    except Exception as exc:
        return jsonify({"error": f"Could not read Excel file: {exc}"}), 422

    # Normalise column names to lowercase-with-underscores
    df.columns = (
        df.columns.str.strip()
                  .str.lower()
                  .str.replace(r"[\s\-]+", "_", regex=True)
    )

    required = {"employee", "department", "task",
                "start_date", "end_date", "deadline", "progress"}
    missing = required - set(df.columns)
    if missing:
        return jsonify({"error": f"Missing columns: {', '.join(missing)}"}), 422

    conn, cur = get_db()
    inserted = updated = 0

    for _, row in df.iterrows():
        employee   = str(row.get("employee", "")).strip()
        department = str(row.get("department", "")).strip()
        task       = str(row.get("task", "")).strip()

        if not employee or not task:
            continue  # skip blank rows

        start_date = parse_date(row.get("start_date"))
        end_date   = parse_date(row.get("end_date"))
        deadline   = parse_date(row.get("deadline"))

        try:
            progress = float(row.get("progress", 0))
        except (ValueError, TypeError):
            progress = 0.0

        # UPSERT: insert if new, update if (employee, task) already exists
        existing = cur.execute(
            "SELECT id FROM tasks WHERE employee=? AND task=?",
            (employee, task)
        ).fetchone()

        if existing:
            cur.execute("""
                UPDATE tasks
                   SET department=?, start_date=?, end_date=?,
                       deadline=?, progress=?
                 WHERE employee=? AND task=?
            """, (department, start_date, end_date, deadline, progress,
                  employee, task))
            updated += 1
        else:
            cur.execute("""
                INSERT INTO tasks
                    (employee, department, task, start_date, end_date, deadline, progress)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (employee, department, task, start_date, end_date, deadline, progress))
            inserted += 1

    conn.commit()
    conn.close()

    return jsonify({
        "message": "Upload successful",
        "inserted": inserted,
        "updated": updated
    }), 200


@app.route("/data", methods=["GET"])
def get_data():
    """
    GET /data
    Return all task records as JSON, with a computed 'delay' field.
    Optional query param: ?department=Finance
    """
    dept_filter = request.args.get("department", "").strip()

    conn, cur = get_db()
    if dept_filter:
        rows = cur.execute(
            "SELECT * FROM tasks WHERE department=? ORDER BY employee, start_date",
            (dept_filter,)
        ).fetchall()
    else:
        rows = cur.execute(
            "SELECT * FROM tasks ORDER BY employee, start_date"
        ).fetchall()
    conn.close()

    records = []
    today = datetime.today().date()

    for r in rows:
        rec = dict(r)

        # Calculate delay: End Date − Deadline (in days)
        delay_days = None
        delay_label = "On Time"
        try:
            end  = datetime.strptime(rec["end_date"],  "%Y-%m-%d").date()
            dead = datetime.strptime(rec["deadline"],  "%Y-%m-%d").date()
            diff = (end - dead).days
            if diff > 0:
                delay_days  = diff
                delay_label = f"{diff} day{'s' if diff != 1 else ''} late"
            else:
                delay_label = "On Time"
        except Exception:
            pass

        rec["delay_days"]  = delay_days
        rec["delay_label"] = delay_label
        records.append(rec)

    return jsonify(records), 200


@app.route("/clear", methods=["DELETE"])
def clear_data():
    """
    DELETE /clear
    Remove every row from the tasks table.
    """
    conn, cur = get_db()
    cur.execute("DELETE FROM tasks")
    conn.commit()
    conn.close()
    return jsonify({"message": "All data cleared"}), 200


# ── Entrypoint ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    print("✅  Database initialised. Starting server on http://localhost:5000")
    app.run(debug=True, port=5000)