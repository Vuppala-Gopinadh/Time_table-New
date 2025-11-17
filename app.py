#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Flask Web Application for Automatic Timetable Generator
COMPLETE CODE - Version 5.0
"""
from flask import Flask, render_template, request, redirect, url_for, send_from_directory, jsonify
import random
import os
import subprocess
import traceback
import shutil
from datetime import datetime
import pandas as pd
import io
import logging

# Import timetable generator functions
from timetable_generator import (
    assign_subjects_for_faculty,
    global_subject_placement,
    export_all,
    empty_table_for_shift,
    FREE_DAY_SETTINGS,
    normalize_token,
    ensure_div_table,
    apply_free_day_markings
)

# Configure Flask app
app = Flask(__name__, static_folder='static')

# Configuration
app.config["RESULT_FOLDER_BASE"] = os.path.join(os.getcwd(), "results")
os.makedirs(app.config["RESULT_FOLDER_BASE"], exist_ok=True)

# Global variables
last_result_folder = None
ftables = {}
dtables = {}

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ==================== UTILITY FUNCTIONS ====================

def clear_results_folder():
    """Clear all files in the results folder"""
    base_folder = app.config["RESULT_FOLDER_BASE"]

    if os.path.exists(base_folder):
        for filename in os.listdir(base_folder):
            file_path = os.path.join(base_folder, filename)
            try:
                if os.path.isfile(file_path) or os.path.islink(file_path):
                    os.unlink(file_path)
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)
            except Exception as e:
                logger.error(f"Failed to delete {file_path}. Reason: {e}")

    os.makedirs(base_folder, exist_ok=True)
    logger.info("Results folder cleared")


def validate_faculty_data(faculties):
    """Validate faculty data before processing"""
    if not faculties or len(faculties) == 0:
        return False, "No faculty data provided"

    for idx, f in enumerate(faculties):
        if not f.get("Name"):
            return False, f"Faculty #{idx + 1}: Missing short name"

        if not f.get("Full_Name"):
            f["Full_Name"] = f["Name"]

        if not f.get("Designation"):
            f["Designation"] = "Professor"

        if not f.get("Shift") or f["Shift"] not in ["8-3", "10-5"]:
            return False, f"Faculty {f['Name']}: Invalid or missing shift"

        if not f.get("Weekly_Hours"):
            f["Weekly_Hours"] = 18

        subjects = f.get("Subjects", [])
        if not subjects or len(subjects) == 0:
            return False, f"Faculty {f['Name']}: No subjects assigned"

        for sidx, s in enumerate(subjects):
            if not s.get("Type") or s["Type"] not in ["Theory", "Lab"]:
                return False, f"Faculty {f['Name']}, Subject #{sidx + 1}: Invalid type"

            if not s.get("Semester"):
                return False, f"Faculty {f['Name']}, Subject #{sidx + 1}: Missing semester"

            if not s.get("Division"):
                return False, f"Faculty {f['Name']}, Subject #{sidx + 1}: Missing division"

            if not s.get("Div_Shift") or s["Div_Shift"] not in ["8-3", "10-5"]:
                return False, f"Faculty {f['Name']}, Subject #{sidx + 1}: Invalid division shift"

            if not s.get("Subject"):
                return False, f"Faculty {f['Name']}, Subject #{sidx + 1}: Missing subject name"

            holidays = s.get("Holidays", [])
            num_holidays = s.get("Num_Holidays", 0)

            if len(holidays) > num_holidays:
                return False, f"Faculty {f['Name']}, Subject '{s['Subject']}': Too many holidays selected"

            if s["Type"] == "Theory":
                if not s.get("Theory_Classes") or s["Theory_Classes"] < 1:
                    return False, f"Faculty {f['Name']}, Subject '{s['Subject']}': Theory classes must be >= 1"

            elif s["Type"] == "Lab":
                if not s.get("Num_Labs") or s["Num_Labs"] < 1:
                    return False, f"Faculty {f['Name']}, Subject '{s['Subject']}': Number of labs must be >= 1"

                if not s.get("Batches") or len(s["Batches"]) == 0:
                    s["Batches"] = ["B1"]

    return True, None


def process_timetable_data(faculties, university, department, academic):
    """Main processing function for timetable generation"""
    global ftables, dtables, last_result_folder

    logger.info("=" * 80)
    logger.info("STARTING TIMETABLE GENERATION")
    logger.info("=" * 80)
    logger.info(f"University: {university}")
    logger.info(f"Department: {department}")
    logger.info(f"Academic: {academic}")
    logger.info(f"Number of faculties: {len(faculties)}")

    is_valid, error = validate_faculty_data(faculties)
    if not is_valid:
        raise ValueError(f"Validation failed: {error}")

    ftables, dtables = {}, {}
    random.seed(7)

    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    last_result_folder = os.path.join(app.config["RESULT_FOLDER_BASE"], f"output_{timestamp}")
    os.makedirs(last_result_folder, exist_ok=True)
    logger.info(f"Output folder: {last_result_folder}")

    FREE_DAY_SETTINGS.clear()

    for f in faculties:
        for subj in f.get("Subjects", []):
            sem = subj.get("Semester")
            div = subj.get("Division")
            holidays = subj.get("Holidays", [])

            if sem and div and holidays:
                key = (str(sem), normalize_token(div))
                if key not in FREE_DAY_SETTINGS:
                    FREE_DAY_SETTINGS[key] = holidays
                else:
                    existing = set(FREE_DAY_SETTINGS[key])
                    existing.update(holidays)
                    FREE_DAY_SETTINGS[key] = list(existing)

    logger.info(f"Holiday settings configured for {len(FREE_DAY_SETTINGS)} divisions")

    for f in faculties:
        fname = f.get("Name")
        if not fname:
            continue
        fshift = f.get("Shift", "8-3")
        if fname not in ftables:
            ftables[fname] = empty_table_for_shift(fshift)

    for f in faculties:
        for subj in f.get("Subjects", []):
            sem = subj.get("Semester")
            div = subj.get("Division")
            dshift = subj.get("Div_Shift", "8-3")
            ensure_div_table(dtables, sem, div, dshift)

    apply_free_day_markings(dtables, faculties)

    logger.info("\nInitializing faculty tables...")
    for f in faculties:
        assign_subjects_for_faculty(f, ftables, dtables)

    logger.info("\nStarting global subject placement...")
    tracker = global_subject_placement(ftables, dtables, faculties)

    prev_cwd = os.getcwd()
    try:
        os.chdir(last_result_folder)
        logger.info(f"\nExporting timetables to: {last_result_folder}")

        export_all(
            ftables,
            dtables,
            faculties,
            tracker,
            university=university,
            department=department,
            academic=academic
        )
    finally:
        os.chdir(prev_cwd)

    logger.info("\n" + "=" * 80)
    logger.info("TIMETABLE GENERATION COMPLETE")
    logger.info("=" * 80)


# ==================== EXCEL PARSING ====================

def parse_excel_data(df):
    """Parse Excel DataFrame into faculty data structure"""
    faculties = []
    current_faculty = None

    for _, row in df.iterrows():
        if pd.notna(row.get('Name')):
            if current_faculty:
                faculties.append(current_faculty)

            current_faculty = {
                "Name": str(row['Name']).strip(),
                "Full_Name": str(row.get('Full_Name', row['Name'])).strip(),
                "Designation": str(row.get('Designation', "Professor")).strip(),
                "Shift": str(row.get('Shift', "8-3")).strip(),
                "Weekly_Hours": int(row.get('Weekly_Hours', 18)),
                "Subjects": []
            }

        if current_faculty and pd.notna(row.get('Subject')):
            subj = {
                "Type": str(row.get('Type', 'Theory')).strip(),
                "Semester": str(row.get('Semester', '3')).strip(),
                "Division": str(row.get('Division', 'A')).strip(),
                "Div_Shift": str(row.get('Div_Shift', '8-3')).strip(),
                "Subject": str(row.get('Subject', '')).strip(),
                "Course_Code": str(row.get('Course_Code', "")).strip(),
                "Holidays": [],
                "Num_Holidays": int(row.get('Num_Holidays', 0))
            }

            holidays_str = str(row.get('Holidays', ''))
            if holidays_str and holidays_str != 'nan':
                subj['Holidays'] = [h.strip() for h in holidays_str.split(',') if h.strip()]

            if subj['Type'] == 'Theory':
                subj['Theory_Classes'] = int(row.get('Theory_Classes', 1))
            else:
                subj['Num_Labs'] = int(row.get('Num_Labs', 1))

                batches_str = str(row.get('Batches', 'B1'))
                if batches_str and batches_str != 'nan':
                    batches = [b.strip() for b in batches_str.split(',') if b.strip()]
                    subj['Batches'] = batches if batches else ['B1']
                else:
                    subj['Batches'] = ['B1']

                grouped_str = str(row.get('Batches_Grouped', 'False')).lower()
                subj['Batches_Grouped'] = grouped_str in ['true', '1', 'yes']

            current_faculty['Subjects'].append(subj)

    if current_faculty:
        faculties.append(current_faculty)

    logger.info(f"Parsed {len(faculties)} faculties from Excel")
    return faculties


# ==================== FLASK ROUTES ====================

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/builder", methods=["GET"])
def builder():
    return render_template("builder.html")


@app.route("/upload_excel", methods=["POST"])
def upload_excel():
    try:
        if 'file' not in request.files:
            return jsonify(ok=False, error="No file uploaded"), 400

        file = request.files['file']

        if file.filename == '':
            return jsonify(ok=False, error="No file selected"), 400

        if not (file.filename.endswith('.xlsx') or file.filename.endswith('.csv')):
            return jsonify(ok=False, error="Invalid file type. Please upload .xlsx or .csv"), 400

        stream = io.BytesIO(file.read())

        if file.filename.endswith('.xlsx'):
            df = pd.read_excel(stream)
        else:
            df = pd.read_csv(stream)

        faculties = parse_excel_data(df)

        if not faculties:
            return jsonify(ok=False, error="No valid faculty data found in file"), 400

        university = request.form.get("university", "")
        department = request.form.get("department", "")
        academic = request.form.get("academic", "")

        process_timetable_data(faculties, university, department, academic)

        return jsonify(
            ok=True,
            message="Timetable generated successfully - All subjects placed!",
            redirect=url_for("success")
        )

    except Exception as e:
        tb = traceback.format_exc()
        logger.error(f"ERROR in /upload_excel: {e}")
        logger.error(tb)

        return jsonify(
            ok=False,
            error=str(e),
            traceback=tb.splitlines()[-15:]
        ), 500


@app.route("/generate", methods=["POST"])
def generate():
    try:
        data = request.get_json(force=True)

        faculties = data.get("faculties", [])
        if not faculties:
            return jsonify(ok=False, error="No faculties provided"), 400

        university = data.get("university", "")
        department = data.get("department", "")
        academic = data.get("academic", "")

        process_timetable_data(faculties, university, department, academic)

        return jsonify(
            ok=True,
            message="Timetable generated successfully - All subjects placed!",
            redirect=url_for("success")
        )

    except Exception as e:
        tb = traceback.format_exc()
        logger.error(f"ERROR in /generate: {e}")
        logger.error(tb)

        return jsonify(
            ok=False,
            error=str(e),
            traceback=tb.splitlines()[-15:]
        ), 500


@app.route("/success")
def success():
    global last_result_folder

    files = []
    if last_result_folder and os.path.exists(last_result_folder):
        files = sorted(os.listdir(last_result_folder))
        files = [f for f in files if f.endswith('.xlsx')]

    return render_template("success.html", files=files)


@app.route("/download/<path:filename>")
def download_file(filename):
    global last_result_folder

    if last_result_folder and os.path.exists(last_result_folder):
        file_path = os.path.join(last_result_folder, filename)
        if os.path.exists(file_path):
            return send_from_directory(last_result_folder, filename, as_attachment=True)

    return "File not found", 404


@app.route("/health")
def health():
    return jsonify(status="ok", message="Timetable Generator is running")


# ==================== APPLICATION STARTUP ====================

if __name__ == "__main__":
    clear_results_folder()

    logger.info("=" * 80)
    logger.info("PERFECT SUBJECT PLACEMENT - FLASK APPLICATION")
    logger.info("=" * 80)
    logger.info("Starting web server...")

    proc = None
    try:
        proc = subprocess.Popen([
            "cloudflared", "tunnel", "--url", "http://localhost:5000", "--protocol", "http2"
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        logger.info("✓ Cloudflared tunnel started")
    except FileNotFoundError:
        logger.info("✗ Cloudflared not found - starting local server only")
    except Exception as e:
        logger.info(f"✗ Could not start cloudflared: {e}")

    try:
        logger.info("Server starting on http://localhost:5000")
        logger.info("=" * 80)
        app.run(host="0.0.0.0", port=5000, debug=True, threaded=True)
    finally:
        if proc:
            proc.terminate()
            logger.info("Cloudflared tunnel terminated")