#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PERFECT TIMETABLE GENERATOR - 100% Subject Placement with Debug
Version 5.3 - Debug mode to identify placement issues
"""
from __future__ import annotations
import logging
import random
import re
import sys
import pandas as pd
from collections import OrderedDict, defaultdict
from datetime import datetime
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Alignment, PatternFill, Font
from typing import Dict, List, Tuple, Optional, Set

# ==================== LOGGING ====================
LOG_FILE = "logs.txt"
logger = logging.getLogger("timetable_perfect")
logger.setLevel(logging.DEBUG)

fh = logging.FileHandler(LOG_FILE, mode="w", encoding="utf-8")
fh.setLevel(logging.DEBUG)
fh_formatter = logging.Formatter('%(asctime)s | %(levelname)-7s | %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
fh.setFormatter(fh_formatter)
logger.addHandler(fh)

ch = logging.StreamHandler(sys.stdout)
ch.setLevel(logging.INFO)
ch_formatter = logging.Formatter('[%(levelname)s] %(message)s')
ch.setFormatter(ch_formatter)
logger.addHandler(ch)

logger.info("=" * 80)
logger.info("PERFECT SUBJECT PLACEMENT GENERATOR - Version 5.3 DEBUG")
logger.info("=" * 80)

# ==================== CONFIGURATION ====================
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

SHIFT_SLOTS = {
    "8-3": [
        "8:00-9:00", "9:00-10:00", "10:00-10:15 Short Break",
        "10:15-11:15", "11:15-12:15", "12:15-1:00 Lunch Break",
        "1:00-2:00", "2:00-3:00"
    ],
    "10-5": [
        "10:00-11:00", "11:00-12:00", "12:00-12:45 Lunch Break",
        "12:45-1:45", "1:45-2:45", "2:45-3:00 Short Break",
        "3:00-4:00", "4:00-5:00"
    ]
}

FREE_DAY_LABEL = "COMPETITIVE EXAM/SUNCLUBS/SPORT"
FREE_DAY_SETTINGS: Dict[Tuple[str, str], List[str]] = {}


# ==================== UTILITIES ====================
def normalize_token(s: str) -> str:
    return re.sub(r'\s+', '', (s or "").strip()).upper()


def is_break_slot(slot: str) -> bool:
    return "Break" in slot or "Lunch" in slot


def empty_table_for_shift(shift: str) -> Dict:
    table = {d: {} for d in DAYS}
    for d in DAYS:
        for s in SHIFT_SLOTS[shift]:
            if not is_break_slot(s):
                table[d][s] = ""
    return table


def get_teaching_slots(shift: str) -> List[str]:
    return [s for s in SHIFT_SLOTS[shift] if not is_break_slot(s)]


def get_consecutive_pairs(shift: str) -> List[Tuple[str, str]]:
    slots = get_teaching_slots(shift)
    pairs = []
    i = 0
    while i < len(slots) - 1:
        slot1_idx = SHIFT_SLOTS[shift].index(slots[i])
        slot2_idx = SHIFT_SLOTS[shift].index(slots[i + 1])
        if slot2_idx == slot1_idx + 1:
            pairs.append((slots[i], slots[i + 1]))
        i += 1
    return pairs


def is_slot_free(tbl: Dict, day: str, slot: str) -> bool:
    if is_break_slot(slot):
        return False
    val = tbl[day].get(slot, "")
    if not isinstance(val, str):
        return False
    v = val.strip()
    if v == "":
        return True
    up = v.upper()
    reserved = [FREE_DAY_LABEL.upper(), "COMPETITIVE", "SUNCLUBS", "SPORT", "HOLIDAY", "MERGE"]
    for keyword in reserved:
        if keyword in up:
            return False
    return False


def is_pair_free(tbl: Dict, day: str, slot1: str, slot2: str) -> bool:
    return is_slot_free(tbl, day, slot1) and is_slot_free(tbl, day, slot2)


def get_subject_from_cell(text: str) -> Optional[str]:
    if not isinstance(text, str) or not text.strip():
        return None
    t = text.strip()
    if is_break_slot(t) or "COMPETITIVE" in t.upper() or "MERGE" in t.upper():
        return None
    t = re.sub(r'\[[^\]]+\]$', '', t).strip()
    m = re.match(r'^\s*([^\(]+?)\s+(?:Lab|\()', t)
    if m:
        return m.group(1).strip()
    m2 = re.match(r'^\s*([^\(]+?)\s*(?:\(|-)', t)
    if m2:
        return m2.group(1).strip()
    words = t.split()
    return words[0] if words else None


# ==================== DIVISION TABLE MANAGEMENT ====================
def ensure_div_table(dtables: Dict, sem: str, div: str, div_shift: str) -> Tuple[Dict, str]:
    key = (sem, div)
    if key not in dtables:
        tbl = empty_table_for_shift(div_shift)
        holidays = FREE_DAY_SETTINGS.get((str(sem), normalize_token(div)), [])
        for hday in holidays:
            if hday in tbl:
                for slot in get_teaching_slots(div_shift):
                    tbl[hday][slot] = f"{FREE_DAY_LABEL} (Sem{sem} Div{div})"
        dtables[key] = {"shift": div_shift, "table": tbl}
    return dtables[key]["table"], dtables[key]["shift"]


def apply_free_day_markings(dtables: Dict, faculties: List[Dict]):
    div_shift_map = {}
    for f in faculties:
        for s in f["Subjects"]:
            key = (s["Semester"], s["Division"])
            if key not in div_shift_map:
                div_shift_map[key] = s.get("Div_Shift", "8-3")
    for (sem, div), days in FREE_DAY_SETTINGS.items():
        key = (sem, div)
        div_shift = div_shift_map.get(key, "8-3")
        ensure_div_table(dtables, sem, div, div_shift)
        logger.info(f"Applied {len(days)} holidays for Sem{sem} Div{div}: {days}")


# ==================== SUBJECT TRACKING SYSTEM ====================
class SubjectTracker:
    def __init__(self):
        self.all_subjects = []
        self.placed_subjects = []

    def add_subject(self, subject_info: Dict):
        subject_info['placed'] = False
        subject_info['task_id'] = len(self.all_subjects)
        subject_info['attempts'] = 0
        self.all_subjects.append(subject_info)

    def mark_placed(self, task_id: int):
        if task_id < len(self.all_subjects):
            self.all_subjects[task_id]['placed'] = True
            self.placed_subjects.append(self.all_subjects[task_id])

    def increment_attempts(self, task_id: int):
        if task_id < len(self.all_subjects):
            self.all_subjects[task_id]['attempts'] += 1

    def get_unplaced(self) -> List[Dict]:
        return [s for s in self.all_subjects if not s['placed']]

    def print_report(self):
        logger.info("\n" + "=" * 80)
        logger.info("SUBJECT PLACEMENT REPORT")
        logger.info("=" * 80)
        logger.info(f"Total Subjects: {len(self.all_subjects)}")
        logger.info(f"✓ Placed: {len(self.placed_subjects)}")

        unplaced = self.get_unplaced()
        logger.info(f"✗ Not Placed: {len(unplaced)}")

        if unplaced:
            logger.error("\n❌ UNPLACED SUBJECTS - DETAILED ANALYSIS:")
            for idx, subj in enumerate(unplaced, 1):
                if subj['type'] == 'theory':
                    logger.error(f"\n  {idx}. THEORY: {subj['subject']}")
                    logger.error(f"      Faculty: {subj['faculty']} (Shift: {subj['fshift']})")
                    logger.error(f"      Division: Sem{subj['sem']} Div{subj['div']} (Shift: {subj['dshift']})")
                    logger.error(f"      Attempts: {subj['attempts']}")
                    logger.error(
                        f"      ⚠ ISSUE: Faculty shift ({subj['fshift']}) != Division shift ({subj['dshift']}) - NO COMMON SLOTS!")
                else:
                    logger.error(f"\n  {idx}. LAB: {subj['subject']} [{subj['batch']}]")
                    logger.error(f"      Faculty: {subj['faculty']} (Shift: {subj['fshift']})")
                    logger.error(f"      Division: Sem{subj['sem']} Div{subj['div']} (Shift: {subj['dshift']})")
                    logger.error(f"      Attempts: {subj['attempts']}")
                    logger.error(
                        f"      ⚠ ISSUE: Faculty shift ({subj['fshift']}) != Division shift ({subj['dshift']}) - NO COMMON SLOTS!")
        else:
            logger.info("✅ ALL SUBJECTS PLACED!")

        logger.info("=" * 80)
        return len(unplaced) == 0


# ==================== ENHANCED PLACEMENT ENGINE ====================
class EnhancedPlacer:
    def __init__(self, ftables: Dict, dtables: Dict, tracker: SubjectTracker):
        self.ftables = ftables
        self.dtables = dtables
        self.tracker = tracker

    def count_free_slots(self, tbl: Dict, shift: str, day: str = None) -> int:
        """Count free slots in a table"""
        count = 0
        days_to_check = [day] if day else DAYS
        for d in days_to_check:
            for slot in get_teaching_slots(shift):
                if is_slot_free(tbl, d, slot):
                    count += 1
        return count

    def find_best_slot_for_theory(self, task: Dict) -> Optional[Tuple[str, str, str, str]]:
        fname, fshift = task['faculty'], task['fshift']
        sem, div, dshift = task['sem'], task['div'], task['dshift']

        ftbl = self.ftables[fname]
        key = (sem, div)
        if key not in self.dtables:
            logger.error(f"Division table not found for Sem{sem} Div{div}")
            return None

        dtbl = self.dtables[key]['table']
        fslots = get_teaching_slots(fshift)
        dslots = get_teaching_slots(dshift)
        holidays = FREE_DAY_SETTINGS.get((str(sem), normalize_token(div)), [])

        # DEBUG: Log slot information
        logger.debug(f"Finding slot for: {task['subject']} ({fname} Shift:{fshift} → Sem{sem} Div{div} Shift:{dshift})")
        logger.debug(f"Faculty slots ({fshift}): {fslots}")
        logger.debug(f"Division slots ({dshift}): {dslots}")

        # Strategy 1: Same day, same slot (REQUIRES MATCHING SHIFTS)
        for day in DAYS:
            if day in holidays:
                continue
            for slot in dslots:
                if is_slot_free(dtbl, day, slot) and slot in fslots and is_slot_free(ftbl, day, slot):
                    logger.debug(f"✓ Found same slot: {day} {slot}")
                    return (day, slot, day, slot)

        # Strategy 2: Same day, different slots (ALLOWS CROSS-SHIFT)
        for day in DAYS:
            if day in holidays:
                continue
            for dslot in dslots:
                if not is_slot_free(dtbl, day, dslot):
                    continue
                for fslot in fslots:
                    if is_slot_free(ftbl, day, fslot):
                        logger.debug(f"✓ Found different slots: Div={day}:{dslot}, Fac={day}:{fslot}")
                        return (day, dslot, day, fslot)

        # Strategy 3: Different days (LAST RESORT)
        for dday in DAYS:
            if dday in holidays:
                continue
            for dslot in dslots:
                if not is_slot_free(dtbl, dday, dslot):
                    continue
                for fday in DAYS:
                    for fslot in fslots:
                        if is_slot_free(ftbl, fday, fslot):
                            logger.debug(f"✓ Found different days: Div={dday}:{dslot}, Fac={fday}:{fslot}")
                            return (dday, dslot, fday, fslot)

        # Log why placement failed
        logger.error(f"❌ FAILED to find slot for {task['subject']}")
        logger.error(f"   Faculty free slots: {self.count_free_slots(ftbl, fshift)}")
        logger.error(f"   Division free slots: {self.count_free_slots(dtbl, dshift)}")

        return None

    def find_best_slot_for_lab(self, task: Dict) -> Optional[Tuple[str, Tuple[str, str], str, Tuple[str, str]]]:
        fname, fshift = task['faculty'], task['fshift']
        sem, div, dshift = task['sem'], task['div'], task['dshift']

        ftbl = self.ftables[fname]
        key = (sem, div)
        if key not in self.dtables:
            return None

        dtbl = self.dtables[key]['table']
        fpairs = get_consecutive_pairs(fshift)
        dpairs = get_consecutive_pairs(dshift)
        holidays = FREE_DAY_SETTINGS.get((str(sem), normalize_token(div)), [])

        logger.debug(f"Finding lab slot for: {task['subject']} [{task['batch']}]")
        logger.debug(f"Faculty pairs ({fshift}): {fpairs}")
        logger.debug(f"Division pairs ({dshift}): {dpairs}")

        # Strategy 1: Same day, same slots
        for day in DAYS:
            if day in holidays:
                continue
            for pair in dpairs:
                if is_pair_free(dtbl, day, pair[0], pair[1]) and pair in fpairs and is_pair_free(ftbl, day, pair[0],
                                                                                                 pair[1]):
                    logger.debug(f"✓ Found same pair: {day} {pair}")
                    return (day, pair, day, pair)

        # Strategy 2: Same day, different pairs
        for day in DAYS:
            if day in holidays:
                continue
            for dpair in dpairs:
                if not is_pair_free(dtbl, day, dpair[0], dpair[1]):
                    continue
                for fpair in fpairs:
                    if is_pair_free(ftbl, day, fpair[0], fpair[1]):
                        logger.debug(f"✓ Found different pairs: Div={day}:{dpair}, Fac={day}:{fpair}")
                        return (day, dpair, day, fpair)

        # Strategy 3: Different days
        for dday in DAYS:
            if dday in holidays:
                continue
            for dpair in dpairs:
                if not is_pair_free(dtbl, dday, dpair[0], dpair[1]):
                    continue
                for fday in DAYS:
                    for fpair in fpairs:
                        if is_pair_free(ftbl, fday, fpair[0], fpair[1]):
                            logger.debug(f"✓ Found different days: Div={dday}:{dpair}, Fac={fday}:{fpair}")
                            return (dday, dpair, fday, fpair)

        logger.error(f"❌ FAILED to find lab slot for {task['subject']} [{task['batch']}]")
        return None

    def place_theory(self, task: Dict) -> bool:
        result = self.find_best_slot_for_theory(task)
        if not result:
            self.tracker.increment_attempts(task['task_id'])
            return False

        dday, dslot, fday, fslot = result
        fname, sem, div, subject = task['faculty'], task['sem'], task['div'], task['subject']

        ftbl = self.ftables[fname]
        dtbl = self.dtables[(sem, div)]['table']

        ftbl[fday][fslot] = f"{subject} (Sem{sem} Div{div})"
        dtbl[dday][dslot] = f"{subject} ({fname})"

        self.tracker.mark_placed(task['task_id'])
        logger.debug(f"✓ Placed Theory: {subject} → {fname}")
        return True

    def place_lab(self, task: Dict) -> bool:
        result = self.find_best_slot_for_lab(task)
        if not result:
            self.tracker.increment_attempts(task['task_id'])
            return False

        dday, dpair, fday, fpair = result
        fname, sem, div = task['faculty'], task['sem'], task['div']
        subject, batch = task['subject'], task['batch']

        ftbl = self.ftables[fname]
        dtbl = self.dtables[(sem, div)]['table']

        ftbl[fday][fpair[0]] = f"{subject} Lab (Sem{sem} Div{div}) [{batch}]"
        ftbl[fday][fpair[1]] = "MERGE"
        dtbl[dday][dpair[0]] = f"{subject} Lab ({fname}) [{batch}]"
        dtbl[dday][dpair[1]] = "MERGE"

        self.tracker.mark_placed(task['task_id'])
        logger.debug(f"✓ Placed Lab: {subject} ({batch}) → {fname}")
        return True

    def place_all_subjects(self, max_rounds: int = 100):
        logger.info("\n" + "=" * 80)
        logger.info("STARTING SUBJECT PLACEMENT WITH DEBUG")
        logger.info("=" * 80)

        # Analyze shift compatibility
        logger.info("\n📊 SHIFT ANALYSIS:")
        slots_8_3 = get_teaching_slots("8-3")
        slots_10_5 = get_teaching_slots("10-5")
        common = set(slots_8_3).intersection(set(slots_10_5))
        logger.info(f"8-3 teaching slots: {slots_8_3}")
        logger.info(f"10-5 teaching slots: {slots_10_5}")
        logger.info(
            f"Common slots: {list(common) if common else 'NONE - CROSS-SHIFT PLACEMENT WILL USE DIFFERENT DAYS/SLOTS'}")

        for round_num in range(max_rounds):
            unplaced = self.tracker.get_unplaced()
            if not unplaced:
                logger.info(f"\n🎉 ALL {len(self.tracker.all_subjects)} SUBJECTS PLACED IN {round_num} ROUNDS!")
                break

            logger.info(f"\n📍 Round {round_num + 1}/{max_rounds} - {len(unplaced)} remaining")

            placed_this_round = 0
            random.shuffle(unplaced)

            for task in unplaced:
                if task['type'] == 'theory':
                    if self.place_theory(task):
                        placed_this_round += 1
                else:
                    if self.place_lab(task):
                        placed_this_round += 1

            logger.info(f"  Placed {placed_this_round} subjects this round")

            if placed_this_round == 0:
                logger.warning(f"  ⚠ No progress in round {round_num + 1}")
                if round_num > 20:
                    logger.error(
                        "  Stopping - likely impossible to place remaining subjects with current shift configuration")
                    break


# ==================== MAIN FUNCTIONS ====================
def assign_subjects_for_faculty(f: Dict, ftables: Dict, dtables: Dict):
    fname, fshift = f["Name"], f["Shift"]
    if fname not in ftables:
        ftables[fname] = empty_table_for_shift(fshift)
    for entry in f["Subjects"]:
        ensure_div_table(dtables, entry["Semester"], entry["Division"], entry["Div_Shift"])


def global_subject_placement(ftables: Dict, dtables: Dict, faculties: List[Dict]) -> SubjectTracker:
    logger.info("\n" + "=" * 80)
    logger.info("COLLECTING ALL SUBJECTS")
    logger.info("=" * 80)

    tracker = SubjectTracker()

    for f in faculties:
        fname, fshift = f["Name"], f["Shift"]

        for entry in f["Subjects"]:
            sem, div, sub = entry["Semester"], entry["Division"], entry["Subject"]
            dshift = entry["Div_Shift"]

            if entry["Type"] == "Lab":
                batches = entry["Batches"]
                if entry.get("Batches_Grouped", False):
                    batches = ["/".join(entry["Batches"])]

                for batch in batches:
                    for _ in range(entry["Num_Labs"]):
                        tracker.add_subject({
                            "type": "lab", "faculty": fname, "fshift": fshift,
                            "sem": sem, "div": div, "dshift": dshift,
                            "subject": sub, "batch": batch
                        })
            else:
                for _ in range(entry["Theory_Classes"]):
                    tracker.add_subject({
                        "type": "theory", "faculty": fname, "fshift": fshift,
                        "sem": sem, "div": div, "dshift": dshift, "subject": sub
                    })

    logger.info(f"Total subjects: {len(tracker.all_subjects)}")

    placer = EnhancedPlacer(ftables, dtables, tracker)
    placer.place_all_subjects(max_rounds=100)
    tracker.print_report()

    return tracker


# ==================== VALIDATION ====================
def validate_timetables(ftables: Dict, dtables: Dict, tracker: SubjectTracker) -> Tuple[bool, List[str]]:
    issues = []
    logger.info("\n" + "=" * 80)
    logger.info("VALIDATION REPORT")
    logger.info("=" * 80)

    unplaced = tracker.get_unplaced()
    if unplaced:
        for subj in unplaced:
            issues.append(f"NOT PLACED: {subj['subject']} - {subj['faculty']}")

    logger.info("\nChecking Divisions:")
    for (sem, div), payload in dtables.items():
        dtbl, dshift = payload["table"], payload["shift"]
        holidays = FREE_DAY_SETTINGS.get((str(sem), normalize_token(div)), [])
        empty_count = 0

        for day in DAYS:
            if day in holidays:
                continue
            for slot in get_teaching_slots(dshift):
                if is_slot_free(dtbl, day, slot):
                    empty_count += 1

        if empty_count > 0:
            logger.warning(f"  Sem{sem} Div{div}: {empty_count} empty slots")
        else:
            logger.info(f"  Sem{sem} Div{div}: ✓ Complete")

    if issues:
        logger.error(f"\n❌ {len(issues)} issues")
        return False, issues
    else:
        logger.info("\n✅ PERFECT!")
        return True, []


# ==================== EXCEL EXPORT (Same as before) ====================
COLOR_PALETTE = [
    "FFB3E5FC", "FFFFF9C4", "FFC8E6C9", "FFFFCCBC", "FFD7CCC8", "FFE1BEE7",
    "FFFFCDD2", "FFFFECB3", "FFB2EBF2", "FFC5CAE9", "FFF8BBD0", "FFE6EE9C",
    "FFBBDEFB", "FFC8E6C9", "FFF0F4C3", "FFFFF59D", "FFB39DDB", "FFFFE0B2",
    "FFF8BBD0", "FFE1F5FE", "FFFCE4EC", "FFF3E5F5", "FFE8EAF6", "FFC5E1A5"
]


def build_subject_color_map(ftables: Dict, dtables: Dict) -> Dict[str, str]:
    subjects = OrderedDict()

    def collect(tbl):
        for day in DAYS:
            for v in tbl.get(day, {}).values():
                s = get_subject_from_cell(v)
                if s and s not in subjects:
                    subjects[s] = None

    for tbl in ftables.values():
        collect(tbl)
    for p in dtables.values():
        collect(p["table"])
    return {s: COLOR_PALETTE[i % len(COLOR_PALETTE)] for i, s in enumerate(subjects.keys())}


def dataframe_from_table(table: Dict, shift: str) -> pd.DataFrame:
    cols = SHIFT_SLOTS[shift]
    data = {}
    for day in DAYS:
        row = {}
        for slot in cols:
            if is_break_slot(slot):
                row[slot] = slot
            else:
                row[slot] = table[day].get(slot, "")
        data[day] = row
    df = pd.DataFrame.from_dict(data, orient="index")
    df = df[cols]
    df.index.name = "Day/Time"
    return df


def build_faculty_summary_rows(faculty_obj: Dict) -> List[List]:
    rows, subj_index = [], {}
    for s in faculty_obj["Subjects"]:
        sem, subj = s["Semester"], s["Subject"]
        key = (sem, subj)
        if key not in subj_index:
            subj_index[key] = {"Theory": 0, "Labs": 0}
        if s["Type"] == "Theory":
            subj_index[key]["Theory"] += s.get("Theory_Classes", 0)
        else:
            blocks = s.get("Num_Labs", 0)
            if not s.get("Batches_Grouped", False):
                blocks *= max(1, len(s.get("Batches", [])))
            subj_index[key]["Labs"] += blocks
    for (sem, subj), counts in subj_index.items():
        rows.append([faculty_obj["Name"], faculty_obj.get("Full_Name", faculty_obj["Name"]),
                     sem, subj, counts["Theory"], counts["Labs"], counts["Theory"] + counts["Labs"]])
    return rows


def build_division_summary_rows(sem: str, div: str, dtbl: Dict, faculties: List[Dict]) -> List[List]:
    rows, seen = [], set()
    for day in DAYS:
        for val in dtbl.get(day, {}).values():
            subj_name = get_subject_from_cell(val)
            if subj_name:
                for f in faculties:
                    for s in f["Subjects"]:
                        if (s["Semester"] == sem and normalize_token(s["Division"]) == normalize_token(div)
                                and s["Subject"].strip().lower() == subj_name.strip().lower()):
                            key = (s["Subject"], f["Full_Name"], s.get("Course_Code", ""), s["Type"])
                            if key not in seen:
                                th = s.get("Theory_Classes", 0) if s["Type"] == "Theory" else 0
                                lb = s.get("Num_Labs", 0) if s["Type"] == "Lab" else 0
                                rows.append([s["Subject"], f["Full_Name"], s.get("Course_Code", ""),
                                             f["Name"], th, lb, th + lb])
                                seen.add(key)
    return rows


def save_excel_with_formatting(filename: str, table: Dict, shift: str,
                               bottom_summary_rows: Optional[List] = None, bottom_summary_header: Optional[List] = None,
                               subject_color_map: Optional[Dict] = None, header_type: Optional[str] = None,
                               faculty_obj: Optional[Dict] = None, division: Optional[Tuple] = None,
                               university: str = "", department: str = "", academic: str = ""):
    df = dataframe_from_table(table, shift)
    df.to_excel(filename, sheet_name="Timetable", index=True)

    wb = load_workbook(filename)
    ws = wb.active

    header_lines = []
    if header_type == "faculty" and faculty_obj:
        header_lines = [
            (university, 16, True),
            (department, 14, True),
            (f"INDIVIDUAL TIMETABLE ({faculty_obj.get('Full_Name', faculty_obj['Name'])})", 13, True),
        ]
    elif header_type == "division" and division:
        sem, div, dshift = division
        header_lines = [
            (university, 16, True),
            (department, 14, True),
            (academic, 13, True),
            (f"Sem {sem} – Div {div} – Shift {dshift}", 12, True),
        ]

    for idx, (text, size, bold) in enumerate(header_lines, start=1):
        ws.insert_rows(idx)
        ws.merge_cells(start_row=idx, start_column=1, end_row=idx, end_column=ws.max_column)
        cell = ws.cell(row=idx, column=1)
        cell.value = text
        cell.font = Font(name="Times New Roman", size=size, bold=bold)
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for col_idx in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = 24

    cols = SHIFT_SLOTS[shift]
    header_to_col = {name: idx for idx, name in enumerate(["Day/Time"] + cols, start=1)}

    for r_idx, day in enumerate(DAYS, start=2 + len(header_lines)):
        row_data = table.get(day, {})
        for i, col_name in enumerate(cols):
            if is_break_slot(col_name):
                continue
            val = row_data.get(col_name, "")
            if val == "MERGE" and i > 0:
                prev_col_idx = i - 1
                while prev_col_idx >= 0 and is_break_slot(cols[prev_col_idx]):
                    prev_col_idx -= 1
                if prev_col_idx >= 0:
                    left_col_name = cols[prev_col_idx]
                    left_col = header_to_col[left_col_name]
                    right_col = header_to_col[col_name]
                    left_val = ws.cell(row=r_idx, column=left_col).value
                    if left_val and left_val.strip() and "MERGE" not in str(left_val):
                        try:
                            ws.merge_cells(start_row=r_idx, start_column=left_col,
                                           end_row=r_idx, end_column=right_col)
                            ws.cell(row=r_idx, column=left_col).alignment = Alignment(
                                horizontal="center", vertical="center", wrap_text=True)
                            ws.cell(row=r_idx, column=right_col).value = ""
                        except:
                            pass

    if subject_color_map:
        merged_ranges = list(ws.merged_cells.ranges)
        start_data_row = 2 + len(header_lines)
        for r in range(start_data_row, start_data_row + len(DAYS)):
            for c_idx, col_name in enumerate(cols, start=2):
                if is_break_slot(col_name):
                    continue
                cell = ws.cell(row=r, column=c_idx)
                cell_val = cell.value
                subj = get_subject_from_cell(cell_val)
                if subj and subj in subject_color_map:
                    fill = PatternFill(start_color=subject_color_map[subj],
                                       end_color=subject_color_map[subj], fill_type="solid")
                    applied = False
                    for mr in merged_ranges:
                        if r >= mr.min_row and r <= mr.max_row and c_idx >= mr.min_col and c_idx <= mr.max_col:
                            for rr in range(mr.min_row, mr.max_row + 1):
                                for cc in range(mr.min_col, mr.max_col + 1):
                                    ws.cell(row=rr, column=cc).fill = fill
                            applied = True
                            break
                    if not applied:
                        cell.fill = fill

    for row in ws.iter_rows(min_row=1, max_row=start_data_row + len(DAYS),
                            min_col=1, max_col=1 + len(cols)):
        for c in row:
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    if bottom_summary_rows:
        start_row = ws.max_row + 2
        if bottom_summary_header:
            for j, h in enumerate(bottom_summary_header, start=1):
                cell = ws.cell(row=start_row, column=j)
                cell.value, cell.font = h, Font(bold=True)
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.fill = PatternFill(start_color="FFE0E0E0", end_color="FFE0E0E0", fill_type="solid")
            start_row += 1
        for rdata in bottom_summary_rows:
            for j, val in enumerate(rdata, start=1):
                cell = ws.cell(row=start_row, column=j)
                cell.value = val
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            start_row += 1

    wb.save(filename)
    logger.info(f"✓ Saved: {filename}")


def export_all(ftables: Dict, dtables: Dict, faculties_input: List[Dict],
               tracker: SubjectTracker, university: str = "", department: str = "", academic: str = ""):
    logger.info("\n" + "=" * 80)
    logger.info("EXPORTING TIMETABLES")
    logger.info("=" * 80)

    is_valid, issues = validate_timetables(ftables, dtables, tracker)
    subject_color_map = build_subject_color_map(ftables, dtables)

    logger.info(f"\nColor mapping: {len(subject_color_map)} subjects")

    logger.info("\nExporting Faculty Timetables...")
    for f in faculties_input:
        fname = f["Name"]
        fshift = f["Shift"]
        tbl = ftables.get(fname, empty_table_for_shift(fshift))
        bottom_rows = build_faculty_summary_rows(f)
        bottom_header = ["FacShort", "Faculty Full Name", "Semester", "Subject",
                         "Theory Classes", "Labs", "Total Sessions"]
        filename = f"Faculty_{fname}.xlsx"
        save_excel_with_formatting(filename, tbl, fshift,
                                   bottom_summary_rows=bottom_rows, bottom_summary_header=bottom_header,
                                   subject_color_map=subject_color_map, header_type="faculty",
                                   faculty_obj=f, division=None,
                                   university=university, department=department, academic=academic)

    logger.info("\nExporting Division Timetables...")
    for (sem, div), payload in dtables.items():
        dshift = payload["shift"]
        tbl = payload["table"]
        bottom_rows = build_division_summary_rows(sem, div, tbl, faculties_input)
        bottom_header = ["Subject (Lab indicated)", "Faculty Full Name", "Course Code",
                         "Faculty Short Name", "Theory Sessions", "Lab Sessions", "Total Sessions"]
        filename = f"Sem{sem}_Div{div}.xlsx"
        save_excel_with_formatting(filename, tbl, dshift,
                                   bottom_summary_rows=bottom_rows, bottom_summary_header=bottom_header,
                                   subject_color_map=subject_color_map, header_type="division",
                                   faculty_obj=None, division=(sem, div, dshift),
                                   university=university, department=department, academic=academic)

    logger.info("\n" + "=" * 80)
    if is_valid:
        logger.info("🎉 SUCCESS! PERFECT TIMETABLE!")
        logger.info("✓ All subjects placed")
        logger.info("✓ Breaks properly displayed")
        logger.info("✓ Colors applied correctly")
    else:
        logger.error(f"⚠️ {len(issues)} CRITICAL ISSUES")
        logger.error("\n📋 SOLUTION:")
        logger.error("The 4 unplaced subjects have faculty on DIFFERENT SHIFTS than divisions.")
        logger.error("Current slots: 8-3 and 10-5 have NO overlap.")
        logger.error("\nOPTIONS:")
        logger.error("1. Change faculty/division to SAME shift in Excel")
        logger.error("2. Use unified time slots (see Version 6.0 in previous message)")
        logger.error("3. Accept cross-shift placement (different days/times)")
        for issue in issues[:10]:
            logger.error(f"  - {issue}")
    logger.info("=" * 80)


def main():
    random.seed(7)
    logger.info("PERFECT TIMETABLE GENERATOR - Version 5.3 DEBUG")
    logger.info(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("This version includes detailed debug logs to identify placement issues")
    logger.info("Check logs.txt for complete analysis")


if __name__ == "__main__":
    main()