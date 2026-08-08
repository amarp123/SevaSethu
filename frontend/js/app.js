/**
 * SetuAI v2 — app.js
 * Core app state, API client, language switching, toast notifications.
 */

const app = {
  // Auto-detect backend origin: same-origin in production, localhost:8000 when opened via file://
  API_BASE: window.location.protocol === 'file:' ? 'http://localhost:8000' : '',

  state: {
    userId: null,
    language: 'en',
  },

  init() {
    const saved = localStorage.getItem('setuai_user_id');
    if (saved) this.state.userId = parseInt(saved, 10);

    const savedLang = localStorage.getItem('setuai_lang') || 'en';
    this.setLanguage(savedLang, false);

    const toggle = document.getElementById('lang-toggle');
    if (toggle) {
      toggle.addEventListener('click', () => {
        this.setLanguage(this.state.language === 'en' ? 'kn' : 'en');
      });
    }

    // Show profile nav link when logged in
    this._updateNavForLoginState();
  },

  _updateNavForLoginState() {
    const loggedIn = !!localStorage.getItem('setuai_user_id');
    const profileLink = document.getElementById('nav-profile-link');
    const ctaOnboard  = document.getElementById('nav-cta-onboard');
    const ctaProfile  = document.getElementById('nav-cta-profile');
    if (profileLink) profileLink.style.display = loggedIn ? '' : 'none';
    if (ctaProfile)  ctaProfile.style.display  = loggedIn ? '' : 'none';
    if (ctaOnboard)  ctaOnboard.style.display  = loggedIn ? 'none' : '';
  },

  // ── API Client ───────────────────────────────────────────────────────
  async api(path, method = 'GET', body = null) {
    const opts = { method, headers: { 'Content-Type': 'application/json' } };
    if (body && method !== 'GET') opts.body = JSON.stringify(body);
    const res = await fetch(this.API_BASE + path, opts);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || 'API error ' + res.status);
    }
    return res.json();
  },

  // ── Language ─────────────────────────────────────────────────────────
  setLanguage(lang, showToastMsg = true) {
    this.state.language = lang;
    localStorage.setItem('setuai_lang', lang);
    document.documentElement.setAttribute('lang', lang);

    const toggle = document.getElementById('lang-toggle');
    if (toggle) toggle.textContent = lang === 'en' ? 'ಕ / EN' : 'EN / ಕ';

    if (lang !== 'en') this._applyTranslations(lang);
    else this._resetTranslations();

    if (showToastMsg) showToast(lang === 'kn' ? 'ಕನ್ನಡಕ್ಕೆ ಬದಲಾಯಿಸಲಾಗಿದೆ' : 'Switched to English', 'info', 2000);
  },

  _applyTranslations(lang) {
    document.querySelectorAll('[data-i18n]').forEach(el => {
      const key = el.getAttribute('data-i18n');
      const t = (translations[lang] || {})[key];
      if (t) el.textContent = t;
    });
  },

  _resetTranslations() {
    // English is baked into HTML; just clear any applied translations
    // by reloading the page is simplest for hackathon scope
  },
};

// ── Translations ──────────────────────────────────────────────────────
const translations = {
  kn: {
    'hero.eyebrow':     '4,693 ನಿಜವಾದ ಸರ್ಕಾರಿ ಯೋಜನೆಗಳು · myScheme.gov.in ನಿಂದ',
    'hero.title.1':     'ಹುಡುಕಿ ಮತ್ತು ಪಡೆದುಕೊಳ್ಳಿ ಪ್ರತಿ',
    'hero.title.2':     'ಸರ್ಕಾರಿ ಕಲ್ಯಾಣ ಯೋಜನೆ',
    'hero.subtitle':    'ನಿಮ್ಮ ಆಧಾರ್ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ. ನಮ್ಮ 3 AI ಏಜೆಂಟ್‌ಗಳು ನಿಮ್ಮ ಅರ್ಹತೆ ಪರಿಶೀಲಿಸಿ ಸ್ಪಷ್ಟ ಉತ್ತರ ನೀಡುತ್ತಾರೆ.',
    'stats.schemes':    'ನಿಜವಾದ ಯೋಜನೆಗಳು',
    'stats.agents':     'AI ಏಜೆಂಟ್‌ಗಳು',
    'stats.rag':        'RAG ಆಧಾರಿತ',
    'stats.speed':      'ತ್ವರಿತ ಪರಿಶೀಲನೆ',
    'how.title':        'SetuAI ಹೇಗೆ ಕಾರ್ಯನಿರ್ವಹಿಸುತ್ತದೆ',
    'how.subtitle':     'ಮೂರು ವಿಶೇಷ AI ಏಜೆಂಟ್‌ಗಳು ಅನುಕ್ರಮವಾಗಿ ನಿಮ್ಮ ಅರ್ಹತೆ ಪರಿಶೀಲಿಸುತ್ತಾರೆ.',
    'cta.title':        'ನಿಮ್ಮ ಹಕ್ಕುಗಳನ್ನು ಕಂಡುಹಿಡಿಯಲು ಸಿದ್ಧರಾಗಿದ್ದೀರಾ?',
    'cta.btn':          'ಉಚಿತ ಪರಿಶೀಲನೆ ಪ್ರಾರಂಭಿಸಿ',
    'ob.title':         'ನಿಮ್ಮ ಯೋಜನೆ ಅರ್ಹತೆ ಪರಿಶೀಲಿಸಿ',
    'ob.subtitle':      '4 ಸುಲಭ ಹಂತಗಳಲ್ಲಿ ನಿಮ್ಮ ಪ್ರೊಫೈಲ್ ಪೂರ್ಣಗೊಳಿಸಿ',
    'ob.step1.title':   'ನಿಮ್ಮ ವಿವರಗಳು',
    'ob.step1.sub':     'ನಿಮ್ಮ ಹೆಸರು ಮತ್ತು ಫೋನ್ ನಂಬರ್ ನಮೂದಿಸಿ',
    'ob.step2.title':   'OTP ಪರಿಶೀಲಿಸಿ',
    'ob.step3.title':   'ದಾಖಲೆ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ',
    'ob.step3.sub':     'ಆಧಾರ್, PAN, ಆದಾಯ ಅಥವಾ ಜಾತಿ ಪ್ರಮಾಣಪತ್ರ',
    'ob.step4.title':   'ಪ್ರೊಫೈಲ್ ಪರಿಶೀಲಿಸಿ',
    'ob.step4.sub':     'ತಪ್ಪುಗಳನ್ನು ಸರಿಪಡಿಸಿ — ಇವು ಅರ್ಹತೆ ಪರಿಶೀಲನೆಗೆ ಬಳಸಲಾಗುತ್ತದೆ',
    'ob.voice.tap':     'ಧ್ವನಿ ಮೂಲಕ ಉತ್ತರಿಸಲು ಟ್ಯಾಪ್ ಮಾಡಿ',
    'ob.name':          'ಪೂರ್ಣ ಹೆಸರು',
    'ob.phone':         'ಮೊಬೈಲ್ ಸಂಖ್ಯೆ',
    'ob.lang':          'ಆದ್ಯತೆಯ ಭಾಷೆ',
    'ob.upload.title':  'ದಾಖಲೆ ಇಲ್ಲಿ ಎಳೆಯಿರಿ ಅಥವಾ ಕ್ಲಿಕ್ ಮಾಡಿ',
    'ob.upload.formats':'JPG, PNG, PDF · ಗರಿಷ್ಠ 10 MB',
    'verify.cta.title': 'ನಿಮ್ಮ ಅರ್ಹತೆ ಪರಿಶೀಲಿಸಿ',
    'verify.cta.desc':  'ನಮ್ಮ 3 AI ಏಜೆಂಟ್‌ಗಳು ನಿಮ್ಮ ದಾಖಲೆಗಳನ್ನು ವಿಶ್ಲೇಷಿಸಿ ವಿಸ್ತೃತ ತೀರ್ಪು ನೀಡುತ್ತಾರೆ.',
  }
};

// ── Toast ─────────────────────────────────────────────────────────────
function showToast(message, type = 'info', duration = 3500) {
  const container = document.getElementById('toast-container');
  if (!container) return;
  const toast = document.createElement('div');
  toast.className = 'toast toast--' + type;
  const icons = { success: '✅', error: '❌', info: 'ℹ️' };
  toast.innerHTML = '<span aria-hidden="true">' + (icons[type] || '') + '</span> ' + message;
  toast.setAttribute('role', 'status');
  container.appendChild(toast);
  setTimeout(() => {
    toast.style.transition = 'opacity 0.3s, transform 0.3s';
    toast.style.opacity = '0';
    toast.style.transform = 'translateX(24px)';
    setTimeout(() => toast.remove(), 320);
  }, duration);
}

document.addEventListener('DOMContentLoaded', () => app.init());
