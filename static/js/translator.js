/**
 * LenLang AI Translation Studio - Frontend Logic
 */

document.addEventListener('DOMContentLoaded', () => {
  // DOM Elements
  const sourceText = document.getElementById('source-text');
  const charCount = document.getElementById('char-count');
  const sourceLang = document.getElementById('source-lang');
  const targetLang = document.getElementById('target-lang');
  const btnSwap = document.getElementById('btn-swap');
  const btnTranslate = document.getElementById('btn-translate');
  const toneStyle = document.getElementById('tone-style');
  const modelSelect = document.getElementById('model-select');
  const apiKeyInput = document.getElementById('api-key-input');
  const btnTestConnection = document.getElementById('btn-test-connection');
  const connectionFeedback = document.getElementById('connection-feedback');
  const statusPill = document.getElementById('status-pill');
  const configBanner = document.getElementById('config-banner');
  const toggleConfigBtn = document.getElementById('toggle-config');

  // Result Elements
  const emptyResult = document.getElementById('empty-result');
  const skeletonLoader = document.getElementById('skeleton-loader');
  const resultDisplay = document.getElementById('result-display');
  const translatedText = document.getElementById('translated-text');
  const pronunciationAudio = document.getElementById('pronunciation-audio');
  const phoneticText = document.getElementById('phonetic-text');
  const toneGuideBadge = document.getElementById('tone-guide-badge');
  const posTag = document.getElementById('pos-tag');
  const literalMeaning = document.getElementById('literal-meaning');
  const btnCopy = document.getElementById('btn-copy');
  const btnSpeak = document.getElementById('btn-speak');
  const btnSaveLexicon = document.getElementById('btn-save-lexicon');

  // Tabs & Details
  const tabBtns = document.querySelectorAll('.tab-btn');
  const tabContents = document.querySelectorAll('.tab-content');
  const vocabTableBody = document.getElementById('vocab-table-body');
  const examplesContainer = document.getElementById('examples-container');
  const grammarNotes = document.getElementById('grammar-notes');
  const culturalNotes = document.getElementById('cultural-notes');
  const rawJsonViewer = document.getElementById('raw-json-viewer');

  // History & Presets
  const presetChips = document.querySelectorAll('.preset-chip');
  const historyList = document.getElementById('history-list');
  const btnClearHistory = document.getElementById('btn-clear-history');
  const toastContainer = document.getElementById('toast-container');

  // State
  let currentTranslationData = null;
  let pronunciationUrl = null;
  // Versioned so results stored before the UTF-8 stream decoding fix are not
  // presented as new translations.
  const HISTORY_STORAGE_KEY = 'lenlang_translation_history_v2';

  // Initialize Theme
  initTheme();

  // Initialize History
  loadHistory();

  // Character Counter
  sourceText.addEventListener('input', () => {
    charCount.textContent = sourceText.value.length;
  });

  // Toggle API Configuration Banner
  if (toggleConfigBtn) {
    toggleConfigBtn.addEventListener('click', () => {
      configBanner.classList.toggle('collapsed');
    });
  }

  if (statusPill) {
    statusPill.addEventListener('click', () => {
      configBanner.classList.remove('collapsed');
      apiKeyInput.focus();
    });
  }

  // Swap Languages
  btnSwap.addEventListener('click', () => {
    const srcVal = sourceLang.value;
    const tgtVal = targetLang.value;

    if (srcVal === 'auto') {
      showToast('Cannot swap when source is set to Auto-Detect', 'info');
      return;
    }

    sourceLang.value = tgtVal;
    targetLang.value = srcVal;

    // Swap text if translation exists
    if (currentTranslationData && translatedText.textContent) {
      const prevSource = sourceText.value;
      sourceText.value = currentTranslationData.target_text;
      charCount.textContent = sourceText.value.length;
    }
  });

  // Preset Chips
  presetChips.forEach(chip => {
    chip.addEventListener('click', () => {
      const text = chip.dataset.text || chip.textContent.trim();
      const target = chip.dataset.target || 'yor';
      const source = chip.dataset.source || 'en';

      sourceText.value = text;
      charCount.textContent = text.length;

      if (target) targetLang.value = target;
      if (source && sourceLang.querySelector(`option[value="${source}"]`)) {
        sourceLang.value = source;
      }

      // Auto trigger translation
      triggerTranslation();
    });
  });

  // Hotkey: Ctrl+Enter or Cmd+Enter to Translate
  sourceText.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      triggerTranslation();
    }
  });

  // Translate Button
  btnTranslate.addEventListener('click', triggerTranslation);

  // Test Connection Button
  btnTestConnection.addEventListener('click', async () => {
    const key = apiKeyInput.value.trim();
    const model = modelSelect.value;

    btnTestConnection.disabled = true;
    btnTestConnection.innerHTML = '<span class="spinner"></span> Testing...';
    connectionFeedback.textContent = 'Contacting Gemini API...';
    connectionFeedback.className = 'config-help-text';

    try {
      const response = await fetch('/api/v1/translation/test-connection/', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Gemini-API-Key': key,
        },
        body: JSON.stringify({
          api_key: key,
          model: model,
        }),
      });

      const data = await response.json();

      if (response.ok && data.success) {
        connectionFeedback.textContent = `✅ Connected! Latency: ${data.latency_ms}ms (${data.model})`;
        connectionFeedback.style.color = 'var(--success)';
        updateStatusBadge(true, key ? `${key.slice(0, 6)}...` : 'Configured');
        showToast('Gemini API connection verified!', 'success');
      } else {
        connectionFeedback.textContent = `❌ ${data.message || 'Connection failed'}`;
        connectionFeedback.style.color = 'var(--danger)';
        showToast(data.message || 'Connection test failed', 'error');
      }
    } catch (err) {
      connectionFeedback.textContent = `❌ Error: ${err.message}`;
      connectionFeedback.style.color = 'var(--danger)';
      showToast('Network error while testing connection', 'error');
    } finally {
      btnTestConnection.disabled = false;
      btnTestConnection.innerHTML = 'Test Connection';
    }
  });

  // Translation Function
  async function triggerTranslation() {
    const text = sourceText.value.trim();
    if (!text) {
      showToast('Please enter text to translate', 'info');
      sourceText.focus();
      return;
    }

    const payload = {
      text: text,
      source_language: sourceLang.value,
      target_language: targetLang.value,
      tone_style: toneStyle.value,
      model: modelSelect.value,
      api_key: apiKeyInput.value.trim(),
    };

    // UI Loading state
    setLoadingState(true);

    try {
      const response = await fetch('/api/v1/translation/translate/', {
        method: 'POST',
        cache: 'no-store',
        headers: {
          'Content-Type': 'application/json',
          'X-Gemini-API-Key': apiKeyInput.value.trim(),
        },
        body: JSON.stringify(payload),
      });

      const data = await response.json();

      if (response.ok) {
        currentTranslationData = data;
        displayTranslation(data);
        saveToHistory(data);
        showToast('Translation completed with tone marks!', 'success');
      } else {
        if (data.code === 'API_KEY_MISSING') {
          configBanner.classList.remove('collapsed');
          apiKeyInput.focus();
          showToast('Please configure your Gemini API key below or in .env', 'error');
        } else {
          showToast(data.message || 'Translation failed', 'error');
        }
      }
    } catch (err) {
      showToast(`Error: ${err.message}`, 'error');
    } finally {
      setLoadingState(false);
    }
  }

  // Display Translation in UI
  function displayTranslation(data) {
    emptyResult.style.display = 'none';
    skeletonLoader.style.display = 'none';
    resultDisplay.style.display = 'flex';

    translatedText.textContent = data.target_text || '—';
    if (pronunciationAudio) {
      pronunciationAudio.pause();
      pronunciationAudio.removeAttribute('src');
      pronunciationAudio.hidden = true;
      if (pronunciationUrl) URL.revokeObjectURL(pronunciationUrl);
      pronunciationUrl = null;
    }

    // Phonetics & IPA
    const phonetic = data.phonetic || data.ipa;
    if (phonetic) {
      phoneticText.textContent = phonetic;
      phoneticText.parentElement.style.display = 'inline-flex';
    } else {
      phoneticText.parentElement.style.display = 'none';
    }

    // Tone Guide
    if (data.tone_guide) {
      toneGuideBadge.textContent = `Tone: ${data.tone_guide}`;
      toneGuideBadge.style.display = 'inline-block';
    } else {
      toneGuideBadge.style.display = 'none';
    }

    // Part of speech
    if (data.part_of_speech) {
      posTag.textContent = data.part_of_speech;
      posTag.style.display = 'inline-block';
    } else {
      posTag.style.display = 'none';
    }

    // Literal meaning
    if (data.literal_meaning) {
      literalMeaning.textContent = `Literal: "${data.literal_meaning}"`;
      literalMeaning.style.display = 'block';
    } else {
      literalMeaning.style.display = 'none';
    }

    // Render Vocabulary Breakdown Table
    vocabTableBody.innerHTML = '';
    const breakdown = data.vocabulary_breakdown || [];
    if (breakdown.length > 0) {
      breakdown.forEach(item => {
        const row = document.createElement('tr');
        row.innerHTML = `
          <td class="vocab-token">${escapeHtml(item.target_token || '—')}</td>
          <td>${escapeHtml(item.source_token || '—')}</td>
          <td><span class="pos-tag">${escapeHtml(item.pos || 'word')}</span></td>
          <td>${escapeHtml(item.meaning || '—')}</td>
        `;
        vocabTableBody.appendChild(row);
      });
    } else {
      vocabTableBody.innerHTML = '<tr><td colspan="4" style="text-align: center; color: var(--text-muted); padding: 1rem;">No individual vocabulary breakdown available</td></tr>';
    }

    // Render Examples
    examplesContainer.innerHTML = '';
    const examples = data.example_sentences || [];
    if (examples.length > 0) {
      examples.forEach(ex => {
        const card = document.createElement('div');
        card.className = 'example-card';
        card.innerHTML = `
          <div class="example-target">${escapeHtml(ex.target || '')}</div>
          <div class="example-source">${escapeHtml(ex.source || '')}</div>
        `;
        examplesContainer.appendChild(card);
      });
    } else {
      examplesContainer.innerHTML = '<p style="color: var(--text-muted); font-size: 0.85rem;">No example sentences provided for this entry.</p>';
    }

    // Grammar & Cultural Notes
    grammarNotes.textContent = data.grammatical_notes || 'Standard grammatical structure applies.';
    culturalNotes.textContent = data.cultural_notes || 'No specific cultural nuances noted.';

    // Raw JSON Viewer
    rawJsonViewer.textContent = JSON.stringify(data, null, 2);
  }

  // Save to Len_lang Lexicon Database
  btnSaveLexicon.addEventListener('click', async () => {
    if (!currentTranslationData) return;

    btnSaveLexicon.disabled = true;
    btnSaveLexicon.innerHTML = '<span class="spinner"></span> Saving...';

    const payload = {
      source_text: currentTranslationData.source_text,
      target_text: currentTranslationData.target_text,
      source_language_code: currentTranslationData.source_language_code || sourceLang.value || 'eng',
      target_language_code: currentTranslationData.target_language_code || targetLang.value || 'yor',
      pos: currentTranslationData.part_of_speech || '',
      ipa: currentTranslationData.ipa || '',
      note: currentTranslationData.cultural_notes || currentTranslationData.literal_meaning || '',
      status: 'draft',
    };

    try {
      const response = await fetch('/api/v1/translation/save-to-lexicon/', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(payload),
      });

      const res = await response.json();
      if (response.ok) {
        showToast(`Saved to Lexicon as Draft Lexeme!`, 'success');
        btnSaveLexicon.innerHTML = '✓ Saved to Lexicon';
        btnSaveLexicon.classList.add('btn-success');
      } else {
        showToast(res.message || 'Failed to save to Lexicon', 'error');
        btnSaveLexicon.innerHTML = 'Save to Lexicon';
      }
    } catch (e) {
      showToast(`Error saving: ${e.message}`, 'error');
      btnSaveLexicon.innerHTML = 'Save to Lexicon';
    } finally {
      setTimeout(() => {
        btnSaveLexicon.disabled = false;
        btnSaveLexicon.innerHTML = 'Save to Lexicon';
        btnSaveLexicon.classList.remove('btn-success');
      }, 3000);
    }
  });

  // Copy Translation
  btnCopy.addEventListener('click', () => {
    if (!translatedText.textContent) return;
    navigator.clipboard.writeText(translatedText.textContent).then(() => {
      showToast('Copied translation to clipboard!', 'success');
    }).catch(() => {
      showToast('Could not copy to clipboard', 'error');
    });
  });

  // Speech (TTS)
  btnSpeak.addEventListener('click', async () => {
    if (!translatedText.textContent) return;
    const text = translatedText.textContent;
    const code = targetLang.value;

    // Yoruba, Igbo and Hausa use the server-side YarnGPT integration so their
    // spelling is not handed to an unrelated browser voice.
    if (['yor', 'ibo', 'hau'].includes(code)) {
      btnSpeak.disabled = true;
      btnSpeak.textContent = 'Preparing audio…';
      const warmupNotice = setTimeout(() => {
        btnSpeak.textContent = '⏳ Starting voice…';
      }, 8000);
      try {
        const response = await fetch('/api/v1/translation/speech/', {
          method: 'POST',
          cache: 'no-store',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text, language: code }),
        });
        if (!response.ok) {
          const error = await response.json().catch(() => ({}));
          throw new Error(error.message || 'Could not generate pronunciation audio.');
        }
        if (!pronunciationAudio) throw new Error('Audio player is unavailable. Refresh the page and try again.');
        if (pronunciationUrl) URL.revokeObjectURL(pronunciationUrl);
        pronunciationUrl = URL.createObjectURL(await response.blob());
        pronunciationAudio.src = pronunciationUrl;
        pronunciationAudio.hidden = false;
        pronunciationAudio.load();
        // Deliberately do not autoplay: show the native media controls so the
        // listener can start, pause, seek, and replay the pronunciation.
        showToast('Pronunciation is ready. Press play in the audio player.', 'success');
      } catch (error) {
        showToast(error.message || 'Could not play pronunciation audio.', 'error');
      } finally {
        clearTimeout(warmupNotice);
        btnSpeak.disabled = false;
        btnSpeak.textContent = '🔊';
      }
      return;
    }

    if ('speechSynthesis' in window) {
      const utterance = new SpeechSynthesisUtterance(text);
      // Map code to BCP-47 if available
      const langMap = {
        'yor': 'yo-NG',
        'ibo': 'ig-NG',
        'hau': 'ha-NG',
        'swa': 'sw-KE',
        'eng': 'en-US',
        'fra': 'fr-FR',
        'spa': 'es-ES',
        'deu': 'de-DE',
        'ara': 'ar-SA',
      };
      if (langMap[code]) {
        utterance.lang = langMap[code];
      }
      window.speechSynthesis.speak(utterance);
    } else {
      showToast('Speech synthesis not supported on this browser', 'info');
    }
  });

  // Tabs Switcher
  tabBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      const targetTab = btn.dataset.tab;
      tabBtns.forEach(b => b.classList.remove('active'));
      tabContents.forEach(c => c.classList.remove('active'));

      btn.classList.add('active');
      const activeContent = document.getElementById(targetTab);
      if (activeContent) activeContent.classList.add('active');
    });
  });

  // Loading State Helper
  function setLoadingState(isLoading) {
    btnTranslate.disabled = isLoading;
    if (isLoading) {
      btnTranslate.innerHTML = '<span class="spinner"></span> Translating...';
      emptyResult.style.display = 'none';
      resultDisplay.style.display = 'none';
      skeletonLoader.style.display = 'flex';
    } else {
      btnTranslate.innerHTML = 'Translate <span class="hotkey-badge">Ctrl+↵</span>';
      skeletonLoader.style.display = 'none';
    }
  }

  // Status Badge Updater
  function updateStatusBadge(isConfigured, keyPreview) {
    if (isConfigured) {
      statusPill.className = 'status-pill configured';
      statusPill.innerHTML = `<span class="status-dot"></span> Gemini Ready (${keyPreview || 'Active'})`;
    } else {
      statusPill.className = 'status-pill unconfigured';
      statusPill.innerHTML = `<span class="status-dot"></span> Setup API Key`;
    }
  }

  // History Functions
  function loadHistory() {
    try {
      const raw = localStorage.getItem(HISTORY_STORAGE_KEY);
      const items = raw ? JSON.parse(raw) : [];
      renderHistory(items);
    } catch {
      renderHistory([]);
    }
  }

  function saveToHistory(item) {
    try {
      const raw = localStorage.getItem(HISTORY_STORAGE_KEY);
      let items = raw ? JSON.parse(raw) : [];
      // Deduplicate by source_text
      items = items.filter(h => h.source_text !== item.source_text);
      items.unshift(item);
      if (items.length > 12) items = items.slice(0, 12);
      localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(items));
      renderHistory(items);
    } catch (e) {
      console.error('History save error', e);
    }
  }

  function renderHistory(items) {
    historyList.innerHTML = '';
    if (!items || items.length === 0) {
      historyList.innerHTML = '<p style="color: var(--text-muted); font-size: 0.85rem; grid-column: 1/-1;">No recent translations yet. Try translating a phrase above!</p>';
      return;
    }

    items.forEach(h => {
      const card = document.createElement('div');
      card.className = 'history-card';
      card.innerHTML = `
        <div class="history-langs">
          <span>${escapeHtml(h.source_language || 'Source')} → ${escapeHtml(h.target_language || 'Target')}</span>
          <span>${h.metadata?.model_used ? escapeHtml(h.metadata.model_used) : ''}</span>
        </div>
        <div class="history-source">${escapeHtml(h.source_text || '')}</div>
        <div class="history-target">${escapeHtml(h.target_text || '')}</div>
      `;
      card.addEventListener('click', () => {
        sourceText.value = h.source_text;
        charCount.textContent = h.source_text.length;
        if (h.target_language_code) targetLang.value = h.target_language_code;
        currentTranslationData = h;
        displayTranslation(h);
        window.scrollTo({ top: 0, behavior: 'smooth' });
      });
      historyList.appendChild(card);
    });
  }

  if (btnClearHistory) {
    btnClearHistory.addEventListener('click', () => {
      localStorage.removeItem(HISTORY_STORAGE_KEY);
      renderHistory([]);
      showToast('Translation history cleared', 'info');
    });
  }

  // Toast Notification
  function showToast(message, type = 'info') {
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    const icon = type === 'success' ? '✓' : type === 'error' ? '⚠️' : 'ℹ️';
    toast.innerHTML = `<span>${icon}</span> <span>${escapeHtml(message)}</span>`;
    toastContainer.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(8px)';
      toast.style.transition = 'all 0.3s ease';
      setTimeout(() => toast.remove(), 300);
    }, 4000);
  }

  // Theme Management
  function initTheme() {
    const themeBtn = document.getElementById('theme-toggle');
    const savedTheme = localStorage.getItem('lenlang_theme') || 'dark';
    document.documentElement.setAttribute('data-theme', savedTheme);

    if (themeBtn) {
      themeBtn.addEventListener('click', () => {
        const current = document.documentElement.getAttribute('data-theme');
        const next = current === 'dark' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', next);
        localStorage.setItem('lenlang_theme', next);
        themeBtn.textContent = next === 'dark' ? '🌙' : '☀️';
      });
      themeBtn.textContent = savedTheme === 'dark' ? '🌙' : '☀️';
    }
  }

  function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
});
