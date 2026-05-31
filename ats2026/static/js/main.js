// Main JavaScript for ATS Flask App

// Utility functions
function showLoading() {
    document.getElementById('loadingSpinner').style.display = 'flex';
}

function hideLoading() {
    document.getElementById('loadingSpinner').style.display = 'none';
}

function showAlert(message, type = 'success') {
    const alertDiv = document.createElement('div');
    alertDiv.className = `alert alert-${type} alert-dismissible fade show`;
    alertDiv.innerHTML = `
        ${message}
        <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
    `;
    
    const container = document.querySelector('.container-fluid');
    container.insertBefore(alertDiv, container.firstChild);
    
    // Auto-dismiss after 5 seconds
    setTimeout(() => {
        if (alertDiv.parentNode) {
            alertDiv.remove();
        }
    }, 5000);
}

// ========== Multi-file upload ==========
let SELECTED_FILES = [];

function initFileUpload() {
    const uploadArea = document.getElementById('uploadArea');
    const fileInput = document.getElementById('resumeFile');
    if (!uploadArea || !fileInput) return;

    uploadArea.addEventListener('click', () => fileInput.click());

    uploadArea.addEventListener('dragover', (e) => {
        e.preventDefault();
        uploadArea.classList.add('dragover');
    });
    uploadArea.addEventListener('dragleave', () => uploadArea.classList.remove('dragover'));
    uploadArea.addEventListener('drop', (e) => {
        e.preventDefault();
        uploadArea.classList.remove('dragover');
        addFiles(e.dataTransfer.files);
    });

    fileInput.addEventListener('change', (e) => addFiles(e.target.files));
}

function addFiles(fileList) {
    for (const f of fileList) {
        if (!SELECTED_FILES.find(x => x.name === f.name && x.size === f.size)) {
            SELECTED_FILES.push(f);
        }
    }
    renderFileList();
}

function removeFile(idx) {
    SELECTED_FILES.splice(idx, 1);
    renderFileList();
}

function renderFileList() {
    const list = document.getElementById('fileList');
    if (!list) return;
    if (!SELECTED_FILES.length) { list.innerHTML = ''; return; }
    list.innerHTML =
        '<div class="small text-muted mb-2">' + SELECTED_FILES.length + ' file(s) selected</div>' +
        SELECTED_FILES.map((f, i) =>
            '<div class="d-flex align-items-center justify-content-between p-2 mb-1 rounded" style="background:#f8fafc;border:1px solid #e5e7eb;">' +
                '<div class="d-flex align-items-center gap-2">' +
                    '<i class="fas fa-file-alt text-primary"></i>' +
                    '<span class="small">' + f.name + '</span>' +
                    '<span class="small text-muted">(' + (f.size/1024/1024).toFixed(2) + ' MB)</span>' +
                '</div>' +
                '<button type="button" class="btn btn-sm btn-link text-danger p-0" onclick="removeFile(' + i + ')"><i class="fas fa-times"></i></button>' +
            '</div>'
        ).join('');
}

function initUploadForm() {
    const form = document.getElementById('uploadForm');
    if (!form) return;

    form.addEventListener('submit', async (e) => {
        e.preventDefault();

        const hrName = (form.hr_name?.value || '').trim();
        const company = (form.company?.value || '').trim();
        if (!hrName || !company) { showAlert('HR name and company are required', 'danger'); return; }
        if (!SELECTED_FILES.length) { showAlert('Please select at least one resume', 'danger'); return; }

        const formData = new FormData();
        formData.append('hr_name', hrName);
        formData.append('company', company);
        formData.append('status', form.status?.value || 'Applied');
        SELECTED_FILES.forEach(f => formData.append('resume_files', f));

        const btn = document.getElementById('uploadBtn');
        const orig = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin me-2"></i>Uploading ' + SELECTED_FILES.length + ' file(s)...';

        try {
            const res = await fetch('/upload_resume', { method: 'POST', body: formData });
            const result = await res.json();
            renderUploadResults(result);
            if (result.uploaded > 0) {
                showAlert(result.message, 'success');
                SELECTED_FILES = [];
                renderFileList();
            } else {
                showAlert(result.message || 'Upload failed', 'danger');
            }
        } catch (err) {
            showAlert('Upload failed: ' + err.message, 'danger');
        } finally {
            btn.disabled = false;
            btn.innerHTML = orig;
        }
    });
}

function renderUploadResults(result) {
    const box = document.getElementById('uploadResults');
    if (!box || !result.results) return;
    let html = '<h6 class="mb-2">Upload Summary</h6>';
    result.results.forEach(r => {
        if (r.success) {
            const tag = r.jd_tag ? ' · <span class="badge bg-primary">'+r.jd_tag.job_title+' · '+r.jd_tag.match_score+'/100</span>' : '';
            html += '<div class="alert alert-success py-2 px-3 mb-2"><i class="fas fa-check-circle me-2"></i><strong>'+r.filename+'</strong> → '+r.name+' ('+r.job_role+')'+tag+'</div>';
        } else if (r.duplicate) {
            html += '<div class="alert alert-warning py-2 px-3 mb-2"><i class="fas fa-exclamation-circle me-2"></i><strong>'+r.filename+'</strong> — '+r.message+'</div>';
        } else {
            html += '<div class="alert alert-danger py-2 px-3 mb-2"><i class="fas fa-times-circle me-2"></i><strong>'+r.filename+'</strong> — '+(r.message||'Failed')+'</div>';
        }
    });
    box.innerHTML = html;
}

function displayCandidatePreview(candidate) {
    const previewDiv = document.getElementById('candidatePreview');
    if (!previewDiv) return;
    
    previewDiv.innerHTML = `
        <div class="card mt-4 fade-in">
            <div class="card-header">
                <h5 class="mb-0"><i class="fas fa-user me-2"></i>Candidate Details</h5>
            </div>
            <div class="card-body">
                <div class="row">
                    <div class="col-md-6">
                        <p><strong>Name:</strong> ${candidate.name}</p>
                        <p><strong>Email:</strong> ${candidate.email}</p>
                        <p><strong>Phone:</strong> ${candidate.phone}</p>
                    </div>
                    <div class="col-md-6">
                        <p><strong>Job Role:</strong> ${candidate.job_role}</p>
                        <p><strong>Experience:</strong> ${candidate.experience} years</p>
                        <p><strong>Skills:</strong> ${candidate.skills}</p>
                    </div>
                </div>
                <div class="mt-3">
                    <a href="/candidates" class="btn btn-primary me-2">
                        <i class="fas fa-users me-1"></i>View All Candidates
                    </a>
                    <button onclick="location.reload()" class="btn btn-outline-primary">
                        <i class="fas fa-plus me-1"></i>Upload Another
                    </button>
                </div>
            </div>
        </div>
    `;
}

// Search functionality
function initSearch() {
    const searchForm = document.getElementById('searchForm');
    if (!searchForm) return;
    
    searchForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        await performSearch();
    });
    
    // Real-time search on input change
    const inputs = searchForm.querySelectorAll('input, select');
    inputs.forEach(input => {
        input.addEventListener('input', debounce(performSearch, 500));
    });
}

async function performSearch() {
    const form = document.getElementById('searchForm');
    const resultsDiv = document.getElementById('searchResults');
    
    const searchData = {
        skill: form.skill.value,
        role: form.role.value,
        exp_min: parseInt(form.exp_min.value) || 0,
        exp_max: parseInt(form.exp_max.value) || 20
    };
    
    showLoading();
    
    try {
        const response = await fetch('/api/search_candidates', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(searchData)
        });
        
        const result = await response.json();
        
        if (result.success) {
            displaySearchResults(result.candidates);
        } else {
            showAlert(result.message, 'danger');
        }
    } catch (error) {
        showAlert('Search failed. Please try again.', 'danger');
    } finally {
        hideLoading();
    }
}

function displaySearchResults(candidates) {
    const resultsDiv = document.getElementById('searchResults');
    
    if (candidates.length === 0) {
        resultsDiv.innerHTML = `
            <div class="text-center py-5">
                <i class="fas fa-search fa-3x text-muted mb-3"></i>
                <h5>No candidates found</h5>
                <p class="text-muted">Try adjusting your search criteria</p>
            </div>
        `;
        return;
    }
    
    resultsDiv.innerHTML = candidates.map(candidate => `
        <div class="card candidate-card fade-in">
            <div class="card-body">
                <div class="row">
                    <div class="col-md-8">
                        <h5 class="card-title">${candidate.name}</h5>
                        <p class="text-muted mb-2">${candidate.job_role} • ${candidate.experience} years experience</p>
                        <p class="mb-2"><strong>Skills:</strong> ${candidate.skills}</p>
                        <p class="mb-2"><strong>Contact:</strong> ${candidate.email} | ${candidate.phone}</p>
                        <small class="text-muted">Uploaded by: ${candidate.uploaded_by}</small>
                    </div>
                    <div class="col-md-4 text-end">
                        <a href="/download_resume/${candidate.filename}" class="btn btn-outline-primary btn-sm me-2">
                            <i class="fas fa-download me-1"></i>Download
                        </a>
                        <a href="/export_excel/${candidate.email}" class="btn btn-outline-success btn-sm">
                            <i class="fas fa-file-excel me-1"></i>Excel
                        </a>
                    </div>
                </div>
            </div>
        </div>
    `).join('');
}

// Chat functionality
function initChat() {
    const chatForm = document.getElementById('chatForm');
    const chatContainer = document.getElementById('chatContainer');
    
    if (!chatForm || !chatContainer) return;
    
    chatForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        const messageInput = document.getElementById('messageInput');
        const message = messageInput.value.trim();
        
        if (!message) return;
        
        // Add user message
        addChatMessage(message, 'user');
        messageInput.value = '';
        
        // Send to server
        await sendChatMessage(message);
    });
    
    // Load suggestions
    loadChatSuggestions();
}

async function sendChatMessage(message) {
    // Show typing indicator
    addTypingIndicator();
    
    try {
        const response = await fetch('/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message })
        });
        
        const result = await response.json();
        
        // Remove typing indicator
        removeTypingIndicator();
        
        if (result.success) {
            addChatMessage(result.response, 'assistant');
            
            // Display candidate cards if it's a search query with results
            if (result.is_search_query && result.candidates && result.candidates.length > 0) {
                displayChatCandidates(result.candidates);
            }
        } else {
            addChatMessage(`Sorry, I encountered an error: ${result.message}`, 'assistant');
        }
    } catch (error) {
        removeTypingIndicator();
        addChatMessage('Sorry, I encountered a connection error. Please try again.', 'assistant');
    }
}

function addChatMessage(message, sender) {
    const chatContainer = document.getElementById('chatContainer');
    const messageDiv = document.createElement('div');
    messageDiv.className = `chat-message ${sender}`;
    
    if (sender === 'user') {
        messageDiv.innerHTML = `
            <div class="d-flex align-items-start justify-content-end">
                <div class="me-3">
                    <strong>You</strong>
                    <p class="mb-0 mt-1">${message}</p>
                </div>
                <div>
                    <i class="fas fa-user fa-2x text-primary"></i>
                </div>
            </div>
        `;
    } else {
        messageDiv.innerHTML = `
            <div class="d-flex align-items-start">
                <div class="me-3">
                    <i class="fas fa-robot fa-2x text-primary"></i>
                </div>
                <div>
                    <strong>ATS AI Assistant</strong>
                    <div class="mt-1">${formatMessage(message)}</div>
                </div>
            </div>
        `;
    }
    
    chatContainer.appendChild(messageDiv);
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

function formatMessage(message) {
    // Convert markdown-style formatting to HTML
    return message
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\n/g, '<br>')
        .replace(/- (.*?)\n/g, '<li>$1</li>')
        .replace(/(<li>.*<\/li>)/s, '<ul>$1</ul>');
}

function addTypingIndicator() {
    const chatContainer = document.getElementById('chatContainer');
    const typingDiv = document.createElement('div');
    typingDiv.className = 'chat-message assistant typing-indicator';
    typingDiv.id = 'typingIndicator';
    typingDiv.innerHTML = `
        <div class="d-flex align-items-start">
            <div class="me-3">
                <i class="fas fa-robot fa-2x text-primary"></i>
            </div>
            <div>
                <strong>ATS AI Assistant</strong>
                <div class="mt-1">
                    <div class="typing-dots">
                        <span></span><span></span><span></span>
                    </div>
                </div>
            </div>
        </div>
    `;
    
    chatContainer.appendChild(typingDiv);
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

function removeTypingIndicator() {
    const typingIndicator = document.getElementById('typingIndicator');
    if (typingIndicator) {
        typingIndicator.remove();
    }
}

function displayChatCandidates(candidates) {
    const chatContainer = document.getElementById('chatContainer');
    const candidatesDiv = document.createElement('div');
    candidatesDiv.className = 'mt-3';
    
    candidatesDiv.innerHTML = candidates.map(candidate => `
        <div class="card mb-2" style="max-width: 400px;">
            <div class="card-body p-2">
                <h6 class="card-title mb-1">${candidate.name}</h6>
                <small class="text-muted">${candidate.job_role} • ${candidate.experience} yrs</small>
                <p class="mb-1 small">${candidate.skills}</p>
            </div>
        </div>
    `).join('');
    
    chatContainer.appendChild(candidatesDiv);
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

async function loadChatSuggestions() {
    try {
        const response = await fetch('/api/chat_suggestions');
        const result = await response.json();
        
        const suggestionsDiv = document.getElementById('chatSuggestions');
        if (suggestionsDiv && result.suggestions) {
            suggestionsDiv.innerHTML = result.suggestions.slice(0, 6).map(suggestion => `
                <button class="suggestion-btn" onclick="useSuggestion('${suggestion.replace(/'/g, "&apos;")}')"
                        title="${suggestion}">
                    <i class="fas fa-lightbulb me-1"></i>
                    ${suggestion.length > 40 ? suggestion.substring(0, 37) + '...' : suggestion}
                </button>
            `).join('');
        }
    } catch (error) {
        console.error('Failed to load suggestions:', error);
    }
}

function useSuggestion(suggestion) {
    const messageInput = document.getElementById('messageInput');
    messageInput.value = suggestion;
    messageInput.focus();
    
    // Trigger form submission
    const chatForm = document.getElementById('chatForm');
    const submitEvent = new Event('submit', { bubbles: true, cancelable: true });
    chatForm.dispatchEvent(submitEvent);
}

// Utility function for debouncing
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// Initialize everything when DOM is loaded
document.addEventListener('DOMContentLoaded', function() {
    initFileUpload();
    initUploadForm();
    initSearch();
    initChat();
    
    // Add fade-in animation to cards
    const cards = document.querySelectorAll('.card');
    cards.forEach((card, index) => {
        setTimeout(() => {
            card.classList.add('fade-in');
        }, index * 100);
    });
});