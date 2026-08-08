/**
 * SetuAI v2 — animation.js
 * Scheme detail page: loads scheme info + runs/animates the 3-agent verification pipeline.
 *
 * DESIGN PRINCIPLE:
 * /verify API runs ALL 3 agents to completion BEFORE animation starts.
 * We then animate through the returned steps[] array client-side.
 * This ensures smooth, consistent pacing regardless of LLM latency.
 */

let currentSchemeId  = null;
let currentScheme    = null;
let currentSections  = {};

// ── Page init ──────────────────────────────────────────────────────────────

async function initDetailPage() {
  const params = new URLSearchParams(window.location.search);
  currentSchemeId = params.get('id');
  if (!currentSchemeId) { window.location.href = 'schemes.html'; return; }

  try {
    const scheme = await app.api('/api/schemes/' + currentSchemeId);
    currentScheme  = scheme;
    currentSections = {
      eligibility: scheme.raw_eligibility_text  || 'Eligibility information not available.',
      benefits:    scheme.raw_benefits_text     || 'Benefits information not available.',
      application: scheme.raw_application_text  || 'Application process not available.',
    };

    // ── Populate banner ──────────────────────────────────────────────
    document.getElementById('scheme-category').textContent = scheme.category || 'General';
    document.getElementById('banner-category').textContent  = scheme.category || 'General';
    document.getElementById('scheme-name').textContent     = scheme.name;
    document.getElementById('scheme-dept').textContent     = scheme.department || 'N/A';
    document.title = scheme.name + ' — SetuAI';

    // ── Populate left panel ──────────────────────────────────────────
    document.getElementById('scheme-skeleton').classList.add('hidden');
    document.getElementById('scheme-content').classList.remove('hidden');

    document.getElementById('scheme-state').textContent  = scheme.state || 'Central';
    document.getElementById('scheme-income').textContent = scheme.income_max
      ? '₹' + (scheme.income_max / 100000).toFixed(1) + 'L / yr'
      : 'No limit';
    document.getElementById('scheme-age').textContent = (scheme.age_min && scheme.age_max)
      ? scheme.age_min + '–' + scheme.age_max + ' yrs'
      : scheme.age_min ? scheme.age_min + '+ yrs' : 'No restriction';

    document.getElementById('scheme-desc').textContent    = scheme.description || '';
    document.getElementById('section-text').textContent   = currentSections.eligibility;

    // Official link
    if (scheme.official_link) {
      const link = document.getElementById('official-link');
      link.href  = scheme.official_link;
      link.style.display = 'inline-flex';
    }

    // Tab switching
    document.querySelectorAll('.section-tab').forEach(tab => {
      tab.addEventListener('click', () => {
        document.querySelectorAll('.section-tab').forEach(t => {
          t.classList.remove('active');
          t.setAttribute('aria-selected', 'false');
        });
        tab.classList.add('active');
        tab.setAttribute('aria-selected', 'true');
        const panel = document.getElementById('section-text');
        panel.setAttribute('aria-labelledby', 'tab-' + tab.dataset.section);
        panel.textContent = currentSections[tab.dataset.section] || '—';
      });
    });

    // ── Check login state ────────────────────────────────────────────
    const userId = localStorage.getItem('setuai_user_id');
    if (!userId) {
      document.getElementById('verify-user-check').innerHTML = `
        <div style="background:#FEF3C7;border:1px solid #FDE68A;border-radius:10px;padding:14px;margin-bottom:16px;font-size:0.85rem;color:#92400E;">
          ⚠️ You need to complete onboarding before verifying eligibility.
        </div>
        <a href="onboarding.html" class="btn btn--primary w-full btn--lg">→ Complete Onboarding First</a>`;
    }

  } catch (e) {
    document.getElementById('scheme-skeleton').innerHTML = `
      <div style="text-align:center;padding:48px 20px;color:var(--text-muted);">
        <div style="font-size:2.5rem;margin-bottom:12px;">⚠️</div>
        <p style="font-weight:700;margin-bottom:6px;">Scheme not found</p>
        <p style="font-size:0.82rem;">Backend may be offline or scheme ID is invalid.</p>
        <a href="schemes.html" class="btn btn--ghost" style="margin-top:16px;display:inline-flex;">← Back to Schemes</a>
      </div>`;
    console.error('Scheme load error:', e);
  }
}

// ── Verification entry point ────────────────────────────────────────────────

async function startVerification() {
  const userId = localStorage.getItem('setuai_user_id');
  if (!userId)        { showToast('Complete onboarding first', 'error'); return; }
  if (!currentSchemeId) return;

  // Show pipeline, hide CTA
  document.getElementById('verify-cta').classList.add('hidden');
  document.getElementById('pipeline-wrapper').classList.remove('hidden');
  document.getElementById('reverify-btn').classList.add('hidden');

  resetPipelineUI();
  setAllStagesWaiting();

  showToast('Running 3-agent pipeline…', 'info', 10000);

  try {
    // ── ALL 3 agents run on the server — we get back the complete steps[] ──
    const result = await app.api(
      '/api/schemes/' + currentSchemeId + '/verify?user_id=' + userId,
      'POST'
    );

    // ── Animate through the already-complete steps[] client-side ──
    await animatePipeline(result);
    document.getElementById('reverify-btn').classList.remove('hidden');
    showToast('Verification complete!', 'success');

  } catch (e) {
    showToast('Verification failed: ' + e.message, 'error');
    console.error('Verify error:', e);
    document.getElementById('verify-cta').classList.remove('hidden');
    document.getElementById('pipeline-wrapper').classList.add('hidden');
  }
}

// ── Pipeline animation engine ───────────────────────────────────────────────

function resetPipelineUI() {
  ['extraction','validation','eligibility'].forEach(s => {
    const card = document.getElementById('stage-' + s);
    card.classList.remove('stage--active','stage--done');
    card.querySelector('.stage-card__body').style.display = 'none';
  });
  document.getElementById('extraction-fields').innerHTML   = '';
  document.getElementById('rag-source-container').innerHTML = '';
  document.getElementById('validation-reqs').innerHTML     = '';
  document.getElementById('verdict-container').innerHTML   = '';
}

function setAllStagesWaiting() {
  ['extraction','validation','eligibility'].forEach(s => {
    document.getElementById('status-' + s).innerHTML =
      '<div class="spinner" aria-label="Waiting"></div>';
    const prog = document.getElementById('prog-' + s);
    if (prog) { prog.style.color = '#94A3B8'; }
  });
}

async function animatePipeline(result) {
  const steps          = result.steps || [];
  const extractionSteps = steps.filter(s => s.stage === 'extraction');
  const validationSteps = steps.filter(s => s.stage === 'validation');
  const eligibilityStep = steps.find(s  => s.stage === 'eligibility');

  // ── STAGE 1: Extraction ──────────────────────────────────────────
  activateStage('extraction', '#1D4ED8');
  await sleep(500);

  for (let i = 0; i < extractionSteps.length; i++) {
    await sleep(Math.min(100, 1200 / (extractionSteps.length + 1)));
    renderExtractionField(extractionSteps[i], i);
  }

  await sleep(600);
  completeStage('extraction', '✓');

  // ── STAGE 2: Validation ──────────────────────────────────────────
  activateStage('validation', '#7C3AED');
  await sleep(500);

  // Show RAG source snippet — this is the visual proof of grounding
  const chunks = result.retrieved_context || [];
  if (chunks.length > 0) {
    renderRagSource(chunks[0]);
    await sleep(1400); // Let judges read the source text
  }

  for (let i = 0; i < validationSteps.length; i++) {
    await sleep(280 + i * 60);
    renderValidationReq(validationSteps[i], i);
  }

  await sleep(500);
  const fails    = validationSteps.filter(s => s.result === 'fail').length;
  const reviews  = validationSteps.filter(s => s.result === 'needs_review').length;
  completeStage('validation', fails > 0 ? '⚠️' : reviews > 0 ? '⚠️' : '✓');

  // ── STAGE 3: Eligibility ─────────────────────────────────────────
  activateStage('eligibility', '#059669');
  await sleep(800);

  renderVerdict(result, eligibilityStep);

  const verdict   = result.final_result || 'needs_review';
  const statusIcon = verdict === 'eligible' ? '✅' : verdict === 'partially_eligible' ? '⚠️' : '❌';
  completeStage('eligibility', statusIcon);
}

// ── Stage state helpers ─────────────────────────────────────────────────────

function activateStage(stage, color) {
  const card = document.getElementById('stage-' + stage);
  card.classList.add('stage--active');
  card.querySelector('.stage-card__body').style.display = 'block';
  card.querySelector('.stage-card__header').style.borderBottom = '1px solid var(--border-subtle)';

  document.getElementById('status-' + stage).innerHTML =
    '<div class="spinner" aria-label="Processing"></div>';

  const prog = document.getElementById('prog-' + stage);
  if (prog) { prog.style.color = color; }

  const line1 = document.getElementById('prog-line-1');
  const line2 = document.getElementById('prog-line-2');
  if (stage === 'validation' && line1) line1.style.background = '#1D4ED8';
  if (stage === 'eligibility' && line2) line2.style.background = '#7C3AED';
}

function completeStage(stage, icon) {
  const card = document.getElementById('stage-' + stage);
  card.classList.remove('stage--active');
  card.classList.add('stage--done');

  const statusEl = document.getElementById('status-' + stage);
  statusEl.innerHTML = `<span style="font-size:1.25rem;animation:statusPop 0.4s var(--ease-spring);">${icon}</span>`;
}

// ── Render helpers ──────────────────────────────────────────────────────────

const FIELD_LABELS = {
  full_name: 'Name', date_of_birth: 'DOB', age: 'Age', gender: 'Gender',
  address: 'Address', state: 'State', id_number: 'ID No.',
  annual_income: 'Income', occupation: 'Occupation',
  caste_category: 'Caste', land_ownership: 'Land', farmer_type: 'Farmer Type',
  disability_status: 'Disability',
};

function renderExtractionField(step, index) {
  const cont = document.getElementById('extraction-fields');
  const row  = document.createElement('div');
  row.className = 'field-row';
  row.style.animationDelay = (index * 50) + 'ms';

  const conf      = parseFloat(step.confidence ?? 0);
  const chipClass = conf >= 0.8 ? 'confidence-chip--high' : conf >= 0.5 ? 'confidence-chip--medium' : 'confidence-chip--low';
  const flagMark  = step.flagged ? '<span title="Flagged by extraction agent" style="color:#B45309;">⚠️</span> ' : '';

  row.innerHTML =
    '<span class="field-row__name">' + (FIELD_LABELS[step.field] || step.field) + '</span>' +
    '<span class="field-row__value">' + flagMark + escapeHtml(String(step.value)) + '</span>' +
    '<span class="confidence-chip ' + chipClass + '">' + (conf * 100).toFixed(0) + '%</span>';
  cont.appendChild(row);
}

function renderRagSource(chunk) {
  const cont = document.getElementById('rag-source-container');
  const el   = document.createElement('div');
  el.className = 'rag-source';
  const snippet = (chunk.chunk || '').substring(0, 240);
  el.innerHTML =
    '<span class="rag-source__label">📖 RAG Source — myScheme · ' + (chunk.source_section || 'eligibility') + '</span>' +
    '<span class="rag-source__text">"' + escapeHtml(snippet) + (chunk.chunk.length > 240 ? '…' : '') + '"</span>';
  cont.appendChild(el);
}

function renderValidationReq(step, index) {
  const cont = document.getElementById('validation-reqs');
  const row  = document.createElement('div');
  row.className = 'req-row';
  row.style.animationDelay = (index * 45) + 'ms';

  const icons  = { pass: '✅', fail: '❌', needs_review: '⚠️' };
  const icon   = icons[step.result] || '•';
  const srcLbl = step.source === 'tool' ? '⚙️ tool' : '🧠 reasoning';

  let html = `<div class="req-row__top">
    <span class="req-row__indicator" aria-label="${step.result}">${icon}</span>
    <span class="req-row__text">${escapeHtml(step.requirement)}</span>
    <span class="req-row__source">${srcLbl}</span>
  </div>
  <div class="req-row__reason">${escapeHtml(step.reason || '')}</div>`;

  if (step.tool_call_detail) {
    html += `<div class="req-row__tool">${escapeHtml(step.tool_call_detail)}</div>`;
  }
  if (step.retrieved_text_snippet) {
    html += `<div class="req-row__snippet">"${escapeHtml(step.retrieved_text_snippet.substring(0, 120))}"</div>`;
  }

  row.innerHTML = html;
  cont.appendChild(row);
}

function renderVerdict(result, eligibilityStep) {
  const cont    = document.getElementById('verdict-container');
  const verdict = result.final_result || eligibilityStep?.final_result || 'needs_review';
  const emoji   = result.verdict_emoji || (verdict === 'eligible' ? '✅' : verdict === 'partially_eligible' ? '⚠️' : '❌');

  const titles = {
    eligible:           '🎉 You are Eligible!',
    partially_eligible: '📋 Possibly Eligible',
    not_eligible:       '❌ Not Currently Eligible',
    needs_review:       '⚠️ Needs Review',
  };

  const actionHTML = (result.action_items || []).slice(0, 3)
    .map(a => `<div class="action-item">${escapeHtml(a)}</div>`).join('');

  const citationsHTML = (result.cited_text || []).slice(0, 2).map(c =>
    `<div class="rag-source" style="margin-top:8px; text-align:left;">
       <span class="rag-source__label">📖 Citation</span>
       <span class="rag-source__text">"${escapeHtml((c.source || '').substring(0, 160))}"</span>
     </div>`
  ).join('');

  let applyCTA = '';
  if ((verdict === 'eligible' || verdict === 'partially_eligible') && currentScheme?.official_link) {
    applyCTA = `<a href="${currentScheme.official_link}" target="_blank" rel="noopener"
          class="btn btn--primary" style="margin-top:16px;display:inline-flex;gap:6px;width:100%;justify-content:center;font-weight:800;font-size:0.95rem;">
         🚀 Apply Directly on Official Portal →
       </a>`;
  } else if (verdict === 'not_eligible') {
    applyCTA = `<div style="margin-top:14px;padding:12px;background:#FEF2F2;border:1px solid #FCA5A5;border-radius:10px;font-size:0.8rem;color:#991B1B;">
      ❌ You do not meet the scheme criteria based on current uploaded documents. Update your profile in <a href="profile.html" style="color:#7F1D1D;font-weight:700;text-decoration:underline;">My Profile</a> if needed.
    </div>`;
  } else {
    applyCTA = `<div style="margin-top:14px;padding:12px;background:#FEF3C7;border:1px solid #FDE68A;border-radius:10px;font-size:0.8rem;color:#92400E;">
      ⚠️ Additional document proof required. <a href="profile.html" style="color:#B45309;font-weight:800;text-decoration:underline;">Upload Income / Caste Certificate in My Profile →</a> to complete verification and unlock application link.
    </div>`;
  }

  cont.innerHTML = `
    <div class="verdict-box verdict-box--${verdict}">
      <span class="verdict-box__emoji" aria-hidden="true">${emoji}</span>
      <h3 class="verdict-box__title">${titles[verdict] || 'Result'}</h3>
      <p class="verdict-box__explanation">${escapeHtml(result.explanation || '')}</p>
      ${result.what_would_change_outcome
        ? `<div class="verdict-box__change"><strong>💡 What would help:</strong> ${escapeHtml(result.what_would_change_outcome)}</div>`
        : ''}
      ${actionHTML ? `<div class="action-items">${actionHTML}</div>` : ''}
      ${citationsHTML}
      ${applyCTA}
    </div>`;
}

// ── Utilities ───────────────────────────────────────────────────────────────

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

document.addEventListener('DOMContentLoaded', () => initDetailPage());
