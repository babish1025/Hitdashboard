/**
 * HIT Smart Academic Dashboard - Comprehensive Student Edit Modal Manager
 * Supports 6-tab navigation, change diff tracking, photo uploads, address sync, and safe API submission.
 */

(function () {
    'use strict';

    let originalData = null;
    let currentStudentId = null;
    let initialAadhaar = '';
    let isAadhaarRevealed = false;
    let isSubmitting = false;

    // Open the Edit Modal for a given student ID
    window.openMasterEditStudentModal = function (studentId) {
        if (!studentId) return;
        currentStudentId = studentId;

        const modalEl = document.getElementById('masterEditStudentModal');
        if (!modalEl) return;

        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);

        // Reset form & states
        resetEditForm();
        showEditLoading(true);
        modal.show();

        // Fetch complete student data from full-details API
        fetch(`/api/admin/students/${studentId}/full-details`)
            .then(res => {
                if (!res.ok) throw new Error('Failed to load student details');
                return res.json();
            })
            .then(data => {
                if (!data || !data.student) {
                    throw new Error('Invalid student data returned from server');
                }
                originalData = JSON.parse(JSON.stringify(data));
                populateEditForm(data);
                showEditLoading(false);
                updateChangeSummary();
            })
            .catch(err => {
                showEditLoading(false);
                showEditError('Error loading student details: ' + err.message);
            });
    };

    function resetEditForm() {
        const form = document.getElementById('masterEditStudentForm');
        if (form) form.reset();

        document.getElementById('edit_remove_photo_flag').value = '0';
        document.getElementById('edit_photo_preview_img').src = '';
        document.getElementById('edit_photo_preview_img').classList.add('d-none');
        document.getElementById('edit_photo_initials').classList.remove('d-none');
        document.getElementById('edit_photo_input').value = '';

        // Reset to first tab
        const firstTabBtn = document.querySelector('#editStudentTabs button[data-bs-target="#tab-edit-basic"]');
        if (firstTabBtn) {
            bootstrap.Tab.getOrCreateInstance(firstTabBtn).show();
        }

        isAadhaarRevealed = false;
        const aadhField = document.getElementById('edit_aadhaar_no');
        if (aadhField) {
            aadhField.type = 'password';
        }
        const aadhBtn = document.getElementById('btn_edit_reveal_aadhaar');
        if (aadhBtn) {
            aadhBtn.innerHTML = '<i class="bi bi-eye"></i>';
        }

        document.getElementById('edit_modal_error_alert').classList.add('d-none');
        document.getElementById('edit_modal_success_alert').classList.add('d-none');
    }

    function showEditLoading(isLoading) {
        const spinner = document.getElementById('edit_modal_loading_spinner');
        const body = document.getElementById('edit_modal_content_body');
        const saveBtn = document.getElementById('btn_save_student_changes');

        if (isLoading) {
            if (spinner) spinner.classList.remove('d-none');
            if (body) body.classList.add('d-none');
            if (saveBtn) saveBtn.disabled = true;
        } else {
            if (spinner) spinner.classList.add('d-none');
            if (body) body.classList.remove('d-none');
            if (saveBtn) saveBtn.disabled = false;
        }
    }

    function showEditError(msg) {
        const alert = document.getElementById('edit_modal_error_alert');
        if (alert) {
            alert.innerText = msg;
            alert.classList.remove('d-none');
        }
    }

    function populateEditForm(data) {
        const st = data.student || {};
        const pers = data.personal || {};
        const par = data.family || data.parents || {};
        const cont = data.contact || {};
        const addr = data.address || {};
        const acad = data.academic || {};

        // Header
        document.getElementById('editModalHeaderReg').innerText = st.register_no || '--';
        document.getElementById('editModalHeaderName').innerText = `· ${st.name || ''}`;

        // Hidden ID
        document.getElementById('edit_student_id').value = st.id;

        // Photo
        if (st.photo_url) {
            document.getElementById('edit_photo_preview_img').src = st.photo_url;
            document.getElementById('edit_photo_preview_img').classList.remove('d-none');
            document.getElementById('edit_photo_initials').classList.add('d-none');
        } else {
            document.getElementById('edit_photo_preview_img').classList.add('d-none');
            document.getElementById('edit_photo_initials').innerText = st.initials || 'ST';
            document.getElementById('edit_photo_initials').classList.remove('d-none');
        }

        // Tab 1: Basic & Profile
        setVal('edit_name', st.name);
        setVal('edit_register_no', st.register_no);
        setVal('edit_department_id', st.department_id);
        setVal('edit_degree', acad.degree);
        setVal('edit_admission_year', acad.admission_year);
        setVal('edit_academic_year_label', acad.academic_year);
        setVal('edit_year_id', acad.year_id);
        setVal('edit_semester', acad.semester);
        setVal('edit_section_id', acad.section_id);
        setVal('edit_student_type', pers.residence);
        setVal('edit_status', st.status);

        // Tab 2: Personal
        setVal('edit_dob', pers.dob || '');
        setVal('edit_gender', pers.gender);
        setVal('edit_blood_group', pers.blood_group);
        setVal('edit_community', pers.community);
        setVal('edit_quota', pers.quota);
        setVal('edit_native_place', pers.native_place || '');

        const isHostel = (pers.residence || '').toLowerCase() === 'hosteller';
        setVal('edit_hostel_name', isHostel ? pers.hostel_name : '');
        setVal('edit_room_no', isHostel ? pers.room_no : '');
        toggleHostelFields(isHostel);

        initialAadhaar = '';
        setVal('edit_aadhaar_no', initialAadhaar);

        // Tab 3: Contact & Family
        setVal('edit_mobile', cont.phone || st.mobile || '');
        setVal('edit_whatsapp', cont.whatsapp || st.whatsapp || '');
        setVal('edit_email', cont.email || st.email || '');

        setVal('edit_father_name', par.father_name || '');
        setVal('edit_father_occupation', par.father_occupation || '');
        setVal('edit_father_mobile', par.father_mobile || '');
        setVal('edit_father_whatsapp', par.father_whatsapp);

        setVal('edit_mother_name', par.mother_name || '');
        setVal('edit_mother_occupation', par.mother_occupation || '');
        setVal('edit_mother_mobile', par.mother_mobile || '');
        setVal('edit_mother_whatsapp', par.mother_whatsapp);

        setVal('edit_guardian_name', par.guardian_name || '');
        setVal('edit_guardian_relation', par.guardian_relation || '');
        setVal('edit_guardian_mobile', par.guardian_mobile || '');

        // Tab 4: Addresses
        const comm = addr.communication || {};
        const perm = addr.permanent || {};

        setVal('edit_comm_door', comm.door || '');
        setVal('edit_comm_street', comm.street || '');
        setVal('edit_comm_area', comm.area || '');
        setVal('edit_comm_village', comm.village || '');
        setVal('edit_comm_city', comm.city || '');
        setVal('edit_comm_taluk', comm.taluk || '');
        setVal('edit_comm_district', comm.district || '');
        setVal('edit_comm_state', comm.state);
        setVal('edit_comm_pincode', comm.pincode || '');

        setVal('edit_perm_door', perm.door || '');
        setVal('edit_perm_street', perm.street || '');
        setVal('edit_perm_area', perm.area || '');
        setVal('edit_perm_village', perm.village || '');
        setVal('edit_perm_city', perm.city || '');
        setVal('edit_perm_taluk', perm.taluk || '');
        setVal('edit_perm_district', perm.district || '');
        setVal('edit_perm_state', perm.state);
        setVal('edit_perm_pincode', perm.pincode || '');

        // Same address check
        const isSameAddr = addr.are_identical || false;
        const chkSameAddr = document.getElementById('chk_same_address');
        if (chkSameAddr) {
            chkSameAddr.checked = isSameAddr;
            togglePermanentAddressFields(isSameAddr);
        }

        // Tab 5: Academic
        setVal('edit_admission_no', acad.admission_no || '');
        setVal('edit_admission_date', acad.admission_date_iso);
        setVal('edit_admission_category', acad.admission_category);
        setVal('edit_college_id_card', acad.college_id_card || '');

        syncAcademicMirrors();
    }

    function setVal(id, val) {
        const el = document.getElementById(id);
        if (el) {
            const unavailable = val === 'Not provided' || val === 'Address not provided';
            el.value = (val !== null && val !== undefined && !unavailable) ? val : '';
        }
    }

    function getVal(id) {
        const el = document.getElementById(id);
        return el ? el.value.trim() : '';
    }

    // Toggle Hosteller/Day Scholar fields
    window.toggleHostelFields = function (isHostel) {
        const hostelSection = document.getElementById('edit_hostel_fields_container');
        if (hostelSection) {
            if (isHostel) {
                hostelSection.classList.remove('d-none');
            } else {
                hostelSection.classList.add('d-none');
            }
        }
    };

    // Toggle Same Permanent Address
    window.togglePermanentAddressFields = function (isSame) {
        const permContainer = document.getElementById('edit_perm_address_fields');
        if (permContainer) {
            const inputs = permContainer.querySelectorAll('input, select');
            inputs.forEach(input => {
                input.readOnly = isSame;
                if (isSame) {
                    input.classList.add('bg-secondary', 'text-white-50');
                } else {
                    input.classList.remove('bg-secondary', 'text-white-50');
                }
            });
            if (isSame) {
                syncAddressCommToPerm();
            }
        }
    };

    function syncAddressCommToPerm() {
        setVal('edit_perm_door', getVal('edit_comm_door'));
        setVal('edit_perm_street', getVal('edit_comm_street'));
        setVal('edit_perm_area', getVal('edit_comm_area'));
        setVal('edit_perm_village', getVal('edit_comm_village'));
        setVal('edit_perm_city', getVal('edit_comm_city'));
        setVal('edit_perm_taluk', getVal('edit_comm_taluk'));
        setVal('edit_perm_district', getVal('edit_comm_district'));
        setVal('edit_perm_state', getVal('edit_comm_state'));
        setVal('edit_perm_pincode', getVal('edit_comm_pincode'));
    }

    // Sync mirrored academic fields between Tab 1 and Tab 5
    function syncAcademicMirrors() {
        setVal('edit_acad_reg', getVal('edit_register_no'));
        setVal('edit_acad_dept', getVal('edit_department_id'));
        setVal('edit_acad_degree', getVal('edit_degree'));
        setVal('edit_acad_batch', getVal('edit_admission_year'));
        setVal('edit_acad_year', getVal('edit_academic_year_label'));
        setVal('edit_acad_cur_year', getVal('edit_year_id'));
        setVal('edit_acad_cur_sem', getVal('edit_semester'));
        setVal('edit_acad_sec', getVal('edit_section_id'));
        setVal('edit_acad_status', getVal('edit_status'));
    }

    // Photo Management
    window.handleEditPhotoSelect = function (event) {
        const file = event.target.files[0];
        if (!file) return;

        if (file.size > 5 * 1024 * 1024) {
            alert('File size exceeds 5 MB limit. Please select a smaller photo.');
            event.target.value = '';
            return;
        }

        const validTypes = ['image/jpeg', 'image/png', 'image/webp'];
        if (!validTypes.includes(file.type)) {
            alert('Invalid image type. Please select a JPG, PNG, or WEBP file.');
            event.target.value = '';
            return;
        }

        const reader = new FileReader();
        reader.onload = function (e) {
            document.getElementById('edit_photo_preview_img').src = e.target.result;
            document.getElementById('edit_photo_preview_img').classList.remove('d-none');
            document.getElementById('edit_photo_initials').classList.add('d-none');
            document.getElementById('edit_remove_photo_flag').value = '0';
        };
        reader.readAsDataURL(file);
    };

    window.removeEditPhoto = function () {
        document.getElementById('edit_remove_photo_flag').value = '1';
        document.getElementById('edit_photo_input').value = '';
        document.getElementById('edit_photo_preview_img').classList.add('d-none');
        document.getElementById('edit_photo_preview_img').src = '';
        document.getElementById('edit_photo_initials').innerText = (getVal('edit_name').substring(0, 2) || 'ST').toUpperCase();
        document.getElementById('edit_photo_initials').classList.remove('d-none');
    };

    window.cancelEditPhoto = function () {
        document.getElementById('edit_remove_photo_flag').value = '0';
        document.getElementById('edit_photo_input').value = '';
        if (originalData && originalData.student && originalData.student.photo_url) {
            document.getElementById('edit_photo_preview_img').src = originalData.student.photo_url;
            document.getElementById('edit_photo_preview_img').classList.remove('d-none');
            document.getElementById('edit_photo_initials').classList.add('d-none');
        } else {
            document.getElementById('edit_photo_preview_img').classList.add('d-none');
            document.getElementById('edit_photo_initials').classList.remove('d-none');
        }
    };

    // Toggle Reveal/Hide Aadhaar in Edit Modal
    window.toggleEditAadhaarReveal = function () {
        const aadhField = document.getElementById('edit_aadhaar_no');
        const aadhBtn = document.getElementById('btn_edit_reveal_aadhaar');
        if (!aadhField || !aadhBtn) return;

        if (aadhField.type === 'password') {
            aadhField.type = 'text';
            aadhBtn.innerHTML = '<i class="bi bi-eye-slash"></i>';
        } else {
            aadhField.type = 'password';
            aadhBtn.innerHTML = '<i class="bi bi-eye"></i>';
        }
    };

    // Diffing & Change Summary for Tab 6
    function computeDifferences() {
        if (!originalData) return [];

        const diffs = [];
        const st = originalData.student || {};
        const pers = originalData.personal || {};
        const cont = originalData.contact || {};
        const par = originalData.family || originalData.parents || {};
        const addr = originalData.address || {};
        const acad = originalData.academic || {};

        function addDiff(group, field, oldV, newV, isSensitive) {
            const normalize = value => {
                const text = (value !== null && value !== undefined ? String(value) : '').trim();
                return ['Not provided', 'Address not provided', 'Protected'].includes(text) ? '' : text;
            };
            const oldStr = normalize(oldV);
            const newStr = normalize(newV);
            if (oldStr !== newStr) {
                diffs.push({
                    group: group,
                    field: field,
                    oldVal: isSensitive ? '••••••••' + oldStr.slice(-4) : (oldStr || 'Not provided'),
                    newVal: isSensitive ? '••••••••' + newStr.slice(-4) : (newStr || 'Not provided')
                });
            }
        }

        // 1. Basic & Profile
        addDiff('Basic & Profile', 'Student Name', st.name, getVal('edit_name'));
        addDiff('Basic & Profile', 'Gender', pers.gender, getVal('edit_gender'));
        addDiff('Basic & Profile', 'Date of Birth', pers.dob, getVal('edit_dob'));
        addDiff('Basic & Profile', 'Blood Group', pers.blood_group, getVal('edit_blood_group'));
        addDiff('Basic & Profile', 'Community', pers.community, getVal('edit_community'));
        addDiff('Basic & Profile', 'Admission Quota', pers.quota, getVal('edit_quota'));
        addDiff('Basic & Profile', 'Residence Type', pers.residence, getVal('edit_student_type'));
        if (getVal('edit_student_type') === 'Hosteller') {
            addDiff('Basic & Profile', 'Hostel Block', pers.hostel_name, getVal('edit_hostel_name'));
            addDiff('Basic & Profile', 'Room Number', pers.room_no, getVal('edit_room_no'));
        }
        addDiff('Basic & Profile', 'Native Place', pers.native_place, getVal('edit_native_place'));
        if (getVal('edit_aadhaar_no')) addDiff('Basic & Profile', 'Aadhaar Card', 'Protected', getVal('edit_aadhaar_no'), true);

        // Photo change
        const isPhotoRemoved = document.getElementById('edit_remove_photo_flag').value === '1';
        const isPhotoUploaded = document.getElementById('edit_photo_input').files.length > 0;
        if (isPhotoRemoved) {
            diffs.push({ group: 'Basic & Profile', field: 'Profile Photo', oldVal: 'Existing Photo', newVal: 'Removed (Default Avatar)' });
        } else if (isPhotoUploaded) {
            diffs.push({ group: 'Basic & Profile', field: 'Profile Photo', oldVal: 'Existing Photo', newVal: 'New Uploaded File' });
        }

        // 2. Contact & Family
        addDiff('Contact & Family', 'Student Phone', cont.phone, getVal('edit_mobile'));
        addDiff('Contact & Family', 'WhatsApp Number', cont.whatsapp, getVal('edit_whatsapp'));
        addDiff('Contact & Family', 'Official Email', cont.email, getVal('edit_email'));
        addDiff('Contact & Family', 'Father Name', par.father_name, getVal('edit_father_name'));
        addDiff('Contact & Family', 'Father Occupation', par.father_occupation, getVal('edit_father_occupation'));
        addDiff('Contact & Family', 'Father Mobile', par.father_mobile, getVal('edit_father_mobile'));
        addDiff('Contact & Family', 'Father WhatsApp', par.father_whatsapp, getVal('edit_father_whatsapp'));
        addDiff('Contact & Family', 'Mother Name', par.mother_name, getVal('edit_mother_name'));
        addDiff('Contact & Family', 'Mother Occupation', par.mother_occupation, getVal('edit_mother_occupation'));
        addDiff('Contact & Family', 'Mother Mobile', par.mother_mobile, getVal('edit_mother_mobile'));
        addDiff('Contact & Family', 'Mother WhatsApp', par.mother_whatsapp, getVal('edit_mother_whatsapp'));
        addDiff('Contact & Family', 'Guardian Name', par.guardian_name, getVal('edit_guardian_name'));
        addDiff('Contact & Family', 'Guardian Relation', par.guardian_relation, getVal('edit_guardian_relation'));
        addDiff('Contact & Family', 'Guardian Mobile', par.guardian_mobile, getVal('edit_guardian_mobile'));

        // 3. Addresses
        const comm = addr.communication || {};
        const perm = addr.permanent || {};
        addDiff('Addresses', 'Comm. Door/Street', (comm.door || '') + ' ' + (comm.street || ''), getVal('edit_comm_door') + ' ' + getVal('edit_comm_street'));
        addDiff('Addresses', 'Comm. City/Taluk', (comm.city || '') + ' ' + (comm.taluk || ''), getVal('edit_comm_city') + ' ' + getVal('edit_comm_taluk'));
        addDiff('Addresses', 'Comm. District', comm.district, getVal('edit_comm_district'));
        addDiff('Addresses', 'Comm. PIN Code', comm.pincode, getVal('edit_comm_pincode'));

        addDiff('Addresses', 'Perm. Door/Street', (perm.door || '') + ' ' + (perm.street || ''), getVal('edit_perm_door') + ' ' + getVal('edit_perm_street'));
        addDiff('Addresses', 'Perm. City/Taluk', (perm.city || '') + ' ' + (perm.taluk || ''), getVal('edit_perm_city') + ' ' + getVal('edit_perm_taluk'));
        addDiff('Addresses', 'Perm. District', perm.district, getVal('edit_perm_district'));
        addDiff('Addresses', 'Perm. PIN Code', perm.pincode, getVal('edit_perm_pincode'));

        // 4. Academic & Admission
        addDiff('Academic & Admission', 'Department', st.department_id, getVal('edit_department_id'));
        addDiff('Academic & Admission', 'Degree', acad.degree, getVal('edit_degree'));
        addDiff('Academic & Admission', 'Batch / Year', acad.admission_year, getVal('edit_admission_year'));
        addDiff('Academic & Admission', 'Academic Year', acad.academic_year, getVal('edit_academic_year_label'));
        addDiff('Academic & Admission', 'Current Year', acad.year_id, getVal('edit_year_id'));
        addDiff('Academic & Admission', 'Current Semester', acad.semester, getVal('edit_semester'));
        addDiff('Academic & Admission', 'Section', acad.section_id, getVal('edit_section_id'));
        addDiff('Academic & Admission', 'Enrollment Status', st.status, getVal('edit_status'));
        addDiff('Academic & Admission', 'Admission Number', acad.admission_no, getVal('edit_admission_no'));
        addDiff('Academic & Admission', 'Admission Date', acad.admission_date, getVal('edit_admission_date'));
        addDiff('Academic & Admission', 'Admission Category', acad.admission_category, getVal('edit_admission_category'));
        addDiff('Academic & Admission', 'College ID Card', acad.college_id_card, getVal('edit_college_id_card'));

        return diffs;
    }

    function updateChangeSummary() {
        const diffs = computeDifferences();
        const tbody = document.getElementById('edit_diff_table_tbody');
        const emptyAlert = document.getElementById('edit_no_changes_alert');
        const diffWrapper = document.getElementById('edit_diff_table_wrapper');
        const majorAlert = document.getElementById('edit_major_change_notice');

        if (!tbody) return;
        tbody.innerHTML = '';

        if (diffs.length === 0) {
            if (emptyAlert) emptyAlert.classList.remove('d-none');
            if (diffWrapper) diffWrapper.classList.add('d-none');
            if (majorAlert) majorAlert.classList.add('d-none');
        } else {
            if (emptyAlert) emptyAlert.classList.add('d-none');
            if (diffWrapper) diffWrapper.classList.remove('d-none');

            // Check if major academic fields changed
            const majorFields = ['Department', 'Year', 'Semester', 'Section'];
            const hasMajor = diffs.some(d => majorFields.includes(d.field));
            if (majorAlert) {
                if (hasMajor) {
                    majorAlert.classList.remove('d-none');
                } else {
                    majorAlert.classList.add('d-none');
                }
            }

            diffs.forEach(d => {
                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td class="align-middle"><span class="badge bg-secondary">${d.group}</span></td>
                    <td class="align-middle fw-bold text-warning">${d.field}</td>
                    <td class="align-middle text-white-50 text-decoration-line-through">${escapeHtml(d.oldVal)}</td>
                    <td class="align-middle text-success fw-bold">${escapeHtml(d.newVal)}</td>
                `;
                tbody.appendChild(tr);
            });
        }
    }

    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    // Save Changes Handler
    window.submitMasterEditStudent = function () {
        if (isSubmitting || !currentStudentId) return;

        // Perform Client-side validations
        const name = getVal('edit_name');
        if (!name) {
            showEditError('Student full name is required.');
            switchToTab('tab-edit-basic');
            const el = document.getElementById('edit_name');
            if (el) {
                el.focus();
                el.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
            return;
        }

        const reg = getVal('edit_register_no');
        if (!reg) {
            showEditError('Register number is required.');
            switchToTab('tab-edit-basic');
            const el = document.getElementById('edit_register_no');
            if (el) {
                el.focus();
                el.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
            return;
        }

        const phone = getVal('edit_mobile');
        if (phone && phone.replace(/\D/g, '').length !== 10) {
            showEditError('Student phone number must contain 10 digits.');
            switchToTab('tab-edit-contact');
            const el = document.getElementById('edit_mobile');
            if (el) {
                el.focus();
                el.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
            return;
        }

        const pinComm = getVal('edit_comm_pincode');
        if (pinComm && pinComm.replace(/\D/g, '').length !== 6) {
            showEditError('Communication address PIN code must contain 6 digits.');
            switchToTab('tab-edit-address');
            const el = document.getElementById('edit_comm_pincode');
            if (el) {
                el.focus();
                el.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
            return;
        }

        const pinPerm = getVal('edit_perm_pincode');
        const chkSame = document.getElementById('chk_same_address');
        if ((!chkSame || !chkSame.checked) && pinPerm && pinPerm.replace(/\D/g, '').length !== 6) {
            showEditError('Permanent address PIN code must contain 6 digits.');
            switchToTab('tab-edit-address');
            const el = document.getElementById('edit_perm_pincode');
            if (el) {
                el.focus();
                el.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
            return;
        }

        // Major academic confirmation
        const diffs = computeDifferences();
        const majorFields = ['Department', 'Year', 'Semester', 'Section'];
        const hasMajor = diffs.some(d => majorFields.includes(d.field));
        if (hasMajor) {
            if (!confirm('You are updating major academic placement (Department/Year/Semester/Section). This will update timetable assignments. Do you want to proceed?')) {
                return;
            }
        }

        // Build FormData
        const formEl = document.getElementById('masterEditStudentForm');
        const formData = new FormData(formEl);

        // Ensure register_no is included even if field was disabled
        if (!formData.has('register_no') || !formData.get('register_no')) {
            formData.set('register_no', getVal('edit_register_no'));
        }

        // Include file if present
        const photoFile = document.getElementById('edit_photo_input').files[0];
        if (photoFile) {
            formData.set('photo', photoFile);
        }

        isSubmitting = true;
        const saveBtn = document.getElementById('btn_save_student_changes');
        const origBtnText = saveBtn ? saveBtn.innerHTML : 'Save Changes';
        if (saveBtn) {
            saveBtn.disabled = true;
            saveBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>Saving...';
        }

        document.getElementById('edit_modal_error_alert').classList.add('d-none');
        document.getElementById('edit_modal_success_alert').classList.add('d-none');

        fetch(`/api/admin/students/${currentStudentId}/edit`, {
            method: 'POST',
            body: formData
        })
            .then(res => res.json().then(data => ({ status: res.status, data })))
            .then(({ status, data }) => {
                isSubmitting = false;
                if (saveBtn) {
                    saveBtn.disabled = false;
                    saveBtn.innerHTML = origBtnText;
                }

                if (status >= 400 || !data.success) {
                    showEditError(data.message || 'Failed to update student profile.');
                    return;
                }

                // Show success
                const succAlert = document.getElementById('edit_modal_success_alert');
                if (succAlert) {
                    succAlert.innerText = data.message || 'Student details updated successfully.';
                    succAlert.classList.remove('d-none');
                }

                setTimeout(() => {
                    // Close Edit Modal
                    const modalEl = document.getElementById('masterEditStudentModal');
                    if (window.bootstrap && modalEl) {
                        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
                        modal.hide();
                    }

                    // If student details modal is open or view student was active, refresh it
                    if (typeof window.openStudentDetailsModal === 'function' && currentStudentId) {
                        const detModalEl = document.getElementById('studentDetailsModal');
                        if (detModalEl && detModalEl.classList.contains('show')) {
                            window.openStudentDetailsModal(currentStudentId);
                        }
                    }

                    // Reload page to reflect refreshed student cards
                    window.location.reload();
                }, 800);
            })
            .catch(err => {
                isSubmitting = false;
                if (saveBtn) {
                    saveBtn.disabled = false;
                    saveBtn.innerHTML = origBtnText;
                }
                showEditError('Network or server error: ' + err.message);
            });
    };

    function switchToTab(tabId) {
        const tabBtn = document.querySelector(`#editStudentTabs button[data-bs-target="#${tabId}"]`);
        if (tabBtn && window.bootstrap) {
            bootstrap.Tab.getOrCreateInstance(tabBtn).show();
        }
    }

    // Modal Close Guard
    window.confirmCloseEditModal = function () {
        const diffs = computeDifferences();
        if (diffs.length > 0) {
            if (!confirm('You have unsaved changes. Are you sure you want to discard them?')) {
                return;
            }
        }
        const modalEl = document.getElementById('masterEditStudentModal');
        if (window.bootstrap && modalEl) {
            const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
            modal.hide();
        }
    };

    // Event Listeners setup when DOM is loaded
    document.addEventListener('DOMContentLoaded', function () {
        // Tab switch listener to compute review diffs
        const tabs = document.querySelectorAll('#editStudentTabs button[data-bs-toggle="tab"]');
        tabs.forEach(tab => {
            tab.addEventListener('shown.bs.tab', function (e) {
                if (e.target.getAttribute('data-bs-target') === '#tab-edit-review') {
                    updateChangeSummary();
                }
                syncAcademicMirrors();
            });
        });

        // Form change/input listeners for instant change summary updates
        const editForm = document.getElementById('masterEditStudentForm');
        if (editForm) {
            editForm.addEventListener('input', function () {
                updateChangeSummary();
            });
            editForm.addEventListener('change', function () {
                updateChangeSummary();
            });
        }

        // Phone same as whatsapp checkbox
        const chkSamePhone = document.getElementById('chk_same_phone');
        if (chkSamePhone) {
            chkSamePhone.addEventListener('change', function () {
                if (this.checked) {
                    setVal('edit_whatsapp', getVal('edit_mobile'));
                }
                updateChangeSummary();
            });
        }

        const mobInput = document.getElementById('edit_mobile');
        if (mobInput) {
            mobInput.addEventListener('input', function () {
                const chk = document.getElementById('chk_same_phone');
                if (chk && chk.checked) {
                    setVal('edit_whatsapp', this.value);
                }
            });
        }

        // Student Type listener
        const stTypeSelect = document.getElementById('edit_student_type');
        if (stTypeSelect) {
            stTypeSelect.addEventListener('change', function () {
                const isHostel = this.value === 'Hosteller';
                toggleHostelFields(isHostel);
            });
        }

        // Same address checkbox
        const chkSameAddr = document.getElementById('chk_same_address');
        if (chkSameAddr) {
            chkSameAddr.addEventListener('change', function () {
                togglePermanentAddressFields(this.checked);
                updateChangeSummary();
            });
        }

        // Address input listeners for real-time copy
        const commInputs = document.querySelectorAll('.comm-addr-input');
        commInputs.forEach(input => {
            input.addEventListener('input', function () {
                const chk = document.getElementById('chk_same_address');
                if (chk && chk.checked) {
                    syncAddressCommToPerm();
                }
            });
        });

        // Save Changes Button Click
        const saveBtn = document.getElementById('btn_save_student_changes');
        if (saveBtn) {
            saveBtn.addEventListener('click', window.submitMasterEditStudent);
        }
    });

})();
