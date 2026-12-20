# HIT Smart Academic Dashboard (College-Wide Edition)
**Hindusthan Institute of Technology (HITECH)**

A complete, enterprise-grade, college-wide academic management dashboard built with **Python Flask**, **MySQL**, **SQLAlchemy ORM**, **HTML5/CSS3/JavaScript**, and **REST APIs**.

---

## 🌟 Key System Features

1. **Role Selection Landing Screen ("Who are you?")**:
   - 4 Role Options: **ADMIN**, **HOD**, **FACULTY**, **STUDENT**.
2. **Role-Based Authentication & Authorization (RBAC)**:
   - **ADMIN**: College-wide control, Department CRUD, Faculty CRUD, HOD assignments, Student CRUD with soft delete (Trash/Restore), Bulk CSV/XLSX imports, and Audit Log history.
   - **HOD**: Department-isolated control center (e.g. CSE HOD can access ONLY CSE data; cross-department access returns 403 Forbidden).
   - **FACULTY**: Daily Attendance marking matrix (Present/Absent toggles, Mark All Present/Absent), attendance correction with audit reasons, and marks entry.
   - **STUDENT**: Log in using `Register Number` (e.g. `25CSE001`). Initial password: `HIT` + last 4 digits of WhatsApp (e.g. `HIT3210`). Enforces password change on first login. Auto-resolves Department, Year, and Section context.
3. **Student Profile & Dual Addresses**:
   - Complete Personal, Admission, 10th/12th Education, Parent/Guardian contacts, and Dual Addresses (**Communication Address** vs **Permanent Address** with "Same as Communication" checkbox).
   - **Get Directions**: Opens Google Maps link (`College -> Student Communication Address`). No GPS tracking.
   - **WhatsApp Link**: Direct WhatsApp chat link (`https://wa.me/...`).
4. **Bulk CSV / XLSX Student Import**:
   - Auto-detects columns, validates headers, checks for duplicate Register Numbers, previews import stats, and populates MySQL database.
5. **Daily Attendance Engine**:
   - Session recording by Date, Department, Year, Section, and Subject.
   - Dynamic Percentage Formula: `(Present / Total Conducted Classes) * 100`.
   - Low attendance warnings (<75% Warning, <65% Critical).
6. **Document Vault & Aadhaar Masking**:
   - Masked Aadhaar by default (`XXXX-XXXX-1234`) with "Reveal" button (audited). Non-public secure document routes.
7. **Live Clock & Birthday System**:
   - Live digital header clock. Auto-detects Today's, Tomorrow's, and Upcoming Birthdays.
8. **RBAC-Aware AI Assistant & Classroom Image Identifier**:
   - Permission-aware natural language query assistant enforcing RBAC boundaries.
   - Classroom image analyzer detecting explicit visible **QR Codes**, **College IDs**, or **Register Numbers** (Strictly NO facial recognition).

---

## 🚀 Demo Credentials

| Role | Username / ID | Password | Access Scope |
| :--- | :--- | :--- | :--- |
| **ADMIN** | `admin` | `admin123` | Full College-Wide Control |
| **HOD (CSE)** | `FAC001` | `faculty123` | CSE Department Only |
| **HOD (ECE)** | `FAC003` | `faculty123` | ECE Department Only |
| **FACULTY** | `FAC002` | `faculty123` | Assigned Class / Subjects |
| **STUDENT (Babish)** | `25CSE001` | `HIT3210` | II CSE-A Personal Dashboard |
| **STUDENT (Arun)** | `25CSE002` | `HIT3211` | II CSE-A Personal Dashboard |

---

## 🛠️ Installation & Execution Guide

### 1. Prerequisites
- Python 3.12, 3.13, or 3.14
- MySQL 8.0 (Host: `localhost`, Port: `3307` or `3306`, User: `root`)

### 2. Environment Configuration
Edit `.env` or set environment variables:
```env
SECRET_KEY=hit-smart-academic-dashboard-secret-2026-superkey
DB_HOST=localhost
DB_PORT=3307
DB_USER=root
DB_PASSWORD=
DB_NAME=hit_academic_db
```
*(Note: If MySQL server is temporarily offline, the system automatically runs using an isolated SQLite fallback database so the app never crashes during testing!)*

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Launch the Web Application
```bash
python run.py
```
Open your browser and navigate to: **`http://localhost:5000/`**

---
