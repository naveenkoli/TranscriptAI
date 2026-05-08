/* TranscriptAI — Frontend JavaScript */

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

    const validExts = ['mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'wma', 'opus'];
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

    } catch (err) {
        showError(err.message);
        updatePipeline('error');
    } finally {
        state.processing = false;
        setTimeout(() => showProgress(false), 1500);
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
    const steps = ['ingestion', 'preprocessor', 'transcription', 'validation', 'storage'];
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
            filename: data.filename,
            full_text: data.full_text,
            duration: data.duration,
            avg_confidence: data.avg_confidence,
            processing_time: data.processing_time,
            segments: (data.segments || []).map(s => ({
                id: s.segment_index,
                start: s.start_time,
                end: s.end_time,
                text: s.text,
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
    initUpload();

    // Tab click handlers
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            switchTab(btn.dataset.tab);
            if (btn.dataset.tab === 'history') loadHistory();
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
});
