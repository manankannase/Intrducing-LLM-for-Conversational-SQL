"""Generate demo/college.sql: a fictional college database for the demo deployment.

Deterministic (fixed seed), so the same file is produced on every run:
    python demo/seed.py > demo/college.sql
All people are randomly generated combinations of common names; no real records.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

rng = random.Random(20261129)

FIRST = ["Aarav", "Aditi", "Akash", "Ananya", "Arjun", "Diya", "Farhan", "Gauri", "Harsh", "Ishita", "Kabir",
         "Kavya", "Meera", "Neha", "Nikhil", "Pooja", "Priya", "Rahul", "Riya", "Rohan", "Sanjana", "Sara",
         "Shreya", "Siddharth", "Sneha", "Tanvi", "Varun", "Vikram", "Yash", "Zoya", "Aditya", "Bhavna",
         "Chirag", "Deepak", "Esha", "Gautam", "Irfan", "Jyoti", "Karan", "Lakshmi", "Manish", "Nandini"]
LAST = ["Sharma", "Verma", "Reddy", "Iyer", "Nair", "Patel", "Gupta", "Singh", "Rao", "Kulkarni", "Joshi",
        "Menon", "Das", "Bose", "Mehta", "Khan", "Pillai", "Chopra", "Desai", "Banerjee", "Naidu", "Kapoor"]
CITIES = ["Hyderabad", "Bengaluru", "Chennai", "Pune", "Mumbai", "Delhi", "Kolkata", "Jaipur", "Lucknow",
          "Bhopal", "Kochi", "Nagpur", "Indore", "Vizag", "Coimbatore"]
DEPTS = [("CSE", "Computer Science and Engineering", "Academic Block A", 2008),
         ("EE", "Electrical Engineering", "Academic Block B", 2008),
         ("ME", "Mechanical Engineering", "Academic Block C", 2008),
         ("CE", "Civil Engineering", "Academic Block C", 2009),
         ("CHE", "Chemical Engineering", "Academic Block D", 2010),
         ("MA", "Mathematics", "Academic Block A", 2009),
         ("PH", "Physics", "Academic Block D", 2009),
         ("AI", "Artificial Intelligence", "Academic Block A", 2019)]
COURSE_TOPICS = {
    "CSE": ["Data Structures", "Algorithms", "Operating Systems", "Database Systems", "Computer Networks",
            "Compilers", "Distributed Systems", "Computer Architecture", "Cryptography", "Software Engineering"],
    "EE": ["Signals and Systems", "Control Systems", "Power Electronics", "Digital Communication", "VLSI Design",
           "Electromagnetics", "Embedded Systems", "Analog Circuits"],
    "ME": ["Thermodynamics", "Fluid Mechanics", "Machine Design", "Heat Transfer", "Manufacturing Processes",
           "Robotics", "Finite Element Methods"],
    "CE": ["Structural Analysis", "Geotechnical Engineering", "Transportation Engineering", "Hydrology",
           "Concrete Technology", "Surveying"],
    "CHE": ["Mass Transfer", "Reaction Engineering", "Process Control", "Transport Phenomena", "Polymer Science"],
    "MA": ["Linear Algebra", "Probability Theory", "Real Analysis", "Numerical Methods", "Optimization",
           "Graph Theory", "Statistics"],
    "PH": ["Quantum Mechanics", "Classical Mechanics", "Statistical Physics", "Optics", "Solid State Physics"],
    "AI": ["Machine Learning", "Deep Learning", "Natural Language Processing", "Computer Vision",
           "Reinforcement Learning", "Probabilistic Graphical Models", "AI Ethics"],
}
DESIGNATIONS = [("Professor", 185000, 240000), ("Associate Professor", 140000, 185000),
                ("Assistant Professor", 101500, 140000)]
GRADES = [("AA", 10, 90), ("AB", 9, 80), ("BB", 8, 70), ("BC", 7, 60), ("CC", 6, 50), ("CD", 5, 45),
          ("DD", 4, 40), ("FR", 0, 0)]
SEMESTERS = ["2024-Odd", "2024-Even", "2025-Odd", "2025-Even", "2026-Odd"]


def q(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


def insert(table: str, columns: list[str], rows: list[tuple], chunk: int = 250) -> str:
    out = []
    for i in range(0, len(rows), chunk):
        values = ",\n".join("(" + ", ".join(q(v) for v in row) + ")" for row in rows[i:i + chunk])
        out.append(f"INSERT INTO {table} ({', '.join(columns)}) VALUES\n{values};")
    return "\n".join(out)


def person(used: set[str]) -> str:
    while True:
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        if name not in used or len(used) > 800:
            used.add(name)
            return name


def main() -> None:
    departments = [(i + 1, code, name, building, year) for i, (code, name, building, year) in enumerate(DEPTS)]
    dept_ids = {code: i for i, code, *_ in departments}

    faculty, used = [], set()
    for dept_id, code, *_ in departments:
        for _ in range(rng.randint(6, 10)):
            fid = len(faculty) + 1
            name = person(used)
            designation, low, high = rng.choices(DESIGNATIONS, weights=[2, 3, 5])[0]
            joined = date(2008, 7, 1) + timedelta(days=rng.randint(0, 6200))
            email = f"{name.lower().replace(' ', '.')}.{fid}@college.example"
            faculty.append((fid, name, email, dept_id, designation, joined.isoformat(),
                            round(rng.uniform(low, high), -2)))

    courses = []
    for dept_id, code, *_ in departments:
        dept_faculty = [f[0] for f in faculty if f[3] == dept_id]
        for n, topic in enumerate(COURSE_TOPICS[code]):
            level = 1000 + (n % 4 + 1) * 1000 + n
            courses.append((len(courses) + 1, f"{code}{level}", topic, dept_id, rng.choice([2, 3, 3, 4]),
                            rng.choice(dept_faculty)))

    students, used = [], set()
    programs = [("B.Tech", 4, 0.62), ("M.Tech", 2, 0.28), ("PhD", 5, 0.10)]
    for sid in range(1, 721):
        dept_id = rng.choices(list(dept_ids.values()), weights=[22, 14, 12, 10, 8, 6, 6, 14])[0]
        program = rng.choices([p[0] for p in programs], weights=[p[2] for p in programs])[0]
        year = rng.randint(2021, 2026)
        name = person(used)
        roll = f"{DEPTS[dept_id - 1][0]}{year % 100:02d}{program[0]}{sid:04d}"
        cgpa = None if year == 2026 else round(min(10, max(4.2, rng.gauss(7.6, 1.1))), 2)
        students.append((sid, roll, name, f"{roll.lower()}@college.example", rng.choice(["F", "M"]),
                         dept_id, program, year, rng.choice(CITIES), cgpa))

    enrollments = []
    for sid, _, _, _, _, dept_id, _, year, _, _ in students:
        own = [c for c in courses if c[3] == dept_id]
        other = [c for c in courses if c[3] != dept_id]
        for semester in SEMESTERS:
            if int(semester[:4]) < year:
                continue
            picks = rng.sample(own, min(len(own), rng.randint(2, 4))) + rng.sample(other, rng.randint(0, 1))
            for course in picks:
                current = semester == SEMESTERS[-1]
                if current:
                    grade, marks = None, None
                else:
                    grade, _, floor = rng.choices(GRADES, weights=[10, 16, 22, 18, 13, 8, 6, 4])[0]
                    marks = rng.randint(floor, floor + 9) if grade != "FR" else rng.randint(12, 39)
                enrollments.append((len(enrollments) + 1, sid, course[0], semester, grade, marks))

    payments = []
    fees = {"B.Tech": 112500, "M.Tech": 35000, "PhD": 22500}
    for sid, _, _, _, _, _, program, year, _, _ in students:
        for semester in SEMESTERS:
            if int(semester[:4]) < year:
                continue
            start = date(int(semester[:4]), 7 if semester.endswith("Odd") else 1, 1)
            status = rng.choices(["Paid", "Pending", "Failed"], weights=[90, 7, 3])[0]
            paid_on = None if status == "Pending" else (start + timedelta(days=rng.randint(0, 40))).isoformat()
            payments.append((len(payments) + 1, sid, semester, fees[program], paid_on,
                             rng.choice(["UPI", "Card", "NetBanking", "DD"]), status))

    print("""-- Fictional college database for the Conversational SQL demo (generated by demo/seed.py).
SET NAMES utf8mb4;
DROP TABLE IF EXISTS fee_payments, enrollments, courses, students, faculty, departments;

CREATE TABLE departments (
  dept_id INT PRIMARY KEY,
  code VARCHAR(8) NOT NULL UNIQUE,
  name VARCHAR(80) NOT NULL,
  building VARCHAR(40) NOT NULL,
  established_year SMALLINT NOT NULL
);
CREATE TABLE faculty (
  faculty_id INT PRIMARY KEY,
  name VARCHAR(80) NOT NULL,
  email VARCHAR(120) NOT NULL UNIQUE,
  dept_id INT NOT NULL,
  designation VARCHAR(40) NOT NULL,
  joined_on DATE NOT NULL,
  monthly_salary DECIMAL(10,2) NOT NULL,
  FOREIGN KEY (dept_id) REFERENCES departments(dept_id)
);
CREATE TABLE students (
  student_id INT PRIMARY KEY,
  roll_no VARCHAR(16) NOT NULL UNIQUE,
  name VARCHAR(80) NOT NULL,
  email VARCHAR(120) NOT NULL UNIQUE,
  gender CHAR(1) NOT NULL,
  dept_id INT NOT NULL,
  program VARCHAR(10) NOT NULL,
  admission_year SMALLINT NOT NULL,
  home_city VARCHAR(40) NOT NULL,
  cgpa DECIMAL(4,2) NULL COMMENT 'NULL for first-semester students',
  FOREIGN KEY (dept_id) REFERENCES departments(dept_id)
);
CREATE TABLE courses (
  course_id INT PRIMARY KEY,
  code VARCHAR(12) NOT NULL UNIQUE,
  title VARCHAR(80) NOT NULL,
  dept_id INT NOT NULL,
  credits TINYINT NOT NULL,
  faculty_id INT NOT NULL,
  FOREIGN KEY (dept_id) REFERENCES departments(dept_id),
  FOREIGN KEY (faculty_id) REFERENCES faculty(faculty_id)
);
CREATE TABLE enrollments (
  enrollment_id INT PRIMARY KEY,
  student_id INT NOT NULL,
  course_id INT NOT NULL,
  semester VARCHAR(10) NOT NULL,
  grade CHAR(2) NULL COMMENT 'NULL while the semester is in progress; FR = fail',
  marks TINYINT NULL,
  FOREIGN KEY (student_id) REFERENCES students(student_id),
  FOREIGN KEY (course_id) REFERENCES courses(course_id),
  INDEX (semester)
);
CREATE TABLE fee_payments (
  payment_id INT PRIMARY KEY,
  student_id INT NOT NULL,
  semester VARCHAR(10) NOT NULL,
  amount DECIMAL(10,2) NOT NULL,
  paid_on DATE NULL,
  mode VARCHAR(12) NOT NULL,
  status VARCHAR(10) NOT NULL,
  FOREIGN KEY (student_id) REFERENCES students(student_id)
);
""")
    print(insert("departments", ["dept_id", "code", "name", "building", "established_year"], departments))
    print(insert("faculty", ["faculty_id", "name", "email", "dept_id", "designation", "joined_on", "monthly_salary"],
                 faculty))
    print(insert("students", ["student_id", "roll_no", "name", "email", "gender", "dept_id", "program",
                              "admission_year", "home_city", "cgpa"], students))
    print(insert("courses", ["course_id", "code", "title", "dept_id", "credits", "faculty_id"], courses))
    print(insert("enrollments", ["enrollment_id", "student_id", "course_id", "semester", "grade", "marks"],
                 enrollments))
    print(insert("fee_payments", ["payment_id", "student_id", "semester", "amount", "paid_on", "mode", "status"],
                 payments))


if __name__ == "__main__":
    main()
