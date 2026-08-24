// Step Elements
const btnGenerate = document.getElementById('btn-generate');
const btnReconcile = document.getElementById('btn-reconcile');
const btnEvaluate = document.getElementById('btn-evaluate');

const cardStep01 = document.getElementById('step-01-card');
const cardStep02 = document.getElementById('step-02-card');
const cardStep03 = document.getElementById('step-03-card');

const status01 = document.getElementById('status-01');
const status02 = document.getElementById('status-02');
const status03 = document.getElementById('status-03');

// Other Layout Elements
const geminiStatusBanner = document.getElementById('gemini-status-banner');
const bannerStampText = document.getElementById('banner-stamp-text');
const bannerErrorText = document.getElementById('banner-error-text');
const btnRecheck = document.getElementById('btn-recheck');
const statsGrid = document.getElementById('stats-grid');
const resultsBook = document.getElementById('results-book');
const consoleBox = document.getElementById('console-box');
const consoleLog = document.getElementById('console-log');

// Stats Values
const statMatchedRate = document.getElementById('stat-matched-rate');
const statMatchedRaw = document.getElementById('stat-matched-raw');
const statRulesMatches = document.getElementById('stat-rules-matches');
const statLlmMatches = document.getElementById('stat-llm-matches');
const statLlmDesc = document.getElementById('stat-llm-desc');
const statExceptions = document.getElementById('stat-exceptions');
const statAccuracy = document.getElementById('stat-accuracy');
const statCorrectCount = document.getElementById('stat-correct-count');
const statRecall = document.getElementById('stat-recall');
const statTruthCount = document.getElementById('stat-truth-count');

// Tables
const matchesTableBody = document.getElementById('matches-table-body');
const exceptionsTableBody = document.getElementById('exceptions-table-body');

// Logs printer
function logOutput(stdout, stderr = '') {
    consoleBox.classList.remove('hidden');
    consoleLog.textContent = stdout + (stderr ? '\n--- ERRORS ---\n' + stderr : '');
    consoleLog.scrollTop = consoleLog.scrollHeight;
}

async function updateAiStatus(forceRecheck = false) {
    try {
        const url = forceRecheck ? '/api/ai-status?recheck=1' : '/api/ai-status';
        const response = await fetch(url);
        const data = await response.json();
        
        geminiStatusBanner.className = 'ai-banner';
        bannerErrorText.classList.add('hidden');
        bannerErrorText.textContent = '';
        
        if (data.status === 'active') {
            geminiStatusBanner.classList.add('active-mode');
            bannerStampText.textContent = 'AI Layer: Gemini Active';
            statLlmDesc.textContent = 'Gemini LLM matches';
        } else if (data.status === 'quota_exceeded') {
            geminiStatusBanner.classList.add('quota-mode');
            bannerStampText.textContent = 'AI Layer: Quota Limit Hit';
            bannerErrorText.textContent = data.error;
            bannerErrorText.classList.remove('hidden');
            statLlmDesc.textContent = 'Heuristic fallback (quota exceeded)';
        } else if (data.status === 'key_invalid') {
            geminiStatusBanner.classList.add('invalid-mode');
            bannerStampText.textContent = 'AI Layer: Key Invalid';
            bannerErrorText.textContent = data.error;
            bannerErrorText.classList.remove('hidden');
            statLlmDesc.textContent = 'Heuristic fallback (invalid key)';
        } else {
            geminiStatusBanner.classList.add('no-key-mode');
            bannerStampText.textContent = 'AI Layer: No Key Set';
            statLlmDesc.textContent = 'Heuristic fallback (no key)';
        }
        geminiStatusBanner.classList.remove('hidden');
    } catch (err) {
        console.error('Failed to fetch AI status:', err);
    }
}

if (btnRecheck) {
    btnRecheck.addEventListener('click', async (e) => {
        e.stopPropagation();
        const originalText = btnRecheck.textContent;
        btnRecheck.textContent = '[ CHECKING... ]';
        btnRecheck.disabled = true;
        await updateAiStatus(true);
        btnRecheck.textContent = originalText;
        btnRecheck.disabled = false;
    });
}

// Generate Data call
btnGenerate.addEventListener('click', async () => {
    status01.textContent = 'Generating...';
    btnGenerate.disabled = true;
    
    try {
        const response = await fetch('/api/generate', { method: 'POST' });
        const data = await response.json();
        
        if (data.success) {
            status01.textContent = 'Completed';
            status01.className = 'status-indicator completed';
            logOutput(data.stdout);
            
            // Enable next step
            cardStep02.classList.remove('disabled');
            btnReconcile.disabled = false;
            status02.textContent = 'Ready';
            status02.className = 'status-indicator ready';
        } else {
            status01.textContent = 'Failed';
            logOutput('', data.error);
            btnGenerate.disabled = false;
        }
    } catch (err) {
        status01.textContent = 'Error';
        logOutput('', err.toString());
        btnGenerate.disabled = false;
    }
});

// Reconcile call (async with polling to avoid Render 30s proxy timeout)
btnReconcile.addEventListener('click', async () => {
    status02.textContent = 'Reconciling...';
    btnReconcile.disabled = true;
    let elapsed = 0;
    let pollTimer = null;

    try {
        // Step 1: kick off the background job
        const startResp = await fetch('/api/reconcile', { method: 'POST' });
        if (!startResp.ok) throw new Error(`Server error ${startResp.status}`);
        const startData = await startResp.json();
        const jobId = startData.job_id;

        // Step 2: poll until done or error
        await new Promise((resolve, reject) => {
            pollTimer = setInterval(async () => {
                elapsed += 2;
                status02.textContent = `Reconciling... ${elapsed}s`;
                try {
                    const pollResp = await fetch(`/api/reconcile/status/${jobId}`);
                    const pollData = await pollResp.json();

                    if (pollData.status === 'done') {
                        clearInterval(pollTimer);
                        resolve(pollData);
                    } else if (pollData.status === 'error') {
                        clearInterval(pollTimer);
                        reject(new Error(pollData.error || 'Reconcile failed'));
                    }
                    // still 'running' → keep polling
                } catch (e) {
                    clearInterval(pollTimer);
                    reject(e);
                }
            }, 2000);
        }).then(data => {
            status02.textContent = 'Completed';
            status02.className = 'status-indicator completed';
            logOutput(data.stdout);

            // Render Stats
            statsGrid.classList.remove('hidden');
            const total = data.summary.total_settlements;
            const rulesMatched = data.summary.matched_rules;
            const llmMatched = data.summary.matched_llm;
            const totalMatched = rulesMatched + llmMatched;
            const exceptionsCount = data.exceptions.length;
            const matchRateVal = total > 0 ? ((totalMatched / total) * 100).toFixed(1) : '0.0';

            statMatchedRate.textContent = `${matchRateVal}%`;
            statMatchedRaw.textContent = `${totalMatched} of ${total} settled`;
            statRulesMatches.textContent = rulesMatched;
            statLlmMatches.textContent = llmMatched;
            statExceptions.textContent = exceptionsCount;

            // Render AI Banner
            updateAiStatus();

            // Render Tables
            renderMatches(data.matches);
            renderExceptions(data.exceptions);
            resultsBook.classList.remove('hidden');

            // Enable next step
            cardStep03.classList.remove('disabled');
            btnEvaluate.disabled = false;
            status03.textContent = 'Ready';
            status03.className = 'status-indicator ready';
        });

    } catch (err) {
        if (pollTimer) clearInterval(pollTimer);
        status02.textContent = 'Error';
        status02.className = 'status-indicator error';
        logOutput('', err.toString());
        btnReconcile.disabled = false;
    }
});


// Evaluate call
btnEvaluate.addEventListener('click', async () => {
    status03.textContent = 'Evaluating...';
    btnEvaluate.disabled = true;
    
    try {
        const response = await fetch('/api/evaluate', { method: 'POST' });
        const data = await response.json();
        
        if (data.success) {
            status03.textContent = 'Completed';
            status03.className = 'status-indicator completed';
            logOutput(data.stdout);
            
            // Render Evaluation Stats
            document.querySelectorAll('.eval-stat').forEach(el => el.classList.remove('hidden'));
            
            const accuracyVal = data.summary.accuracy_pct.toFixed(1);
            const recallVal = data.summary.recall_pct.toFixed(1);
            
            statAccuracy.textContent = `${accuracyVal}%`;
            statCorrectCount.textContent = `${data.summary.correct} of ${data.summary.matches_made} correct`;
            statRecall.textContent = `${recallVal}%`;
            statTruthCount.textContent = `Found ${data.summary.correct} of ${data.summary.total_ground_truth} actual`;
        } else {
            status03.textContent = 'Failed';
            logOutput('', data.error);
            btnEvaluate.disabled = false;
        }
    } catch (err) {
        status03.textContent = 'Error';
        logOutput('', err.toString());
        btnEvaluate.disabled = false;
    }
});

// Render matches rows
function renderMatches(matches) {
    matchesTableBody.innerHTML = '';
    
    if (matches.length === 0) {
        matchesTableBody.innerHTML = '<tr><td colspan="5" style="text-align: center; color: #8E99A5; padding: 25px;">No confirmed matches recorded.</td></tr>';
        return;
    }
    
    matches.forEach(m => {
        const tr = document.createElement('tr');
        
        // Settlement ID
        const tdSettle = document.createElement('td');
        tdSettle.className = 'mono';
        tdSettle.textContent = m.settlement_id;
        tr.appendChild(tdSettle);
        
        // Ledger Txn IDs
        const tdTxn = document.createElement('td');
        tdTxn.className = 'mono';
        tdTxn.textContent = m.txn_ids;
        tr.appendChild(tdTxn);
        
        // Confidence Score
        const tdConf = document.createElement('td');
        tdConf.className = 'mono';
        tdConf.textContent = m.confidence;
        tr.appendChild(tdConf);
        
        // Match Layer Stamp
        const tdLayer = document.createElement('td');
        const stamp = document.createElement('span');
        const matchedBy = m.matched_by || 'rule';
        
        if (matchedBy.startsWith('rule')) {
            stamp.className = 'stamp stamp-rule';
            stamp.textContent = 'Rule Match';
        } else {
            stamp.className = 'stamp stamp-llm';
            stamp.textContent = 'AI Match';
        }
        tdLayer.appendChild(stamp);
        tr.appendChild(tdLayer);
        
        // Match Reasoning (Click to expand)
        const tdReason = document.createElement('td');
        tdReason.className = 'reasoning-cell';
        tdReason.textContent = m.reasoning || '-';
        tdReason.addEventListener('click', () => {
            tdReason.classList.toggle('expanded');
        });
        tr.appendChild(tdReason);
        
        matchesTableBody.appendChild(tr);
    });
}

// Render exceptions rows
function renderExceptions(exceptions) {
    exceptionsTableBody.innerHTML = '';
    
    if (exceptions.length === 0) {
        exceptionsTableBody.innerHTML = '<tr><td colspan="3" style="text-align: center; color: #8E99A5; padding: 25px;">No exceptions logged.</td></tr>';
        return;
    }
    
    exceptions.forEach(e => {
        const tr = document.createElement('tr');
        
        // Side
        const tdSide = document.createElement('td');
        tdSide.textContent = e.side;
        tr.appendChild(tdSide);
        
        // ID
        const tdId = document.createElement('td');
        tdId.className = 'mono';
        tdId.textContent = e.id;
        tr.appendChild(tdId);
        
        // Reason stamp
        const tdReason = document.createElement('td');
        const stamp = document.createElement('span');
        stamp.className = 'stamp stamp-exception';
        stamp.textContent = e.reason;
        tdReason.appendChild(stamp);
        tr.appendChild(tdReason);
        
        exceptionsTableBody.appendChild(tr);
    });
}

// Tab Switching
function switchTab(tabId) {
    document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(content => content.classList.remove('active'));
    
    // Find matching button using onclick attribute
    const btn = Array.from(document.querySelectorAll('.tab-btn')).find(b => b.getAttribute('onclick').includes(tabId));
    if (btn) btn.classList.add('active');
    
    const targetContent = document.getElementById(tabId);
    if (targetContent) targetContent.classList.add('active');
}

// Initial load checks
updateAiStatus();

