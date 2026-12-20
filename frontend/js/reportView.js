// Hesaplama Sonuç Raporu ve Emsal Kararlar görünümü (Bootstrap 5 + saf DOM)

import { createDecisionTextElement } from './decisionText.js';

const ACCIDENT_TYPE_LABELS = {
  carpisma: 'Araçların Çarpışması',
  yaya_carpmasi: 'Yayaya Çarpma',
  tek_tarafli: 'Tek Taraflı Kaza',
  park_halindeki_arac: 'Park Halindeki Araca Çarpma',
  diger: 'Diğer',
};

const VICTIM_ROLE_LABELS = {
  surucu: 'Sürücü',
  yolcu: 'Yolcu (Araç İçi)',
  yaya: 'Yaya',
};

const GENDER_LABELS = {
  E: 'Erkek',
  K: 'Kadın',
};

const INCOME_BASIS_LABELS = {
  net: 'Net Gelir',
  brut: 'Brüt Gelir',
  bilinmiyor: 'Bilinmiyor (asgari ücret)',
  asgari: 'Asgari Ücret',
};

const RULE_VERSION_LABELS = {
  genel_sartlar_2021: 'ZMSS Genel Şartları (TRH-2010, %1,65 teknik iskonto)',
  yargitay_4hd_trh2010_progresif_rant:
    'Yargıtay 4. HD Yöntemi (TRH-2010, Progresif Rant %10 artış / %10 iskonto)',
  'karsilastirmali (varsayilan: genel_sartlar_2021)':
    'ZMSS Genel Şartları (TRH-2010, %1,65 iskonto) — Yargıtay yöntemiyle karşılaştırmalı',
  'karsilastirmali (varsayilan: yargitay_4hd_trh2010_progresif_rant)':
    'Yargıtay 4. HD Yöntemi (TRH-2010, Progresif Rant) — ZMSS Genel Şartları ile karşılaştırmalı',
};

const METHOD_COMPARISON_LABELS = {
  genel_sartlar: 'ZMSS Genel Şartları (TRH-2010, %1,65 iskonto)',
  yargitay: 'Yargıtay 4. HD (TRH-2010, Progresif Rant)',
};

const OUTCOME_LABELS = {
  kabul: 'Kabul',
  kismen_kabul: 'Kısmen kabul',
  ret: 'Ret',
  istinaf_reddi: 'İstinaf başvurusunun reddi',
  kaldirma: 'Kaldırma (yeniden hüküm)',
  bozma: 'Bozma',
};

const AWARDED_ITEM_LABELS = {
  surekli_isgoremezlik: 'Sürekli iş göremezlik',
  gecici_isgoremezlik: 'Geçici iş göremezlik',
  bakici_gideri: 'Bakıcı gideri',
  tedavi_gideri: 'Tedavi gideri',
  manevi_tazminat: 'Manevi tazminat',
  diger: 'Diğer',
};

const SECTION_LABELS = { olay: 'Olay', gerekce: 'Gerekçe', hukum: 'Hüküm' };

const PRECEDENT_LIST_LIMIT = 10;
const ISTINAF_LIST_LIMIT = 5;

const TERMS = {
  kabul: 'Kabul: mahkeme davacının istediği tutarın tamamına hükmetti.',
  kismen_kabul: 'Kısmen kabul: mahkeme istenen tutarın bir kısmına hükmetti, kalanını reddetti.',
  ret: 'Ret: mahkeme davacının talebini reddetti.',
  ilk_derece:
    'İlk derece: davaya ilk bakan mahkeme (ör. asliye ticaret mahkemesi). Dağılım yalnızca bu kararlardan hesaplanır.',
  istinaf:
    'İstinaf (BAM): ilk derece kararına itiraz üzerine bakan bölge adliye mahkemesi. Bu kararlar davanın değil itirazın sonucunu gösterdiği için dağılıma katılmaz.',
  olasi_aralik:
    'Olası aralık: karar sayısı az olduğu için oran kesin değildir; gerçek oranın %95 olasılıkla bu aralıkta olduğu tahmin edilir.',
  genel_sartlar:
    'ZMSS Genel Şartları: zorunlu trafik sigortası genel şartlarındaki hesap yöntemi (TRH-2010 tablosu, %1,65 iskonto).',
  yargitay:
    'Yargıtay yöntemi: Yargıtay 4. Hukuk Dairesi uygulamasındaki hesap (gelirin her yıl artacağı varsayılır).',
};

const ONES_SUFFIX = ['', "'i", "'si", "'ü", "'ü", "'i", "'sı", "'si", "'i", "'u"];
const TENS_SUFFIX = ['', "'u", "'si", "'u", "'ı", "'si", "'ı", "'i", "'i", "'ı"];

function possessive(n) {
  if (n === 0) return "0'ı";
  if (n % 10) return `${n}${ONES_SUFFIX[n % 10]}`;
  if (n % 100) return `${n}${TENS_SUFFIX[(n % 100) / 10]}`;
  if (n % 1000) return `${n}'ü`;
  return `${n}'i`;
}

function formatRuleVersion(ruleVersion) {
  if (!ruleVersion) return 'Hesaplama yöntemi belirtilmedi';
  return RULE_VERSION_LABELS[ruleVersion] || ruleVersion;
}

function formatCurrencyTR(value) {
  if (value === null || value === undefined || value === '' || Number.isNaN(Number(value))) {
    return 'Hesaplanmadı';
  }
  return `${Number(value).toLocaleString('tr-TR', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} TL`;
}

function formatDateTR(isoDate) {
  if (!isoDate || typeof isoDate !== 'string') return 'Belirtilmedi';
  const parts = isoDate.split('-');
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}.${parts[1]}.${parts[0]}`;
}

function formatPercentTR(value) {
  if (value === null || value === undefined) return '';
  return `%${(Number(value) * 100).toLocaleString('tr-TR', { maximumFractionDigits: 1 })}`;
}

function outcomeSentence(dist) {
  if (!dist || dist.status !== 'ok' || !dist.probabilities) return null;
  const parts = Object.entries(dist.probabilities)
    .filter(([, p]) => p.count > 0)
    .sort((a, b) => b[1].count - a[1].count)
    .map(
      ([key, p]) =>
        `${possessive(p.count)} ${(OUTCOME_LABELS[key] || key).toLocaleLowerCase('tr-TR')}`,
    );
  return `Benzer ${dist.sample_size} ilk derece kararının ${parts.join(', ')} ile sonuçlandı.`;
}

function el(tag, className = '', text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null && text !== undefined) node.textContent = text;
  return node;
}

function createTerm(text, tip) {
  if (!tip) {
    return el('span', '', text);
  }
  const wrap = el('span', 'd-inline-flex align-items-baseline gap-1');
  const label = el('span', 'app-term-underline', text);
  label.title = tip;
  const icon = el('span', 'app-term-icon', 'ⓘ');
  icon.title = tip;
  icon.setAttribute('aria-label', tip);
  icon.setAttribute('role', 'img');
  wrap.append(label, icon);
  return wrap;
}

function createCollapsible({ title, count, defaultOpen = false, content }) {
  const details = el('details', 'app-collapsible print-block');
  if (defaultOpen) details.open = true;

  const summary = document.createElement('summary');
  const titleSpan = el('span', 'font-serif-heading fs-6 app-text-primary');
  titleSpan.appendChild(document.createTextNode(title));
  if (count !== undefined) {
    const countSpan = el('span', 'ms-2 app-text-xs app-text-secondary', `(${count})`);
    countSpan.style.fontFamily = "'IBM Plex Sans', sans-serif";
    titleSpan.appendChild(countSpan);
  }

  const chevron = el('span', 'collapsible-chevron', '▾');
  chevron.setAttribute('aria-hidden', 'true');
  summary.append(titleSpan, chevron);

  const body = el('div', 'p-3 p-sm-4 d-flex flex-column gap-3');
  if (Array.isArray(content)) {
    content.filter(Boolean).forEach((child) => body.appendChild(child));
  } else if (content) {
    body.appendChild(content);
  }

  details.append(summary, body);
  return details;
}

function createPrecedentFacts(item, apiBaseUrl) {
  const wrap = el('div', 'd-flex flex-column gap-2');
  const rows = [];

  rows.push([
    'Sonuç',
    item.outcome ? OUTCOME_LABELS[item.outcome] || item.outcome : 'Karar metninden okunamadı',
    null,
  ]);
  if (item.plaintiff_fault !== undefined && item.plaintiff_fault !== null) {
    rows.push(['Davacı kusuru', formatPercentTR(item.plaintiff_fault), item.evidence?.plaintiff_fault]);
  }
  if (item.disability_rate !== undefined && item.disability_rate !== null) {
    rows.push(['Maluliyet', formatPercentTR(item.disability_rate), item.evidence?.disability_rate]);
  }
  if (item.injury_type) {
    rows.push(['Yaralanma', item.injury_type, item.evidence?.injury_type]);
  }
  Object.entries(item.awarded_items || {}).forEach(([key, amount]) => {
    rows.push([
      `Hükmedilen: ${AWARDED_ITEM_LABELS[key] || key}`,
      formatCurrencyTR(amount),
      item.evidence?.[`awarded_items.${key}`],
    ]);
  });

  const ul = el('ul', 'list-unstyled mb-0 d-flex flex-column gap-1 app-text-xs app-text-primary');
  rows.forEach(([label, value, quote]) => {
    const li = document.createElement('li');
    li.append(el('span', 'app-text-secondary', `${label}: `), el('span', 'fw-medium', value));
    if (quote) {
      li.appendChild(el('blockquote', 'app-blockquote app-text-secondary fst-italic', `“${quote}”`));
    }
    ul.appendChild(li);
  });
  wrap.appendChild(ul);

  if (item.excerpt?.text) {
    const excerptBox = el('div', 'app-text-xs');
    excerptBox.appendChild(
      el(
        'div',
        'app-text-secondary',
        `Olayınıza en çok benzeyen bölüm (${SECTION_LABELS[item.excerpt.section] || item.excerpt.section}):`,
      ),
    );
    excerptBox.appendChild(
      el('blockquote', 'app-blockquote app-text-primary lh-base', `“${item.excerpt.text}”`),
    );
    wrap.appendChild(excerptBox);
  }

  wrap.appendChild(
    createDecisionTextElement({
      apiBaseUrl,
      decisionId: item.decision_id,
      quotes: [item.excerpt?.text, ...Object.values(item.evidence || {})],
    }),
  );

  return wrap;
}

function createPrecedentNotes(notes, audit, kept) {
  const dropped = (audit || []).filter((a) => /^ifade \d+:/.test(a)).length;
  if (!(notes || []).length && !dropped) return null;

  const box = el('div', 'd-flex flex-column gap-1');
  const h4 = el('h4', 'small fw-medium app-text-primary mb-1', 'Bu bölümle ilgili notlar');
  h4.style.fontFamily = 'inherit';
  box.appendChild(h4);

  const ul = el('ul', 'ps-3 mb-0 d-flex flex-column gap-1 app-text-xs app-text-secondary lh-base');
  (notes || []).forEach((n) => ul.appendChild(el('li', '', n)));
  if (dropped > 0) {
    ul.appendChild(
      el(
        'li',
        '',
        `Dil modelinin yazdığı ifadelerden ${dropped} tanesi karar metninde birebir doğrulanamadığı için özete alınmadı${
          kept ? `; ${kept} doğrulanmış ifade gösteriliyor` : ''
        }.`,
      ),
    );
  }
  box.appendChild(ul);
  return box;
}

function createPrecedentSection({ analysis, notes, audit, apiBaseUrl }) {
  const container = el('div', 'd-flex flex-column gap-3');

  if (!analysis) {
    container.appendChild(
      el(
        'div',
        'app-surface-box p-3 app-text-xs app-text-secondary',
        'Emsal araması bu hesaplamada yapılamadı. Yalnızca girilen bilgilere dayalı hesap gösterilmektedir.',
      ),
    );
    const notesEl = createPrecedentNotes(notes, audit, 0);
    if (notesEl) container.appendChild(notesEl);
    return container;
  }

  const dist = analysis.outcome_distribution;
  const all = analysis.precedents || [];
  const isAppeal = (item) => (item.court_level || '').startsWith('İstinaf');
  const precedents = all.filter((item) => !isAppeal(item));
  const appeals = all.filter(isAppeal);

  container.appendChild(
    el(
      'p',
      'app-text-xs app-text-secondary lh-base mb-0',
      `Girilen olaya en çok benzeyen ${analysis.retrieved_decisions} karar bulundu${
        analysis.relaxed
          ? ' (seçilen dava türünde yeterli karar olmadığı için konu filtresi kaldırıldı)'
          : ''
      }. Aşağıdaki bilgiler kararların kendi metinlerinden alınmıştır; tutar hesabına katılmaz.`,
    ),
  );

  // Özet ve alıntılar
  if (analysis.summary) {
    const sumBox = el('div', 'app-surface-box p-3 d-flex flex-column gap-2');
    const h4 = el('h4', 'small fw-medium app-text-primary mb-0', 'Benzer kararlarda neler tespit edildi');
    h4.style.fontFamily = 'inherit';
    sumBox.appendChild(h4);

    sumBox.appendChild(
      el(
        'p',
        'app-text-2xs app-text-secondary mb-0',
        'Aşağıdaki cümleler sizin davanızla ilgili değil, benzer kararlarda mahkemenin tespit ettikleridir. Her cümlenin dayandığı karar ve kararın kendi metninden alıntı altında verilmiştir.',
      ),
    );

    if ((analysis.statements || []).length > 0) {
      const ul = el('ul', 'list-unstyled mb-0 d-flex flex-column gap-1 app-text-xs app-text-primary lh-base');
      analysis.statements.forEach((st) => {
        const li = document.createElement('li');
        li.append(
          el(
            'span',
            'app-text-secondary',
            `Bir kararda (${st.court_short}${st.year ? `, ${st.year}` : ''}): `,
          ),
          document.createTextNode(`${st.text} `),
          el('span', 'app-text-secondary', `[${st.number}]`),
        );
        ul.appendChild(li);
      });
      sumBox.appendChild(ul);
    } else {
      const div = el('div', 'app-text-xs app-text-primary lh-base', analysis.summary);
      div.style.whiteSpace = 'pre-line';
      sumBox.appendChild(div);
    }

    if ((analysis.citations || []).length > 0) {
      const ol = el('ol', 'list-unstyled mb-0 d-flex flex-column gap-1 app-text-xs app-text-secondary');
      analysis.citations.forEach((c) => {
        ol.appendChild(
          el('li', '', `[${c.number}] ${c.court} — ${c.case_no} (${formatDateTR(c.date)}): “${c.quote}”`),
        );
      });
      sumBox.appendChild(ol);
    }

    container.appendChild(sumBox);
  }

  // Sonuç dağılımı tablosu
  const distBox = el('div', 'app-surface-box p-3 d-flex flex-column gap-2');
  const distH4 = el('h4', 'small fw-medium app-text-primary mb-0');
  distH4.style.fontFamily = 'inherit';
  distH4.append(
    document.createTextNode('Benzer '),
    createTerm('ilk derece', TERMS.ilk_derece),
    document.createTextNode(' kararlarında sonuç dağılımı'),
  );
  distBox.appendChild(distH4);

  if (dist && dist.status === 'ok' && dist.probabilities) {
    const table = el('table', 'table table-sm app-table app-text-xs mb-1');
    const thead = document.createElement('thead');
    const headRow = el('tr', 'app-text-secondary');
    const th1 = el('th', 'fw-normal py-1', 'Sonuç');
    const th2 = el('th', 'fw-normal py-1 text-end', 'Karar');
    const th3 = el('th', 'fw-normal py-1 text-end', 'Oran');
    const th4 = el('th', 'fw-normal py-1 text-end');
    th4.appendChild(createTerm('Olası aralık', TERMS.olasi_aralik));
    headRow.append(th1, th2, th3, th4);
    thead.appendChild(headRow);

    const tbody = document.createElement('tbody');
    Object.entries(dist.probabilities).forEach(([key, p]) => {
      const tr = document.createElement('tr');
      const td1 = el('td', 'py-1');
      if (TERMS[key]) {
        td1.appendChild(createTerm(OUTCOME_LABELS[key] || key, TERMS[key]));
      } else {
        td1.textContent = OUTCOME_LABELS[key] || key;
      }
      const td2 = el('td', 'py-1 text-end tabular-nums', String(p.count));
      const td3 = el('td', 'py-1 text-end tabular-nums', formatPercentTR(p.proportion));
      const td4 = el(
        'td',
        'py-1 text-end tabular-nums',
        `${formatPercentTR(p.wilson_95_ci[0])} – ${formatPercentTR(p.wilson_95_ci[1])}`,
      );
      tr.append(td1, td2, td3, td4);
      tbody.appendChild(tr);
    });

    table.append(thead, tbody);
    distBox.appendChild(table);
    distBox.appendChild(
      el('p', 'app-text-xs app-text-secondary mb-0', `${outcomeSentence(dist)} Bu bir tahmin değildir.`),
    );
  } else {
    distBox.appendChild(
      el('p', 'app-text-xs app-text-secondary mb-0', dist?.message || 'Sonuç dağılımı gösterilmiyor.'),
    );
  }
  container.appendChild(distBox);

  // En benzer ilk derece kararları
  if (precedents.length > 0) {
    const listWrap = el('div', 'd-flex flex-column gap-2');
    const h4 = el('h4', 'small fw-medium app-text-primary mb-1');
    h4.style.fontFamily = 'inherit';
    h4.append(
      document.createTextNode('En benzer '),
      createTerm('ilk derece', TERMS.ilk_derece),
      document.createTextNode(
        ` kararları (${Math.min(precedents.length, PRECEDENT_LIST_LIMIT)} / ${precedents.length})`,
      ),
    );
    listWrap.appendChild(h4);

    precedents.slice(0, PRECEDENT_LIST_LIMIT).forEach((item) => {
      const card = el('div', 'app-card-box p-3 d-flex flex-column gap-2');
      const cardTitle = el('div', 'app-text-xs fw-semibold app-text-primary');
      cardTitle.appendChild(
        document.createTextNode(`${item.court} — ${item.case_no} (${formatDateTR(item.date)})`),
      );
      const levelSpan = el('span', 'ms-2 fw-normal app-text-secondary');
      levelSpan.appendChild(
        createTerm(
          item.court_level,
          (item.court_level || '').startsWith('İstinaf') ? TERMS.istinaf : TERMS.ilk_derece,
        ),
      );
      cardTitle.appendChild(levelSpan);

      card.append(cardTitle, createPrecedentFacts(item, apiBaseUrl));
      listWrap.appendChild(card);
    });

    container.appendChild(listWrap);
  }

  // Benzer istinaf kararları
  if (appeals.length > 0) {
    const appealsDetails = el('details', 'app-collapsible');
    const summary = document.createElement('summary');
    summary.className = 'px-3 py-2 small fw-medium app-text-primary';
    const sumLabel = document.createElement('span');
    sumLabel.append(
      document.createTextNode('Benzer '),
      createTerm('istinaf', TERMS.istinaf),
      document.createTextNode(
        ` kararları (${Math.min(appeals.length, ISTINAF_LIST_LIMIT)} / ${appeals.length})`,
      ),
    );
    const chevron = el('span', 'collapsible-chevron', '▾');
    chevron.setAttribute('aria-hidden', 'true');
    summary.append(sumLabel, chevron);

    const body = el('div', 'px-3 pb-3 pt-2 d-flex flex-column gap-2');
    body.appendChild(
      el(
        'p',
        'app-text-xs app-text-secondary mb-1',
        'Bu kararlar ilk derece kararına yapılan itirazın sonucunu gösterir; sonuç dağılımına katılmaz.',
      ),
    );
    appeals.slice(0, ISTINAF_LIST_LIMIT).forEach((item) => {
      const card = el('div', 'app-card-box p-3 d-flex flex-column gap-2');
      card.append(
        el(
          'div',
          'app-text-xs fw-semibold app-text-primary',
          `${item.court} — ${item.case_no} (${formatDateTR(item.date)})`,
        ),
        createPrecedentFacts(item, apiBaseUrl),
      );
      body.appendChild(card);
    });

    appealsDetails.append(summary, body);
    container.appendChild(appealsDetails);
  }

  const notesEl = createPrecedentNotes(notes, audit, (analysis.citations || []).length);
  if (notesEl) container.appendChild(notesEl);

  return container;
}

export function renderReport(container, result, { apiBaseUrl, onPrint }) {
  const comp = result?.calculation_results?.compensation;
  if (!result || !comp) {
    container.classList.add('d-none');
    container.innerHTML = '';
    return;
  }

  const costs = result?.calculation_results?.costs;
  const warnings = result?.calculation_results?.warnings || [];
  const engineErrors = result?.calculation_results?.errors || comp?.errors || [];
  const methodComparison = comp?.method_comparison || null;
  const caseSummary = result?.case_summary || {};
  const warningGroups = result?.warning_groups || { hesap: warnings, emsal: [], denetim: [] };

  const methodTotals = methodComparison
    ? Object.values(methodComparison)
        .map((d) => Number(d?.net_total))
        .filter((v) => !Number.isNaN(v))
    : [];
  const methodRange =
    methodTotals.length > 1 ? [Math.min(...methodTotals), Math.max(...methodTotals)] : null;

  const precedentLine = (() => {
    const pa = result?.precedent_analysis;
    if (!pa) return 'Emsal araması bu hesaplamada yapılamadı.';
    const sentence = outcomeSentence(pa.outcome_distribution);
    if (sentence) return `${sentence} Bu bir tahmin değildir.`;
    return `Girilen olaya benzeyen ${pa.retrieved_decisions} karar bulundu; sonuç dağılımı için yeterli ilk derece kararı yok.`;
  })();

  const root = el('div', 'd-flex flex-column gap-4');

  // Başlık satırı + Yazdır / PDF
  const topRow = el(
    'div',
    'd-flex flex-column flex-sm-row align-items-start align-items-sm-center justify-content-between gap-3 no-print',
  );
  const titleBlock = document.createElement('div');
  titleBlock.append(
    el('h2', 'font-serif-heading h4 app-text-primary mb-1', 'Hesaplama Sonuç Raporu'),
    el(
      'p',
      'app-text-xs app-text-secondary mb-0',
      'Aşağıdaki döküm girilen parametrelere göre oluşturulan ön hesaplama özetidir.',
    ),
  );
  const printBtn = el('button', 'btn btn-sm app-btn-surface app-text-accent px-3 py-2', 'Hesaplama özeti (PDF)');
  printBtn.type = 'button';
  printBtn.addEventListener('click', onPrint);
  topRow.append(titleBlock, printBtn);
  root.appendChild(topRow);

  // Kapsam dışı uyarısı
  if (result.status === 'kapsam_disi') {
    root.appendChild(el('div', 'app-warning-box p-3 app-text-xs print-block', result.message || ''));
  }

  // Motor doğrulama hataları
  if (engineErrors.length > 0) {
    const errBox = el('div', 'app-warning-box p-3 print-block');
    errBox.appendChild(
      el(
        'h3',
        'font-serif-heading small app-text-warning mb-2',
        'Hesap yapılamadı: girilen bilgileri kontrol edin',
      ),
    );
    const ul = el('ul', 'ps-3 mb-0 d-flex flex-column gap-1 app-text-xs lh-base');
    engineErrors.forEach((msg) => ul.appendChild(el('li', '', msg)));
    errBox.appendChild(ul);
    root.appendChild(errBox);
  }

  // Sonuç özeti kutusu
  if (engineErrors.length === 0 && result.status !== 'kapsam_disi') {
    const sumBox = el('div', 'app-summary-box p-4 d-flex flex-column gap-3 print-block');
    sumBox.appendChild(el('h3', 'font-serif-heading h5 app-text-primary mb-0', 'Sonuç özeti'));

    const grid = el('div', 'row g-3');

    const col1 = el('div', 'col-12 col-sm-4');
    col1.append(
      el('div', 'app-text-xs app-text-secondary', 'Tahmini net maddi tazminat'),
      el('div', 'fs-4 fw-semibold app-text-accent tabular-nums mt-1', formatCurrencyTR(comp.net_total)),
      el('div', 'app-text-2xs app-text-secondary mt-1', formatRuleVersion(comp.rule_version)),
    );
    grid.appendChild(col1);

    if (methodRange) {
      const col2 = el('div', 'col-12 col-sm-4');
      col2.append(
        el('div', 'app-text-xs app-text-secondary', 'İki yöntemle hesaplanan aralık'),
        el(
          'div',
          'fs-6 fw-medium app-text-primary tabular-nums mt-1',
          `${formatCurrencyTR(methodRange[0])} – ${formatCurrencyTR(methodRange[1])}`,
        ),
      );
      const sub = el('div', 'app-text-2xs app-text-secondary mt-1');
      sub.append(
        createTerm('Genel Şartlar', TERMS.genel_sartlar),
        document.createTextNode(' ve '),
        createTerm('Yargıtay', TERMS.yargitay),
        document.createTextNode(' yöntemleri'),
      );
      col2.appendChild(sub);
      grid.appendChild(col2);
    }

    if (costs?.total_upfront_costs !== undefined) {
      const col3 = el('div', 'col-12 col-sm-4');
      col3.append(
        el('div', 'app-text-xs app-text-secondary', 'Dava açılırken ödenecek tahmini masraf'),
        el(
          'div',
          'fs-6 fw-medium app-text-primary tabular-nums mt-1',
          formatCurrencyTR(costs.total_upfront_costs),
        ),
        el(
          'div',
          'app-text-2xs app-text-secondary mt-1',
          'Başvurma harcı, peşin harç ve tahmini bilirkişi ücreti. Peşin harç, dava değeri olarak hesaplanan tutarın tamamı alınarak bulundu.',
        ),
      );
      grid.appendChild(col3);
    }

    sumBox.appendChild(grid);

    const footerNotes = el('div', 'app-text-xs app-text-primary lh-base border-top pt-3 d-flex flex-column gap-1');
    if (Number(comp.excess_over_limit) > 0) {
      const p = el('p', 'mb-0');
      p.append(
        document.createTextNode(
          `Zorunlu trafik sigortasının kişi başı teminat limiti ${formatCurrencyTR(comp.policy_limit)}. Sigorta şirketinden istenebilecek en yüksek tutar `,
        ),
        el('span', 'tabular-nums', formatCurrencyTR(comp.insurer_payable)),
        document.createTextNode('; aşan '),
        el('span', 'tabular-nums', formatCurrencyTR(comp.excess_over_limit)),
        document.createTextNode(' için araç işleteni ve sürücü sorumludur.'),
      );
      footerNotes.appendChild(p);
    }
    if (precedentLine) {
      footerNotes.appendChild(el('p', 'mb-0', precedentLine));
    }
    if (warningGroups.hesap.length > 0) {
      footerNotes.appendChild(
        el(
          'p',
          'app-text-secondary mb-0',
          `Hesapta ${warningGroups.hesap.length} varsayım veya kontrol notu var; aşağıda listelenmiştir.`,
        ),
      );
    }
    sumBox.appendChild(footerNotes);
    root.appendChild(sumBox);
  }

  // Hesap varsayımları / uyarılar
  if (warningGroups.hesap.length > 0) {
    const ul = el('ul', 'ps-3 mb-0 d-flex flex-column gap-1 app-text-xs app-text-warning lh-base');
    warningGroups.hesap.forEach((w) => ul.appendChild(el('li', '', w)));
    root.appendChild(
      createCollapsible({
        title: 'Hesapta yapılan varsayımlar ve kontrol edilecekler',
        count: warningGroups.hesap.length,
        defaultOpen: true,
        content: ul,
      }),
    );
  }

  // Tazminat hesabı ayrıntısı
  if (engineErrors.length === 0 && result.status !== 'kapsam_disi') {
    const tableWrap = el('div', 'app-table-wrapper');
    const table = el('table', 'table table-sm app-table small');
    table.innerHTML = `
      <thead>
        <tr>
          <th class="py-2 px-3 fw-semibold">Zarar Kalemi</th>
          <th class="py-2 px-3 fw-semibold">Hukuki / Aktüeryal Dayanak</th>
          <th class="py-2 px-3 fw-semibold text-end">Hesaplanan Tutar</th>
        </tr>
      </thead>
    `;
    const tbody = document.createElement('tbody');

    // Sürekli iş göremezlik
    const tr1 = document.createElement('tr');
    tr1.append(
      el('td', 'py-2 px-3 fw-medium app-text-primary', 'Sürekli İş Göremezlik (Kalıcı Maluliyet)'),
      el('td', 'py-2 px-3 app-text-xs app-text-secondary', `TBK m. 54/3 — ${formatRuleVersion(comp.rule_version)}`),
      el('td', 'py-2 px-3 text-end fw-medium app-text-primary tabular-nums', formatCurrencyTR(comp.items?.permanent_disability?.amount)),
    );
    tbody.appendChild(tr1);

    // Geçici iş göremezlik
    const tr2 = document.createElement('tr');
    const td2Val = el('td', 'py-2 px-3 text-end fw-medium app-text-primary tabular-nums');
    if (
      caseSummary.temporary_incapacity_months === null ||
      caseSummary.temporary_incapacity_months === undefined
    ) {
      td2Val.appendChild(el('span', 'app-text-secondary fw-normal', 'Girilmedi'));
    } else {
      td2Val.textContent = formatCurrencyTR(comp.items?.temporary_disability?.amount);
    }
    tr2.append(
      el('td', 'py-2 px-3 fw-medium app-text-primary', 'Geçici İş Göremezlik Tazminatı'),
      el('td', 'py-2 px-3 app-text-xs app-text-secondary', 'TBK m. 54/2, Tedavi ve İyileşme Süresi Gelir Kaybı Esası'),
      td2Val,
    );
    tbody.appendChild(tr2);

    // Manevi tazminat talebi
    if (
      caseSummary.non_pecuniary_claim !== null &&
      caseSummary.non_pecuniary_claim !== undefined &&
      Number(caseSummary.non_pecuniary_claim) > 0
    ) {
      const tr3 = document.createElement('tr');
      tr3.append(
        el('td', 'py-2 px-3 fw-medium app-text-primary', 'Manevi Tazminat Talebi (Kullanıcı Beyanı)'),
        el(
          'td',
          'py-2 px-3 app-text-xs app-text-secondary',
          'TBK m. 56 (Hâkimin takdir yetkisine tabidir; aktüeryal hesaba dahil değildir)',
        ),
        el('td', 'py-2 px-3 text-end fw-medium app-text-secondary tabular-nums', formatCurrencyTR(caseSummary.non_pecuniary_claim)),
      );
      tbody.appendChild(tr3);
    }

    // Toplam
    const trTotal = el('tr', 'app-table-total fw-semibold');
    const tdTotalLabel = el('td', 'py-2 px-3 app-text-primary', 'Toplam Hesaplanan Net Maddi Tazminat');
    tdTotalLabel.colSpan = 2;
    trTotal.append(
      tdTotalLabel,
      el('td', 'py-2 px-3 text-end app-text-accent tabular-nums', formatCurrencyTR(comp.net_total)),
    );
    tbody.appendChild(trTotal);

    table.appendChild(tbody);
    tableWrap.appendChild(table);

    const detailItems = [tableWrap];

    if (methodComparison && Object.keys(methodComparison).length > 0) {
      const cmpBox = el('div', 'app-surface-box p-3 d-flex flex-column gap-2 app-text-xs');
      cmpBox.appendChild(el('div', 'fw-semibold app-text-primary', 'Yöntem Karşılaştırması (Net Maddi Tazminat)'));
      const cmpRow = el('div', 'row g-2');
      Object.entries(methodComparison).forEach(([key, detail]) => {
        const col = el('div', 'col-12 col-sm-6');
        const card = el('div', 'app-card-box p-2 px-3 d-flex align-items-center justify-content-between gap-2');
        const left = el('span', 'app-text-secondary');
        left.appendChild(createTerm(METHOD_COMPARISON_LABELS[key] || key, TERMS[key] || ''));
        const right = el('span', 'fw-semibold app-text-primary tabular-nums', formatCurrencyTR(detail?.net_total));
        card.append(left, right);
        col.appendChild(card);
        cmpRow.appendChild(col);
      });
      cmpBox.appendChild(cmpRow);
      detailItems.push(cmpBox);
    }

    root.appendChild(
      createCollapsible({
        title: 'Tazminat hesabı ayrıntısı',
        defaultOpen: true,
        content: detailItems,
      }),
    );
  }

  // Yargılama giderleri ve harçlar
  if (costs && Object.keys(costs).length > 0) {
    const costWrap = el('div', 'app-table-wrapper');
    const costTable = el('table', 'table table-sm app-table small');
    costTable.innerHTML = `
      <thead>
        <tr>
          <th class="py-2 px-3 fw-semibold">Gider Kalemi</th>
          <th class="py-2 px-3 fw-semibold">Dayanak</th>
          <th class="py-2 px-3 fw-semibold text-end">Tutar</th>
        </tr>
      </thead>
    `;
    const cBody = document.createElement('tbody');

    const addCostRow = (name, basis, amount) => {
      const tr = document.createElement('tr');
      tr.append(
        el('td', 'py-2 px-3 app-text-primary', name),
        el('td', 'py-2 px-3 app-text-xs app-text-secondary', basis),
        el('td', 'py-2 px-3 text-end tabular-nums', formatCurrencyTR(amount)),
      );
      cBody.appendChild(tr);
    };

    addCostRow('Başvurma Harcı', '492 sayılı Harçlar Kanunu Tarifesi', costs.basvurma_harci);
    addCostRow('Peşin Karar ve İlam Harcı', "Nispi Harç Oranı (Binde 68,31'in 1/4'ü)", costs.pesin_harc);
    if (costs.bilirkisi_ucreti !== undefined) {
      addCostRow('Bilirkişi Ücreti (tahmini)', 'Kesin tutarı mahkeme belirler', costs.bilirkisi_ucreti);
    }

    const trTot = el('tr', 'app-table-total fw-semibold');
    const tdTot = el('td', 'py-2 px-3 app-text-primary', 'Dava Açılırken Ödenecek Toplam');
    tdTot.colSpan = 2;
    trTot.append(
      tdTot,
      el('td', 'py-2 px-3 text-end app-text-primary tabular-nums', formatCurrencyTR(costs.total_upfront_costs)),
    );
    cBody.appendChild(trTot);
    costTable.appendChild(cBody);
    costWrap.appendChild(costTable);

    root.appendChild(
      createCollapsible({
        title: 'Yargılama giderleri ve harçlar',
        defaultOpen: false,
        content: costWrap,
      }),
    );
  }

  // Emsal kararlar
  if (result.status !== 'kapsam_disi') {
    root.appendChild(
      createCollapsible({
        title: 'Emsal kararlar',
        defaultOpen: true,
        content: createPrecedentSection({
          analysis: result?.precedent_analysis,
          notes: warningGroups.emsal,
          audit: warningGroups.denetim,
          apiBaseUrl,
        }),
      }),
    );
  }

  // Girdi özeti
  const inputSummaryBox = el('div', 'app-surface-box p-3');
  const dl = el('dl', 'row g-3 mb-0 app-text-xs');
  const summaryFields = [
    ['Kaza Tarihi', formatDateTR(caseSummary.accident_date), true],
    ['Kaza Türü', ACCIDENT_TYPE_LABELS[caseSummary.accident_type] || 'Belirtilmedi', false],
    ['Kazadaki Konum', VICTIM_ROLE_LABELS[caseSummary.victim_role] || 'Belirtilmedi', false],
    [
      'Yaş / Cinsiyet',
      `${
        caseSummary.age !== null && caseSummary.age !== undefined ? `${caseSummary.age} yaş` : 'Belirtilmedi'
      } / ${GENDER_LABELS[caseSummary.gender] || 'Belirtilmedi'}`,
      true,
    ],
    [
      'Aylık Gelir',
      caseSummary.income_basis === 'bilinmiyor' &&
      (caseSummary.monthly_income === null || caseSummary.monthly_income === undefined)
        ? 'Bilinmiyor (net asgari ücret esas alındı)'
        : caseSummary.monthly_income !== null && caseSummary.monthly_income !== undefined
          ? `${formatCurrencyTR(caseSummary.monthly_income)} (${
              INCOME_BASIS_LABELS[caseSummary.income_basis] || 'Belirtilmedi'
            })`
          : 'Belirtilmedi',
      true,
    ],
    [
      'Maluliyet Oranı',
      caseSummary.disability_rate !== null && caseSummary.disability_rate !== undefined
        ? `%${(Number(caseSummary.disability_rate) * 100).toLocaleString('tr-TR')}`
        : 'Belirtilmedi',
      true,
    ],
    [
      'Geçici İş Göremezlik',
      caseSummary.temporary_incapacity_months !== null &&
      caseSummary.temporary_incapacity_months !== undefined
        ? `${Number(caseSummary.temporary_incapacity_months).toLocaleString('tr-TR')} ay`
        : 'Belirtilmedi',
      true,
    ],
    [
      'Davacı Kusur Oranı',
      caseSummary.plaintiff_fault !== null && caseSummary.plaintiff_fault !== undefined
        ? `%${(Number(caseSummary.plaintiff_fault) * 100).toLocaleString('tr-TR')}`
        : 'Belirtilmedi',
      true,
    ],
  ];

  summaryFields.forEach(([label, val, tabular]) => {
    const col = el('div', 'col-6 col-sm-3');
    col.append(
      el('dt', 'fw-normal app-text-secondary', label),
      el('dd', `fw-medium app-text-primary mt-1 mb-0${tabular ? ' tabular-nums' : ''}`, val),
    );
    dl.appendChild(col);
  });
  inputSummaryBox.appendChild(dl);

  root.appendChild(
    createCollapsible({
      title: 'Girdi özeti',
      defaultOpen: false,
      content: inputSummaryBox,
    }),
  );

  // Hesabın dayanakları ve bilgilendirme
  const legalBox = el('div', 'app-surface-box p-3 app-text-xs app-text-secondary lh-base d-flex flex-column gap-2');
  const p1 = el('p', 'mb-0');
  p1.append(
    el('strong', 'app-text-primary fw-medium', 'Uygulanan Yöntem ve Mevzuat: '),
    document.createTextNode('Hesaplamada 6098 sayılı TBK m. 54 ve 2918 sayılı KTK çerçevesinde '),
    el('strong', 'app-text-primary fw-medium', formatRuleVersion(comp.rule_version)),
    document.createTextNode(' esas alınmıştır.'),
  );
  if (comp.disability_regulation) {
    p1.appendChild(document.createTextNode(` Maluliyet tespit mevzuatı: ${comp.disability_regulation}.`));
  }
  if (comp.parameter_version) {
    p1.appendChild(document.createTextNode(` (Parametre sürümü: ${comp.parameter_version})`));
  }

  const p2 = el('p', 'mb-0');
  p2.append(
    el('strong', 'app-text-primary fw-medium', 'Bilgilendirme Niteliği: '),
    document.createTextNode(
      'Bu döküm yalnızca girilen beyan verilerine dayalı teknik bir ön hesaplama özetidir; kesin hüküm veya resmî adli bilirkişi raporu niteliği taşımaz. Nihai tazminat tutarı yargılama sürecinde alınacak kusur ve sağlık kurulu raporlarıyla belirlenir.',
    ),
  );
  legalBox.append(p1, p2);

  root.appendChild(
    createCollapsible({
      title: 'Hesabın dayanakları ve bilgilendirme',
      defaultOpen: false,
      content: legalBox,
    }),
  );

  container.classList.remove('d-none');
  container.replaceChildren(root);
}
