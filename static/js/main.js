document.addEventListener('DOMContentLoaded', function() {
    // 1. Live Digital Clock
    function updateClock() {
        const clockEl = document.getElementById('liveClock');
        if (clockEl) {
            const now = new Date();
            const timeStr = now.toLocaleTimeString('en-US', { hour12: true, hour: '2-digit', minute: '2-digit', second: '2-digit' });
            const dateStr = now.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
            clockEl.innerHTML = `<i class="bi bi-clock-fill me-1"></i> ${dateStr} | ${timeStr}`;
        }
    }
    setInterval(updateClock, 1000);
    updateClock();

    // 2. Same as Communication Address Handler
    const sameAddrChk = document.getElementById('same_as_comm');
    if (sameAddrChk) {
        sameAddrChk.addEventListener('change', function() {
            if (this.checked) {
                document.getElementById('perm_door').value = document.getElementById('comm_door').value;
                document.getElementById('perm_street').value = document.getElementById('comm_street').value;
                document.getElementById('perm_area').value = document.getElementById('comm_area').value;
                document.getElementById('perm_city').value = document.getElementById('comm_city').value;
                document.getElementById('perm_district').value = document.getElementById('comm_district').value;
                document.getElementById('perm_state').value = document.getElementById('comm_state').value;
                document.getElementById('perm_pincode').value = document.getElementById('comm_pincode').value;
            }
        });
    }

    // 3. Aadhaar Reveal Handler
    const revealBtn = document.getElementById('revealAadhaarBtn');
    if (revealBtn) {
        revealBtn.addEventListener('click', function() {
            const studId = this.getAttribute('data-student-id');
            fetch(`/documents/reveal-aadhaar/${studId}`, { method: 'POST' })
                .then(res => res.json())
                .then(data => {
                    if (data.aadhaar_no) {
                        document.getElementById('aadhaarDisplay').innerText = data.aadhaar_no;
                        this.style.display = 'none';
                    }
                });
        });
    }

    // 4. Directions Click Logger
    const dirBtn = document.getElementById('getDirectionsBtn');
    if (dirBtn) {
        dirBtn.addEventListener('click', function() {
            fetch('/student/directions-clicked', { method: 'POST' });
        });
    }

    // 5. WhatsApp Click Logger
    const waBtns = document.querySelectorAll('.whatsapp-click-btn');
    waBtns.forEach(btn => {
        btn.addEventListener('click', function() {
            fetch('/student/whatsapp-clicked', { method: 'POST' });
        });
    });

    // 6. AI Assistant Query Sender
    const aiSendBtn = document.getElementById('aiSendBtn');
    const aiInput = document.getElementById('aiQueryInput');
    const aiChatBox = document.getElementById('aiChatBox');

    if (aiSendBtn && aiInput) {
        aiSendBtn.addEventListener('click', function() {
            const query = aiInput.value.trim();
            if (!query) return;

            // User Message
            aiChatBox.innerHTML += `<div class="text-end mb-2"><span class="badge bg-warning text-dark p-2">${query}</span></div>`;
            aiInput.value = '';

            fetch('/api/ai-assistant', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ prompt: query })
            })
            .then(res => res.json())
            .then(data => {
                let html = `<div class="text-start mb-2"><div class="p-3 bg-secondary text-white rounded">${data.text}</div>`;
                if (data.table && data.table.length > 0) {
                    html += `<table class="table table-sm table-dark mt-2"><thead><tr>`;
                    Object.keys(data.table[0]).forEach(k => html += `<th>${k}</th>`);
                    html += `</tr></thead><tbody>`;
                    data.table.forEach(row => {
                        html += `<tr>`;
                        Object.values(row).forEach(v => html += `<td>${v}</td>`);
                        html += `</tr>`;
                    });
                    html += `</tbody></table>`;
                }
                html += `</div>`;
                aiChatBox.innerHTML += html;
                aiChatBox.scrollTop = aiChatBox.scrollHeight;
            });
        });
    }

    // 8. Timetable Slot Click Modal Handler
    const ttSlots = document.querySelectorAll('.tt-slot-clickable');
    ttSlots.forEach(slot => {
        slot.addEventListener('click', function() {
            const subjectId = this.getAttribute('data-subject-id');
            if (!subjectId) return;

            const formData = new FormData();
            formData.append('subject_id', subjectId);

            fetch('/student/subject-modal-info', {
                method: 'POST',
                body: formData
            })
            .then(res => res.json())
            .then(data => {
                if (data.success) {
                    document.getElementById('modalSubName').innerText = data.subject_name;
                    document.getElementById('modalSubCode').innerText = `${data.subject_code} (Semester ${data.semester})`;
                    document.getElementById('modalFacName').innerText = data.faculty_name;
                    document.getElementById('modalFacDesig').innerText = `${data.faculty_designation} (${data.faculty_email})`;
                    document.getElementById('modalRoom').innerText = data.room_no;
                    document.getElementById('modalCredits').innerText = `${data.credits} Credits`;
                    
                    const attBar = document.getElementById('modalAttBar');
                    const attText = document.getElementById('modalAttText');
                    attBar.style.width = `${data.attendance_percentage}%`;
                    attBar.className = `progress-bar ${data.attendance_percentage < 65 ? 'bg-danger' : (data.attendance_percentage < 75 ? 'bg-warning' : 'bg-success')}`;
                    attText.innerText = `${data.attendance_percentage}% Attendance (${data.present_classes}/${data.total_classes} classes) - ${data.status}`;

                    const subModal = new bootstrap.Modal(document.getElementById('subjectModal'));
                    subModal.show();
                }
            })
            .catch(err => console.error('Error fetching subject details:', err));
        });
    });

    // 9. Assignment Submission Modal Handler
    const submitAsgBtns = document.querySelectorAll('.submit-asg-btn');
    submitAsgBtns.forEach(btn => {
        btn.addEventListener('click', function() {
            const asgId = this.getAttribute('data-asg-id');
            const asgTitle = this.getAttribute('data-asg-title');
            const idInput = document.getElementById('modalAsgId');
            const titleEl = document.getElementById('submitAsgModalTitle');
            const modalEl = document.getElementById('submitAsgModal');
            if (idInput) idInput.value = asgId;
            if (titleEl) titleEl.innerText = `Submit: ${asgTitle}`;
            if (modalEl && typeof bootstrap !== 'undefined') {
                const asgModal = new bootstrap.Modal(modalEl);
                asgModal.show();
            }
        });
    });

    // 10. Accessible Keyboard Navigation for KPI & Portal Cards
    document.querySelectorAll('.kpi-clickable, .hover-card').forEach(card => {
        card.addEventListener('keydown', function(e) {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                const parentLink = this.closest('a');
                if (parentLink) {
                    parentLink.click();
                } else {
                    this.click();
                }
            }
        });
    });
});



