/**
 * SetuAI v2 — voice.js
 * Web Speech API: STT (speech-to-text) for onboarding + TTS (text-to-speech) for profile readback.
 * Works in Chrome/Edge. Falls back gracefully in Firefox/Safari.
 */

const voiceModule = {
  recognition: null,
  synthesis:   window.speechSynthesis || null,
  isListening: false,
  currentStep: null,

  init() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      console.info('[Voice] Web Speech API not available in this browser. Use Chrome or Edge.');
      // Disable voice buttons gracefully
      document.querySelectorAll('.voice-btn').forEach(btn => {
        btn.title   = 'Voice input not supported in this browser. Please use Chrome.';
        btn.style.opacity = '0.4';
        btn.onclick = () => showToast('Voice input requires Chrome or Edge browser', 'info');
      });
      return;
    }

    this.recognition = new SpeechRecognition();
    this.recognition.continuous      = false;
    this.recognition.interimResults  = true;
    this.recognition.maxAlternatives = 1;

    this.recognition.onstart = () => {
      this.isListening = true;
      this._updateUI(this.currentStep, 'listening');
    };

    this.recognition.onresult = event => {
      const transcript = Array.from(event.results)
        .map(r => r[0].transcript).join('');
      const el = document.getElementById('voice-transcript-' + this.currentStep);
      if (el) el.textContent = '"' + transcript + '"';
      if (event.results[event.results.length - 1].isFinal) {
        this._handleTranscript(transcript, this.currentStep);
      }
    };

    this.recognition.onerror = event => {
      console.warn('[Voice] Error:', event.error);
      if (event.error === 'not-allowed') {
        showToast('Microphone access denied. Please allow it in browser settings.', 'error');
      } else if (event.error === 'no-speech') {
        showToast('No speech detected — try again', 'info');
      }
      this._stopListening();
    };

    this.recognition.onend = () => {
      this.isListening = false;
      this._updateUI(this.currentStep, 'idle');
    };
  },

  startListening(step) {
    if (!this.recognition) {
      showToast('Voice input requires Chrome or Edge browser', 'info');
      return;
    }
    if (this.isListening) { this._stopListening(); return; }

    this.currentStep = step;
    this.recognition.lang = app.state.language === 'kn' ? 'kn-IN' : 'en-IN';

    const prompts = {
      en: {
        1: 'Please say your full name and 10-digit mobile number.',
      },
      kn: {
        1: 'ದಯವಿಟ್ಟು ನಿಮ್ಮ ಹೆಸರು ಮತ್ತು ಮೊಬೈಲ್ ನಂಬರ್ ಹೇಳಿ.',
      }
    };

    const langPrompts = prompts[app.state.language] || prompts.en;
    const prompt      = langPrompts[step];

    if (prompt) {
      this.speak(prompt, () => {
        try { this.recognition.start(); }
        catch (e) { console.warn('[Voice] Cannot start:', e); }
      });
    } else {
      try { this.recognition.start(); }
      catch (e) { console.warn('[Voice] Cannot start:', e); }
    }
  },

  _stopListening() {
    try { if (this.recognition) this.recognition.stop(); } catch (_) {}
    this.isListening = false;
    this._updateUI(this.currentStep, 'idle');
  },

  _handleTranscript(transcript, step) {
    const t = transcript.toLowerCase().trim();
    if (step !== 1) return;

    // Extract phone number (10 consecutive digits)
    const phoneMatch = t.match(/(\d[\s\-]*){10}/);
    if (phoneMatch) {
      const phone = phoneMatch[0].replace(/[\s\-]/g, '');
      const el    = document.getElementById('input-phone');
      if (el) el.value = phone.startsWith('+91') ? phone : '+91' + phone;
    }

    // Extract name (text before a number, or after "my name is")
    const namePatterns = [
      /(?:my name is|i am|i'm|name is)\s+([a-z\s]{2,40})(?:\s+and|\s+my|\s+\d|$)/i,
      /^([a-z][a-z\s]{2,30})\s+(?:and|\d)/i,
      /^([a-z][a-z\s]{2,30})\s*$/i,
    ];
    for (const pat of namePatterns) {
      const m = transcript.match(pat);
      if (m && m[1]) {
        const nameEl = document.getElementById('input-name');
        if (nameEl) {
          nameEl.value = m[1].trim().replace(/\b\w/g, c => c.toUpperCase());
          break;
        }
      }
    }
  },

  speak(text, callback) {
    if (!this.synthesis) { if (callback) callback(); return; }
    this.synthesis.cancel();
    const utt   = new SpeechSynthesisUtterance(text);
    utt.lang    = app.state.language === 'kn' ? 'kn-IN' : 'en-IN';
    utt.rate    = 0.88;
    utt.pitch   = 1;
    utt.volume  = 1;
    utt.onend   = () => { if (callback) callback(); };
    utt.onerror = () => { if (callback) callback(); };
    this.synthesis.speak(utt);
  },

  readBackProfile() {
    const inputs = document.querySelectorAll('.field-review-item__input');
    if (!inputs.length) { showToast('No profile fields to read', 'info'); return; }

    const LABELS = {
      full_name: 'Name', date_of_birth: 'Date of birth', age: 'Age',
      gender: 'Gender', annual_income: 'Annual income', caste_category: 'Caste category',
      state: 'State of residence', occupation: 'Occupation', farmer_type: 'Farmer type',
    };

    const parts = [];
    inputs.forEach(inp => {
      const key = inp.dataset.field;
      const val = inp.value;
      if (val && val !== 'null' && val !== 'None' && val !== '') {
        parts.push((LABELS[key] || key.replace(/_/g, ' ')) + ': ' + val);
      }
    });

    if (!parts.length) { showToast('No profile data to read aloud', 'info'); return; }

    const text = app.state.language === 'kn'
      ? 'ನಿಮ್ಮ ಮಾಹಿತಿ: ' + parts.join('. ') + '.'
      : 'Your extracted profile: ' + parts.join('. ') + '.';

    this.speak(text);
    showToast('Reading your profile aloud…', 'info', 2000);
  },

  _updateUI(step, state) {
    if (!step) return;
    const btn    = document.getElementById('voice-btn-' + step);
    const status = document.getElementById('voice-status-' + step);
    if (!btn || !status) return;

    btn.className = 'voice-btn voice-btn--' + state;

    const texts = {
      en: { idle: 'Tap microphone to speak', listening: '🎤 Listening… tap to stop', speaking: 'Speaking…' },
      kn: { idle: 'ಮೈಕ್ ಟ್ಯಾಪ್ ಮಾಡಿ', listening: '🎤 ಕೇಳುತ್ತಿದ್ದೇನೆ…', speaking: 'ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ…' },
    };
    const lang = app.state.language === 'kn' ? 'kn' : 'en';
    status.textContent = (texts[lang] || texts.en)[state] || '';
  },
};

document.addEventListener('DOMContentLoaded', () => voiceModule.init());
