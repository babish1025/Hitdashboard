import hashlib
import os
import re
import uuid
from io import BytesIO

from flask import Blueprint, send_file, abort, session, request, Response, current_app, jsonify, redirect
from werkzeug.utils import secure_filename
from PIL import Image, UnidentifiedImageError
from sqlalchemy.exc import SQLAlchemyError

from database.models import db, StudentDocument, Student, Faculty
from middleware.rbac import login_required, role_required
from middleware.audit import log_action
from services.attendance_service import authorize_attendance_access

documents_bp = Blueprint('documents', __name__, url_prefix='/documents')

ALLOWED_DOCUMENTS = {
    '.pdf': 'application/pdf',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
}
MAX_DOCUMENT_SIZE = 16 * 1024 * 1024


def can_access_student(student, allow_upload=False):
    """Apply server-side ownership and class/department checks to every document action."""
    role = (session.get('role') or '').upper()
    if role == 'ADMIN':
        return True
    if role == 'STUDENT':
        return not allow_upload and student.id == session.get('student_id')
    if role not in ('HOD', 'FACULTY'):
        return False

    faculty = Faculty.query.get(session.get('faculty_id')) if session.get('faculty_id') else None
    if not faculty:
        faculty = Faculty.query.filter_by(user_id=session.get('user_id')).first()
    if not faculty or faculty.department_id != student.department_id:
        return False
    if role == 'HOD':
        return True

    # Faculty access follows assigned classes. Class-advisor access is supported
    # for faculty accounts that do not have subject-assignment rows.
    from database.models import FacultySubjectAssignment
    assignments = FacultySubjectAssignment.query.filter_by(faculty_id=faculty.id).all()
    if assignments:
        return any(a.year_id == student.year_id and a.section_id == student.section_id for a in assignments)
    return bool(
        faculty.advisor_year_id == student.year_id
        and faculty.advisor_section_id == student.section_id
    )


def _document_path(doc):
    """Resolve current and legacy file paths, rejecting paths outside app storage."""
    if (doc.storage_provider or 'local') == 'supabase':
        return None
    raw_path = doc.file_path or ''
    upload_root = os.path.abspath(current_app.config['UPLOAD_FOLDER'])
    static_root = os.path.abspath(current_app.static_folder)
    candidates = [raw_path] if os.path.isabs(raw_path) else [
        os.path.join(upload_root, raw_path),
        os.path.join(current_app.root_path, raw_path),
        os.path.join(static_root, raw_path),
    ]
    allowed_roots = (upload_root, static_root)
    for candidate in candidates:
        resolved = os.path.abspath(candidate)
        try:
            inside_storage = any(os.path.commonpath((resolved, root)) == root for root in allowed_roots)
        except ValueError:
            inside_storage = False
        if inside_storage and os.path.isfile(resolved):
            return resolved
    return None


def _document_payload(doc):
    return {
        'id': doc.id,
        'name': doc.file_name,
        'category': doc.category or doc.doc_type or 'Other Documents',
        'description': doc.description,
        'upload_date': doc.uploaded_at.isoformat() if doc.uploaded_at else None,
        'academic_year': doc.academic_year,
        'semester': doc.semester,
        'file_size': doc.file_size,
        'file_format': (doc.file_format or os.path.splitext(doc.file_name or '')[1].lstrip('.')).upper(),
        'mime_type': doc.mime_type,
        'view_url': f'/documents/view/{doc.id}',
        'download_url': f'/documents/view/{doc.id}?download=1',
        'pdf_url': f'/documents/pdf/{doc.id}',
    }


def _image_as_pdf(path):
    image = Image.open(path).convert('RGB')
    output = BytesIO()
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
    from reportlab.lib.pagesizes import A4
    page_width, page_height = A4
    image_width, image_height = image.size
    scale = min((page_width - 48) / image_width, (page_height - 48) / image_height)
    draw_width, draw_height = image_width * scale, image_height * scale
    pdf = canvas.Canvas(output, pagesize=A4)
    pdf.drawImage(ImageReader(image), (page_width - draw_width) / 2, (page_height - draw_height) / 2,
                  width=draw_width, height=draw_height, preserveAspectRatio=True, mask='auto')
    pdf.save()
    output.seek(0)
    return output


def _document_contents(doc):
    if (doc.storage_provider or 'local') == 'supabase':
        from services.document_storage import get_object
        raw, mime_type = get_object(doc.file_path)
        return raw, mime_type or doc.mime_type
    path = _document_path(doc)
    if not path:
        return None, None
    with open(path, 'rb') as source:
        return source.read(), doc.mime_type or ALLOWED_DOCUMENTS.get(os.path.splitext(path)[1].lower())


@documents_bp.route('/view/<int:doc_id>')
@login_required
def view_document(doc_id):
    doc = StudentDocument.query.get(doc_id)
    if not doc:
        abort(404)
    student = db.session.get(Student, doc.student_id)
    if not student or not can_access_student(student):
        log_action('UNAUTHORIZED_DOCUMENT_ACCESS', f"User {session.get('username')} attempted access to document #{doc_id}")
        abort(403)

    if (doc.storage_provider or 'local') == 'supabase':
        from services.document_storage import create_signed_url
        try:
            signed_url = create_signed_url(
                doc.file_path, expires_in=60,
                download_name=secure_filename(doc.file_name) if request.args.get('download') == '1' else None,
            )
        except Exception:
            current_app.logger.exception('Could not create a private signed URL for student document %s', doc_id)
            return Response('Document storage is temporarily unavailable.', status=503)
        log_action('DOWNLOAD_DOCUMENT' if request.args.get('download') == '1' else 'VIEW_DOCUMENT',
                   f"Document #{doc_id} ({doc.doc_type}) accessed by {session.get('username')}")
        return redirect(signed_url, code=302)

    path = _document_path(doc)
    if not path:
        current_app.logger.error('Document %s points to a missing or out-of-storage file', doc_id)
        abort(404)
    log_action('DOWNLOAD_DOCUMENT' if request.args.get('download') == '1' else 'VIEW_DOCUMENT',
               f"Document #{doc_id} ({doc.doc_type}) accessed by {session.get('username')}")
    mimetype = doc.mime_type or ALLOWED_DOCUMENTS.get(os.path.splitext(path)[1].lower(), 'application/octet-stream')
    return send_file(path, mimetype=mimetype, as_attachment=request.args.get('download') == '1',
                     download_name=secure_filename(doc.file_name or os.path.basename(path)))


@documents_bp.route('/student/<int:student_id>')
@login_required
def student_documents(student_id):
    student = db.session.get(Student, student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404
    if not can_access_student(student):
        abort(403)
    docs = StudentDocument.query.filter_by(student_id=student.id).order_by(StudentDocument.uploaded_at.desc()).all()
    return jsonify({'success': True, 'documents': [_document_payload(doc) for doc in docs]})


@documents_bp.route('/student/<int:student_id>/upload', methods=['POST'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def upload_student_document(student_id):
    student = db.session.get(Student, student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404
    if not can_access_student(student, allow_upload=True):
        return jsonify({'success': False, 'message': 'You are not authorized to upload documents for this student.'}), 403

    uploaded = request.files.get('file')
    if not uploaded or not uploaded.filename:
        return jsonify({'success': False, 'message': 'Choose a PDF, JPG, JPEG, or PNG file.'}), 400
    original_name = secure_filename(uploaded.filename)[:150]
    extension = os.path.splitext(original_name)[1].lower()
    if extension not in ALLOWED_DOCUMENTS:
        return jsonify({'success': False, 'message': 'Unsupported format. Upload PDF, JPG, JPEG, or PNG.'}), 400

    contents = uploaded.stream.read(MAX_DOCUMENT_SIZE + 1)
    if not contents:
        return jsonify({'success': False, 'message': 'The selected file is empty.'}), 400
    if len(contents) > MAX_DOCUMENT_SIZE:
        return jsonify({'success': False, 'message': 'File exceeds the 16 MB upload limit.'}), 413

    # Verify the actual file signature/content rather than trusting the browser MIME type.
    if extension == '.pdf':
        valid_content = contents[:1024].lstrip().startswith(b'%PDF-')
    else:
        try:
            image = Image.open(BytesIO(contents))
            valid_content = image.format in ({'JPEG'} if extension in ('.jpg', '.jpeg') else {'PNG'})
            image.verify()
        except (UnidentifiedImageError, OSError, ValueError):
            valid_content = False
    if not valid_content:
        return jsonify({'success': False, 'message': 'The file content does not match its extension or is damaged.'}), 400

    digest = hashlib.sha256(contents).hexdigest()
    duplicate = StudentDocument.query.filter_by(student_id=student.id, sha256=digest).first()
    if duplicate:
        return jsonify({'success': True, 'duplicate': True, 'document': _document_payload(duplicate),
                        'message': 'This file is already stored for the student.'}), 200

    category = (request.form.get('category') or request.form.get('doc_type') or 'Other Documents').strip()[:80]
    label = (request.form.get('name') or '').strip()[:150] or original_name
    academic_year = (request.form.get('academic_year') or '').strip()[:50] or None
    semester_raw = (request.form.get('semester') or '').strip()
    try:
        semester = int(semester_raw) if semester_raw else None
        if semester is not None and not 1 <= semester <= 8:
            raise ValueError
    except ValueError:
        return jsonify({'success': False, 'message': 'Semester must be between 1 and 8.'}), 400

    relative_dir = os.path.join('student-documents', str(student.id))
    safe_storage_name = f'{uuid.uuid4().hex}{extension}'
    storage_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], relative_dir)
    from services.document_storage import supabase_configured, put_object, delete_object
    storage_provider = 'local'
    destination = None
    if supabase_configured():
        storage_provider = 'supabase'
        relative_dir = os.path.join('students', str(student.id))
        stored_path = f'{relative_dir.replace(os.sep, "/")}/{safe_storage_name}'
        try:
            put_object(stored_path, contents, ALLOWED_DOCUMENTS[extension])
        except Exception as exc:
            current_app.logger.exception('Supabase Storage rejected student document upload')
            return jsonify({'success': False, 'message': f'Upload failed: {exc}'}), 502
    else:
        os.makedirs(storage_dir, exist_ok=True)
        destination = os.path.join(storage_dir, safe_storage_name)
        stored_path = os.path.join(relative_dir, safe_storage_name)
        with open(destination, 'xb') as target:
            target.write(contents)

    doc = StudentDocument(
        student_id=student.id,
        doc_type=category,
        category=category,
        description=(request.form.get('description') or '').strip()[:4000] or None,
        semester=semester,
        academic_year=academic_year,
        file_path=stored_path,
        file_name=label,
        uploaded_by_id=session.get('user_id'),
        file_size=len(contents),
        mime_type=ALLOWED_DOCUMENTS[extension],
        file_format=extension.lstrip('.').upper(),
        sha256=digest,
        storage_provider=storage_provider,
    )
    try:
        db.session.add(doc)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        if destination:
            try:
                os.remove(destination)
            except OSError:
                pass
        elif storage_provider == 'supabase':
            try:
                delete_object(stored_path)
            except Exception:
                current_app.logger.exception('Could not clean up orphaned Supabase document upload')
        current_app.logger.exception('Could not save metadata for uploaded student document')
        return jsonify({'success': False, 'message': 'The file was received, but its record could not be saved. Please retry.'}), 500

    log_action('UPLOAD_STUDENT_DOCUMENT', f"Uploaded document #{doc.id} for student {student.register_no}")
    return jsonify({'success': True, 'document': _document_payload(doc), 'message': 'Document uploaded successfully.'}), 201


@documents_bp.route('/<int:doc_id>/replace', methods=['POST'])
@login_required
def replace_student_document(doc_id):
    doc = db.session.get(StudentDocument, doc_id)
    if not doc:
        return jsonify({'success': False, 'message': 'Document not found.'}), 404
    student = db.session.get(Student, doc.student_id)
    if not student or not can_access_student(student, allow_upload=True):
        log_action('UNAUTHORIZED_DOCUMENT_REPLACE', f"User {session.get('username')} attempted replace on document #{doc_id}")
        return jsonify({'success': False, 'message': 'Unauthorized to replace this document.'}), 403

    file = request.files.get('file')
    if not file or not file.filename:
        return jsonify({'success': False, 'message': 'Please choose a replacement file.'}), 400

    original_name = secure_filename(file.filename)
    ext = os.path.splitext(original_name)[1].lower()
    if ext not in ALLOWED_DOCUMENTS:
        return jsonify({'success': False, 'message': 'Unsupported file format. Allowed: PDF, JPG, PNG, DOC, DOCX, XLS, XLSX.'}), 400

    payload = file.read()
    file_size = len(payload)
    if file_size == 0:
        return jsonify({'success': False, 'message': 'Uploaded file is empty.'}), 400
    if file_size > 16 * 1024 * 1024:
        return jsonify({'success': False, 'message': 'File size exceeds 16 MB limit.'}), 400

    from services.document_storage import supabase_configured, put_object, delete_object
    mime_type = file.mimetype or ALLOWED_DOCUMENTS[ext]
    sha256 = hashlib.sha256(payload).hexdigest()
    storage_name = f"student_{student.id}_{uuid.uuid4().hex[:12]}{ext}"

    old_provider = doc.storage_provider or 'local'
    old_path = _document_path(doc) if old_provider != 'supabase' else doc.file_path

    destination = None
    if supabase_configured():
        stored_path = f"students/{student.id}/{storage_name}"
        storage_provider = 'supabase'
        try:
            put_object(stored_path, payload, content_type=mime_type)
        except Exception:
            current_app.logger.exception('Supabase document replace failed')
            return jsonify({'success': False, 'message': 'Document storage is temporarily unavailable.'}), 503
    else:
        rel_dir = os.path.join('student_documents', str(student.id))
        abs_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], rel_dir)
        os.makedirs(abs_dir, exist_ok=True)
        stored_path = os.path.join(rel_dir, storage_name)
        destination = os.path.join(current_app.config['UPLOAD_FOLDER'], stored_path)
        storage_provider = 'local'
        with open(destination, 'wb') as out_f:
            out_f.write(payload)

    doc.file_path = stored_path
    doc.file_name = original_name
    doc.file_size = file_size
    doc.mime_type = mime_type
    doc.file_format = ext.lstrip('.').upper()
    doc.sha256 = sha256
    doc.storage_provider = storage_provider
    doc.uploaded_by_id = session.get('user_id')
    doc.uploaded_at = datetime.utcnow()
    if request.form.get('description') is not None:
        doc.description = (request.form.get('description') or '').strip() or doc.description

    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        if destination and os.path.exists(destination):
            try:
                os.remove(destination)
            except OSError:
                pass
        elif storage_provider == 'supabase':
            try:
                delete_object(stored_path)
            except Exception:
                pass
        return jsonify({'success': False, 'message': 'Failed to update document metadata.'}), 500

    # Clean up old file
    if old_path:
        if old_provider == 'supabase':
            try:
                delete_object(old_path)
            except Exception:
                current_app.logger.warning('Could not delete old Supabase object %s', old_path)
        elif os.path.isfile(old_path):
            try:
                os.remove(old_path)
            except OSError:
                pass

    log_action('REPLACE_STUDENT_DOCUMENT', f"Replaced document #{doc.id} for student {student.register_no}")
    return jsonify({'success': True, 'document': _document_payload(doc), 'message': 'Document replaced successfully.'})


@documents_bp.route('/<int:doc_id>/delete', methods=['POST', 'DELETE'])
@login_required
def delete_student_document(doc_id):
    doc = db.session.get(StudentDocument, doc_id)
    if not doc:
        return jsonify({'success': False, 'message': 'Document not found.'}), 404
    student = db.session.get(Student, doc.student_id)
    if not student or not can_access_student(student, allow_upload=True):
        log_action('UNAUTHORIZED_DOCUMENT_DELETE', f"User {session.get('username')} attempted delete on document #{doc_id}")
        return jsonify({'success': False, 'message': 'Unauthorized to delete this document.'}), 403

    provider = doc.storage_provider or 'local'
    old_path = _document_path(doc) if provider != 'supabase' else doc.file_path

    try:
        db.session.delete(doc)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({'success': False, 'message': 'Failed to delete document record.'}), 500

    if old_path:
        if provider == 'supabase':
            from services.document_storage import delete_object
            try:
                delete_object(old_path)
            except Exception:
                current_app.logger.warning('Could not delete Supabase object %s', old_path)
        elif os.path.isfile(old_path):
            try:
                os.remove(old_path)
            except OSError:
                pass

    log_action('DELETE_STUDENT_DOCUMENT', f"Deleted document #{doc_id} for student {student.register_no}")
    return jsonify({'success': True, 'message': 'Document deleted successfully.'})


@documents_bp.route('/pdf/<int:doc_id>')
@login_required
def download_document_pdf(doc_id):
    doc = StudentDocument.query.get(doc_id)
    if not doc:
        abort(404)
    student = db.session.get(Student, doc.student_id)
    if not student or not can_access_student(student):
        abort(403)
    path = _document_path(doc)
    contents, _mime = _document_contents(doc)
    if contents is None:
        abort(404)
    ext = os.path.splitext(doc.file_name or doc.file_path)[1].lower()
    if ext == '.pdf':
        return send_file(BytesIO(contents), mimetype='application/pdf', as_attachment=True,
                         download_name=f'{os.path.splitext(secure_filename(doc.file_name))[0]}.pdf')
    if ext not in ('.jpg', '.jpeg', '.png'):
        abort(415)
    pdf_stream = _image_as_pdf(BytesIO(contents))
    return send_file(pdf_stream, mimetype='application/pdf', as_attachment=True,
                     download_name=f'{os.path.splitext(secure_filename(doc.file_name))[0]}.pdf')


@documents_bp.route('/student/<int:student_id>/combined.pdf')
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def combined_student_documents(student_id):
    student = db.session.get(Student, student_id)
    if not student:
        abort(404)
    if not can_access_student(student):
        abort(403)
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for doc in StudentDocument.query.filter_by(student_id=student.id).order_by(StudentDocument.uploaded_at.asc()).all():
        contents, _mime = _document_contents(doc)
        if contents is None:
            continue
        ext = os.path.splitext(doc.file_name or doc.file_path)[1].lower()
        if ext == '.pdf':
            reader = PdfReader(BytesIO(contents))
            for page in reader.pages:
                writer.add_page(page)
        elif ext in ('.jpg', '.jpeg', '.png'):
            reader = PdfReader(_image_as_pdf(BytesIO(contents)))
            for page in reader.pages:
                writer.add_page(page)
    if not writer.pages:
        return jsonify({'success': False, 'message': 'There are no readable documents to combine.'}), 404
    output = BytesIO()
    writer.write(output)
    output.seek(0)
    log_action('DOWNLOAD_COMBINED_STUDENT_DOCUMENTS', f"Combined documents for student {student.register_no}")
    return send_file(output, mimetype='application/pdf', as_attachment=True,
                     download_name=f'{secure_filename(student.register_no)}_documents.pdf')


@documents_bp.route('/reveal-aadhaar/<int:student_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def reveal_aadhaar(student_id):
    student = Student.query.get(student_id)
    if not student:
        abort(404)

    if not student.aadhaar_no:
        return {'success': False, 'message': 'Aadhaar record not found.'}, 404
    log_action('REVEAL_AADHAAR', f"Aadhaar number of student {student.register_no} revealed by user {session.get('username')}")
    return {'aadhaar_no': student.aadhaar_no}


@documents_bp.route('/download-attendance-report', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def download_attendance_report():
    """Generate and download attendance report (PDF, Excel, CSV) with strict RBAC."""
    from services.report_service import generate_attendance_report, generate_date_attendance_report

    params = request.form if request.method == 'POST' else request.args
    user_role = (session.get('role') or '').upper()

    requested_dept_id = params.get('department_id') or None
    year_id = params.get('year_id') or None
    section_id = params.get('section_id') or None
    subject_id = params.get('subject_id') or None
    period_number = params.get('period_number') or None
    report_mode = params.get('report_mode', 'period')
    format_type = (params.get('format') or 'csv').lower()

    faculty_obj = None
    if user_role in ['HOD', 'FACULTY']:
        faculty_id = session.get('faculty_id')
        faculty_obj = Faculty.query.get(faculty_id) if faculty_id else Faculty.query.filter_by(user_id=session.get('user_id')).first()
        if not requested_dept_id:
            requested_dept_id = faculty_obj.department_id if faculty_obj else session.get('department_id')

        allowed, err = authorize_attendance_access(
            user_role, faculty_obj, requested_dept_id,
            year_id=year_id, section_id=section_id, subject_id=subject_id
        )
        if not allowed:
            return Response(err or "Forbidden", status=403)

    att_date = params.get('att_date') or params.get('date')
    from_date = params.get('from_date')
    to_date = params.get('to_date')

    if format_type == 'pdf':
        mimetype = 'application/pdf'
    elif format_type in ('excel', 'xlsx'):
        mimetype = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    else:
        mimetype = 'text/csv'

    try:
        if att_date:
            file_stream, filename = generate_date_attendance_report(
                att_date,
                dept_id=requested_dept_id,
                year_id=year_id,
                section_id=section_id,
                subject_id=subject_id,
                period_number=period_number,
                report_mode=report_mode,
                format_type=format_type
            )
            log_action('DOWNLOAD_ATTENDANCE_REPORT', f"Downloaded {report_mode} {format_type.upper()} attendance report for {att_date}")
        else:
            from_d = from_date or '2026-08-01'
            to_d = to_date or '2026-08-31'
            file_stream, filename = generate_attendance_report(
                from_d, to_d,
                dept_id=requested_dept_id,
                year_id=year_id,
                section_id=section_id,
                format_type=format_type
            )
            log_action('DOWNLOAD_ATTENDANCE_REPORT', f"Downloaded attendance report {from_d} to {to_d} ({format_type.upper()})")

        return send_file(file_stream, mimetype=mimetype, as_attachment=True, download_name=filename)
    except ValueError as ve:
        return Response(f"Invalid report parameters: {str(ve)}", status=400)
    except Exception as e:
        return Response(f"Error generating report: {str(e)}", status=500)
