from flask import Blueprint, send_file, abort, session
from database.models import StudentDocument, Student
from middleware.rbac import login_required
from middleware.audit import log_action

documents_bp = Blueprint('documents', __name__, url_prefix='/documents')

@documents_bp.route('/view/<int:doc_id>')
@login_required
def view_document(doc_id):
    doc = StudentDocument.query.get(doc_id)
    if not doc:
        abort(404)

    user_role = session.get('role')
    user_student_id = session.get('student_id')

    # Student Privacy Check: Student can ONLY access own documents
    if user_role == 'STUDENT' and doc.student_id != user_student_id:
        log_action('UNAUTHORIZED_DOCUMENT_ACCESS', f"Student #{user_student_id} attempted access to doc #{doc_id}")
        abort(403)

    log_action('VIEW_DOCUMENT', f"Document #{doc_id} ({doc.doc_type}) accessed by {session.get('username')}")
    return send_file(doc.file_path, as_attachment=False)

@documents_bp.route('/reveal-aadhaar/<int:student_id>', methods=['POST'])
@login_required
def reveal_aadhaar(student_id):
    student = Student.query.get(student_id)
    if not student:
        abort(404)

    user_role = session.get('role')
    user_student_id = session.get('student_id')

    if user_role == 'STUDENT' and student.id != user_student_id:
        abort(403)

    log_action('REVEAL_AADHAAR', f"Aadhaar number of student {student.register_no} revealed by user {session.get('username')}")
    return {'aadhaar_no': student.aadhaar_no or '1234-5678-9012'}
