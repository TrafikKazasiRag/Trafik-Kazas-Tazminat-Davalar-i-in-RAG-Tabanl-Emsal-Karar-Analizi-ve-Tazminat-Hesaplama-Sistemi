// Trafik Kazası Tazminat Hesaplama — Ana Uygulama (Sade HTML/CSS/JS + Bootstrap 5)

import { initTheme } from './theme.js';
import { applyEvent, initialProgress, streamAnalysis } from './progressModel.js';
import { createProgressController } from './progressView.js';
import { renderReport } from './reportView.js';

const API_BASE_URL = window.API_BASE_URL || '';
const DEV_MODE = new URLSearchParams(window.location.search).get('dev') === '1';

const REQUIRED_FIELDS = [
  ['accident_date', 'Kaza tarihi'],
  ['accident_type', 'Kaza oluş türü'],
  ['case_type', 'Dava türü'],
  ['narrative', 'Olayın kısa anlatımı'],
  ['age', 'Kaza tarihindeki yaş'],
  ['gender', 'Cinsiyet'],
  ['income_basis', 'Gelir esası'],
  ['disability_rate', 'Sürekli maluliyet oranı (%)'],
  ['temporary_incapacity_months', 'Geçici iş göremezlik (ay)'],
  ['non_pecuniary_claim', 'Manevi tazminat talebi (TL)'],
  ['victim_role', 'Kazadaki sıfat / konum'],
  ['plaintiff_fault', 'Davacı kusur oranı (%)'],
];

document.addEventListener('DOMContentLoaded', () => {
  // Tema yönetimi
  initTheme({
    button: document.getElementById('theme-toggle-btn'),
    icon: document.getElementById('theme-toggle-icon'),
    label: document.getElementById('theme-toggle-label'),
  });

  // Yazdırma tarihi
  const printDateEl = document.getElementById('print-date');
  if (printDateEl) {
    printDateEl.textContent = new Date().toLocaleDateString('tr-TR');
  }

  // Görünümler ve gezinme
  const landingView = document.getElementById('landing-view');
  const calculatorView = document.getElementById('calculator-view');
  const brandHomeBtn = document.getElementById('brand-home-btn');
  const goToCalculatorBtn = document.getElementById('go-to-calculator-btn');
  const backToLandingBtn = document.getElementById('back-to-landing-btn');

  function setView(view) {
    const isCalculator = view === 'calculator';
    landingView.classList.toggle('d-none', isCalculator);
    calculatorView.classList.toggle('d-none', !isCalculator);
    backToLandingBtn.classList.toggle('d-none', !isCalculator);
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  brandHomeBtn.addEventListener('click', () => setView('landing'));
  backToLandingBtn.addEventListener('click', () => setView('landing'));
  goToCalculatorBtn.addEventListener('click', () => setView('calculator'));

  // Form elemanları
  const form = document.getElementById('calc-form');
  const caseTypeEl = document.getElementById('case_type');
  const deathWarningEl = document.getElementById('death-case-warning');
  const victimRoleEl = document.getElementById('victim_role');
  const seatbeltWrapper = document.getElementById('seatbelt-field-wrapper');
  const seatbeltEl = document.getElementById('seatbelt_or_helmet');
  const incomeBasisEl = document.getElementById('income_basis');
  const monthlyIncomeEl = document.getElementById('monthly_income');
  const includeSummaryEl = document.getElementById('include_summary');
  const devThinkingWrapper = document.getElementById('dev-thinking-wrapper');
  const showThinkingEl = document.getElementById('show_thinking');
  const submitBtn = document.getElementById('submit-btn');

  const progressContainer = document.getElementById('progress-container');
  const errorContainer = document.getElementById('error-container');
  const errorMessageEl = document.getElementById('error-message');
  const reportContainer = document.getElementById('report-container');

  const progressCtrl = createProgressController(progressContainer);

  function showError(msg) {
    if (!msg) {
      errorContainer.classList.add('d-none');
      errorMessageEl.textContent = '';
      return;
    }
    errorMessageEl.textContent = msg;
    errorContainer.classList.remove('d-none');
  }

  function syncFormVisibility() {
    const isDeathCase = caseTypeEl.value === 'olum';
    deathWarningEl.classList.toggle('d-none', !isDeathCase);

    const isPedestrian = victimRoleEl.value === 'yaya';
    seatbeltWrapper.classList.toggle('d-none', isPedestrian);
    if (isPedestrian) {
      seatbeltEl.value = '';
    }

    const isUnknownIncome = incomeBasisEl.value === 'bilinmiyor';
    monthlyIncomeEl.disabled = isUnknownIncome;
    if (isUnknownIncome) {
      monthlyIncomeEl.value = '';
      monthlyIncomeEl.placeholder = 'Asgari ücret esas alınır';
    } else {
      monthlyIncomeEl.placeholder = '';
    }

    // Zorunlu alan özelliklerini güncelle
    REQUIRED_FIELDS.forEach(([name]) => {
      if (name === 'case_type') return;
      const field = form.elements.namedItem(name);
      if (field) field.required = !isDeathCase;
    });
    monthlyIncomeEl.required = !isDeathCase && !isUnknownIncome;
    seatbeltEl.required = false;

    // ?dev=1 geliştirici seçeneği
    const showDevOption = DEV_MODE && includeSummaryEl.checked;
    devThinkingWrapper.classList.toggle('d-none', !showDevOption);
    if (!showDevOption) {
      showThinkingEl.checked = false;
    }
  }

  caseTypeEl.addEventListener('change', syncFormVisibility);
  victimRoleEl.addEventListener('change', syncFormVisibility);
  incomeBasisEl.addEventListener('change', syncFormVisibility);
  includeSummaryEl.addEventListener('change', syncFormVisibility);
  syncFormVisibility();

  function handlePrint() {
    document.querySelectorAll('details').forEach((d) => d.setAttribute('open', ''));
    window.print();
  }

  function getFieldValue(name) {
    const field = form.elements.namedItem(name);
    if (!field) return '';
    return field.type === 'checkbox' ? field.checked : field.value;
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();

    const caseType = getFieldValue('case_type');
    const isDeathCase = caseType === 'olum';
    const victimRole = getFieldValue('victim_role');
    const incomeBasis = getFieldValue('income_basis');

    if (!isDeathCase) {
      const checks = [...REQUIRED_FIELDS];
      if (incomeBasis !== 'bilinmiyor') {
        checks.push(['monthly_income', 'Aylık gelir (TL)']);
      }

      const missingLabels = checks
        .filter(([key]) => String(getFieldValue(key) ?? '').trim() === '')
        .map(([, label]) => label);

      if (missingLabels.length > 0) {
        showError(
          `Hesaplama yapılabilmesi için tüm alanlar doldurulmalıdır. Eksik alanlar: ${missingLabels.join(', ')}.`,
        );
        renderReport(reportContainer, null, { apiBaseUrl: API_BASE_URL, onPrint: handlePrint });
        progressCtrl.clear();
        return;
      }

      const fault = Number(getFieldValue('plaintiff_fault'));
      if (!Number.isInteger(fault) || fault < 0 || fault > 100) {
        showError('Davacı kusur oranı 0 ile 100 arasında tam sayı olmalıdır (ör. 30).');
        renderReport(reportContainer, null, { apiBaseUrl: API_BASE_URL, onPrint: handlePrint });
        progressCtrl.clear();
        return;
      }
    }

    submitBtn.disabled = true;
    submitBtn.textContent = 'Hesaplanıyor, emsaller aranıyor...';
    showError(null);
    renderReport(reportContainer, null, { apiBaseUrl: API_BASE_URL, onPrint: handlePrint });
    progressCtrl.setState(initialProgress(Date.now()));

    let seatbeltVal = null;
    const rawSeatbelt = getFieldValue('seatbelt_or_helmet');
    if (victimRole !== 'yaya' && rawSeatbelt !== '') {
      seatbeltVal = rawSeatbelt === 'true';
    }

    const rawAge = getFieldValue('age');
    const rawIncome = getFieldValue('monthly_income');
    const rawNonPecuniary = getFieldValue('non_pecuniary_claim');
    const rawDisability = getFieldValue('disability_rate');
    const rawFault = getFieldValue('plaintiff_fault');
    const rawTempMonths = getFieldValue('temporary_incapacity_months');
    const includeSummary = Boolean(getFieldValue('include_summary'));

    const payload = {
      case_type: caseType || null,
      narrative: String(getFieldValue('narrative') || '').trim() || null,
      include_summary: includeSummary,
      show_thinking: DEV_MODE && includeSummary && Boolean(getFieldValue('show_thinking')),
      accident_type: getFieldValue('accident_type') || null,
      victim_role: victimRole || null,
      seatbelt_or_helmet: seatbeltVal,
      age: rawAge === '' ? null : Number(rawAge),
      gender: getFieldValue('gender') || null,
      monthly_income: incomeBasis === 'bilinmiyor' || rawIncome === '' ? null : Number(rawIncome),
      income_basis: incomeBasis || null,
      non_pecuniary_claim: rawNonPecuniary === '' ? null : Number(rawNonPecuniary),
      disability_rate: rawDisability === '' ? null : Number(rawDisability) / 100,
      plaintiff_fault: rawFault === '' ? null : Number(rawFault) / 100,
      temporary_incapacity_months: rawTempMonths === '' ? null : Number(rawTempMonths),
      accident_date: getFieldValue('accident_date') || null,
    };

    try {
      await streamAnalysis(`${API_BASE_URL}/api/analyze/stream`, payload, (event) => {
        const prev = progressCtrl.getState();
        if (prev) {
          progressCtrl.setState(applyEvent(prev, event, Date.now()));
        }
        if (event.type === 'result') {
          renderReport(reportContainer, event.data, {
            apiBaseUrl: API_BASE_URL,
            onPrint: handlePrint,
          });
        }
        if (event.type === 'error') {
          showError(event.message);
        }
      });
    } catch (err) {
      progressCtrl.clear();
      showError(err.message || 'Hesaplama servisine bağlanırken bir hata oluştu.');
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = 'Tazminat Hesapla';
    }
  });
});
