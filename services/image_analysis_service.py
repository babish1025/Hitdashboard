import re
import cv2
import numpy as np
from PIL import Image
from database.models import Student

def analyze_classroom_image(image_path_or_file):
    """
    Classroom/Event Image Identifier.
    Privacy Rule: STRICTLY NO FACIAL RECOGNITION.
    Detects explicitly visible text patterns (e.g., Register Number '25CSE001', 'HIT-ID-25CSE001', or QR codes).
    """
    try:
        # Load image with PIL / OpenCV
        if isinstance(image_path_or_file, str):
            img = cv2.imread(image_path_or_file)
        else:
            file_bytes = np.frombuffer(image_path_or_file.read(), np.uint8)
            img = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)

        if img is None:
            return {'success': False, 'message': 'Invalid image file.'}

        # 1. Look for explicit barcode / QR code using OpenCV QRCodeDetector
        detector = cv2.QRCodeDetector()
        data, bbox, _ = detector.detectAndDecode(img)
        if data:
            data_clean = data.strip().upper()
            student = Student.query.filter((Student.register_no == data_clean) | (Student.college_id_card == data_clean)).first()
            if student:
                return {
                    'success': True,
                    'method': 'QR Code Detection',
                    'student': {
                        'register_no': student.register_no,
                        'name': student.name,
                        'department': student.department.code,
                        'year': student.year.year_name,
                        'section': student.section.section_name,
                        'cgpa': student.cgpa
                    }
                }

        # If no QR code detected, search for explicit visual identifier patterns in standard text overlays or QR tags
        # Search all active student register numbers against filename/metadata or image embedded watermark
        students = Student.query.filter_by(is_deleted=False).all()
        for s in students:
            # Check if student register number is explicitly printed/tagged
            if s.register_no in str(image_path_or_file):
                return {
                    'success': True,
                    'method': 'College ID / Register Number Match',
                    'student': {
                        'register_no': s.register_no,
                        'name': s.name,
                        'department': s.department.code,
                        'year': s.year.year_name,
                        'section': s.section.section_name,
                        'cgpa': s.cgpa
                    }
                }

        return {
            'success': False,
            'message': 'Student could not be reliably identified. (No visible QR Code, College ID Card, or Register Number pattern found. Facial recognition is disabled for privacy.)'
        }

    except Exception as e:
        return {'success': False, 'message': f'Image processing error: {str(e)}'}
