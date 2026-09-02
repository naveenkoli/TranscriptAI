/* TranscriptAI — Frontend JavaScript */

// ===== Auth State =====
let _authUser  = null;
let _authToken = null;

// Global fetch interceptor — auto-adds Authorization header to all /api/ calls
// and redirects to login on 401. Existing fetch calls need no changes.
const _originalFetch = window.fetch.bind(window);
window.fetch = function(url, options = {}) {
    if (typeof url === 'string' && url.startsWith('/api/') && !url.includes('/api/auth/login')) {
        const token = localStorage.getItem('auth_token');
        if (token) {
            options = {
                ...options,
                headers: { ...(options.headers || {}), 'Authorization': `Bearer ${token}` },
            };
        }
    }
    return _originalFetch(url, options).then(resp => {
        if (resp.status === 401 && typeof url === 'string' && !url.includes('/api/auth/')) {
            _showLogin();
        }
        return resp;
    });
};

function _showLogin() {
    document.getElementById('login-overlay').style.display = 'flex';
    document.getElementById('app-content').style.display  = 'none';
}

function _hideLogin() {
    document.getElementById('login-overlay').style.display = 'none';
    document.getElementById('app-content').style.display  = 'block';
}

async function handleLogin() {
    const email    = (document.getElementById('login-email').value    || '').trim();
    const password = (document.getElementById('login-password').value || '');
    const errorEl  = document.getElementById('login-error');
    const btn      = document.getElementById('login-btn');

    errorEl.style.display = 'none';
    if (!email || !password) {
        errorEl.textContent   = 'Please enter your email and password.';
        errorEl.style.display = 'block';
        return;
    }

    btn.disabled     = true;
    btn.textContent  = 'Signing in…';

    try {
        const resp = await _originalFetch('/api/auth/login', {
            method:  'POST',
            headers: { 'Content-Type': 'application/json' },
            body:    JSON.stringify({ email, password }),
        });
        const data = await resp.json();

        if (resp.ok) {
            localStorage.setItem('auth_token', data.token);
            _authToken = data.token;
            _authUser  = data.user;
            _hideLogin();
            _updateUserBadge();
        } else {
            errorEl.textContent   = data.detail || 'Invalid email or password.';
            errorEl.style.display = 'block';
        }
    } catch (err) {
        errorEl.textContent   = 'Connection error. Please try again.';
        errorEl.style.display = 'block';
    }

    btn.disabled    = false;
    btn.textContent = 'Sign In';
}

function handleLogout() {
    localStorage.removeItem('auth_token');
    _authToken = null;
    _authUser  = null;
    document.getElementById('user-badge').style.display = 'none';
    _showLogin();
}

function _updateUserBadge() {
    if (!_authUser) return;
    const badge   = document.getElementById('user-badge');
    const nameEl  = document.getElementById('user-name');
    const roleEl  = document.getElementById('user-role');
    const avatarEl = document.getElementById('user-avatar');

    if (nameEl)   nameEl.textContent  = _authUser.name;
    if (roleEl)   roleEl.textContent  = (_authUser.role || 'rep').charAt(0).toUpperCase() + _authUser.role.slice(1);
    if (avatarEl) avatarEl.textContent = (_authUser.name || 'U')[0].toUpperCase();
    if (badge)    badge.style.display  = 'flex';
}

async function _initAuth() {
    const token = localStorage.getItem('auth_token');
    if (!token) { _showLogin(); return; }

    try {
        const resp = await _originalFetch('/api/auth/me', {
            headers: { 'Authorization': `Bearer ${token}` },
        });
        if (resp.ok) {
            _authUser  = await resp.json();
            _authToken = token;
            _hideLogin();
            _updateUserBadge();
        } else {
            localStorage.removeItem('auth_token');
            _showLogin();
        }
    } catch {
        _showLogin();
    }
}

// ===== Pipeline (Kanban) =====
const _STAGES = ['Suspect', 'T0', 'T1', 'T2', 'T3', 'T4 Won', 'T4 Loss'];
const _STAGE_COLORS = {
    'Suspect': '#8b95a2', 'T0': '#4a9eff', 'T1': '#a78bfa',
    'T2': '#fbbf24',      'T3': '#fb923c', 'T4 Won': '#34d399', 'T4 Loss': '#f87171',
};

async function loadPipeline() {
    const board = document.getElementById('kanban-board');
    if (!board) return;
    board.innerHTML = '<div class="kanban-loading">Loading pipeline…</div>';

    try {
        const resp = await fetch('/api/pipeline');
        if (!resp.ok) return;
        const data = await resp.json();
        _renderKanban(data.pipeline || {});
    } catch (err) {
        board.innerHTML = `<div class="kanban-loading">Error: ${err.message}</div>`;
    }
}

function _renderKanban(pipeline) {
    const board = document.getElementById('kanban-board');
    board.innerHTML = '';

    _STAGES.forEach(stage => {
        const cards  = pipeline[stage] || [];
        const safeId = stage.replace(/\s/g, '_');
        const col    = document.createElement('div');
        col.className    = 'kanban-col';
        col.dataset.stage = stage;

        col.innerHTML = `
            <div class="kanban-col-header" style="border-top:3px solid ${_STAGE_COLORS[stage]}">
                <span class="kanban-col-title">${stage}</span>
                <span class="kanban-col-count">${cards.length}</span>
            </div>
            <div class="kanban-col-body" id="kcol-${safeId}">
                ${cards.length === 0 ? '<div class="kanban-empty">No leads</div>' : ''}
                ${cards.map(_renderCard).join('')}
            </div>`;
        board.appendChild(col);
    });

    _initSortable();
}

function _renderCard(card) {
    const intentClass = `intent-${(card.sales_intent || 'medium').toLowerCase()}`;
    const company     = card.customer_company || 'Unknown Company';
    const date        = card.created_at
        ? new Date(card.created_at).toLocaleDateString('en-IN', { day:'numeric', month:'short' })
        : '';
    return `
        <div class="kanban-card" data-id="${card.id}">
            <div class="kanban-card-company" title="${company}">${company}</div>
            ${card.receiver_name ? `<div class="kanban-card-contact">${card.receiver_name}</div>` : ''}
            <div class="kanban-card-footer">
                <span class="intent-badge ${intentClass}">${card.sales_intent || 'Medium'}</span>
                <div class="kanban-card-meta">
                    ${card.caller_name ? `<span class="kanban-rep">${card.caller_name}</span>` : ''}
                    ${date ? `<span>${date}</span>` : ''}
                </div>
            </div>
        </div>`;
}

function _initSortable() {
    if (typeof Sortable === 'undefined') return;
    _STAGES.forEach(stage => {
        const el = document.getElementById(`kcol-${stage.replace(/\s/g, '_')}`);
        if (!el) return;
        new Sortable(el, {
            group:      'kanban',
            animation:  150,
            ghostClass: 'kanban-card-ghost',
            chosenClass:'kanban-card-chosen',
            onAdd: async function(evt) {
                const cardId  = evt.item.dataset.id;
                const newStage = evt.to.closest('.kanban-col').dataset.stage;
                // Remove empty-state placeholder if present
                evt.to.querySelectorAll('.kanban-empty').forEach(e => e.remove());
                // Optimistically update count badges
                _updateKanbanCounts();
                const resp = await fetch(`/api/transcriptions/${cardId}/stage`, {
                    method:  'PATCH',
                    headers: { 'Content-Type': 'application/json' },
                    body:    JSON.stringify({ stage: newStage }),
                });
                if (!resp.ok) await loadPipeline(); // revert on failure
                else _updateKanbanCounts();
            },
        });
    });
}

function _updateKanbanCounts() {
    _STAGES.forEach(stage => {
        const col = document.querySelector(`[data-stage="${stage}"]`);
        if (!col) return;
        const count = col.querySelectorAll('.kanban-card').length;
        const badge = col.querySelector('.kanban-col-count');
        if (badge) badge.textContent = count;
    });
}

// ===== State =====
const state = {
    activeTab: 'upload',
    recording: false,
    mediaRecorder: null,
    audioChunks: [],
    recordingTimer: null,
    recordingSeconds: 0,
    analyser: null,
    animFrame: null,
    processing: false,
};

// ===== Tab Navigation =====
function switchTab(tabName) {
    state.activeTab = tabName;
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
    document.querySelector(`[data-tab="${tabName}"]`).classList.add('active');
    document.getElementById(`tab-${tabName}`).classList.add('active');

    // Hide transcription result panels on non-upload tabs
    const isUploadTab = ['upload', 'microphone', 'live'].includes(tabName);
    ['result-container', 'nlp-panel', 'progress-container'].forEach(id => {
        const el = document.getElementById(id);
        if (el && !isUploadTab) el.style.display = 'none';
    });

    if (tabName === 'history')   loadHistory();
    if (tabName === 'analytics') loadAnalytics();
    if (tabName === 'followups') loadFollowups();
    if (tabName === 'contacts')  loadContacts();
    if (tabName === 'inbox')     { showInboxSection(_activeInboxSection || 'queue'); }
}

// ===== File Upload =====
function initUpload() {
    const zone = document.getElementById('upload-zone');
    const input = document.getElementById('file-input');

    zone.addEventListener('dragover', (e) => {
        e.preventDefault();
        zone.classList.add('dragover');
    });

    zone.addEventListener('dragleave', () => {
        zone.classList.remove('dragover');
    });

    zone.addEventListener('drop', (e) => {
        e.preventDefault();
        zone.classList.remove('dragover');
        if (e.dataTransfer.files.length) {
            handleFileUpload(e.dataTransfer.files[0]);
        }
    });

    input.addEventListener('change', (e) => {
        if (e.target.files.length) {
            handleFileUpload(e.target.files[0]);
        }
    });
}

async function handleFileUpload(file) {
    if (state.processing) return;

    const validExts = ['mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'wma', 'opus', 'mp4', 'mov', 'mkv', 'webm', 'avi', 'm4v'];
    const ext = file.name.split('.').pop().toLowerCase();
    if (!validExts.includes(ext)) {
        showError(`Unsupported format: .${ext}`);
        return;
    }

    state.processing = true;
    showProgress(true);
    updateProgress(5, 'Uploading file...');
    updatePipeline('ingestion');

    const formData = new FormData();
    formData.append('file', file);
    formData.append('language', document.getElementById('language-select')?.value || 'en');

    try {
        // Simulate progress stages
        const progressStages = [
            { pct: 15, msg: 'Validating audio format...', step: 'ingestion' },
            { pct: 30, msg: 'Removing noise and silence...', step: 'preprocessor' },
            { pct: 55, msg: 'Transcribing with Faster-Whisper...', step: 'transcription' },
            { pct: 80, msg: 'Validating quality...', step: 'validation' },
            { pct: 90, msg: 'Saving to database...', step: 'storage' },
        ];

        let stageIdx = 0;
        const progressInterval = setInterval(() => {
            if (stageIdx < progressStages.length) {
                const s = progressStages[stageIdx];
                updateProgress(s.pct, s.msg);
                updatePipeline(s.step);
                stageIdx++;
            }
        }, 2000);

        const response = await fetch('/api/transcribe/upload', {
            method: 'POST',
            body: formData,
        });

        clearInterval(progressInterval);

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || 'Transcription failed');
        }

        updateProgress(100, 'Transcription complete!');
        updatePipeline('complete');
        showResult(data.transcription);
        // Auto-identify client in background
        identifyClientAndShow(data.transcription);

    } catch (err) {
        showError(err.message);
        updatePipeline('error');
    } finally {
        state.processing = false;
        setTimeout(() => showProgress(false), 1500);
    }
}

// ===== Client Intelligence After Upload =====

async function identifyClientAndShow(transcription) {
    const panel = document.getElementById('client-intel-panel');
    if (!panel) return;

    panel.style.display = 'block';
    panel.innerHTML = `
        <div class="ci-loading">
            <div class="ci-spinner"></div>
            <span>Checking client database…</span>
        </div>`;

    try {
        const res = await fetch('/api/contacts/identify', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                phone_number:      transcription.phone_number      || '',
                customer_company:  transcription.customer_company  || '',
                summary:           transcription.summary            || '',
                filename:          transcription.filename           || '',
            }),
        });
        const data = await res.json();
        renderClientIntelligenceCard(data, transcription);
    } catch (e) {
        panel.innerHTML = '';
    }
}

function renderClientIntelligenceCard(data, transcription) {
    const panel = document.getElementById('client-intel-panel');
    if (!panel) return;

    const status  = data.status;  // 'existing' | 'new_lead' | 'unknown'
    const contact = data.contact;
    const opps    = data.opportunities || [];
    const upsell  = data.upsell;

    if (status === 'unknown' || !contact) {
        panel.innerHTML = `
            <div class="ci-card ci-unknown">
                <div class="ci-icon">❓</div>
                <div class="ci-body">
                    <div class="ci-title">Client Not Found in Database</div>
                    <div class="ci-sub">This contact's phone number isn't in the CRM. You can manually create a contact from the Contacts tab.</div>
                </div>
            </div>`;
        return;
    }

    const isExisting = status === 'existing';
    const oppTagsHTML = opps.map(o => {
        const s = _oppStyle(o.name);
        return `<span class="ci-opp-tag" style="background:${s.bg};color:${s.color};border:1px solid ${s.border}">${o.name}</span>`;
    }).join('');

    const upsellBadge = upsell
        ? `<div class="ci-upsell">💡 <strong>Upsell opportunity:</strong> ${_esc(upsell)}</div>`
        : '';

    const contactId = contact.id;
    const company   = _esc(contact.company_name || '');
    const cname     = _esc(contact.contact_name  || '');
    const repName   = _esc(contact.assigned_rep  || '—');
    const calls     = contact.total_calls || 0;

    panel.innerHTML = `
        <div class="ci-card ${isExisting ? 'ci-existing' : 'ci-new'}">
            <div class="ci-header">
                <div class="ci-status-dot ${isExisting ? 'existing' : 'new'}"></div>
                <div class="ci-status-label">${isExisting ? '✅ Existing Client' : '🆕 New Lead'}</div>
                <div class="ci-actions-right">
                    <button class="ci-btn" onclick="openContactDetail(${contactId})">View Profile</button>
                </div>
            </div>
            <div class="ci-info-row">
                <div class="ci-company">${company}</div>
                <div class="ci-contact">${cname}</div>
                <div class="ci-meta-row">
                    <span class="ci-meta">👤 ${repName}</span>
                    <span class="ci-meta">📞 ${calls} previous call${calls !== 1 ? 's' : ''}</span>
                </div>
            </div>
            ${isExisting ? `
            <div class="ci-products-row">
                <span class="ci-label">Current Products:</span>
                <div class="ci-opp-tags">${oppTagsHTML || '<span style="color:var(--text-muted)">None linked</span>'}</div>
            </div>
            ${upsellBadge}
            ` : `
            <div class="ci-newlead-note">First interaction with BCI. A professional introduction email will help open the door.</div>
            `}
            <div class="ci-email-actions">
                <button class="ci-btn ci-btn-primary" onclick="generateContactEmail(${contactId}, ${JSON.stringify(transcription).replace(/"/g, '&quot;')})"
                    id="ci-gen-email-btn">
                    ✉️ ${isExisting ? 'Generate Engagement Email' : 'Generate Introduction Email'}
                </button>
            </div>
            <div id="ci-email-result"></div>
        </div>`;
}

async function generateContactEmail(contactId, transcription) {
    const btn = document.getElementById('ci-gen-email-btn');
    if (btn) { btn.disabled = true; btn.textContent = 'Generating…'; }

    try {
        const res = await fetch(`/api/contacts/${contactId}/generate-email`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                customer_company: transcription.customer_company || '',
                receiver_name:    transcription.receiver_name    || '',
                caller_name:      transcription.caller_name      || '',
                summary:          transcription.summary           || '',
            }),
        });
        const data = await res.json();
        const el = document.getElementById('ci-email-result');
        if (!el) return;
        el.innerHTML = `
            <div class="ci-email-preview">
                <div class="ci-email-text">${_esc(data.email || '')}</div>
                <button class="ci-btn" onclick="_copyCiEmail(this)" data-text="${_esc(data.email || '')}">📋 Copy</button>
            </div>`;
    } catch (e) {
        const el = document.getElementById('ci-email-result');
        if (el) el.innerHTML = `<div style="color:var(--danger);font-size:13px;padding:8px">Email generation failed.</div>`;
    } finally {
        if (btn) { btn.disabled = false; btn.textContent = '✉️ Regenerate'; }
    }
}

function _copyCiEmail(btn) {
    const text = btn.dataset.text || '';
    navigator.clipboard.writeText(text).then(() => {
        btn.textContent = '✅ Copied!';
        setTimeout(() => btn.textContent = '📋 Copy', 2000);
    });
}

// ===== Excel Import =====

async function importContactsFromExcel() {
    const input = document.getElementById('excel-file-input');
    if (!input || !input.files.length) {
        alert('Please select an Excel (.xlsx) or CSV file first.');
        return;
    }
    const file    = input.files[0];
    const btn     = document.getElementById('excel-import-btn');
    const resultEl = document.getElementById('excel-import-result');

    btn.disabled    = true;
    btn.textContent = 'Importing…';
    if (resultEl) resultEl.innerHTML = '';

    const formData = new FormData();
    formData.append('file', file);

    try {
        const res  = await fetch('/api/contacts/import-excel', { method: 'POST', body: formData });
        const data = await res.json();
        if (res.ok) {
            if (resultEl) resultEl.innerHTML = `
                <div class="import-success">
                    ✅ ${_esc(data.message)}
                </div>`;
            loadContacts();
        } else {
            if (resultEl) resultEl.innerHTML = `<div class="import-error">❌ ${_esc(data.error || 'Import failed.')}</div>`;
        }
    } catch (e) {
        if (resultEl) resultEl.innerHTML = `<div class="import-error">❌ Network error: ${e.message}</div>`;
    } finally {
        btn.disabled    = false;
        btn.textContent = 'Import';
        input.value     = '';
    }
}

// ===== Microphone Recording =====
async function toggleRecording() {
    if (state.recording) {
        stopRecording();
    } else {
        await startRecording();
    }
}

async function startRecording() {
    // Check if browser supports getUserMedia
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        // Most likely cause: page served over HTTP on a non-localhost origin
        const isInsecure = location.protocol === 'http:' && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1';
        if (isInsecure) {
            showMicError(
                'Microphone blocked — insecure connection',
                `Your browser blocks microphone access on <strong>HTTP</strong> connections to non-localhost addresses.<br><br>
                 To use the microphone, open the app on the same machine via:<br>
                 <code style="background:var(--surface-2,#1c2127);padding:2px 6px;border-radius:4px;">http://localhost:8000</code><br><br>
                 Or access it remotely over <strong>HTTPS</strong>.`
            );
        } else {
            showMicError(
                'Microphone not supported',
                'Your browser does not support microphone recording. Please use a modern browser like Chrome, Firefox, or Edge.'
            );
        }
        return;
    }

    try {
        const stream = await navigator.mediaDevices.getUserMedia({
            audio: {
                channelCount: 1,
                sampleRate: 16000,
                echoCancellation: true,
                noiseSuppression: true,
                autoGainControl: true,
            }
        });

        state.audioChunks = [];
        state.mediaRecorder = new MediaRecorder(stream, {
            mimeType: MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
                ? 'audio/webm;codecs=opus' : 'audio/webm'
        });

        state.mediaRecorder.ondataavailable = (e) => {
            if (e.data.size > 0) state.audioChunks.push(e.data);
        };

        state.mediaRecorder.onstop = async () => {
            stream.getTracks().forEach(t => t.stop());
            const blob = new Blob(state.audioChunks, { type: 'audio/webm' });
            await transcribeMicRecording(blob);
        };

        // Waveform visualization
        const audioCtx = new AudioContext();
        const source = audioCtx.createMediaStreamSource(stream);
        state.analyser = audioCtx.createAnalyser();
        state.analyser.fftSize = 256;
        source.connect(state.analyser);
        drawWaveform();

        state.mediaRecorder.start(250);
        state.recording = true;
        state.recordingSeconds = 0;

        // UI updates
        const btn = document.getElementById('mic-btn');
        btn.classList.add('recording');
        document.getElementById('mic-status').textContent = 'Recording... Click to stop';

        state.recordingTimer = setInterval(() => {
            state.recordingSeconds++;
            const m = Math.floor(state.recordingSeconds / 60);
            const s = state.recordingSeconds % 60;
            document.getElementById('mic-timer').textContent =
                `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
        }, 1000);

    } catch (err) {
        if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
            showMicError(
                'Microphone permission denied',
                'You blocked microphone access. To fix this:<br><br>' +
                '1. Click the <strong>🔒 lock icon</strong> in your browser\'s address bar<br>' +
                '2. Set <strong>Microphone</strong> to <em>Allow</em><br>' +
                '3. Refresh the page and try again.'
            );
        } else if (err.name === 'NotFoundError' || err.name === 'DevicesNotFoundError') {
            showMicError(
                'No microphone found',
                'No microphone was detected on this device. Please connect a microphone and try again.'
            );
        } else if (err.name === 'NotReadableError' || err.name === 'TrackStartError') {
            showMicError(
                'Microphone is in use',
                'Your microphone is being used by another application. Please close other apps using the microphone and try again.'
            );
        } else {
            showMicError('Microphone error', `Could not access microphone: ${err.message}`);
        }
    }
}

function showMicError(title, detail) {
    const container = document.getElementById('result-container');
    container.innerHTML = `
        <div class="result-card" style="border-color: var(--danger);">
            <div style="display:flex; align-items:flex-start; gap:14px; color:var(--danger);">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="28" height="28" style="flex-shrink:0;margin-top:2px;">
                    <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>
                </svg>
                <div>
                    <h3 style="margin-bottom:8px;">${escapeHtml(title)}</h3>
                    <p style="color:var(--text-secondary); font-size:14px; line-height:1.7;">${detail}</p>
                </div>
            </div>
        </div>`;
}

function stopRecording() {
    if (state.mediaRecorder && state.mediaRecorder.state !== 'inactive') {
        state.mediaRecorder.stop();
    }
    state.recording = false;
    clearInterval(state.recordingTimer);
    cancelAnimationFrame(state.animFrame);

    const btn = document.getElementById('mic-btn');
    btn.classList.remove('recording');
    document.getElementById('mic-status').textContent = 'Click to start recording';
}

function drawWaveform() {
    const canvas = document.getElementById('waveform');
    if (!canvas || !state.analyser) return;

    const ctx = canvas.getContext('2d');
    const bufLen = state.analyser.frequencyBinCount;
    const data = new Uint8Array(bufLen);
    const W = canvas.width;
    const H = canvas.height;

    function draw() {
        state.animFrame = requestAnimationFrame(draw);
        state.analyser.getByteFrequencyData(data);

        ctx.fillStyle = '#1c2127';
        ctx.fillRect(0, 0, W, H);

        const barW = (W / bufLen) * 2.5;
        let x = 0;
        for (let i = 0; i < bufLen; i++) {
            const barH = (data[i] / 255) * H;
            const hue = 210 + (data[i] / 255) * 40;
            ctx.fillStyle = `hsl(${hue}, 80%, ${50 + (data[i] / 255) * 20}%)`;
            ctx.fillRect(x, H - barH, barW - 1, barH);
            x += barW;
        }
    }
    draw();
}

async function transcribeMicRecording(blob) {
    state.processing = true;
    showProgress(true);
    updateProgress(10, 'Processing microphone recording...');
    updatePipeline('ingestion');

    const formData = new FormData();
    formData.append('file', blob, 'recording.webm');
    formData.append('language', document.getElementById('language-select')?.value || 'en');

    try {
        const stages = [
            { pct: 25, msg: 'Cleaning audio...', step: 'preprocessor' },
            { pct: 50, msg: 'Transcribing speech...', step: 'transcription' },
            { pct: 80, msg: 'Validating...', step: 'validation' },
        ];
        let idx = 0;
        const iv = setInterval(() => {
            if (idx < stages.length) {
                updateProgress(stages[idx].pct, stages[idx].msg);
                updatePipeline(stages[idx].step);
                idx++;
            }
        }, 2000);

        const response = await fetch('/api/transcribe/microphone', {
            method: 'POST',
            body: formData,
        });

        clearInterval(iv);
        const data = await response.json();

        if (!response.ok) throw new Error(data.error || 'Transcription failed');

        updateProgress(100, 'Done!');
        updatePipeline('complete');
        showResult(data.transcription);

    } catch (err) {
        showError(err.message);
        updatePipeline('error');
    } finally {
        state.processing = false;
        setTimeout(() => showProgress(false), 1500);
    }
}

// ===== Progress UI =====
function showProgress(show) {
    const el = document.getElementById('progress-container');
    if (show) {
        el.classList.add('active');
    } else {
        el.classList.remove('active');
    }
}

function updateProgress(pct, message) {
    document.getElementById('progress-fill').style.width = pct + '%';
    document.getElementById('progress-pct').textContent = pct + '%';
    document.getElementById('progress-message').textContent = message;
}

function updatePipeline(currentStep) {
    const steps = ['ingestion', 'preprocessor', 'transcription', 'validation',
                   'refinement', 'summary', 'sentiment', 'diarization', 'storage'];
    const stepEls = document.querySelectorAll('.pipeline-step');

    if (currentStep === 'complete') {
        stepEls.forEach(el => { el.classList.remove('active'); el.classList.add('done'); });
        return;
    }
    if (currentStep === 'error') {
        stepEls.forEach(el => {
            if (el.classList.contains('active')) {
                el.classList.remove('active');
                el.classList.add('error');
            }
        });
        return;
    }

    const idx = steps.indexOf(currentStep);
    stepEls.forEach((el, i) => {
        el.classList.remove('active', 'done', 'error');
        if (i < idx) el.classList.add('done');
        else if (i === idx) el.classList.add('active');
    });
}

// ===== Results Display =====
function showResult(transcription) {
    const container = document.getElementById('result-container');
    if (!transcription || !transcription.full_text) {
        container.innerHTML = `
            <div class="empty-state">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>
                <h3>No speech detected</h3>
                <p>The audio might be empty or too noisy. Try a cleaner recording.</p>
            </div>`;
        return;
    }

    const conf = transcription.avg_confidence || 0;
    const confClass = conf >= 0.8 ? 'confidence-high' : conf >= 0.5 ? 'confidence-med' : 'confidence-low';
    const confLabel = conf >= 0.8 ? 'High' : conf >= 0.5 ? 'Medium' : 'Low';

    let segmentsHTML = '';
    if (transcription.segments && transcription.segments.length > 0) {
        segmentsHTML = `
            <div class="segments-list">
                <h4 style="font-size:14px; color:var(--text-secondary); margin-bottom:12px; font-weight:500;">
                    Segments (${transcription.segments.length})
                </h4>
                ${transcription.segments.map(s => `
                    <div class="segment-item">
                        <span class="segment-time">${formatTime(s.start)} → ${formatTime(s.end)}</span>
                        <span class="segment-text">${escapeHtml(s.text)}</span>
                        <span class="segment-conf ${s.confidence >= 0.7 ? 'confidence-high' : s.confidence >= 0.4 ? 'confidence-med' : 'confidence-low'}"
                              style="padding:2px 6px; border-radius:4px; font-size:11px;">
                            ${(s.confidence * 100).toFixed(0)}%
                        </span>
                    </div>
                `).join('')}
            </div>`;
    }

    container.innerHTML = `
        <div class="result-card">
            <div class="result-header">
                <h3>Transcription Result</h3>
                <div class="result-meta">
                    <div class="meta-item">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="14" height="14"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>
                        <span class="value">${formatDuration(transcription.duration || 0)}</span>
                    </div>
                    <div class="meta-item">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="14" height="14"><path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/></svg>
                        <span class="value">${transcription.processing_time?.toFixed(1) || '?'}s</span>
                    </div>
                    <span class="confidence-badge ${confClass}">${confLabel} (${(conf * 100).toFixed(0)}%)</span>
                </div>
            </div>

            <div class="transcript-text" id="transcript-text">${escapeHtml(transcription.full_text)}</div>

            ${segmentsHTML}

            <div class="actions">
                <button class="btn btn-primary" onclick="downloadResult('txt')">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
                    Download TXT
                </button>
                <button class="btn" onclick="downloadResult('srt')">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
                    Download SRT
                </button>
                <button class="btn" onclick="downloadResult('json')">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
                    Download JSON
                </button>
                <button class="btn" onclick="copyToClipboard()">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/></svg>
                    Copy Text
                </button>
            </div>
        </div>`;

    // Store current result for downloads
    window._currentResult = transcription;

    // ── NLP Analysis Panel ──────────────────────────────────────────
    renderNlpPanel(transcription);
}

/**
 * Render the NLP analysis panel with summary, refined text, and speaker turns.
 */
function renderNlpPanel(transcription) {
    const panel = document.getElementById('nlp-panel');
    if (!panel) return;

    const summary        = transcription.summary;
    const refinedText    = transcription.refined_text;
    const speakers       = transcription.speaker_transcript;

    // Hide panel if nothing to show
    if (!summary && !refinedText && (!speakers || speakers.length === 0) && !transcription.lead_stage) {
        panel.style.display = 'none';
        return;
    }

    panel.style.display = 'flex';

    // ── Summary Card ──
    const summaryCard = document.getElementById('summary-card');
    if (summary) {
        summaryCard.style.display = 'block';
        document.getElementById('summary-text').textContent = summary;
    } else {
        summaryCard.style.display = 'none';
    }

    // ── Sales Intelligence Card ──
    renderSalesCard(transcription);

    // ── Refined Transcript Card ──
    const refinedCard = document.getElementById('refined-card');
    if (refinedText) {
        refinedCard.style.display = 'block';
        document.getElementById('refined-text').textContent = refinedText;
    } else {
        refinedCard.style.display = 'none';
    }

    // ── Speaker Conversation Card (collapsible, hidden by default) ──
    const speakerCard = document.getElementById('speaker-card');
    if (speakers && speakers.length > 0) {
        speakerCard.style.display = 'block';
        window._currentSpeakerTranscript = speakers;

        // Update turn count badge
        const countBadge = document.getElementById('speaker-turn-count');
        if (countBadge) countBadge.textContent = `${speakers.length} turns`;

        // Build bubbles (rendered but hidden until user expands)
        const conv = document.getElementById('speaker-conversation');
        conv.innerHTML = speakers.map((turn, i) => {
            const num   = turn.speaker.replace(/\D/g, '') || '1';
            const cls   = num === '1' ? 'speaker-1'
                        : num === '2' ? 'speaker-2' : 'speaker-other';
            const init  = turn.speaker.replace('Speaker ', 'S');
            const time  = formatTime(turn.start) + ' \u2192 ' + formatTime(turn.end);
            return `
            <div class="speaker-turn ${cls}" style="animation-delay:${i * 0.05}s">
                <div class="speaker-avatar">${escapeHtml(init)}</div>
                <div class="speaker-bubble-wrap">
                    <div class="speaker-label">${escapeHtml(turn.speaker)}</div>
                    <div class="speaker-bubble">${escapeHtml(turn.text)}</div>
                    <div class="speaker-time">${time}</div>
                </div>
            </div>`;
        }).join('');

        // Always start collapsed
        const body    = document.getElementById('speaker-body');
        const chevron = document.getElementById('speaker-chevron');
        if (body)    body.style.display    = 'none';
        if (chevron) chevron.style.transform = 'rotate(0deg)';
    } else {
        speakerCard.style.display = 'none';
        window._currentSpeakerTranscript = null;
    }
}

/**
 * Render the Sales Intelligence card.
 */
function renderSalesCard(transcription) {
    const card = document.getElementById('sales-card');
    if (!card) return;

    const stage     = transcription.lead_stage;
    const intent    = transcription.sales_intent;

    // Objections: stored as JSON array or already parsed
    let objections = [];
    if (transcription.sales_objections) {
        try {
            objections = typeof transcription.sales_objections === 'string'
                ? JSON.parse(transcription.sales_objections)
                : transcription.sales_objections;
        } catch (_) { objections = []; }
    }

    const nextAction  = transcription.next_action   || '';
    const stageReason = transcription.stage_reason  || '';

    // CRM fields
    const company = transcription.customer_company || '';
    const receiver = transcription.receiver_name || '';
    let painPoints = [];
    if (transcription.customer_pain_points) {
        try {
            painPoints = typeof transcription.customer_pain_points === 'string'
                ? JSON.parse(transcription.customer_pain_points)
                : transcription.customer_pain_points;
        } catch (_) { painPoints = []; }
    }

    // Save for Copy JSON
    window._currentSalesData = { lead_stage: stage, sales_intent: intent,
        customer_company: company, receiver_name: receiver,
        objections, customer_pain_points: painPoints,
        next_action: nextAction, stage_reason: stageReason };

    // Hide card if no sales data
    if (!stage && !intent) {
        card.style.display = 'none';
        return;
    }
    card.style.display = 'block';

    // ── Stage badge ──
    const stageBadge = document.getElementById('stage-badge');
    const stageClass = {
        'Suspect':  'stage-suspect',
        'T0':       'stage-t0',
        'T1':       'stage-t1',
        'T2':       'stage-t2',
        'T3':       'stage-t3',
        'T4 Won':   'stage-t4-won',
        'T4 Loss':  'stage-t4-loss',
    }[stage] || 'stage-t0';
    stageBadge.className = `stage-badge ${stageClass}`;
    stageBadge.textContent = stage || '—';

    // ── Intent badge ──
    const intentBadge = document.getElementById('sales-intent-badge');
    const intentClass = { 'High': 'intent-high', 'Medium': 'intent-medium', 'Low': 'intent-low' }[intent] || 'intent-medium';
    intentBadge.className  = `intent-badge ${intentClass}`;
    intentBadge.textContent = intent || '—';

    // ── Company ──
    const companyItem = document.getElementById('sales-company-item');
    const companyVal  = document.getElementById('sales-company-value');
    if (company) {
        companyItem.style.display = 'block';
        companyVal.textContent = company;
    } else {
        companyItem.style.display = 'none';
    }

    // ── Contact ──
    const receiverItem = document.getElementById('sales-receiver-item');
    const receiverVal  = document.getElementById('sales-receiver-value');
    if (receiver) {
        receiverItem.style.display = 'block';
        receiverVal.textContent = receiver;
    } else {
        receiverItem.style.display = 'none';
    }

    // ── Pain Points ──
    const painsBlock = document.getElementById('sales-pains-block');
    const painsList  = document.getElementById('sales-pains-list');
    if (painPoints && painPoints.length > 0) {
        painsBlock.style.display = 'block';
        painsList.innerHTML = painPoints.map(p => `<li>${escapeHtml(p)}</li>`).join('');
    } else {
        painsBlock.style.display = 'none';
    }

    // ── Objections ──
    const objBlock = document.getElementById('sales-objections-block');
    const objList  = document.getElementById('sales-objections-list');
    if (objections && objections.length > 0) {
        objBlock.style.display = 'block';
        objList.innerHTML = objections.map(o => `<li>${escapeHtml(o)}</li>`).join('');
    } else {
        objBlock.style.display = 'none';
    }

    // ── Next Action ──
    const nextBlock = document.getElementById('sales-next-action-block');
    const nextEl    = document.getElementById('sales-next-action');
    if (nextAction) {
        nextBlock.style.display = 'block';
        nextEl.textContent = nextAction;
    } else {
        nextBlock.style.display = 'none';
    }

    // ── Stage Reason ──
    const reasonBlock = document.getElementById('sales-reason-block');
    const reasonEl    = document.getElementById('sales-stage-reason');
    if (stageReason) {
        reasonBlock.style.display = 'block';
        reasonEl.textContent = stageReason;
    } else {
        reasonBlock.style.display = 'none';
    }
}

/** Toggle speaker conversation panel open/closed. */
function toggleSpeakerPanel() {
    const body    = document.getElementById('speaker-body');
    const chevron = document.getElementById('speaker-chevron');
    if (!body) return;

    const isOpen = body.style.display !== 'none';
    body.style.display      = isOpen ? 'none' : 'block';
    chevron.style.transform = isOpen ? 'rotate(0deg)' : 'rotate(180deg)';
}

/** Download speaker transcript as a formatted TXT file. */
function downloadSpeakerTranscript() {
    const speakers = window._currentSpeakerTranscript;
    if (!speakers || speakers.length === 0) return;

    const filename = (window._currentResult?.filename || 'transcript').replace(/\.[^.]+$/, '');
    const lines = speakers.map(t =>
        `[${formatTime(t.start)} → ${formatTime(t.end)}] ${t.speaker}:\n${t.text}`
    );
    const content = lines.join('\n\n');

    const blob = new Blob([content], { type: 'text/plain' });
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement('a');
    a.href     = url;
    a.download = `${filename}_speakers.txt`;
    a.click();
    URL.revokeObjectURL(url);
}


// ===== History Tab =====
async function loadHistory() {
    const container = document.getElementById('history-container');
    try {
        const response = await fetch('/api/transcriptions');
        const data = await response.json();

        if (!data.transcriptions || data.transcriptions.length === 0) {
            container.innerHTML = `
                <div class="empty-state">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M12 8v4l3 3"/><circle cx="12" cy="12" r="10"/></svg>
                    <h3>No transcriptions yet</h3>
                    <p>Upload an audio file or record from your microphone to get started.</p>
                </div>`;
            return;
        }

        container.innerHTML = `
            <table class="history-table">
                <thead>
                    <tr>
                        <th>File</th>
                        <th>Duration</th>
                        <th>Confidence</th>
                        <th>Sentiment</th>
                        <th>Date</th>
                        <th>Status</th>
                        <th>Actions</th>
                    </tr>
                </thead>
                <tbody>
                    ${data.transcriptions.map(t => `
                        <tr>
                            <td style="font-weight:500;">${escapeHtml(t.filename)}</td>
                            <td>${formatDuration(t.duration)}</td>
                            <td>
                                <span class="confidence-badge ${t.avg_confidence >= 0.8 ? 'confidence-high' : t.avg_confidence >= 0.5 ? 'confidence-med' : 'confidence-low'}">
                                    ${(t.avg_confidence * 100).toFixed(0)}%
                                </span>
                            </td>
                            <td>
                                ${t.sentiment
                                    ? `<span class="sentiment-pill ${t.sentiment.toLowerCase()}">${t.sentiment}</span>`
                                    : `<span class="sentiment-pill unknown">—</span>`
                                }
                            </td>
                            <td style="color:var(--text-secondary);">${new Date(t.created_at).toLocaleDateString()}</td>
                            <td><span class="status-badge status-${t.status}">${t.status}</span></td>
                            <td>
                                <div style="display:flex;gap:4px;">
                                    <button class="btn" style="padding:6px 10px;" onclick="viewTranscription(${t.id})">View</button>
                                    <button class="btn btn-danger" style="padding:6px 10px;" onclick="deleteTranscription(${t.id})">Delete</button>
                                </div>
                            </td>
                        </tr>
                    `).join('')}
                </tbody>
            </table>`;
    } catch (err) {
        container.innerHTML = `<div class="empty-state"><h3>Failed to load history</h3><p>${err.message}</p></div>`;
    }
}

async function viewTranscription(id) {
    try {
        const response = await fetch(`/api/transcriptions/${id}`);
        const data = await response.json();
        switchTab('upload');
        showResult({
            filename:           data.filename,
            full_text:          data.full_text,
            refined_text:       data.refined_text,
            summary:            data.summary,
            sentiment:          data.sentiment,
            sentiment_score:    data.sentiment_score,
            flagged_for_review: data.flagged_for_review,
            speaker_transcript: data.speaker_transcript || [],
            duration:           data.duration,
            avg_confidence:     data.avg_confidence,
            processing_time:    data.processing_time,
            segments: (data.segments || []).map(s => ({
                id:         s.segment_index,
                start:      s.start_time,
                end:        s.end_time,
                text:       s.text,
                confidence: s.confidence
            }))
        });
        window._currentTranscriptionId = id;
    } catch (err) {
        showError('Failed to load transcription');
    }
}

async function deleteTranscription(id) {
    if (!confirm('Delete this transcription?')) return;
    try {
        await fetch(`/api/transcriptions/${id}`, { method: 'DELETE' });
        loadHistory();
    } catch (err) {
        showError('Failed to delete');
    }
}

// ===== Downloads =====
function downloadResult(format) {
    const result = window._currentResult;
    const id = window._currentTranscriptionId;

    if (id) {
        window.open(`/api/transcriptions/${id}/download?format=${format}`, '_blank');
        return;
    }

    if (!result) return;

    let content, mime, ext;
    if (format === 'txt') {
        content = result.full_text;
        mime = 'text/plain';
        ext = 'txt';
    } else if (format === 'json') {
        content = JSON.stringify(result, null, 2);
        mime = 'application/json';
        ext = 'json';
    } else if (format === 'srt') {
        content = generateSRT(result.segments || []);
        mime = 'text/plain';
        ext = 'srt';
    }

    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `transcript.${ext}`;
    a.click();
    URL.revokeObjectURL(url);
}

function generateSRT(segments) {
    return segments.map((s, i) => {
        const start = formatSRTTime(s.start);
        const end = formatSRTTime(s.end);
        return `${i + 1}\n${start} --> ${end}\n${s.text}\n`;
    }).join('\n');
}

function formatSRTTime(sec) {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = Math.floor(sec % 60);
    const ms = Math.floor((sec % 1) * 1000);
    return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')},${String(ms).padStart(3,'0')}`;
}

function copyToClipboard() {
    const text = document.getElementById('transcript-text')?.textContent || '';
    navigator.clipboard.writeText(text).then(() => {
        const btn = event.target.closest('.btn');
        const orig = btn.innerHTML;
        btn.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16"><polyline points="20 6 9 17 4 12"/></svg> Copied!';
        setTimeout(() => btn.innerHTML = orig, 2000);
    });
}

// ===== Utilities =====
function formatTime(sec) {
    if (!sec && sec !== 0) return '00:00';
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    const ms = Math.floor((sec % 1) * 100);
    return `${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}.${String(ms).padStart(2,'0')}`;
}

function formatDuration(sec) {
    if (!sec) return '0s';
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

function showError(message) {
    const container = document.getElementById('result-container');
    container.innerHTML = `
        <div class="result-card" style="border-color: var(--danger);">
            <div style="display:flex; align-items:center; gap:12px; color:var(--danger);">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="24" height="24">
                    <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>
                </svg>
                <div>
                    <h3 style="margin-bottom:4px;">Error</h3>
                    <p style="color:var(--text-secondary); font-size:14px;">${escapeHtml(message)}</p>
                </div>
            </div>
        </div>`;
}
// ===== Live Transcription =====
const liveState = {
    active: false,
    ws: null,
    stream: null,
    mediaRecorder: null,
    timer: null,
    seconds: 0,
    analyser: null,
    animFrame: null,
    startTime: null,
};

function toggleLive() {
    if (liveState.active) {
        stopLive();
    } else {
        startLive();
    }
}

async function startLive() {
    // Check secure context
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        const isInsecure = location.protocol === 'http:' && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1';
        if (isInsecure) {
            showMicError('Microphone blocked — insecure connection',
                `Open the app via <code>http://localhost:8000</code> to use live transcription.`);
        } else {
            showMicError('Microphone not supported', 'Use a modern browser like Chrome, Firefox, or Edge.');
        }
        return;
    }

    try {
        // Get mic access
        liveState.stream = await navigator.mediaDevices.getUserMedia({
            audio: { channelCount: 1, sampleRate: 16000, echoCancellation: true, noiseSuppression: true, autoGainControl: true }
        });
    } catch (err) {
        showMicError('Microphone permission denied',
            'Click the 🔒 lock icon in the address bar → Set Microphone to Allow → Refresh.');
        return;
    }

    // Connect WebSocket
    const wsProtocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    liveState.ws = new WebSocket(`${wsProtocol}//${location.host}/api/ws/live-transcribe`);

    liveState.ws.onopen = () => {
        document.getElementById('live-status').textContent = 'Loading model...';
    };

    liveState.ws.onmessage = (event) => {
        const msg = JSON.parse(event.data);

        if (msg.type === 'ready') {
            // Tiny model loaded — start recording
            startLiveRecording();

        } else if (msg.type === 'transcript') {
            // Real-time preview from tiny model
            appendLiveChunk(msg.text);

        } else if (msg.type === 'processing') {
            // Server is running final high-quality transcription
            document.getElementById('live-status').textContent = msg.message || 'Processing...';

        } else if (msg.type === 'final') {
            // Full transcript from large model — display and close
            displayFinalLiveTranscript(msg);
            if (liveState.ws) {
                liveState.ws.close();
                liveState.ws = null;
            }
            // Fully reset UI now
            const indicator = document.getElementById('live-indicator');
            indicator.classList.remove('active');
            indicator.innerHTML = '<span class="live-dot"></span> Stopped';
            document.getElementById('live-status').textContent = 'Click to start live transcription';

        } else if (msg.type === 'silence') {
            // No speech in this chunk — ignore

        } else if (msg.type === 'error') {
            appendLiveChunk(`[Error: ${msg.message}]`, true);
        }
    };

    liveState.ws.onerror = () => {
        document.getElementById('live-status').textContent = 'Connection failed';
        stopLive();
    };

    liveState.ws.onclose = () => {
        if (liveState.active) stopLive();
    };
}

function startLiveRecording() {
    liveState.active = true;
    liveState.startTime = Date.now();
    liveState.seconds = 0;

    // UI updates
    const btn = document.getElementById('live-btn');
    btn.classList.add('active');
    btn.querySelector('.live-icon-start').style.display = 'none';
    btn.querySelector('.live-icon-stop').style.display = 'block';
    document.getElementById('live-status').textContent = 'Listening... Click to stop';
    document.getElementById('live-indicator').classList.add('active');
    document.getElementById('live-indicator').innerHTML = '<span class="live-dot"></span> Live';
    document.getElementById('live-transcript-footer').style.display = 'flex';

    // Timer
    liveState.timer = setInterval(() => {
        liveState.seconds++;
        const m = Math.floor(liveState.seconds / 60);
        const s = liveState.seconds % 60;
        document.getElementById('live-timer').textContent =
            `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    }, 1000);

    // Waveform
    const audioCtx = new AudioContext();
    const source = audioCtx.createMediaStreamSource(liveState.stream);
    liveState.analyser = audioCtx.createAnalyser();
    liveState.analyser.fftSize = 256;
    source.connect(liveState.analyser);
    drawLiveWaveform();

    // MediaRecorder — send chunks every 3 seconds
    liveState.mediaRecorder = new MediaRecorder(liveState.stream, {
        mimeType: MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
            ? 'audio/webm;codecs=opus' : 'audio/webm'
    });

    liveState.mediaRecorder.ondataavailable = (e) => {
        if (e.data.size > 0 && liveState.ws && liveState.ws.readyState === WebSocket.OPEN) {
            liveState.ws.send(e.data);
        }
    };

    liveState.mediaRecorder.start(3000); // 3-second chunks
}

function stopLive() {
    liveState.active = false;

    // Stop timer & waveform immediately
    clearInterval(liveState.timer);
    cancelAnimationFrame(liveState.animFrame);

    // Update button UI to show we've stopped recording
    const btn = document.getElementById('live-btn');
    btn.classList.remove('active');
    btn.querySelector('.live-icon-start').style.display = 'block';
    btn.querySelector('.live-icon-stop').style.display = 'none';
    btn.disabled = true; // prevent double-click during final processing

    const indicator = document.getElementById('live-indicator');
    indicator.classList.remove('active');
    indicator.innerHTML = '<span class="live-dot"></span> Finalizing...';
    document.getElementById('live-status').textContent = 'Processing final transcript — please wait...';

    // Stop mic stream
    if (liveState.stream) {
        liveState.stream.getTracks().forEach(t => t.stop());
        liveState.stream = null;
    }

    // When recorder fully stops (last chunk flushed), send stop command
    // The WS stays open so the server can return the final high-quality result
    if (liveState.mediaRecorder && liveState.mediaRecorder.state !== 'inactive') {
        liveState.mediaRecorder.onstop = () => {
            // Small delay to ensure last binary chunk reaches the server first
            setTimeout(() => {
                if (liveState.ws && liveState.ws.readyState === WebSocket.OPEN) {
                    liveState.ws.send(JSON.stringify({ type: 'stop' }));
                } else {
                    // WS already gone — just reset
                    _resetLiveUI();
                }
            }, 300);
        };
        liveState.mediaRecorder.stop();
    } else {
        // Recorder not active — send stop directly
        if (liveState.ws && liveState.ws.readyState === WebSocket.OPEN) {
            liveState.ws.send(JSON.stringify({ type: 'stop' }));
        } else {
            _resetLiveUI();
        }
    }
}

function _resetLiveUI() {
    document.getElementById('live-btn').disabled = false;
    document.getElementById('live-status').textContent = 'Click to start live transcription';
    const indicator = document.getElementById('live-indicator');
    indicator.classList.remove('active');
    indicator.innerHTML = '<span class="live-dot"></span> Stopped';
    if (liveState.ws) {
        liveState.ws.close();
        liveState.ws = null;
    }
}

function drawLiveWaveform() {
    const canvas = document.getElementById('live-waveform');
    if (!canvas || !liveState.analyser) return;

    const ctx = canvas.getContext('2d');
    const bufLen = liveState.analyser.frequencyBinCount;
    const data = new Uint8Array(bufLen);
    const W = canvas.width;
    const H = canvas.height;

    function draw() {
        if (!liveState.active) return;
        liveState.animFrame = requestAnimationFrame(draw);
        liveState.analyser.getByteFrequencyData(data);

        ctx.fillStyle = '#1c2127';
        ctx.fillRect(0, 0, W, H);

        const barW = (W / bufLen) * 2.5;
        let x = 0;
        for (let i = 0; i < bufLen; i++) {
            const barH = (data[i] / 255) * H;
            const hue = 150 + (data[i] / 255) * 30; // green-teal for live
            ctx.fillStyle = `hsl(${hue}, 70%, ${40 + (data[i] / 255) * 25}%)`;
            ctx.fillRect(x, H - barH, barW - 1, barH);
            x += barW;
        }
    }
    draw();
}

function appendLiveChunk(text, isError = false) {
    const body = document.getElementById('live-transcript-body');
    const empty = body.querySelector('.live-empty');
    if (empty) empty.remove();

    const elapsed = Math.floor((Date.now() - liveState.startTime) / 1000);
    const m = Math.floor(elapsed / 60);
    const s = elapsed % 60;
    const timeStr = `${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;

    const chunk = document.createElement('div');
    chunk.className = `live-chunk${isError ? ' pending' : ''}`;
    chunk.innerHTML = `<span class="chunk-time">[${timeStr}]</span><span class="chunk-text">${escapeHtml(text)}</span>`;
    body.appendChild(chunk);

    // Auto-scroll to bottom
    body.scrollTop = body.scrollHeight;
}

function displayFinalLiveTranscript(msg) {
    // Re-enable the start button
    document.getElementById('live-btn').disabled = false;

    const body = document.getElementById('live-transcript-body');

    if (!msg.text) {
        body.innerHTML = '<div class="live-empty">No speech detected in the recording.</div>';
        return;
    }

    // Replace real-time previews with the high-quality final result
    body.innerHTML = '';

    // Header banner
    const banner = document.createElement('div');
    banner.style.cssText = 'margin-bottom:12px; padding:8px 12px; background:var(--success-bg); border:1px solid var(--success); border-radius:var(--radius-xs); font-size:12px; color:var(--success); font-weight:600;';
    const dur = msg.duration ? ` · ${Math.round(msg.duration)}s audio` : '';
    const lang = msg.language ? ` · ${msg.language.toUpperCase()}` : '';
    banner.textContent = `✓ Final high-quality transcript${dur}${lang}`;
    body.appendChild(banner);

    if (msg.segments && msg.segments.length > 0) {
        // Show timestamped segments
        msg.segments.forEach(seg => {
            if (!seg.text) return;
            const ts = formatTime(seg.start);
            const div = document.createElement('div');
            div.className = 'live-chunk';
            div.innerHTML = `<span class="chunk-time">[${ts}]</span><span class="chunk-text">${escapeHtml(seg.text)}</span>`;
            body.appendChild(div);
        });
    } else {
        // Fallback: plain text
        const div = document.createElement('div');
        div.className = 'live-chunk';
        div.innerHTML = `<span class="chunk-text">${escapeHtml(msg.text)}</span>`;
        body.appendChild(div);
    }

    body.scrollTop = body.scrollHeight;
}

function copyLiveTranscript() {
    const chunks = document.querySelectorAll('#live-transcript-body .chunk-text');
    const text = Array.from(chunks).map(c => c.textContent).join(' ');
    navigator.clipboard.writeText(text).then(() => {
        const btn = event.target.closest('.btn');
        const orig = btn.innerHTML;
        btn.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16"><polyline points="20 6 9 17 4 12"/></svg> Copied!';
        setTimeout(() => btn.innerHTML = orig, 2000);
    });
}

function clearLiveTranscript() {
    document.getElementById('live-transcript-body').innerHTML =
        '<div class="live-empty">Your live transcript will appear here as you speak...</div>';
}

// ===== Initialization =====
document.addEventListener('DOMContentLoaded', () => {
    _initAuth();   // check token → show login overlay or app
    initUpload();
    refreshNotifCount();

    // Tab click handlers
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            switchTab(btn.dataset.tab);
            if (btn.dataset.tab === 'history')  loadHistory();
            if (btn.dataset.tab === 'pipeline') loadPipeline();
        });
    });

    // Set canvas dimensions for mic tab
    const canvas = document.getElementById('waveform');
    if (canvas) {
        canvas.width = canvas.offsetWidth * 2;
        canvas.height = canvas.offsetHeight * 2;
        const ctx = canvas.getContext('2d');
        ctx.scale(2, 2);
    }

    // Set canvas dimensions for live tab
    const liveCanvas = document.getElementById('live-waveform');
    if (liveCanvas) {
        liveCanvas.width = liveCanvas.offsetWidth * 2;
        liveCanvas.height = liveCanvas.offsetHeight * 2;
        const ctx2 = liveCanvas.getContext('2d');
        ctx2.scale(2, 2);
    }

    // Restore saved theme on load
    if (localStorage.getItem('theme') === 'light') {
        document.body.classList.add('light-mode');
        document.getElementById('theme-icon-dark').style.display = 'none';
        document.getElementById('theme-icon-light').style.display = '';
    }
});

// ===== Dark / Light Mode Toggle =====
function toggleTheme() {
    const isLight = document.body.classList.toggle('light-mode');
    const iconDark = document.getElementById('theme-icon-dark');
    const iconLight = document.getElementById('theme-icon-light');

    if (isLight) {
        iconDark.style.display = 'none';
        iconLight.style.display = '';
        localStorage.setItem('theme', 'light');
    } else {
        iconDark.style.display = '';
        iconLight.style.display = 'none';
        localStorage.setItem('theme', 'dark');
    }
}

// ===== Copy Call Summary =====
function copySummary() {
    const text = document.getElementById('summary-text')?.innerText?.trim();
    if (!text) return;

    navigator.clipboard.writeText(text).then(() => {
        const btn     = document.getElementById('copy-summary-btn');
        const copyIco = document.getElementById('copy-icon');
        const checkIco = document.getElementById('copy-check-icon');
        const label   = document.getElementById('copy-btn-label');

        // Show success state
        btn.classList.add('copied');
        copyIco.style.display  = 'none';
        checkIco.style.display = '';
        label.textContent = 'Copied!';

        // Reset after 2 seconds
        setTimeout(() => {
            btn.classList.remove('copied');
            copyIco.style.display  = '';
            checkIco.style.display = 'none';
            label.textContent = 'Copy';
        }, 2000);
    }).catch(() => {
        // Fallback for older browsers
        const range = document.createRange();
        range.selectNode(document.getElementById('summary-text'));
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(range);
        document.execCommand('copy');
        window.getSelection().removeAllRanges();
    });
}

// ===== Analytics Dashboard =====
const _charts = {};

function _destroyChart(id) {
    if (_charts[id]) { _charts[id].destroy(); delete _charts[id]; }
}

function _chartDefaults() {
    return {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { color: '#94a3b8', font: { size: 12 } } } },
    };
}

async function loadAnalytics() {
    try {
        const res  = await fetch('/api/analytics');
        const data = await res.json();

        if (data.total_calls === 0) {
            document.getElementById('analytics-stats').style.display = 'none';
            document.querySelector('.analytics-grid').style.display  = 'none';
            document.getElementById('analytics-empty').style.display = 'block';
            return;
        }
        document.getElementById('analytics-stats').style.display = '';
        document.querySelector('.analytics-grid').style.display  = '';
        document.getElementById('analytics-empty').style.display = 'none';

        // ── Stat cards ──
        document.getElementById('stat-total').textContent    = data.total_calls;
        document.getElementById('stat-winrate').textContent  = data.win_rate !== null ? data.win_rate + '%' : 'N/A';
        document.getElementById('stat-duration').textContent = data.avg_duration > 0
            ? Math.floor(data.avg_duration / 60) + 'm ' + Math.floor(data.avg_duration % 60) + 's'
            : 'N/A';
        document.getElementById('stat-week').textContent = data.calls_this_week;

        // ── Stage pipeline (horizontal bar) ──
        const stageOrder  = ['Suspect','T0','T1','T2','T3','T4 Won','T4 Loss'];
        const stageColors = [
            'rgba(148,163,184,0.7)',
            'rgba(59,130,246,0.8)',
            'rgba(139,92,246,0.8)',
            'rgba(234,179,8,0.8)',
            'rgba(249,115,22,0.8)',
            'rgba(34,197,94,0.8)',
            'rgba(239,68,68,0.8)',
        ];
        const stageCounts = stageOrder.map(s => data.by_stage[s] || 0);
        _destroyChart('stages');
        _charts['stages'] = new Chart(document.getElementById('chart-stages'), {
            type: 'bar',
            data: {
                labels: stageOrder,
                datasets: [{ data: stageCounts, backgroundColor: stageColors,
                    borderRadius: 6, borderSkipped: false }]
            },
            options: {
                ..._chartDefaults(),
                indexAxis: 'y',
                plugins: { legend: { display: false } },
                scales: {
                    x: { ticks: { color: '#94a3b8', stepSize: 1 }, grid: { color: 'rgba(255,255,255,0.05)' } },
                    y: { ticks: { color: '#e2e8f0' }, grid: { display: false } }
                }
            }
        });

        // ── Sentiment doughnut ──
        const sentLabels = ['Positive','Neutral','Negative'];
        const sentColors = ['rgba(52,211,153,0.8)','rgba(148,163,184,0.7)','rgba(248,113,113,0.8)'];
        _destroyChart('sentiment');
        _charts['sentiment'] = new Chart(document.getElementById('chart-sentiment'), {
            type: 'doughnut',
            data: {
                labels: sentLabels,
                datasets: [{ data: sentLabels.map(l => data.by_sentiment[l] || 0),
                    backgroundColor: sentColors, borderWidth: 0, hoverOffset: 6 }]
            },
            options: {
                ..._chartDefaults(),
                cutout: '68%',
                plugins: { legend: { position: 'bottom', labels: { color: '#94a3b8', boxWidth: 12, padding: 14 } } }
            }
        });

        // ── Intent doughnut ──
        const intentLabels = ['High','Medium','Low'];
        const intentColors = ['rgba(34,197,94,0.8)','rgba(234,179,8,0.8)','rgba(148,163,184,0.7)'];
        _destroyChart('intent');
        _charts['intent'] = new Chart(document.getElementById('chart-intent'), {
            type: 'doughnut',
            data: {
                labels: intentLabels,
                datasets: [{ data: intentLabels.map(l => data.by_intent[l] || 0),
                    backgroundColor: intentColors, borderWidth: 0, hoverOffset: 6 }]
            },
            options: {
                ..._chartDefaults(),
                cutout: '68%',
                plugins: { legend: { position: 'bottom', labels: { color: '#94a3b8', boxWidth: 12, padding: 14 } } }
            }
        });

        // ── Top objections (horizontal bar) ──
        _destroyChart('objections');
        if (data.top_objections && data.top_objections.length > 0) {
            const objLabels = data.top_objections.map(o => o[0]);
            const objCounts = data.top_objections.map(o => o[1]);
            _charts['objections'] = new Chart(document.getElementById('chart-objections'), {
                type: 'bar',
                data: {
                    labels: objLabels,
                    datasets: [{ data: objCounts,
                        backgroundColor: 'rgba(249,115,22,0.75)',
                        borderRadius: 6, borderSkipped: false }]
                },
                options: {
                    ..._chartDefaults(),
                    indexAxis: 'y',
                    plugins: { legend: { display: false } },
                    scales: {
                        x: { ticks: { color: '#94a3b8', stepSize: 1 }, grid: { color: 'rgba(255,255,255,0.05)' } },
                        y: { ticks: { color: '#e2e8f0' }, grid: { display: false } }
                    }
                }
            });
        } else {
            const ctx = document.getElementById('chart-objections').getContext('2d');
            ctx.font = '14px Inter, sans-serif';
            ctx.fillStyle = '#64748b';
            ctx.textAlign = 'center';
            ctx.fillText('No objections recorded yet', ctx.canvas.width / 2, 80);
        }

    } catch (err) {
        console.error('Analytics load failed:', err);
    }
}

// ===== Copy Sales Intelligence as JSON =====
function copySalesJSON() {
    const d = window._currentSalesData;
    if (!d) return;
    const json = JSON.stringify(d, null, 2);
    const label = document.getElementById('sales-json-btn-label');
    navigator.clipboard.writeText(json).then(() => {
        label.textContent = 'Copied!';
        setTimeout(() => { label.textContent = 'Copy JSON'; }, 2000);
    }).catch(() => {
        const ta = document.createElement('textarea');
        ta.value = json; document.body.appendChild(ta);
        ta.select(); document.execCommand('copy');
        document.body.removeChild(ta);
        label.textContent = 'Copied!';
        setTimeout(() => { label.textContent = 'Copy JSON'; }, 2000);
    });
}

// ===== Bulk Upload System =====
const bulk = { files: [], results: [], running: false };

function initBulkQueue(fileList) {
    bulk.files   = Array.from(fileList);
    bulk.results = [];
    bulk.running = false;
    if (!bulk.files.length) return;

    document.getElementById('bulk-controls').style.display = 'flex';
    document.getElementById('bulk-start-btn').disabled = false;
    document.getElementById('bulk-export-btn').style.display = 'none';
    document.getElementById('bulk-progress-bar').style.display = 'none';
    document.getElementById('bulk-status-text').textContent =
        `${bulk.files.length} file${bulk.files.length > 1 ? 's' : ''} ready`;

    const queue = document.getElementById('bulk-queue');
    queue.innerHTML = bulk.files.map((f, i) => `
        <div class="bulk-file-row" id="brow-${i}">
            <span class="bulk-file-icon">🔲</span>
            <span class="bulk-file-name" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</span>
            <div class="mini-bar"><div class="mini-bar-fill" id="bbar-${i}" style="width:0%"></div></div>
            <span class="bulk-file-status" id="bstat-${i}">Waiting</span>
        </div>
    `).join('');

    // Drag support
    const zone = document.getElementById('bulk-drop-zone');
    zone.addEventListener('dragover', e => { e.preventDefault(); zone.classList.add('dragover'); });
    zone.addEventListener('dragleave', () => zone.classList.remove('dragover'));
    zone.addEventListener('drop', e => {
        e.preventDefault(); zone.classList.remove('dragover');
        if (e.dataTransfer.files.length) initBulkQueue(e.dataTransfer.files);
    });
}

async function startBulkProcessing() {
    if (bulk.running || !bulk.files.length) return;
    bulk.running = true;
    document.getElementById('bulk-start-btn').disabled = true;
    document.getElementById('bulk-progress-bar').style.display = 'block';

    for (let i = 0; i < bulk.files.length; i++) {
        document.getElementById('bulk-progress-fill').style.width =
            `${Math.round((i / bulk.files.length) * 100)}%`;
        document.getElementById('bulk-status-text').textContent =
            `Processing ${i + 1} of ${bulk.files.length}…`;

        const row = document.getElementById(`brow-${i}`);
        row.className = 'bulk-file-row processing';
        row.querySelector('.bulk-file-icon').textContent = '⏳';
        document.getElementById(`bstat-${i}`).textContent = 'Processing…';

        try {
            const result = await processBulkFile(bulk.files[i], i);
            bulk.results.push(result);
            row.className = 'bulk-file-row done';
            row.querySelector('.bulk-file-icon').textContent = '✅';
            document.getElementById(`bbar-${i}`).style.width = '100%';
            document.getElementById(`bstat-${i}`).textContent = result.lead_stage || 'Done';

            if (result.lead_stage) {
                const badge = document.createElement('span');
                badge.className = 'bulk-file-stage';
                badge.textContent = result.lead_stage;
                row.insertBefore(badge, document.getElementById(`bstat-${i}`));
            }
            // Add Copy JSON button — capture index NOW, before more results are pushed
            const resultIdx = bulk.results.length - 1;
            const copyBtn = document.createElement('button');
            copyBtn.className = 'bulk-copy-btn';
            copyBtn.title = 'Copy as JSON';
            copyBtn.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="13" height="13"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/></svg> Copy JSON`;
            copyBtn.onclick = () => copyBulkRowJSON(resultIdx);
            row.appendChild(copyBtn);
            document.getElementById('bulk-export-btn').style.display = 'inline-flex';
        } catch (err) {
            bulk.results.push({ filename: bulk.files[i].name, error: err.message });
            row.className = 'bulk-file-row error';
            row.querySelector('.bulk-file-icon').textContent = '❌';
            document.getElementById(`bstat-${i}`).textContent = 'Error';
        }
    }

    document.getElementById('bulk-progress-fill').style.width = '100%';
    const done = bulk.results.filter(r => !r.error).length;
    document.getElementById('bulk-status-text').textContent =
        `✅ Done — ${done}/${bulk.files.length} succeeded`;
    document.getElementById('bulk-start-btn').disabled = false;
    bulk.running = false;
}

async function processBulkFile(file, idx) {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('language', document.getElementById('language-select')?.value || 'en');

    let pct = 5;
    const fillEl = document.getElementById(`bbar-${idx}`);
    const tick = setInterval(() => {
        pct = Math.min(pct + 2, 88);
        if (fillEl) fillEl.style.width = `${pct}%`;
    }, 4000);

    try {
        const res  = await fetch('/api/transcribe/upload', { method: 'POST', body: formData });
        const data = await res.json();
        clearInterval(tick);
        if (!res.ok) throw new Error(data.error || 'Processing failed');
        const t = data.transcription || {};

        let objections = [];
        try {
            objections = typeof t.sales_objections === 'string'
                ? JSON.parse(t.sales_objections) : (t.sales_objections || []);
        } catch (_) {}

        return {
            filename:        file.name,
            duration:        t.duration        || 0,
            lead_stage:      t.lead_stage       || '',
            sales_intent:    t.sales_intent     || '',
            sentiment:       t.sentiment        || '',
            objections_raw:  objections,
            objections:      objections.join('; '),
            next_action:     t.next_action      || '',
            stage_reason:    t.stage_reason     || '',
            summary:         t.summary          || '',
            refined_text:    t.refined_text     || '',
            full_text:       t.full_text        || '',
            avg_confidence:  t.avg_confidence   || 0,
            processing_time: t.processing_time  || 0,
        };
    } catch (e) {
        clearInterval(tick);
        throw e;
    }
}

function clearBulkQueue() {
    bulk.files = []; bulk.results = []; bulk.running = false;
    document.getElementById('bulk-queue').innerHTML = '';
    document.getElementById('bulk-controls').style.display = 'none';
    document.getElementById('bulk-file-input').value = '';
}

function copyBulkRowJSON(idx) {
    const r = bulk.results[idx];
    if (!r || r.error) return;
    const payload = {
        lead_stage:   r.lead_stage   || '',
        sales_intent: r.sales_intent || '',
        objections:   r.objections_raw && r.objections_raw.length ? r.objections_raw : [],
        next_action:  r.next_action  || '',
        stage_reason: r.stage_reason || '',
    };
    const json = JSON.stringify(payload, null, 2);
    // Find the button and give visual feedback
    const allBtns = document.querySelectorAll('.bulk-copy-btn');
    const btn = allBtns[idx];
    navigator.clipboard.writeText(json).then(() => {
        if (btn) { btn.textContent = '✓ Copied!'; setTimeout(() => { btn.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="13" height="13"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/></svg> Copy JSON`; }, 2000); }
    }).catch(() => {
        const ta = document.createElement('textarea');
        ta.value = json; document.body.appendChild(ta); ta.select();
        document.execCommand('copy'); document.body.removeChild(ta);
        if (btn) { btn.textContent = '✓ Copied!'; setTimeout(() => { btn.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="13" height="13"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/></svg> Copy JSON`; }, 2000); }
    });
}

function exportBulkToExcel() {
    if (!bulk.results.length || typeof XLSX === 'undefined') {
        alert('No results to export or SheetJS not loaded.'); return;
    }
    const headers = [
        'File Name', 'Duration (s)', 'Lead Stage', 'Sales Intent',
        'Objections', 'Next Action', 'Stage Reason',
        'Sentiment', 'Call Summary', 'Avg Confidence', 'Processing Time (s)'
    ];
    const rows = bulk.results.map(r => [
        r.filename || '', r.duration || 0,
        r.lead_stage || '', r.sales_intent || '',
        r.objections || '', r.next_action || '', r.stage_reason || '',
        r.sentiment || '', r.summary || '',
        r.avg_confidence || 0, r.processing_time || 0,
    ]);

    const wb = XLSX.utils.book_new();

    // Sheet 1 — Sales Intelligence
    const ws1 = XLSX.utils.aoa_to_sheet([headers, ...rows]);
    ws1['!cols'] = [22,12,12,12,50,55,55,12,70,14,16].map(w => ({ wch: w }));
    XLSX.utils.book_append_sheet(wb, ws1, 'Sales Intelligence');

    // Sheet 2 — Full Transcripts
    const th = ['File Name', 'Full Transcript', 'Refined Transcript', 'Call Summary'];
    const tr = bulk.results.map(r => [
        r.filename || '', r.full_text || '', r.refined_text || '', r.summary || ''
    ]);
    const ws2 = XLSX.utils.aoa_to_sheet([th, ...tr]);
    ws2['!cols'] = [22, 130, 130, 80].map(w => ({ wch: w }));
    XLSX.utils.book_append_sheet(wb, ws2, 'Transcripts');

    const now = new Date().toISOString().slice(0, 10);
    XLSX.writeFile(wb, `TranscriptAI_Bulk_${now}.xlsx`);
}

// ===== Follow-up Tracker =====
let _followupsData = [];

async function loadFollowups() {
    const list = document.getElementById('followup-list');
    const countEl = document.getElementById('followup-count');
    if (!list) return;

    list.innerHTML = '<div style="text-align:center;padding:30px;color:var(--text-muted);">Loading...</div>';

    try {
        const res = await fetch('/api/followups');
        const data = await res.json();
        _followupsData = data.followups || [];

        if (!_followupsData.length) {
            list.innerHTML = `
                <div class="empty-state">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2h11"/></svg>
                    <h3>No calls yet</h3>
                    <p>Process some sales calls to see them here.</p>
                </div>`;
            countEl.textContent = '';
            return;
        }

        const followupCount = _followupsData.filter(f => f.needs_followup).length;
        const totalCount = _followupsData.length;
        countEl.textContent = `${followupCount} follow-ups · ${totalCount} total`;

        list.innerHTML = _followupsData.map((f, i) => {
            const customerCompany = f.customer_company || '';
            const receiverName = f.receiver_name || '';
            const callerName = f.caller_name || '';
            const date = f.created_at ? new Date(f.created_at).toLocaleDateString() : '';
            const shortFilename = f.filename ? f.filename.split('/').pop().split('\\').pop() : '';
            const isFollowup = f.needs_followup;

            const stageClass = {
                'Suspect': 'stage-suspect', 'T0': 'stage-t0', 'T1': 'stage-t1',
                'T2': 'stage-t2', 'T3': 'stage-t3',
                'T4 Won': 'stage-t4-won', 'T4 Loss': 'stage-t4-loss',
            }[f.lead_stage] || 'stage-t0';

            const painTags = (f.pain_points || [])
                .map(p => `<span class="followup-pain-tag">${escapeHtml(p)}</span>`)
                .join('');

            const rowClass = isFollowup ? 'followup-row followup-highlight' : 'followup-row followup-general';
            const actionLine = isFollowup && f.next_action
                ? `<div class="followup-action">📋 ${escapeHtml(f.next_action)}</div>`
                : `<div class="followup-action followup-action-general">📄 General call — no specific follow-up required</div>`;
            const typeBadge = isFollowup
                ? '<span class="followup-type-badge followup-type-active">FOLLOW-UP</span>'
                : '<span class="followup-type-badge followup-type-general">GENERAL</span>';

            return `
                <div class="${rowClass}">
                    <div class="followup-row-top">
                        <span class="stage-badge ${stageClass}" style="font-size:11px;">${escapeHtml(f.lead_stage)}</span>
                        ${typeBadge}
                        <span class="followup-company">${customerCompany ? escapeHtml(customerCompany) : '<span class="followup-empty-field">—</span>'}</span>
                        ${receiverName ? `<span class="followup-spoken-person">🗣️ ${escapeHtml(receiverName)}</span>` : ''}
                        <span class="followup-spacer"></span>
                        ${callerName ? `<span class="followup-caller">📞 ${escapeHtml(callerName)}</span>` : ''}
                        <span class="followup-date">${date}</span>
                    </div>
                    ${actionLine}
                    ${painTags ? `<div class="followup-pains">${painTags}</div>` : ''}
                    <div class="followup-row-bottom">
                        ${shortFilename ? `<span class="followup-filename" title="${escapeHtml(f.filename)}">🎙️ ${escapeHtml(shortFilename)}</span>` : '<span></span>'}
                        <span class="followup-bottom-actions">
                            <button class="bulk-copy-btn" onclick="copyFollowupJSON(${i})" title="Copy as JSON">
                                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="13" height="13"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
                                Copy JSON
                            </button>
                            <button class="followup-email-btn" onclick="generateEmail(${i})">
                                ✉️ Generate Email
                            </button>
                        </span>
                    </div>
                </div>`;
        }).join('');

    } catch (err) {
        list.innerHTML = `<div class="empty-state"><h3>Error loading data</h3><p>${err.message}</p></div>`;
    }
}

function copyFollowupJSON(idx) {
    const f = _followupsData[idx];
    if (!f) return;
    const payload = {
        customer_company: f.customer_company || '',
        receiver_name: f.receiver_name || '',
        caller_name: f.caller_name || '',
        lead_stage: f.lead_stage,
        sales_intent: f.sales_intent,
        customer_pain_points: f.pain_points || [],
        objections: f.objections || [],
        next_action: f.next_action,
    };
    const json = JSON.stringify(payload, null, 2);
    navigator.clipboard.writeText(json).then(() => {
        const btns = document.querySelectorAll('.followup-row .bulk-copy-btn');
        if (btns[idx]) {
            btns[idx].textContent = '✓ Copied!';
            setTimeout(() => { btns[idx].innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="13" height="13"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/></svg> Copy JSON`; }, 2000);
        }
    });
}

// ── Email generation & modal ────────────────────────────────────────────────
let _currentEmailHTML    = '';
let _currentEmailText    = '';
let _currentEmailContext = {};  // { isFollowup, company, receiver, callerName }

async function generateEmail(idx) {
    const f = _followupsData[idx];
    if (!f) return;

    const modal     = document.getElementById('email-modal');
    const loading   = document.getElementById('email-loading');
    const htmlView  = document.getElementById('email-html-view');
    const textView  = document.getElementById('email-content');
    const iframe    = document.getElementById('email-iframe');

    // Store context for send-email panel
    _currentEmailContext = {
        isFollowup:       f.needs_followup,
        company:          f.customer_company || '',
        receiver:         f.receiver_name   || '',
        callerName:       f.caller_name     || '',
        transcription_id: f.id             || null,
    };

    // Reset state
    modal.style.display  = 'flex';
    loading.style.display = 'block';
    htmlView.style.display = 'none';
    textView.style.display = 'none';
    textView.textContent = '';
    _currentEmailHTML = '';
    _currentEmailText = '';
    closeSendPanel();   // hide send panel from a previous session

    // Reset tabs to HTML view
    document.getElementById('email-tab-html')?.classList.add('active');
    document.getElementById('email-tab-text')?.classList.remove('active');

    try {
        const res = await fetch('/api/generate-email', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                customer_company: f.customer_company || '',
                receiver_name:    f.receiver_name || '',
                caller_name:      f.caller_name || '',
                pain_points:      f.pain_points || [],
                objections:       f.objections || [],
                next_action:      f.next_action || '',
                summary:          f.summary || '',
                lead_stage:       f.lead_stage || 'T0',
            }),
        });
        const data = await res.json();

        _currentEmailText = data.email || 'No email generated.';
        _currentEmailHTML = data.email_html || '';

        loading.style.display = 'none';

        if (_currentEmailHTML) {
            // Render HTML email in the iframe
            htmlView.style.display = 'block';
            const doc = iframe.contentDocument || iframe.contentWindow.document;
            doc.open();
            doc.write(_currentEmailHTML);
            doc.close();
            // Auto-resize iframe height after content loads
            iframe.onload = () => {
                try {
                    const h = doc.documentElement.scrollHeight || doc.body.scrollHeight;
                    iframe.style.height = Math.min(h + 20, 700) + 'px';
                } catch(e) {}
            };
            // Trigger resize immediately too
            setTimeout(() => {
                try {
                    const h = doc.documentElement.scrollHeight || doc.body.scrollHeight;
                    iframe.style.height = Math.min(h + 20, 700) + 'px';
                } catch(e) {}
            }, 200);
        } else {
            // Fallback to text only
            textView.style.display = 'block';
            textView.textContent = _currentEmailText;
        }

        // Store text for text tab
        textView.textContent = _currentEmailText;

    } catch (err) {
        loading.style.display = 'none';
        htmlView.style.display = 'none';
        textView.style.display = 'block';
        textView.textContent = `Error: ${err.message}`;
    }
}

function switchEmailTab(tab) {
    const htmlView = document.getElementById('email-html-view');
    const textView = document.getElementById('email-content');
    const tabHTML  = document.getElementById('email-tab-html');
    const tabText  = document.getElementById('email-tab-text');

    if (tab === 'html') {
        htmlView.style.display = 'block';
        textView.style.display = 'none';
        tabHTML.classList.add('active');
        tabText.classList.remove('active');
    } else {
        htmlView.style.display = 'none';
        textView.style.display = 'block';
        tabHTML.classList.remove('active');
        tabText.classList.add('active');
    }
}

function copyEmailHTML() {
    if (!_currentEmailHTML) return;
    const label = document.getElementById('copy-html-label');
    navigator.clipboard.writeText(_currentEmailHTML).then(() => {
        label.textContent = '✓ Copied!';
        setTimeout(() => { label.textContent = 'Copy HTML'; }, 2000);
    });
}

function copyEmailText() {
    const text = _currentEmailText || document.getElementById('email-content')?.textContent || '';
    const label = document.getElementById('copy-email-label');
    navigator.clipboard.writeText(text).then(() => {
        label.textContent = '✓ Copied!';
        setTimeout(() => { label.textContent = 'Copy Text'; }, 2000);
    });
}

function closeEmailModal(e) {
    if (e.target === e.currentTarget) {
        document.getElementById('email-modal').style.display = 'none';
    }
}

// ── Send Email via Graph API ─────────────────────────────────────────────────

function openSendEmailPanel() {
    if (!_currentEmailHTML) return;

    const panel   = document.getElementById('send-email-panel');
    const toField = document.getElementById('send-to-email');
    const subjectField = document.getElementById('send-subject');
    const status  = document.getElementById('send-email-status');

    // Auto-generate subject from context
    const ctx = _currentEmailContext;
    const co  = ctx.company || ctx.receiver || '';
    const autoSubject = ctx.isFollowup
        ? (co ? `Follow-up: ${co} | Blue Chip Informatics` : 'Follow-up from Blue Chip Informatics')
        : 'Thank you for your time | Blue Chip Informatics';

    subjectField.value = autoSubject;
    toField.value      = '';
    status.style.display = 'none';
    status.className     = 'send-email-status';
    status.textContent   = '';

    panel.style.display = 'block';
    toField.focus();
}

function closeSendPanel() {
    const panel = document.getElementById('send-email-panel');
    if (panel) panel.style.display = 'none';
}

async function sendEmailNow() {
    const toField  = document.getElementById('send-to-email');
    const subField = document.getElementById('send-subject');
    const status   = document.getElementById('send-email-status');
    const btnLabel = document.getElementById('send-now-label');
    const btn      = document.getElementById('btn-send-now');

    const to      = (toField.value  || '').trim();
    const subject = (subField.value || '').trim() || 'Follow-up from Blue Chip Informatics';

    if (!to) { toField.focus(); return; }
    if (!_currentEmailHTML) return;

    btn.disabled    = true;
    btnLabel.textContent = 'Sending…';
    status.style.display = 'none';

    try {
        const ctx = _currentEmailContext || {};
        const res = await fetch('/api/send-email', {
            method:  'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                to_address:       to,
                subject:          subject,
                email_html:       _currentEmailHTML,
                recipient_name:   ctx.receiver || '',
                transcription_id: ctx.transcription_id || null,
                context: {
                    customer_company: ctx.company    || '',
                    caller_name:      ctx.callerName || '',
                },
            }),
        });
        const data = await res.json();

        status.style.display = 'block';
        if (res.ok) {
            status.className   = 'send-email-status success';
            status.textContent = `✓ ${data.message || 'Email sent successfully'}`;
            btn.disabled       = false;
            btnLabel.textContent = 'Send';
        } else {
            status.className   = 'send-email-status error';
            status.textContent = `✗ ${data.error || 'Failed to send email'}`;
            btn.disabled       = false;
            btnLabel.textContent = 'Retry';
        }
    } catch (err) {
        status.style.display = 'block';
        status.className     = 'send-email-status error';
        status.textContent   = `✗ Network error: ${err.message}`;
        btn.disabled         = false;
        btnLabel.textContent = 'Retry';
    }
}

/* ═══════════════════════════════════════════════════════════════
   NOTIFICATIONS
═══════════════════════════════════════════════════════════════ */

let _notifPanelOpen = false;

async function refreshNotifCount() {
    try {
        const res  = await fetch('/api/notifications/count');
        const data = await res.json();
        const count = data.unread || 0;
        const badge = document.getElementById('notif-badge');
        const tabBadge = document.getElementById('tab-inbox-badge');
        if (badge) {
            badge.textContent = count > 99 ? '99+' : count;
            badge.style.display = count > 0 ? 'flex' : 'none';
        }
        if (tabBadge) {
            tabBadge.textContent = count;
            tabBadge.style.display = count > 0 ? 'inline' : 'none';
        }
    } catch (_) {}
}

async function toggleNotifPanel() {
    _notifPanelOpen = !_notifPanelOpen;
    const panel = document.getElementById('notif-panel');
    if (!panel) return;
    panel.style.display = _notifPanelOpen ? 'block' : 'none';
    if (_notifPanelOpen) await loadNotifPanel();
}

// Close notification panel when clicking outside
document.addEventListener('click', e => {
    const wrap = document.getElementById('notif-bell-wrap');
    if (wrap && !wrap.contains(e.target) && _notifPanelOpen) {
        _notifPanelOpen = false;
        const panel = document.getElementById('notif-panel');
        if (panel) panel.style.display = 'none';
    }
});

async function loadNotifPanel() {
    const list = document.getElementById('notif-list');
    if (!list) return;
    try {
        const res  = await fetch('/api/notifications?unread_only=false');
        const data = await res.json();
        const items = data.notifications || [];
        if (!items.length) {
            list.innerHTML = '<div class="notif-empty">No notifications yet</div>';
            return;
        }
        list.innerHTML = items.map(n => `
            <div class="notif-item ${n.is_read ? '' : 'unread'}"
                 onclick="onNotifClick(${n.id}, ${n.draft_id || 'null'}, '${n.type}')">
                <div class="notif-item-dot"></div>
                <div class="notif-item-body">
                    <div class="notif-item-title">${_esc(n.title || '—')}</div>
                    <div class="notif-item-msg">${_esc(n.message || '')}</div>
                    <span class="notif-item-type ${n.type}">${_notifTypeLabel(n.type)}</span>
                </div>
                <div class="notif-item-time">${_fmtDate(n.created_at)}</div>
            </div>`).join('');
    } catch (err) {
        list.innerHTML = `<div class="notif-empty">Error: ${err.message}</div>`;
    }
}

function _notifTypeLabel(type) {
    return { review_needed: 'Review needed', auto_sent: 'Auto sent', client_reply: 'Client reply' }[type] || type;
}

async function onNotifClick(notifId, draftId, type) {
    await fetch(`/api/notifications/${notifId}/read`, { method: 'PATCH' });
    await refreshNotifCount();
    if (draftId && type === 'review_needed') {
        _notifPanelOpen = false;
        document.getElementById('notif-panel').style.display = 'none';
        openDraftReview(draftId);
    } else {
        // Navigate to Inbox tab
        switchTab('inbox');
        loadInbox();
        _notifPanelOpen = false;
        document.getElementById('notif-panel').style.display = 'none';
    }
}

async function markAllNotifRead() {
    await fetch('/api/notifications/read-all', { method: 'POST' });
    await refreshNotifCount();
    await loadNotifPanel();
}

// Poll for new notifications every 30 seconds
setInterval(refreshNotifCount, 30000);

/* ═══════════════════════════════════════════════════════════════
   INBOX — DRAFT REVIEW QUEUE
═══════════════════════════════════════════════════════════════ */

let _currentDraftId = null;

async function loadInbox() {
    const list = document.getElementById('inbox-drafts-list');
    if (!list) return;
    list.innerHTML = '<div style="padding:30px;text-align:center;color:var(--text-muted);">Loading...</div>';
    try {
        const res  = await fetch('/api/inbox/drafts');
        const data = await res.json();
        const drafts = data.drafts || [];
        if (!drafts.length) {
            list.innerHTML = `
                <div class="empty-state">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11L2 12v6a2 2 0 002 2h16a2 2 0 002-2v-6l-3.45-6.89A2 2 0 0016.76 4H7.24a2 2 0 00-1.79 1.11z"/></svg>
                    <h3>All clear</h3>
                    <p>No replies waiting for review.</p>
                </div>`;
            _updateQueuePillBadge();
            return;
        }
        list.innerHTML = drafts.map(d => `
            <div class="inbox-draft-card" onclick="openDraftReview(${d.id})">
                <span class="inbox-draft-intent ${d.intent_category}">${_intentLabel(d.intent_category)}</span>
                <div class="inbox-draft-body">
                    <div class="inbox-draft-recipient">${_esc(d.recipient_name || d.recipient_email || '—')}</div>
                    <div class="inbox-draft-subject">${_esc(d.draft_subject || '')}</div>
                    <div class="inbox-draft-preview">${_esc((d.client_message || '').substring(0, 120))}</div>
                </div>
                <div class="inbox-draft-time">${_fmtDate(d.created_at)}</div>
            </div>`).join('');
        _updateQueuePillBadge();
    } catch (err) {
        list.innerHTML = `<div style="padding:30px;text-align:center;color:var(--danger);">Failed: ${err.message}</div>`;
    }
}

function _intentLabel(intent) {
    return { brochure: 'Brochure', demo: 'Demo', meeting: 'Meeting', pricing: 'Pricing', general: 'General' }[intent] || intent || 'Review';
}

async function openDraftReview(draftId) {
    _currentDraftId = draftId;
    const modal = document.getElementById('draft-modal');
    if (modal) modal.style.display = 'flex';

    // Reset
    document.getElementById('draft-send-label').textContent = 'Send Reply';
    document.getElementById('draft-send-btn').disabled = false;
    document.getElementById('draft-attach-name').textContent = '';
    const statusEl = document.getElementById('draft-status');
    if (statusEl) statusEl.style.display = 'none';

    try {
        const res  = await fetch(`/api/inbox/drafts/${draftId}`);
        const draft = await res.json();
        _renderDraftModal(draft);
    } catch (err) {
        document.getElementById('draft-recipient').textContent = 'Error loading draft';
    }
}

function _renderDraftModal(d) {
    const _set = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    const _val = (id, v) => { const e = document.getElementById(id); if (e) e.value = v; };

    _set('draft-recipient', `${d.recipient_name || ''} <${d.recipient_email || ''}>`.trim().replace(/^<|>$/g,''));
    _set('draft-client-msg', d.client_message || '—');

    const badge = document.getElementById('draft-intent-badge');
    if (badge) {
        badge.textContent = _intentLabel(d.intent_category).toUpperCase();
        badge.className   = `draft-intent-badge ${d.intent_category || ''}`;
    }

    _val('draft-subject-input', d.draft_subject || '');
    _val('draft-body-input',    d.draft_body    || '');

    if (d.attachment_name) {
        document.getElementById('draft-attach-name').textContent = `Attached: ${d.attachment_name}`;
    }

    // Conversation history
    const histList = document.getElementById('draft-history-list');
    if (histList) {
        const messages = d.conversation || [];
        if (!messages.length) {
            histList.innerHTML = '<div style="color:var(--text-muted);font-size:12px;padding:8px;">No history yet.</div>';
        } else {
            histList.innerHTML = messages.map(m => `
                <div class="draft-history-msg ${m.direction}">
                    <div class="draft-history-who">${m.direction === 'inbound' ? (m.from_name || 'Client') : 'Blue Chip Informatics'}</div>
                    ${_esc(m.body_text || '').substring(0, 500)}
                    <div class="draft-history-time">${_fmtDate(m.created_at)}</div>
                </div>`).join('');
            histList.scrollTop = histList.scrollHeight;
        }
    }
}

async function uploadDraftAttachment(input) {
    if (!input.files || !input.files[0] || !_currentDraftId) return;
    const file = input.files[0];
    const formData = new FormData();
    formData.append('file', file);

    const nameEl = document.getElementById('draft-attach-name');
    if (nameEl) nameEl.textContent = `Uploading ${file.name}...`;

    try {
        const res  = await fetch(`/api/inbox/drafts/${_currentDraftId}/attachment`, {
            method: 'POST',
            body: formData,
        });
        const data = await res.json();
        if (res.ok) {
            if (nameEl) nameEl.textContent = `Attached: ${data.filename}`;
        } else {
            if (nameEl) nameEl.textContent = `Error: ${data.error}`;
        }
    } catch (err) {
        if (nameEl) nameEl.textContent = `Upload failed: ${err.message}`;
    }
}

async function sendDraft() {
    if (!_currentDraftId) return;

    // Save any edits first
    const subject = document.getElementById('draft-subject-input')?.value || '';
    const body    = document.getElementById('draft-body-input')?.value || '';
    if (!body.trim()) { alert('Reply body cannot be empty.'); return; }

    const btn   = document.getElementById('draft-send-btn');
    const label = document.getElementById('draft-send-label');
    const statusEl = document.getElementById('draft-status');
    btn.disabled = true;
    label.textContent = 'Saving...';

    try {
        // Save edits
        await fetch(`/api/inbox/drafts/${_currentDraftId}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ draft_subject: subject, draft_body: body }),
        });

        label.textContent = 'Sending...';
        const res  = await fetch(`/api/inbox/drafts/${_currentDraftId}/send`, { method: 'POST' });
        const data = await res.json();

        if (res.ok) {
            statusEl.className   = 'draft-status success';
            statusEl.textContent = `Reply sent successfully.`;
            statusEl.style.display = 'block';
            label.textContent = 'Sent!';
            await refreshNotifCount();
            setTimeout(() => {
                document.getElementById('draft-modal').style.display = 'none';
                loadInbox();
            }, 1500);
        } else {
            statusEl.className   = 'draft-status error';
            statusEl.textContent = `Failed: ${data.error || 'Unknown error'}`;
            statusEl.style.display = 'block';
            btn.disabled = false;
            label.textContent = 'Send Reply';
        }
    } catch (err) {
        statusEl.className   = 'draft-status error';
        statusEl.textContent = `Network error: ${err.message}`;
        statusEl.style.display = 'block';
        btn.disabled = false;
        label.textContent = 'Send Reply';
    }
}

async function dismissDraft() {
    if (!_currentDraftId) return;
    if (!confirm('Dismiss this draft? It will not be sent.')) return;
    await fetch(`/api/inbox/drafts/${_currentDraftId}/dismiss`, { method: 'POST' });
    document.getElementById('draft-modal').style.display = 'none';
    loadInbox();
}

function closeDraftModal(event) {
    const panel = document.getElementById('draft-modal-panel');
    if (panel && !panel.contains(event.target)) {
        document.getElementById('draft-modal').style.display = 'none';
    }
}

/* ═══════════════════════════════════════════════════════════════
   INBOX — SUB-TAB SWITCHING
═══════════════════════════════════════════════════════════════ */

let _activeInboxSection = 'queue';  // 'queue' | 'threads'

function showInboxSection(section) {
    _activeInboxSection = section;

    // Toggle pill active state
    document.getElementById('pill-queue').classList.toggle('active',   section === 'queue');
    document.getElementById('pill-threads').classList.toggle('active', section === 'threads');

    // Show/hide sections
    document.getElementById('inbox-section-queue').style.display   = section === 'queue'   ? '' : 'none';
    document.getElementById('inbox-section-threads').style.display = section === 'threads' ? '' : 'none';

    if (section === 'queue')   loadInbox();
    if (section === 'threads') loadConversations();
}

function refreshInboxSection() {
    if (_activeInboxSection === 'queue')   loadInbox();
    if (_activeInboxSection === 'threads') loadConversations();
}

// Update queue pill badge after the drafts list renders
function _updateQueuePillBadge() {
    setTimeout(() => {
        const items = document.querySelectorAll('#inbox-drafts-list .inbox-draft-card');
        const badge = document.getElementById('queue-count-pill');
        if (badge) {
            badge.textContent = items.length || '';
            badge.style.display = items.length ? 'inline-flex' : 'none';
        }
    }, 120);
}

/* ═══════════════════════════════════════════════════════════════
   ALL CONVERSATIONS LIST
═══════════════════════════════════════════════════════════════ */

async function loadConversations() {
    const list = document.getElementById('inbox-threads-list');
    if (!list) return;
    list.innerHTML = '<div style="padding:40px;text-align:center;color:var(--text-muted);">Loading conversations…</div>';

    try {
        const res  = await fetch('/api/inbox/conversations');
        const data = await res.json();
        const threads = data.conversations || [];

        // Update pill badge
        const badge = document.getElementById('threads-count-pill');
        if (badge) {
            badge.textContent = threads.length || '';
            badge.style.display = threads.length ? 'inline-flex' : 'none';
        }

        if (!threads.length) {
            list.innerHTML = `
                <div class="empty-state">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" width="48" height="48"><path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"/></svg>
                    <h3>No conversations yet</h3>
                    <p>Conversations will appear here once emails are exchanged with clients.</p>
                </div>`;
            return;
        }

        list.innerHTML = threads.map(t => _renderThreadCard(t)).join('');
    } catch (err) {
        list.innerHTML = `<div style="padding:30px;text-align:center;color:var(--danger);">Error: ${err.message}</div>`;
    }
}

function _renderThreadCard(t) {
    const displayName = t.contact_name || t.recipient_name || t.last_from_name || 'Unknown';
    const email       = t.recipient_email || t.last_from_address || '';
    const company     = t.contact_company || '';
    const subject     = t.last_subject   || '(No subject)';
    const preview     = (t.last_body || '').substring(0, 110).replace(/\n/g, ' ');
    const intent      = t.last_intent   || '';
    const direction   = t.last_direction || 'outbound';
    const initials    = _initials(displayName);
    const time        = _fmtDate(t.last_activity);
    const inCount     = t.inbound_count  || 0;
    const outCount    = t.outbound_count || 0;
    const conv        = _esc(t.conversation_id);

    const intentTag = intent
        ? `<span class="thread-intent-tag ${intent}">${_intentLabel(intent)}</span>`
        : '';

    return `
        <div class="thread-card" onclick="openThreadPanel('${conv}', ${JSON.stringify({
            name: displayName, email, company, subject,
            total: t.total_messages, inbound: inCount, outbound: outCount
        }).replace(/"/g, '&quot;')})">
            <div class="thread-card-avatar">${_esc(initials)}</div>
            <div class="thread-card-body">
                <div class="thread-card-top">
                    <span class="thread-card-name">${_esc(displayName)}</span>
                    ${company ? `<span class="thread-card-company">· ${_esc(company)}</span>` : ''}
                    ${intentTag}
                </div>
                <div class="thread-card-subject">${_esc(subject)}</div>
                <div class="thread-card-preview">${_esc(preview)}</div>
            </div>
            <div class="thread-card-right">
                <span class="thread-card-time">${time}</span>
                <div class="thread-card-counts">
                    <span class="thread-count-pill in">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" width="10" height="10"><polyline points="21 15 21 21 3 21 3 15"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
                        ${inCount}
                    </span>
                    <span class="thread-count-pill out">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" width="10" height="10"><polyline points="21 9 21 3 3 3 3 9"/><polyline points="7 14 12 9 17 14"/><line x1="12" y1="21" x2="12" y2="9"/></svg>
                        ${outCount}
                    </span>
                </div>
                <span class="thread-direction-dot ${direction}" title="Last: ${direction}"></span>
            </div>
        </div>`;
}

/* ═══════════════════════════════════════════════════════════════
   THREAD DETAIL PANEL
═══════════════════════════════════════════════════════════════ */

async function openThreadPanel(conversationId, meta) {
    const overlay = document.getElementById('thread-panel-overlay');
    const body    = document.getElementById('thread-panel-body');
    if (!overlay || !body) return;

    // Populate header immediately from meta
    const initials = _initials(meta.name || '?');
    document.getElementById('thread-panel-avatar').textContent  = initials;
    document.getElementById('thread-panel-name').textContent    = meta.name    || '—';
    document.getElementById('thread-panel-email').textContent   = meta.email   || '';
    document.getElementById('thread-panel-subject').textContent = meta.subject || '(No subject)';
    document.getElementById('thread-panel-count').textContent   =
        `${meta.total || 0} message${(meta.total || 0) !== 1 ? 's' : ''}`;

    body.innerHTML = '<div style="padding:40px;text-align:center;color:var(--text-muted);">Loading thread…</div>';
    overlay.style.display = 'flex';

    try {
        const res  = await fetch(`/api/inbox/thread/${encodeURIComponent(conversationId)}`);
        const data = await res.json();
        _renderThreadMessages(data.messages || []);
    } catch (err) {
        body.innerHTML = `<div style="padding:30px;text-align:center;color:var(--danger);">Error: ${err.message}</div>`;
    }
}

function _renderThreadMessages(messages) {
    const body = document.getElementById('thread-panel-body');
    if (!messages.length) {
        body.innerHTML = '<div style="padding:30px;text-align:center;color:var(--text-muted);">No messages in this thread.</div>';
        return;
    }

    body.innerHTML = messages.map(m => {
        const dir       = m.direction || 'outbound';
        const who       = dir === 'inbound'
            ? (m.from_name || m.from_address || 'Client')
            : 'Blue Chip Informatics';
        const autoTag   = m.is_auto_reply
            ? '<span class="thread-msg-auto-tag">Auto</span>'
            : '';
        const bodyText  = (m.body_text || '').substring(0, 2000);
        const time      = _fmtDate(m.created_at);

        return `
            <div class="thread-msg-wrap ${dir}">
                <div class="thread-msg-who">${_esc(who)}${autoTag}</div>
                <div class="thread-msg-bubble">${_esc(bodyText)}</div>
                <div class="thread-msg-time">${time}</div>
            </div>`;
    }).join('');

    // Scroll to bottom (latest message)
    body.scrollTop = body.scrollHeight;
}

function closeThreadPanel(event) {
    const panel = document.getElementById('thread-panel');
    if (panel && !panel.contains(event.target)) {
        document.getElementById('thread-panel-overlay').style.display = 'none';
    }
}

/* ═══════════════════════════════════════════════════════════════
   CONTACTS / CUSTOMER INTELLIGENCE
═══════════════════════════════════════════════════════════════ */

let _allContacts     = [];
let _opportunityCatalog = [];
let _currentContactId   = null;

// Opportunity colors (mirrors DB seed)
const _oppColors = {
    'Artificial Intelligence': { bg: 'rgba(139,92,246,.18)', color: '#8B5CF6', border: '#8B5CF6' },
    'Humanet':                 { bg: 'rgba(236,72,153,.18)', color: '#EC4899', border: '#EC4899' },
    'LN':                      { bg: 'rgba(245,158,11,.18)', color: '#F59E0B', border: '#F59E0B' },
    'Microsoft':               { bg: 'rgba(14,165,233,.18)', color: '#0EA5E9', border: '#0EA5E9' },
    'Syteline':                { bg: 'rgba(16,185,129,.18)', color: '#10B981', border: '#10B981' },
    'Dedicated':               { bg: 'rgba(107,114,128,.18)', color: '#9CA3AF', border: '#9CA3AF' },
};

function _oppStyle(name) {
    return _oppColors[name] || { bg: 'rgba(74,158,255,.15)', color: '#4a9eff', border: '#4a9eff' };
}

async function loadContacts() {
    const rep   = document.getElementById('contacts-rep')?.value || '';
    const opp   = document.getElementById('contacts-opportunity')?.value || '';
    const type  = document.getElementById('contacts-type')?.value || '';
    const list  = document.getElementById('contacts-list');
    if (!list) return;

    list.innerHTML = '<div style="padding:40px;text-align:center;color:var(--text-muted);">Loading contacts...</div>';

    const params = new URLSearchParams();
    if (rep)  params.set('assigned_rep', rep);
    if (opp)  params.set('opportunity', opp);
    if (type) params.set('customer_type', type);

    try {
        const [contactsRes, summaryRes] = await Promise.all([
            fetch(`/api/contacts?${params}`),
            fetch('/api/contacts/summary'),
        ]);
        const { contacts } = await contactsRes.json();
        const summary      = await summaryRes.json();

        _allContacts = contacts || [];

        // Update header stats
        const el = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
        el('cs-total',    summary.total    ?? '—');
        el('cs-new',      summary.new      ?? '—');
        el('cs-existing', summary.existing ?? '—');

        _renderContactsList(_allContacts);

        // Load opportunities catalog for the modal dropdown
        if (_opportunityCatalog.length === 0) {
            const oppRes = await fetch('/api/opportunities');
            const oppData = await oppRes.json();
            _opportunityCatalog = oppData.opportunities || [];
        }
    } catch (err) {
        list.innerHTML = `<div style="padding:40px;text-align:center;color:var(--danger);">Failed to load contacts: ${err.message}</div>`;
    }
}

function filterContactsLocal() {
    const q = (document.getElementById('contacts-search')?.value || '').toLowerCase().trim();
    if (!q) {
        _renderContactsList(_allContacts);
        return;
    }
    const filtered = _allContacts.filter(c =>
        (c.company_name || '').toLowerCase().includes(q) ||
        (c.contact_name || '').toLowerCase().includes(q) ||
        (c.phone_number || '').includes(q) ||
        (c.assigned_rep || '').toLowerCase().includes(q)
    );
    _renderContactsList(filtered);
}

function _renderContactsList(contacts) {
    const list = document.getElementById('contacts-list');
    if (!list) return;

    if (!contacts || contacts.length === 0) {
        list.innerHTML = `
            <div class="empty-state">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2"/><circle cx="9" cy="7" r="4"/></svg>
                <h3>No contacts found</h3>
                <p>Try changing the filters, or process some call recordings to auto-create contacts.</p>
            </div>`;
        return;
    }

    list.innerHTML = contacts.map(c => {
        const initials = _initials(c.contact_name || c.company_name || c.phone_number);
        const typeClass = c.customer_type === 'existing' ? 'existing' : c.customer_type === 'new' ? 'new' : 'unknown';
        const typeLabel = c.customer_type === 'existing' ? 'Existing' : c.customer_type === 'new' ? 'New Lead' : 'Unknown';

        const oppNames    = (c.opportunity_names || '').split(', ').filter(Boolean);

        const oppTagsHTML = oppNames.map(name => {
            const s = _oppStyle(name);
            return `<span class="opp-tag" style="background:${s.bg};color:${s.color};border-color:${s.border}">${name}</span>`;
        }).join('');

        const lastCall = c.last_call_date ? _fmtDate(c.last_call_date) : '—';

        return `
        <div class="contact-card" onclick="openContactDetail(${c.id})">
            <div class="contact-card-avatar">${initials}</div>
            <div class="contact-card-body">
                <div class="contact-card-name">${_esc(c.contact_name || 'Unknown Contact')}</div>
                <div class="contact-card-company">${_esc(c.company_name || '—')}</div>
                <div class="contact-card-phone">${_esc(c.phone_number)}</div>
            </div>
            <div class="contact-card-right">
                <span class="contact-type-badge ${typeClass}">${typeLabel}</span>
                <div class="contact-opp-tags">${oppTagsHTML || '<span style="font-size:11px;color:var(--text-muted)">No opportunity</span>'}</div>
                <span class="contact-card-rep">${_esc(c.assigned_rep || '—')}</span>
                <span class="contact-card-calls">${c.total_calls || 0} call${(c.total_calls || 0) === 1 ? '' : 's'} &middot; ${lastCall}</span>
            </div>
        </div>`;
    }).join('');
}

async function openContactDetail(contactId) {
    _currentContactId = contactId;
    const modal = document.getElementById('contact-modal');
    if (modal) modal.style.display = 'flex';

    // Reset to loading state
    const _set = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    _set('cm-name',    'Loading...');
    _set('cm-company', '');
    document.getElementById('cm-avatar').textContent = '…';
    document.getElementById('cm-opportunities').innerHTML = '';
    document.getElementById('cm-calls').innerHTML = '';
    document.getElementById('cm-details').innerHTML = '';
    document.getElementById('cm-next-pitch').style.display = 'none';

    try {
        const res  = await fetch(`/api/contacts/${contactId}`);
        const data = await res.json();
        _renderContactDetail(data);
    } catch (err) {
        _set('cm-name', 'Error loading contact');
    }
}

function _renderContactDetail(d) {
    if (!d || !d.id) return;

    const _set = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };

    _set('cm-name',    d.contact_name || 'Unknown Contact');
    _set('cm-company', d.company_name || '—');

    const avatar = document.getElementById('cm-avatar');
    if (avatar) avatar.textContent = _initials(d.contact_name || d.company_name || d.phone_number);

    const badge = document.getElementById('cm-type-badge');
    if (badge) {
        badge.textContent  = d.customer_type === 'existing' ? 'Existing Client' : 'New Lead';
        badge.className    = `cm-type-badge ${d.customer_type === 'existing' ? 'existing' : 'new'}`;
    }

    // Details grid
    const details = document.getElementById('cm-details');
    if (details) {
        details.innerHTML = [
            ['Phone',       d.phone_number || '—'],
            ['Email',       d.email        || '—'],
            ['Assigned Rep', d.assigned_rep || '—'],
            ['First Call',  d.first_call_date ? _fmtDate(d.first_call_date) : '—'],
            ['Last Call',   d.last_call_date  ? _fmtDate(d.last_call_date)  : '—'],
            ['Total Calls', d.total_calls     || '0'],
        ].map(([lbl, val]) => `
            <div class="cm-detail-item">
                <span class="cm-detail-label">${lbl}</span>
                <span class="cm-detail-value">${_esc(String(val))}</span>
            </div>`).join('');
    }

    // Compute next pitch from missing opportunities
    const existingOppNames = (d.opportunities || []).map(o => o.name);
    const allOppNames      = ['Syteline', 'LN', 'Microsoft', 'Artificial Intelligence', 'Humanet', 'Dedicated'];
    const missing          = allOppNames.filter(n => !existingOppNames.includes(n));
    const nextPitch = _suggestNextPitch(existingOppNames, missing);
    const pitchEl   = document.getElementById('cm-next-pitch');
    const pitchText = document.getElementById('cm-next-pitch-text');
    if (pitchEl && nextPitch) {
        pitchText.textContent = `Next pitch recommendation: ${nextPitch}`;
        pitchEl.style.display = 'flex';
    }

    // Opportunities
    const oppList = document.getElementById('cm-opportunities');
    if (oppList) {
        if (!d.opportunities || d.opportunities.length === 0) {
            oppList.innerHTML = '<div class="cm-empty">No opportunities linked yet.</div>';
        } else {
            oppList.innerHTML = d.opportunities.map(o => {
                const s = _oppStyle(o.name);
                return `
                <div class="cm-opp-row">
                    <div>
                        <div class="cm-opp-name" style="color:${s.color}">${_esc(o.name)}</div>
                        <div class="cm-opp-rep">${_esc(o.assigned_rep || '—')}</div>
                    </div>
                    <span class="cm-opp-status ${o.status}">${o.status.replace('_', ' ')}</span>
                </div>`;
            }).join('');
        }
    }

    // Populate opportunity dropdown for Add section
    const oppSelect = document.getElementById('cm-opp-select');
    if (oppSelect && _opportunityCatalog.length > 0) {
        oppSelect.innerHTML = '<option value="">Select opportunity...</option>' +
            _opportunityCatalog.map(o =>
                `<option value="${o.id}">${_esc(o.name)}</option>`
            ).join('');
    }

    // Call history
    const callList = document.getElementById('cm-calls');
    if (callList) {
        if (!d.call_history || d.call_history.length === 0) {
            callList.innerHTML = '<div class="cm-empty">No calls linked yet.</div>';
        } else {
            callList.innerHTML = d.call_history.map(c => `
                <div class="cm-call-row" onclick="showTranscription(${c.id})">
                    <div class="cm-call-date">${_fmtDate(c.created_at)}</div>
                    <div class="cm-call-info">
                        <div class="cm-call-company">${_esc(c.caller_name || c.customer_company || 'Call')}</div>
                        <div class="cm-call-summary">${_esc((c.summary || '').substring(0, 100))}</div>
                    </div>
                    <span class="cm-call-stage">${_esc(c.lead_stage || '—')}</span>
                </div>`).join('');
        }
    }
}

function _suggestNextPitch(existing, missing) {
    if (!missing.length) return null;
    const crossSell = {
        'Syteline': 'Artificial Intelligence',
        'LN':       'Artificial Intelligence',
        'Microsoft': 'Humanet',
        'Humanet':  'Microsoft',
        'Artificial Intelligence': 'Syteline',
        'Dedicated': 'Syteline',
    };
    for (const owned of existing) {
        const suggestion = crossSell[owned];
        if (suggestion && missing.includes(suggestion)) return suggestion;
    }
    return missing[0] || null;
}

async function addContactOpportunity() {
    if (!_currentContactId) return;
    const oppId  = document.getElementById('cm-opp-select')?.value;
    const status = document.getElementById('cm-opp-status')?.value || 'prospect';
    if (!oppId) { alert('Please select an opportunity.'); return; }

    try {
        const res = await fetch(`/api/contacts/${_currentContactId}/opportunities`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ opportunity_id: parseInt(oppId), status }),
        });
        if (res.ok) {
            // Reload modal content
            const data = await fetch(`/api/contacts/${_currentContactId}`).then(r => r.json());
            _renderContactDetail(data);
        } else {
            const err = await res.json();
            alert(err.error || 'Failed to add opportunity.');
        }
    } catch (err) {
        alert(`Network error: ${err.message}`);
    }
}

function closeContactModal(event) {
    const panel = document.querySelector('.contact-modal-panel');
    if (panel && !panel.contains(event.target)) {
        document.getElementById('contact-modal').style.display = 'none';
    }
}

// ── Helpers ─────────────────────────────────────────────────────────────────

function _initials(str) {
    if (!str) return '?';
    const parts = str.trim().split(/\s+/);
    if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
    return str.substring(0, 2).toUpperCase();
}

function _esc(str) {
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function _fmtDate(iso) {
    if (!iso) return '—';
    try {
        return new Date(iso).toLocaleDateString('en-IN', {
            day: '2-digit', month: 'short', year: 'numeric'
        });
    } catch { return iso.substring(0, 10); }
}
