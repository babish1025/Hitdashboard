/**
 * HIT Smart Academic Dashboard - Google Maps Directions Manager
 * Secure, Role-Aware, Dual-Theme Directions and Route Selection Helper
 */

(function() {
    'use strict';

    const COLLEGE_COORDINATES = {
        lat: 10.9008,
        lng: 76.9942,
        address: "Hindusthan Institute of Technology, Othakkalmandapam, Pollachi Highway, Coimbatore, Tamil Nadu - 641032"
    };

    let currentStudentContext = null;
    let isRequestingLocation = false;

    /**
     * Safely format address components into a single clean string
     * Trims values, eliminates duplicates, ignores missing parts
     */
    function formatAddressString(addr) {
        if (!addr) return '';
        if (typeof addr === 'string') {
            const clean = addr.trim();
            return clean === 'Address not provided' || clean === 'Not provided' ? '' : clean;
        }

        const parts = [];
        const seen = new Set();

        function addPart(val) {
            if (!val) return;
            const str = String(val).trim();
            if (!str || str.toLowerCase() === 'not provided' || str.toLowerCase() === 'address not provided' || str === '-' || str.toLowerCase() === 'none' || str.toLowerCase() === 'null') {
                return;
            }
            // Normalize for duplicate checking
            const norm = str.toLowerCase();
            if (!seen.has(norm)) {
                seen.add(norm);
                parts.push(str);
            }
        }

        // Add components in logical postal order
        addPart(addr.door || addr.door_no);
        addPart(addr.street);
        addPart(addr.area);
        addPart(addr.village);
        addPart(addr.city);
        addPart(addr.taluk);
        addPart(addr.district);
        addPart(addr.state || 'Tamil Nadu');

        let formatted = parts.join(', ');
        const pin = (addr.pincode || '').trim();
        if (pin && pin !== '-' && pin.toLowerCase() !== 'null') {
            formatted += (formatted ? ' - ' : '') + pin;
        }

        return formatted;
    }

    /**
     * Build multi-line safe preview HTML for an address object
     */
    function buildAddressPreviewHTML(addr) {
        if (!addr) return '<div class="text-muted small">No address details available</div>';

        const lines = [];

        // Line 1: Door & Street
        const l1Parts = [addr.door || addr.door_no, addr.street].filter(p => p && String(p).trim() && String(p).toLowerCase() !== 'not provided');
        if (l1Parts.length > 0) lines.push(l1Parts.join(', '));

        // Line 2: Area & Village
        const l2Parts = [addr.area, addr.village].filter(p => p && String(p).trim() && String(p).toLowerCase() !== 'not provided');
        if (l2Parts.length > 0) lines.push(l2Parts.join(', '));

        // Line 3: City & Taluk
        const l3Parts = [addr.city, addr.taluk].filter(p => p && String(p).trim() && String(p).toLowerCase() !== 'not provided');
        if (l3Parts.length > 0) lines.push(l3Parts.join(', '));

        // Line 4: District, State, PIN
        const l4Parts = [addr.district, addr.state || 'Tamil Nadu'].filter(p => p && String(p).trim() && String(p).toLowerCase() !== 'not provided');
        let l4Str = l4Parts.join(', ');
        const pin = (addr.pincode || '').trim();
        if (pin && pin !== '-' && pin.toLowerCase() !== 'null') {
            l4Str += (l4Str ? ' - ' : '') + pin;
        }
        if (l4Str) lines.push(l4Str);

        if (lines.length === 0) {
            const rawFull = addr.full || formatAddressString(addr);
            return rawFull ? `<div class="text-body small">${escapeHTML(rawFull)}</div>` : '<div class="text-muted small">No address details available</div>';
        }

        return lines.map(line => `<div>${escapeHTML(line)}</div>`).join('');
    }

    /**
     * Escape HTML string safely
     */
    function escapeHTML(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    /**
     * Compare whether two address objects represent identical locations
     */
    function areAddressesIdentical(addr1, addr2) {
        if (!addr1 || !addr2) return false;
        const str1 = formatAddressString(addr1).toLowerCase().replace(/[^a-z0-9]/g, '');
        const str2 = formatAddressString(addr2).toLowerCase().replace(/[^a-z0-9]/g, '');
        return str1.length > 0 && str1 === str2;
    }

    /**
     * Reset and populate the destination address options inside the modal
     */
    function populateModalAddresses(context) {
        const container = document.getElementById('dirAddressOptionsContainer');
        const alertEl = document.getElementById('dirNoAddressAlert');
        const launchBtn = document.getElementById('btnLaunchGoogleMaps');
        const subtitle = document.getElementById('directionsModalSubtitle');

        if (!container || !alertEl || !launchBtn) return;

        container.innerHTML = '';
        alertEl.classList.add('d-none');
        launchBtn.removeAttribute('disabled');

        if (context && context.studentName) {
            subtitle.textContent = `Student: ${context.studentName} (${context.registerNo || 'ID'})`;
        } else {
            subtitle.textContent = 'Select destination and route options for Google Maps navigation';
        }

        const commAddr = context ? (context.communication || null) : null;
        const permAddr = context ? (context.permanent || null) : null;

        const commFormatted = formatAddressString(commAddr);
        const permFormatted = formatAddressString(permAddr);

        const hasComm = Boolean(commFormatted);
        const hasPerm = Boolean(permFormatted);
        const isIdentical = hasComm && hasPerm && areAddressesIdentical(commAddr, permAddr);

        if (!hasComm && !hasPerm) {
            alertEl.classList.remove('d-none');
            alertEl.innerHTML = '<i class="bi bi-exclamation-triangle-fill me-1"></i> No address is available for directions.';
            launchBtn.setAttribute('disabled', 'true');
            return;
        }

        if (isIdentical) {
            // Single merged option for identical addresses
            const card = document.createElement('label');
            card.className = 'dir-address-card p-3 rounded border d-flex align-items-start gap-3 cursor-pointer active';
            card.innerHTML = `
                <input type="radio" name="dirDestinationAddress" value="comm" checked class="form-check-input mt-1">
                <div class="flex-grow-1">
                    <div class="d-flex justify-content-between align-items-center mb-1">
                        <span class="fw-bold text-warning d-flex align-items-center gap-1">
                            <i class="bi bi-house-check-fill"></i> Communication & Permanent Address
                        </span>
                        <span class="badge bg-success" style="font-size: 0.7rem;">Same Address</span>
                    </div>
                    <div class="dir-address-preview text-secondary small">
                        ${buildAddressPreviewHTML(commAddr)}
                    </div>
                </div>
            `;
            container.appendChild(card);
        } else {
            // Communication Address Option
            if (hasComm) {
                const cardComm = document.createElement('label');
                cardComm.className = 'dir-address-card p-3 rounded border d-flex align-items-start gap-3 cursor-pointer active';
                cardComm.innerHTML = `
                    <input type="radio" name="dirDestinationAddress" value="comm" checked class="form-check-input mt-1">
                    <div class="flex-grow-1">
                        <div class="d-flex justify-content-between align-items-center mb-1">
                            <span class="fw-bold text-warning d-flex align-items-center gap-1">
                                <i class="bi bi-house-door-fill"></i> Communication Address
                            </span>
                            <span class="badge bg-secondary text-white" style="font-size: 0.7rem;">Primary</span>
                        </div>
                        <div class="dir-address-preview text-secondary small">
                            ${buildAddressPreviewHTML(commAddr)}
                        </div>
                    </div>
                `;
                container.appendChild(cardComm);
            }

            // Permanent Address Option
            if (hasPerm) {
                const cardPerm = document.createElement('label');
                cardPerm.className = `dir-address-card p-3 rounded border d-flex align-items-start gap-3 cursor-pointer ${!hasComm ? 'active' : ''}`;
                cardPerm.innerHTML = `
                    <input type="radio" name="dirDestinationAddress" value="perm" ${!hasComm ? 'checked' : ''} class="form-check-input mt-1">
                    <div class="flex-grow-1">
                        <div class="d-flex justify-content-between align-items-center mb-1">
                            <span class="fw-bold text-info d-flex align-items-center gap-1">
                                <i class="bi bi-geo-alt-fill"></i> Permanent Address
                            </span>
                        </div>
                        <div class="dir-address-preview text-secondary small">
                            ${buildAddressPreviewHTML(permAddr)}
                        </div>
                    </div>
                `;
                container.appendChild(cardPerm);
            }
        }

        // Attach visual active highlight listener for address cards
        const addressRadios = container.querySelectorAll('input[name="dirDestinationAddress"]');
        addressRadios.forEach(radio => {
            radio.addEventListener('change', function() {
                container.querySelectorAll('.dir-address-card').forEach(c => c.classList.remove('active'));
                const parentLabel = this.closest('.dir-address-card');
                if (parentLabel) parentLabel.classList.add('active');
            });
        });
    }

    /**
     * Get user's current GPS position with safe timeout and error handling
     * @returns {Promise<{lat: number, lng: number} | null>}
     */
    function getCurrentPositionPromise() {
        return new Promise((resolve) => {
            if (!navigator.geolocation) {
                resolve(null);
                return;
            }
            navigator.geolocation.getCurrentPosition(
                (pos) => {
                    resolve({
                        lat: pos.coords.latitude,
                        lng: pos.coords.longitude
                    });
                },
                (err) => {
                    console.warn('[DirectionsManager] Geolocation unavailable or permission denied:', err.message);
                    resolve(null);
                },
                {
                    timeout: 6000,
                    maximumAge: 60000,
                    enableHighAccuracy: false
                }
            );
        });
    }

    /**
     * Construct Google Maps directions URL and open in a new tab
     */
    async function launchGoogleMapsRoute() {
        if (!currentStudentContext) return;

        const launchBtn = document.getElementById('btnLaunchGoogleMaps');
        const geoLoading = document.getElementById('dirGeoLoadingNotice');
        
        // 1. Resolve selected destination
        const destRadio = document.querySelector('input[name="dirDestinationAddress"]:checked');
        if (!destRadio) return;

        let destinationText = '';
        if (destRadio.value === 'comm' || destRadio.value === 'same') {
            destinationText = formatAddressString(currentStudentContext.communication) || formatAddressString(currentStudentContext.permanent);
        } else if (destRadio.value === 'perm') {
            destinationText = formatAddressString(currentStudentContext.permanent) || formatAddressString(currentStudentContext.communication);
        } else if (destRadio.value === 'college') {
            destinationText = `${COLLEGE_COORDINATES.lat},${COLLEGE_COORDINATES.lng}`;
        }

        if (!destinationText) return;

        // 2. Resolve travel mode
        const modeRadio = document.querySelector('input[name="dirTravelMode"]:checked');
        const travelMode = modeRadio ? modeRadio.value : 'driving';

        // 3. Resolve starting point / origin
        const originRadio = document.querySelector('input[name="dirOriginOption"]:checked');
        const originType = originRadio ? originRadio.value : 'current';

        let originValue = null;

        if (originType === 'current') {
            if (geoLoading) geoLoading.classList.remove('d-none');
            if (launchBtn) {
                launchBtn.setAttribute('disabled', 'true');
                launchBtn.innerHTML = '<div class="spinner-border spinner-border-sm me-1"></div> Locating...';
            }

            try {
                const userPos = await getCurrentPositionPromise();
                if (userPos) {
                    originValue = `${userPos.lat},${userPos.lng}`;
                }
            } catch (e) {
                console.warn('[DirectionsManager] Location fetch exception:', e);
            } finally {
                if (geoLoading) geoLoading.classList.add('d-none');
                if (launchBtn) {
                    launchBtn.removeAttribute('disabled');
                    launchBtn.innerHTML = '<i class="bi bi-map-fill me-1"></i> Open Route in Google Maps';
                }
            }
        } else if (originType === 'college') {
            originValue = `${COLLEGE_COORDINATES.lat},${COLLEGE_COORDINATES.lng}`;
        }

        // 4. Safely construct Google Maps Directions URL via URLSearchParams
        const params = new URLSearchParams({
            api: '1',
            destination: destinationText,
            travelmode: travelMode
        });

        if (originValue) {
            params.set('origin', originValue);
        }

        const mapsUrl = `https://www.google.com/maps/dir/?${params.toString()}`;

        // 5. Open in a new tab safely
        const newTab = window.open(mapsUrl, '_blank', 'noopener,noreferrer');
        if (!newTab || newTab.closed || typeof newTab.closed === 'undefined') {
            // Popup was blocked by browser
            alert('Unable to open Google Maps. Please allow pop-ups for this website and try again.');
        }

        // 6. Log audit action in backend
        try {
            fetch('/student/directions-clicked', { method: 'POST' });
        } catch (_) {}

        // 7. Hide the modal
        const modalEl = document.getElementById('directionsModal');
        if (modalEl && window.bootstrap && bootstrap.Modal) {
            const instance = bootstrap.Modal.getInstance(modalEl);
            if (instance) instance.hide();
        }
    }

    /**
     * Public Method: Open directions selector for a student
     * @param {Object} studentData { studentName, registerNo, communication, permanent }
     */
    function openForStudent(studentData) {
        currentStudentContext = studentData || null;
        populateModalAddresses(currentStudentContext);

        const modalEl = document.getElementById('directionsModal');
        if (modalEl && window.bootstrap && bootstrap.Modal) {
            const instance = bootstrap.Modal.getOrCreateInstance(modalEl);
            instance.show();
        }
    }

    /**
     * Public Method: Open direct college directions
     */
    async function openForCollege(travelMode = 'driving') {
        const userPos = await getCurrentPositionPromise();
        const params = new URLSearchParams({
            api: '1',
            destination: `${COLLEGE_COORDINATES.lat},${COLLEGE_COORDINATES.lng}`,
            travelmode: travelMode
        });
        if (userPos) {
            params.set('origin', `${userPos.lat},${userPos.lng}`);
        }
        const mapsUrl = `https://www.google.com/maps/dir/?${params.toString()}`;
        window.open(mapsUrl, '_blank', 'noopener,noreferrer');

        try {
            fetch('/student/directions-clicked', { method: 'POST' });
        } catch (_) {}
    }

    /**
     * Initialize listeners on DOM ready
     */
    function init() {
        const launchBtn = document.getElementById('btnLaunchGoogleMaps');
        if (launchBtn) {
            launchBtn.addEventListener('click', launchGoogleMapsRoute);
        }

        // Reset context on modal hide to avoid stale data between students
        const modalEl = document.getElementById('directionsModal');
        if (modalEl) {
            modalEl.addEventListener('hidden.bs.modal', function() {
                const geoLoading = document.getElementById('dirGeoLoadingNotice');
                if (geoLoading) geoLoading.classList.add('d-none');
            });
        }
    }

    // Expose Global API
    window.HITDirectionsManager = {
        formatAddress: formatAddressString,
        buildPreviewHTML: buildAddressPreviewHTML,
        areIdentical: areAddressesIdentical,
        openForStudent: openForStudent,
        openForCollege: openForCollege,
        init: init
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
