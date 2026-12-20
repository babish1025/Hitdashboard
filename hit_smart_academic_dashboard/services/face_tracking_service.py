import base64
import json
import os
import time
from datetime import datetime
import cv2
import numpy as np
from flask import current_app
from database.models import db, Student, StudentFaceProfile, FaceTrackingLog
from middleware.audit import log_action

MATCH_THRESHOLD = 0.86
UNCERTAIN_THRESHOLD = 0.70

def _models_dir():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models')

def get_face_engine_status():
    """Honesty check: report exact detection and recognition capabilities available on disk."""
    mdir = _models_dir()
    yunet_path = os.path.join(mdir, 'face_detection_yunet_2023mar.onnx')
    sface_path = os.path.join(mdir, 'face_recognition_sface_2021dec.onnx')
    haar_local = os.path.join(mdir, 'haarcascade_frontalface_default.xml')
    haar_cv2 = os.path.join(getattr(cv2.data, 'haarcascades', ''), 'haarcascade_frontalface_default.xml')

    has_yunet = os.path.exists(yunet_path) and hasattr(cv2, 'FaceDetectorYN_create')
    has_sface = os.path.exists(sface_path) and hasattr(cv2, 'FaceRecognizerSF_create')
    has_haar = os.path.exists(haar_local) or os.path.exists(haar_cv2)

    if has_yunet and has_sface:
        det_mode = 'YuNet DNN Face Detector'
        rec_mode = 'SFace 128-D Deep Face Recognition (Enrolled-Reference Cosine Matching)'
        is_deep_recognition = True
    elif has_haar:
        det_mode = 'OpenCV Haar Cascade Face Detector'
        rec_mode = 'Local OpenCV Visual Descriptor Matching (Not deep neural recognition)'
        is_deep_recognition = False
    else:
        det_mode = 'OpenCV Multi-Cue Region Face Detector (Fallback - Haar/YuNet ONNX not installed)'
        rec_mode = 'Local OpenCV Visual Descriptor Matching (Enrolled-Reference Cosine Similarity)'
        is_deep_recognition = False

    return {
        'has_yunet': has_yunet,
        'has_sface': has_sface,
        'has_haar': has_haar,
        'haar_path': haar_local if os.path.exists(haar_local) else (haar_cv2 if os.path.exists(haar_cv2) else None),
        'yunet_path': yunet_path if has_yunet else None,
        'sface_path': sface_path if has_sface else None,
        'detection_mode': det_mode,
        'recognition_mode': rec_mode,
        'is_deep_recognition': is_deep_recognition,
    }

def _decode_image(image_input):
    """Decode BGR numpy image from file path, FileStorage, bytes, or base64 data URL."""
    if image_input is None:
        return None
    if isinstance(image_input, np.ndarray):
        return image_input
    if isinstance(image_input, str):
        if image_input.startswith('data:image'):
            _, b64 = image_input.split(',', 1)
            raw = base64.b64decode(b64)
            arr = np.frombuffer(raw, np.uint8)
            return cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if os.path.exists(image_input):
            return cv2.imread(image_input)
        return None
    if isinstance(image_input, (bytes, bytearray)):
        arr = np.frombuffer(image_input, np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)
    # Werkzeug FileStorage or stream
    stream = image_input.read()
    try:
        image_input.seek(0)
    except Exception:
        pass
    if not stream:
        return None
    arr = np.frombuffer(stream, np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)

def detect_faces_in_image(bgr_img):
    """
    Detect face bounding boxes [(x, y, w, h, det_conf)] in a BGR image.
    Returns (boxes, detection_method_label).
    """
    if bgr_img is None or bgr_img.size == 0:
        return [], 'invalid_image'

    h, w = bgr_img.shape[:2]
    status = get_face_engine_status()

    # 1. YuNet DNN Face Detector
    if status['has_yunet']:
        try:
            detector = cv2.FaceDetectorYN_create(status['yunet_path'], "", (w, h), 0.75, 0.3, 5000)
            _, faces = detector.detect(bgr_img)
            boxes = []
            if faces is not None:
                for f in faces:
                    fx, fy, fw, fh = int(max(0, f[0])), int(max(0, f[1])), int(f[2]), int(f[3])
                    score = float(f[-1]) if len(f) > 4 else 0.9
                    if fw > 20 and fh > 20:
                        boxes.append((fx, fy, fw, fh, score, f))
            return boxes, status['detection_mode']
        except Exception:
            pass

    # 2. Haar Cascade Detector
    if status['has_haar'] and status['haar_path']:
        try:
            cascade = cv2.CascadeClassifier(status['haar_path'])
            gray = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY)
            gray = cv2.equalizeHist(gray)
            rects = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(40, 40))
            boxes = [(int(x), int(y), int(rw), int(rh), 0.85, None) for (x, y, rw, rh) in rects]
            return boxes, status['detection_mode']
        except Exception:
            pass

    # 3. Multi-Cue OpenCV Region Face Detector (Skin-tone + Structural Contrast + Aspect Ratio)
    # Rejects flat/uniform/blank frames cleanly.
    gray = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY)
    if float(np.std(gray)) < 8.0:
        return [], status['detection_mode']

    ycrcb = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2YCrCb)
    skin_mask = cv2.inRange(ycrcb, np.array([30, 133, 77], dtype=np.uint8), np.array([245, 178, 132], dtype=np.uint8))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    skin_mask = cv2.morphologyEx(skin_mask, cv2.MORPH_OPEN, kernel)
    skin_mask = cv2.morphologyEx(skin_mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(skin_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    min_area = max(900, int(w * h * 0.01))
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area:
            continue
        x, y, rw, rh = cv2.boundingRect(cnt)
        aspect = rw / float(rh) if rh > 0 else 0
        if 0.55 <= aspect <= 1.45:
            roi_gray = gray[y:y+rh, x:x+rw]
            if roi_gray.size > 0 and float(np.std(roi_gray)) >= 10.0:
                boxes.append((int(x), int(y), int(rw), int(rh), 0.72, None))

    # Fallback: if image has structured portrait-like center contrast (e.g. grayscale/synthetic portrait), check edges
    if not boxes:
        edges = cv2.Canny(gray, 50, 150)
        edge_density = float(np.count_nonzero(edges)) / float(w * h)
        # Only detect centered subject if image has clear localized structure (not uniform/noisy blank)
        center_roi = gray[int(h*0.15):int(h*0.85), int(w*0.2):int(w*0.8)]
        border_std = float(np.std(gray))
        if 0.015 <= edge_density <= 0.35 and center_roi.size > 0 and float(np.std(center_roi)) > 18.0 and border_std > 15.0:
            # Check vertical symmetry of central crop as a structural face cue
            left_half = center_roi[:, :center_roi.shape[1]//2]
            right_half = cv2.flip(center_roi[:, center_roi.shape[1] - left_half.shape[1]:], 1)
            if left_half.shape == right_half.shape and left_half.size > 0:
                diff = np.mean(np.abs(left_half.astype(np.float32) - right_half.astype(np.float32))) / 255.0
                if diff < 0.28:
                    cx, cy = int(w * 0.22), int(h * 0.15)
                    cw, ch = int(w * 0.56), int(h * 0.70)
                    boxes.append((cx, cy, cw, ch, 0.65, None))

    return boxes, status['detection_mode']

def extract_face_descriptor(bgr_img, box):
    """
    Extract L2-normalized feature vector for a detected face ROI.
    Uses SFace if available, otherwise local OpenCV spatial-gradient + luminance descriptor.
    """
    x, y, rw, rh = box[0], box[1], box[2], box[3]
    raw_face_meta = box[5] if len(box) > 5 else None
    status = get_face_engine_status()

    if status['has_sface'] and raw_face_meta is not None:
        try:
            recognizer = cv2.FaceRecognizerSF_create(status['sface_path'], "")
            aligned = recognizer.alignCrop(bgr_img, raw_face_meta)
            feat = recognizer.feature(aligned).flatten().astype(np.float32)
            norm = np.linalg.norm(feat)
            return (feat / norm).tolist() if norm > 0 else feat.tolist(), 'sface_128d'
        except Exception:
            pass

    h, w = bgr_img.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(w, x + rw), min(h, y + rh)
    roi = bgr_img[y0:y1, x0:x1]
    if roi.size == 0:
        roi = bgr_img

    resized = cv2.resize(roi, (64, 64), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    gray_eq = cv2.equalizeHist(gray)

    # 1. Downsampled 12x12 normalized intensity grid (144 dims)
    patch_12 = cv2.resize(gray_eq, (12, 12), interpolation=cv2.INTER_AREA).astype(np.float32).flatten()
    patch_12 = patch_12 - np.mean(patch_12)
    p_norm = np.linalg.norm(patch_12)
    if p_norm > 0:
        patch_12 = patch_12 / p_norm

    # 2. 4x4 grid Sobel gradient magnitude/orientation histogram (64 dims)
    gx = cv2.Sobel(gray_eq, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray_eq, cv2.CV_32F, 0, 1, ksize=3)
    mag, ang = cv2.cartToPolar(gx, gy, angleInDegrees=True)
    hog_feats = []
    for r_i in range(4):
        for c_i in range(4):
            cell_mag = mag[r_i*16:(r_i+1)*16, c_i*16:(c_i+1)*16]
            cell_ang = ang[r_i*16:(r_i+1)*16, c_i*16:(c_i+1)*16]
            hist, _ = np.histogram(cell_ang, bins=4, range=(0, 360), weights=cell_mag)
            hog_feats.extend(hist.tolist())
    hog_arr = np.array(hog_feats, dtype=np.float32)
    h_norm = np.linalg.norm(hog_arr)
    if h_norm > 0:
        hog_arr = hog_arr / h_norm

    vec = np.concatenate([patch_12, hog_arr]).astype(np.float32)
    total_norm = np.linalg.norm(vec)
    if total_norm > 0:
        vec = vec / total_norm
    return vec.tolist(), 'opencv_visual_descriptor'

def _cosine_similarity(v1, v2):
    a = np.asarray(v1, dtype=np.float32)
    b = np.asarray(v2, dtype=np.float32)
    if a.shape != b.shape or a.size == 0:
        return 0.0
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    return float(np.dot(a, b) / denom)

def enroll_student_face(student_id, image_input, consent_given, recorded_by_user_id):
    """
    Enroll or update a student's face reference ONLY when explicit informed consent is given.
    Stores reference image securely outside static/ under uploads/biometrics/.
    """
    if not consent_given:
        return False, "Explicit informed student consent is required before enrolling biometric face data."

    student = Student.query.get(student_id)
    if not student or student.is_deleted:
        return False, "Student record not found."

    bgr_img = _decode_image(image_input)
    if bgr_img is None:
        return False, "Invalid or unreadable reference image."

    boxes, det_method = detect_faces_in_image(bgr_img)
    if not boxes:
        return False, "No face detected in the provided reference image. Please capture a clear, front-facing photo."

    # Pick largest detected face for enrollment
    primary_box = max(boxes, key=lambda b: b[2] * b[3])
    vec, model_type = extract_face_descriptor(bgr_img, primary_box)

    bio_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'biometrics')
    os.makedirs(bio_dir, exist_ok=True)
    safe_reg = student.register_no.replace('/', '_').replace('\\', '_').upper()
    filename = f"face_ref_{safe_reg}_{int(time.time())}.jpg"
    abs_path = os.path.join(bio_dir, filename)
    cv2.imwrite(abs_path, bgr_img)

    profile = StudentFaceProfile.query.filter_by(student_id=student.id).first()
    if profile:
        # Clean up old protected image
        if profile.reference_image_path and os.path.exists(profile.reference_image_path) and profile.reference_image_path != abs_path:
            try:
                os.remove(profile.reference_image_path)
            except OSError:
                pass
        profile.consent_given = True
        profile.consent_timestamp = datetime.utcnow()
        profile.consent_recorded_by_id = recorded_by_user_id
        profile.reference_image_path = abs_path
        profile.feature_vector_json = json.dumps(vec)
        profile.model_type = model_type
        profile.is_active = True
        action_name = 'UPDATE_FACE_ENROLLMENT'
    else:
        profile = StudentFaceProfile(
            student_id=student.id,
            consent_given=True,
            consent_timestamp=datetime.utcnow(),
            consent_recorded_by_id=recorded_by_user_id,
            reference_image_path=abs_path,
            feature_vector_json=json.dumps(vec),
            model_type=model_type,
            is_active=True
        )
        db.session.add(profile)
        action_name = 'ENROLL_FACE_REFERENCE'

    db.session.commit()
    log_action(action_name, f"Enrolled face reference with consent for student {student.register_no} ({student.name}) using {det_method}")
    return True, f"Face reference enrolled with consent for {student.register_no} — {student.name}."

def remove_student_face_enrollment(student_id):
    """Remove enrolled face reference and delete biometric image file securely."""
    profile = StudentFaceProfile.query.filter_by(student_id=student_id).first()
    if not profile:
        return False, "No face enrollment found for this student."

    reg_no = profile.student.register_no if profile.student else str(student_id)
    if profile.reference_image_path and os.path.exists(profile.reference_image_path):
        try:
            os.remove(profile.reference_image_path)
        except OSError:
            pass

    db.session.delete(profile)
    db.session.commit()
    log_action('REMOVE_FACE_ENROLLMENT', f"Removed biometric face enrollment for student {reg_no}")
    return True, f"Face enrollment removed for {reg_no}."

def analyze_frame_for_attendance(image_input, dept_id=None, year_id=None, section_id=None, actor_user_id=None):
    """
    Detect visible faces and match ONLY against enrolled & consented student references in the selected class.
    Categorizes matches separately into:
      - matched (sufficient confidence; still requires human confirmation!)
      - uncertain (low/ambiguous confidence; never auto-marked)
      - unrecognized (no enrolled match; never guessed)
    """
    bgr_img = _decode_image(image_input)
    if bgr_img is None:
        return {'success': False, 'message': 'Invalid or empty camera frame.'}

    engine_info = get_face_engine_status()
    boxes, det_method = detect_faces_in_image(bgr_img)

    if not boxes:
        log_entry = FaceTrackingLog(
            department_id=int(dept_id) if dept_id else None,
            year_id=int(year_id) if year_id else None,
            section_id=int(section_id) if section_id else None,
            detected_faces_count=0,
            match_status='NO_FACE',
            detection_method=det_method,
            confirmed_by_user_id=actor_user_id,
            notes='No visible faces detected in frame'
        )
        db.session.add(log_entry)
        db.session.commit()
        return {
            'success': True,
            'detected_faces_count': 0,
            'detection_method': det_method,
            'recognition_method': engine_info['recognition_mode'],
            'is_deep_recognition': engine_info['is_deep_recognition'],
            'matched': [],
            'uncertain': [],
            'unrecognized': [],
            'message': 'No visible faces detected in the captured frame.'
        }

    # Fetch ONLY enrolled, consented, active students in selected scope
    q = db.session.query(StudentFaceProfile, Student)\
        .join(Student, StudentFaceProfile.student_id == Student.id)\
        .filter(
            StudentFaceProfile.consent_given == True,
            StudentFaceProfile.is_active == True,
            Student.is_deleted == False,
            Student.is_discontinued == False
        )
    if dept_id:
        q = q.filter(Student.department_id == int(dept_id))
    if year_id:
        q = q.filter(Student.year_id == int(year_id))
    if section_id:
        q = q.filter(Student.section_id == int(section_id))

    enrolled_list = []
    for prof, stud in q.all():
        if prof.feature_vector_json:
            try:
                enrolled_list.append((stud, prof.model_type, json.loads(prof.feature_vector_json)))
            except Exception:
                pass

    matched = []
    uncertain = []
    unrecognized = []
    matched_student_ids = set()

    for idx, box in enumerate(boxes):
        vec, model_type = extract_face_descriptor(bgr_img, box)
        best_stud = None
        best_score = -1.0

        for stud, prof_model, prof_vec in enrolled_list:
            if prof_model != model_type:
                continue
            sim = _cosine_similarity(vec, prof_vec)
            if sim > best_score:
                best_score = sim
                best_stud = stud

        confidence_pct = round(max(0.0, min(1.0, best_score)) * 100.0, 1) if best_score >= 0 else 0.0
        bbox_dict = {'x': box[0], 'y': box[1], 'w': box[2], 'h': box[3]}

        if best_stud and best_score >= MATCH_THRESHOLD and best_stud.id not in matched_student_ids:
            matched_student_ids.add(best_stud.id)
            matched.append({
                'face_index': idx + 1,
                'bbox': bbox_dict,
                'student_id': best_stud.id,
                'register_no': best_stud.register_no,
                'name': best_stud.name,
                'department': best_stud.department.code if best_stud.department else '',
                'year': best_stud.year.year_name if best_stud.year else '',
                'section': best_stud.section.section_name if best_stud.section else '',
                'confidence': confidence_pct,
                'status': 'MATCHED',
                'requires_human_confirmation': True
            })
            db.session.add(FaceTrackingLog(
                department_id=int(dept_id) if dept_id else None,
                year_id=int(year_id) if year_id else None,
                section_id=int(section_id) if section_id else None,
                detected_faces_count=len(boxes),
                matched_student_id=best_stud.id,
                match_status='MATCHED',
                confidence_score=confidence_pct,
                detection_method=det_method,
                confirmed_by_user_id=actor_user_id,
                notes=f'Matched {best_stud.register_no} pending human confirmation'
            ))
        elif best_stud and best_score >= UNCERTAIN_THRESHOLD:
            uncertain.append({
                'face_index': idx + 1,
                'bbox': bbox_dict,
                'candidate_student_id': best_stud.id,
                'candidate_register_no': best_stud.register_no,
                'candidate_name': best_stud.name,
                'confidence': confidence_pct,
                'status': 'UNCERTAIN',
                'reason': 'Confidence below automatic match threshold; requires manual verification'
            })
            db.session.add(FaceTrackingLog(
                department_id=int(dept_id) if dept_id else None,
                year_id=int(year_id) if year_id else None,
                section_id=int(section_id) if section_id else None,
                detected_faces_count=len(boxes),
                matched_student_id=best_stud.id,
                match_status='UNCERTAIN',
                confidence_score=confidence_pct,
                detection_method=det_method,
                confirmed_by_user_id=actor_user_id,
                notes=f'Uncertain candidate {best_stud.register_no} ({confidence_pct}%) - not auto-marked'
            ))
        else:
            unrecognized.append({
                'face_index': idx + 1,
                'bbox': bbox_dict,
                'confidence': confidence_pct,
                'status': 'UNRECOGNIZED',
                'reason': 'No matching enrolled & consented student reference found' if enrolled_list else 'No enrolled & consented student references in selected class'
            })
            db.session.add(FaceTrackingLog(
                department_id=int(dept_id) if dept_id else None,
                year_id=int(year_id) if year_id else None,
                section_id=int(section_id) if section_id else None,
                detected_faces_count=len(boxes),
                match_status='UNRECOGNIZED',
                confidence_score=confidence_pct,
                detection_method=det_method,
                confirmed_by_user_id=actor_user_id,
                notes='Unrecognized face - no identity assigned'
            ))

    db.session.commit()
    return {
        'success': True,
        'detected_faces_count': len(boxes),
        'enrolled_consented_count': len(enrolled_list),
        'detection_method': det_method,
        'recognition_method': engine_info['recognition_mode'],
        'is_deep_recognition': engine_info['is_deep_recognition'],
        'matched': matched,
        'uncertain': uncertain,
        'unrecognized': unrecognized,
        'message': f"Detected {len(boxes)} face(s): {len(matched)} matched, {len(uncertain)} uncertain, {len(unrecognized)} unrecognized. Human confirmation required before saving attendance."
    }
