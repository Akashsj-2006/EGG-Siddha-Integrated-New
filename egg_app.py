from flask import Flask, render_template, request, jsonify, send_from_directory
import sqlite3
import os
import csv
import uuid
from datetime import datetime

from werkzeug.utils import secure_filename

from feature_extract import analyze_signal, create_plots


# ============================================================
# PATH CONFIGURATION
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DATABASE = os.path.join(BASE_DIR, "database.db")

UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
RAW_FOLDER = os.path.join(BASE_DIR, "Recordsraw")
FEATURE_FOLDER = os.path.join(BASE_DIR, "Features")
PLOT_FOLDER = os.path.join(BASE_DIR, "Plots")
REPORT_FOLDER = os.path.join(BASE_DIR, "Reports")


for folder in [
    UPLOAD_FOLDER,
    RAW_FOLDER,
    FEATURE_FOLDER,
    PLOT_FOLDER,
    REPORT_FOLDER
]:
    os.makedirs(folder, exist_ok=True)


# ============================================================
# FLASK APP
# ============================================================

app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024


# ============================================================
# DATABASE
# ============================================================

def create_database():

    conn = sqlite3.connect(DATABASE)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            gender TEXT,
            age INTEGER,
            food TEXT,
            raw_file TEXT,
            processed_file TEXT,
            plot_file TEXT
        )
    """)

    conn.commit()
    conn.close()


create_database()


# ============================================================
# HOME
# ============================================================

@app.route("/")
def home():

    return render_template("home.html")


# ============================================================
# LOGIN
# ============================================================

@app.route("/login")
def login():

    return render_template("login.html")


# ============================================================
# FEATURE EXTRACTION PAGE
# ============================================================

@app.route("/extract")
def extract():

    return render_template("extract.html")


# ============================================================
# PATIENT DETAILS
# ============================================================

@app.route("/gender", methods=["POST"])
def gender():

    return render_template(
        "gender.html",
        name=request.form["name"]
    )


@app.route("/age", methods=["POST"])
def age():

    return render_template(
        "age.html",
        name=request.form["name"],
        gender=request.form["gender"]
    )


@app.route("/food", methods=["POST"])
def food():

    return render_template(
        "food.html",
        name=request.form["name"],
        gender=request.form["gender"],
        age=request.form["age"]
    )


# ============================================================
# START RECORDING
# ============================================================

@app.route("/start", methods=["POST"])
def start():

    name = request.form["name"]
    gender_value = request.form["gender"]
    age_value = request.form["age"]
    food_value = request.form["food"]

    conn = sqlite3.connect(DATABASE)

    cursor = conn.cursor()

    cursor.execute(
        """
        INSERT INTO patients
        (name, gender, age, food)
        VALUES (?, ?, ?, ?)
        """,
        (
            name,
            gender_value,
            age_value,
            food_value
        )
    )

    patient_id = cursor.lastrowid

    conn.commit()
    conn.close()

    return render_template(
        "start.html",
        name=name,
        gender=gender_value,
        age=age_value,
        food=food_value,
        patient_id=patient_id
    )


# ============================================================
# RECORDING PAGE
# ============================================================

@app.route("/record", methods=["POST"])
def record():

    patient_id = request.form.get("patient_id")

    return render_template(
        "recording.html",
        patient_id=patient_id
    )


# ============================================================
# SAVE RECORDING
# ============================================================

@app.route("/save_recording", methods=["POST"])
def save_recording():

    payload = request.get_json(silent=True) or {}

    samples = payload.get("samples", [])

    patient_id = payload.get("patient_id")


    # --------------------------------------------------------
    # CHECK SAMPLES
    # --------------------------------------------------------

    if not samples:

        return jsonify({
            "ok": False,
            "error": "No EGG samples received."
        }), 400


    # --------------------------------------------------------
    # CREATE RAW CSV
    # --------------------------------------------------------

    filename = (
        f"EGG_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
        f"{uuid.uuid4().hex[:6]}.csv"
    )

    raw_path = os.path.join(
        RAW_FOLDER,
        filename
    )


    with open(
        raw_path,
        "w",
        newline=""
    ) as f:

        writer = csv.writer(f)

        writer.writerow([
            "Time_s",
            "Voltage_mV"
        ])


        for sample in samples:

            writer.writerow([
                sample.get("time", 0),
                sample.get("voltage", 0)
            ])


    # --------------------------------------------------------
    # PROCESS SIGNAL
    # --------------------------------------------------------

    try:

        result = analyze_signal(
            raw_path,
            RAW_FOLDER,
            already_processed=False
        )

        plot_paths = create_plots(
            result,
            PLOT_FOLDER,
            filename
        )

    except Exception as exc:

        return jsonify({
            "ok": False,
            "error": f"Signal processing failed: {exc}"
        }), 500


    processed_path = result["processed_path"]


    # --------------------------------------------------------
    # UPDATE DATABASE
    # --------------------------------------------------------

    conn = sqlite3.connect(DATABASE)

    cursor = conn.cursor()


    if patient_id:

        cursor.execute(
            """
            UPDATE patients
            SET raw_file=?,
                processed_file=?,
                plot_file=?
            WHERE id=?
            """,
            (
                raw_path,
                processed_path,
                plot_paths["signal"],
                patient_id
            )
        )


    conn.commit()
    conn.close()


    # --------------------------------------------------------
    # RETURN RESPONSE
    # --------------------------------------------------------

    return jsonify({

        "ok": True,

        "raw_file":
            os.path.basename(raw_path),

        "processed_file":
            os.path.basename(processed_path),

        "plot_file":
            os.path.basename(plot_paths["signal"]),

        "fft_plot":
            os.path.basename(plot_paths["fft"]),

        "psd_plot":
            os.path.basename(plot_paths["psd"]),

        "histogram":
            os.path.basename(plot_paths["histogram"]),

        "samples":
            len(samples),

        "features":
            result["features"]
    })


# ============================================================
# RESULTS PAGE
# ============================================================

@app.route("/results")
def results():

    raw_file = request.args.get(
        "raw_file",
        ""
    )

    processed_file = request.args.get(
        "processed_file",
        ""
    )

    plot_file = request.args.get(
        "plot_file",
        ""
    )

    patient_id = request.args.get(
        "patient_id"
    )


    patient = None


    if patient_id:

        conn = sqlite3.connect(
            DATABASE
        )

        conn.row_factory = sqlite3.Row


        patient = conn.execute(
            """
            SELECT *
            FROM patients
            WHERE id=?
            """,
            (patient_id,)
        ).fetchone()


        conn.close()


    return render_template(
        "results.html",
        patient=patient,
        raw_file=raw_file,
        processed_file=processed_file,
        plot_file=plot_file
    )


# ============================================================
# SERVE GENERATED FILES
# ============================================================

@app.route("/file/<folder>/<path:filename>")
def serve_file(folder, filename):

    folders = {

        "raw":
            RAW_FOLDER,

        "processed":
            RAW_FOLDER,

        "plots":
            PLOT_FOLDER,

        "features":
            FEATURE_FOLDER
    }


    directory = folders.get(folder)


    if directory is None:

        return "Invalid file type", 404


    return send_from_directory(
        directory,
        filename,
        as_attachment=False
    )


# ============================================================
# FEATURE EXTRACTION
# ============================================================

@app.route("/run_feature", methods=["POST"])
def run_feature():

    # --------------------------------------------------------
    # CHECK FILE
    # --------------------------------------------------------

    if "csvfile" not in request.files:

        return (
            "No file selected.",
            400
        )


    file = request.files["csvfile"]


    if not file.filename:

        return (
            "No file selected.",
            400
        )


    # --------------------------------------------------------
    # SECURE FILE NAME
    # --------------------------------------------------------

    filename = secure_filename(
        file.filename
    )


    # Prevent overwriting files with same name
    unique_filename = (
        f"{uuid.uuid4().hex[:8]}_{filename}"
    )


    path = os.path.join(
        UPLOAD_FOLDER,
        unique_filename
    )


    file.save(path)


    # --------------------------------------------------------
    # FEATURE EXTRACTION
    # --------------------------------------------------------

    try:

        result = analyze_signal(
            path,
            FEATURE_FOLDER,
            already_processed=True
        )


        plot_paths = create_plots(
            result,
            FEATURE_FOLDER,
            unique_filename
        )


    except Exception as exc:

        return (
            f"Feature extraction failed: {exc}",
            500
        )


    # --------------------------------------------------------
    # GENERATED FILES
    # --------------------------------------------------------

    feature_csv = result[
        "feature_csv"
    ]


    files = [

        os.path.basename(
            feature_csv
        ),

        os.path.basename(
            plot_paths["signal"]
        ),

        os.path.basename(
            plot_paths["fft"]
        ),

        os.path.basename(
            plot_paths["psd"]
        ),

        os.path.basename(
            plot_paths["histogram"]
        )
    ]


    # --------------------------------------------------------
    # DISPLAY RESULTS
    # --------------------------------------------------------

    return render_template(
        "feature_result.html",

        files=files,

        features=result[
            "features"
        ]
    )


# ============================================================
# FEATURE FILES
# ============================================================

@app.route("/Features/<path:filename>")
def feature_files(filename):

    return send_from_directory(
        FEATURE_FOLDER,
        filename
    )


# ============================================================
# ERROR HANDLERS
# ============================================================

@app.errorhandler(404)
def not_found(error):

    return (
        "404 - Page Not Found",
        404
    )


@app.errorhandler(500)
def server_error(error):

    return (
        "500 - Internal Server Error",
        500
    )


# ============================================================
# RUN APPLICATION
# ============================================================

if __name__ == "__main__":

    port = int(
        os.environ.get(
            "PORT",
            5000
        )
    )

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )