import { useState, useEffect } from 'react';
import { Moon, Sun } from 'lucide-react';
import AnalysisProgress from './AnalysisProgress';
import DecisionText from './DecisionText';
import { applyEvent, initialProgress, streamAnalysis } from './progressModel';
import { useTheme } from './useTheme';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';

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
};

const PLAINTIFF_FAULT_OPTIONS = ['0', '25', '50', '75', '100'];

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

const PRECEDENT_LIST_LIMIT = 10;
const ISTINAF_LIST_LIMIT = 5;
// Geliştirici seçenekleri (modelin düşünme metni) yalnızca adres ?dev=1 ile açılınca görünür
const DEV_MODE = new URLSearchParams(window.location.search).get('dev') === '1';
const SECTION_LABELS = { olay: 'Olay', gerekce: 'Gerekçe', hukum: 'Hüküm' };

// Hukuki terimler için kısa açıklamalar (ipucu ve terimler kutusu)
const TERMS = {
  kabul: 'Kabul: mahkeme davacının istediği tutarın tamamına hükmetti.',
  kismen_kabul: 'Kısmen kabul: mahkeme istenen tutarın bir kısmına hükmetti, kalanını reddetti.',
  ret: 'Ret: mahkeme davacının talebini reddetti.',
  ilk_derece: 'İlk derece: davaya ilk bakan mahkeme (ör. asliye ticaret mahkemesi). Dağılım yalnızca bu kararlardan hesaplanır.',
  istinaf: 'İstinaf (BAM): ilk derece kararına itiraz üzerine bakan bölge adliye mahkemesi. Bu kararlar davanın değil itirazın sonucunu gösterdiği için dağılıma katılmaz.',
  olasi_aralik: 'Olası aralık: karar sayısı az olduğu için oran kesin değildir; gerçek oranın %95 olasılıkla bu aralıkta olduğu tahmin edilir.',
  genel_sartlar: 'ZMSS Genel Şartları: zorunlu trafik sigortası genel şartlarındaki hesap yöntemi (TRH-2010 tablosu, %1,65 iskonto).',
  yargitay: 'Yargıtay yöntemi: Yargıtay 4. Hukuk Dairesi uygulamasındaki hesap (gelirin her yıl artacağı varsayılır).',
};

function Term({ tip, children }) {
  return (
    <span className="inline-flex items-baseline gap-0.5">
      <span className="underline decoration-dotted decoration-[var(--text-subtle)] underline-offset-2 cursor-help" title={tip}>
        {children}
      </span>
      <span className="text-[10px] text-[var(--text-subtle)] cursor-help" title={tip} aria-label={tip} role="img">
        ⓘ
      </span>
    </span>
  );
}

function Collapsible({ title, count, defaultOpen = false, children }) {
  return (
    <details open={defaultOpen} className="group border border-[var(--border-default)] rounded-[4px] print-block">
      <summary className="cursor-pointer select-none list-none flex items-center justify-between gap-3 px-4 py-3 bg-[var(--bg-surface)] rounded-[4px]">
        <span className="font-serif-heading text-base text-[var(--text-primary)]">
          {title}
          {count !== undefined && <span className="ml-2 text-xs font-sans text-[var(--text-secondary)]">({count})</span>}
        </span>
        <span className="text-xs text-[var(--text-secondary)] group-open:rotate-180 transition-transform" aria-hidden="true">
          ▾
        </span>
      </summary>
      <div className="p-4 space-y-3">{children}</div>
    </details>
  );
}

// Sayıya iyelik eki: 30'u, 6'sı, 2'si, 1'i (son okunan sözcüğe göre)
const ONES_SUFFIX = ['', "'i", "'si", "'ü", "'ü", "'i", "'sı", "'si", "'i", "'u"];
const TENS_SUFFIX = ['', "'u", "'si", "'u", "'ı", "'si", "'ı", "'i", "'i", "'ı"];

function possessive(n) {
  if (n === 0) return "0'ı";
  if (n % 10) return `${n}${ONES_SUFFIX[n % 10]}`;
  if (n % 100) return `${n}${TENS_SUFFIX[(n % 100) / 10]}`;
  if (n % 1000) return `${n}'ü`;
  return `${n}'i`;
}

function outcomeSentence(dist) {
  if (!dist || dist.status !== 'ok' || !dist.probabilities) return null;
  const parts = Object.entries(dist.probabilities)
    .filter(([, p]) => p.count > 0)
    .sort((a, b) => b[1].count - a[1].count)
    .map(([key, p]) => `${possessive(p.count)} ${(OUTCOME_LABELS[key] || key).toLocaleLowerCase('tr-TR')}`);
  return `Benzer ${dist.sample_size} ilk derece kararının ${parts.join(', ')} ile sonuçlandı.`;
}

function formatPercentTR(value) {
  if (value === null || value === undefined) return '';
  return `%${(Number(value) * 100).toLocaleString('tr-TR', { maximumFractionDigits: 1 })}`;
}

function PrecedentFacts({ item }) {
  const rows = [];
  rows.push(['Sonuç', item.outcome ? OUTCOME_LABELS[item.outcome] || item.outcome : 'Karar metninden okunamadı', null]);
  if (item.plaintiff_fault !== undefined && item.plaintiff_fault !== null) {
    rows.push(['Davacı kusuru', formatPercentTR(item.plaintiff_fault), item.evidence?.plaintiff_fault]);
  }
  if (item.disability_rate !== undefined && item.disability_rate !== null) {
    rows.push(['Maluliyet', formatPercentTR(item.disability_rate), item.evidence?.disability_rate]);
  }
  if (item.injury_type) rows.push(['Yaralanma', item.injury_type, item.evidence?.injury_type]);
  Object.entries(item.awarded_items || {}).forEach(([key, amount]) => {
    rows.push([
      `Hükmedilen: ${AWARDED_ITEM_LABELS[key] || key}`,
      formatCurrencyTR(amount),
      item.evidence?.[`awarded_items.${key}`],
    ]);
  });
  return (
    <div className="space-y-2">
      <ul className="space-y-1.5 text-xs text-[var(--text-primary)]">
        {rows.map(([label, value, quote], idx) => (
          <li key={idx}>
            <span className="text-[var(--text-secondary)]">{label}:</span> <span className="font-medium">{value}</span>
            {quote && (
              <blockquote className="mt-0.5 border-l-2 border-[var(--border-default)] pl-2 text-[var(--text-secondary)] italic">
                “{quote}”
              </blockquote>
            )}
          </li>
        ))}
      </ul>
      {item.excerpt?.text && (
        <div className="text-xs">
          <div className="text-[var(--text-secondary)]">
            Olayınıza en çok benzeyen bölüm ({SECTION_LABELS[item.excerpt.section] || item.excerpt.section}):
          </div>
          <blockquote className="mt-0.5 border-l-2 border-[var(--border-default)] pl-2 text-[var(--text-primary)] leading-relaxed">
            “{item.excerpt.text}”
          </blockquote>
        </div>
      )}
      <DecisionText
        apiBaseUrl={API_BASE_URL}
        decisionId={item.decision_id}
        quotes={[item.excerpt?.text, ...Object.values(item.evidence || {})]}
      />
    </div>
  );
}

function PrecedentNotes({ notes, audit, kept }) {
  const dropped = (audit || []).filter((a) => /^ifade \d+:/.test(a)).length;
  if (!(notes || []).length && !dropped) return null;
  return (
    <div className="space-y-1.5">
      <h4 className="text-sm font-medium text-[var(--text-primary)]">Bu bölümle ilgili notlar</h4>
      <ul className="list-disc pl-5 space-y-1 text-xs text-[var(--text-secondary)] leading-relaxed">
        {(notes || []).map((n, idx) => (
          <li key={idx}>{n}</li>
        ))}
        {dropped > 0 && (
          <li>
            Dil modelinin yazdığı ifadelerden {dropped} tanesi karar metninde birebir doğrulanamadığı için özete
            alınmadı{kept ? `; ${kept} doğrulanmış ifade gösteriliyor` : ''}.
          </li>
        )}
      </ul>
    </div>
  );
}

function PrecedentSection({ analysis, notes, audit }) {
  if (!analysis) {
    return (
      <div className="space-y-3">
        <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 text-xs text-[var(--text-secondary)]">
          Emsal araması bu hesaplamada yapılamadı. Yalnızca girilen bilgilere dayalı hesap gösterilmektedir.
        </div>
        <PrecedentNotes notes={notes} audit={audit} kept={0} />
      </div>
    );
  }
  const dist = analysis.outcome_distribution;
  const all = analysis.precedents || [];
  const isAppeal = (item) => (item.court_level || '').startsWith('İstinaf');
  const precedents = all.filter((item) => !isAppeal(item));
  const appeals = all.filter(isAppeal);
  return (
    <div className="space-y-4">
      <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
        Girilen olaya en çok benzeyen {analysis.retrieved_decisions} karar bulundu
        {analysis.relaxed ? ' (seçilen dava türünde yeterli karar olmadığı için konu filtresi kaldırıldı)' : ''}.
        Aşağıdaki bilgiler kararların kendi metinlerinden alınmıştır; tutar hesabına katılmaz.
      </p>

      {analysis.summary && (
        <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-3">
          <h4 className="text-sm font-medium text-[var(--text-primary)]">Benzer kararlarda neler tespit edildi</h4>
          <p className="text-[11px] text-[var(--text-secondary)]">
            Aşağıdaki cümleler sizin davanızla ilgili değil, benzer kararlarda mahkemenin tespit ettikleridir.
            Her cümlenin dayandığı karar ve kararın kendi metninden alıntı altında verilmiştir.
          </p>
          {(analysis.statements || []).length > 0 ? (
            <ul className="space-y-1.5 text-xs text-[var(--text-primary)] leading-relaxed">
              {analysis.statements.map((st) => (
                <li key={st.number}>
                  <span className="text-[var(--text-secondary)]">
                    Bir kararda ({st.court_short}{st.year ? `, ${st.year}` : ''}):
                  </span>{' '}
                  {st.text} <span className="text-[var(--text-secondary)]">[{st.number}]</span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="text-xs text-[var(--text-primary)] leading-relaxed whitespace-pre-line">{analysis.summary}</div>
          )}
          <ol className="space-y-1.5 text-xs text-[var(--text-secondary)]">
            {(analysis.citations || []).map((c) => (
              <li key={c.number}>
                [{c.number}] {c.court} — {c.case_no} ({formatDateTR(c.date)}): “{c.quote}”
              </li>
            ))}
          </ol>
        </div>
      )}

      <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-2">
        <h4 className="text-sm font-medium text-[var(--text-primary)]">
          Benzer <Term tip={TERMS.ilk_derece}>ilk derece</Term> kararlarında sonuç dağılımı
        </h4>
        {dist && dist.status === 'ok' && dist.probabilities ? (
          <>
            <table className="w-full text-xs">
              <thead>
                <tr className="text-[var(--text-secondary)] text-left">
                  <th className="py-1 font-normal">Sonuç</th>
                  <th className="py-1 font-normal text-right">Karar</th>
                  <th className="py-1 font-normal text-right">Oran</th>
                  <th className="py-1 font-normal text-right">
                    <Term tip={TERMS.olasi_aralik}>Olası aralık</Term>
                  </th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(dist.probabilities).map(([key, p]) => (
                  <tr key={key} className="border-t border-[var(--border-default)]">
                    <td className="py-1.5">
                      {TERMS[key] ? <Term tip={TERMS[key]}>{OUTCOME_LABELS[key] || key}</Term> : OUTCOME_LABELS[key] || key}
                    </td>
                    <td className="py-1.5 text-right tabular-nums">{p.count}</td>
                    <td className="py-1.5 text-right tabular-nums">{formatPercentTR(p.proportion)}</td>
                    <td className="py-1.5 text-right tabular-nums">
                      {formatPercentTR(p.wilson_95_ci[0])} – {formatPercentTR(p.wilson_95_ci[1])}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-xs text-[var(--text-secondary)]">{outcomeSentence(dist)} Bu bir tahmin değildir.</p>
          </>
        ) : (
          <p className="text-xs text-[var(--text-secondary)]">{dist?.message || 'Sonuç dağılımı gösterilmiyor.'}</p>
        )}
      </div>

      {precedents.length > 0 && (
        <div className="space-y-3">
          <h4 className="text-sm font-medium text-[var(--text-primary)]">
            En benzer <Term tip={TERMS.ilk_derece}>ilk derece</Term> kararları (
            {Math.min(precedents.length, PRECEDENT_LIST_LIMIT)} / {precedents.length})
          </h4>
          {precedents.slice(0, PRECEDENT_LIST_LIMIT).map((item) => (
            <div
              key={item.decision_id}
              className="bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-2"
            >
              <div className="text-xs font-semibold text-[var(--text-primary)]">
                {item.court} — {item.case_no} ({formatDateTR(item.date)})
                <span className="ml-2 font-normal text-[var(--text-secondary)]">
                  <Term tip={item.court_level.startsWith('İstinaf') ? TERMS.istinaf : TERMS.ilk_derece}>
                    {item.court_level}
                  </Term>
                </span>
              </div>
              <PrecedentFacts item={item} />
            </div>
          ))}
        </div>
      )}

      {appeals.length > 0 && (
        <details className="border border-[var(--border-default)] rounded-[4px]">
          <summary className="cursor-pointer px-4 py-2.5 text-sm font-medium text-[var(--text-primary)]">
            Benzer <Term tip={TERMS.istinaf}>istinaf</Term> kararları ({Math.min(appeals.length, ISTINAF_LIST_LIMIT)} /{' '}
            {appeals.length})
          </summary>
          <div className="px-4 pb-4 space-y-3">
            <p className="text-xs text-[var(--text-secondary)]">
              Bu kararlar ilk derece kararına yapılan itirazın sonucunu gösterir; sonuç dağılımına katılmaz.
            </p>
            {appeals.slice(0, ISTINAF_LIST_LIMIT).map((item) => (
              <div key={item.decision_id} className="bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-2">
                <div className="text-xs font-semibold text-[var(--text-primary)]">
                  {item.court} — {item.case_no} ({formatDateTR(item.date)})
                </div>
                <PrecedentFacts item={item} />
              </div>
            ))}
          </div>
        </details>
      )}

      <PrecedentNotes notes={notes} audit={audit} kept={(analysis.citations || []).length} />
    </div>
  );
}

export default function App() {
  const [currentView, setCurrentView] = useState('landing'); // 'landing' | 'calculator'
  const { isDark, toggleTheme } = useTheme();

  useEffect(() => {
    document.title = 'Trafik Kazası Tazminat Hesaplama';
  }, []);

  const [formData, setFormData] = useState({
    case_type: 'yaralanma',
    narrative: '',
    include_summary: true,
    show_thinking: false,
    accident_type: '',
    victim_role: '',
    seatbelt_or_helmet: '',
    non_pecuniary_claim: '',
    age: '',
    gender: '',
    disability_rate: '',
    monthly_income: '',
    income_basis: '',
    plaintiff_fault: '',
    temporary_incapacity_months: '',
    accident_date: '',
  });

  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [progress, setProgress] = useState(null);

  const handleChange = (e) => {
    const { name, type, checked } = e.target;
    const value = type === 'checkbox' ? checked : e.target.value;

    if (name === 'victim_role' && value === 'yaya') {
      setFormData((prev) => ({
        ...prev,
        victim_role: value,
        seatbelt_or_helmet: '',
      }));
      return;
    }

    setFormData((prev) => ({
      ...prev,
      [name]: value,
    }));
  };

  const isDeathCase = formData.case_type === 'olum';

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!isDeathCase) {
      const requiredFields = [
        ['accident_date', 'Kaza tarihi'],
        ['accident_type', 'Kaza oluş türü'],
        ['case_type', 'Dava türü'],
        ['narrative', 'Olayın kısa anlatımı'],
        ['age', 'Kaza tarihindeki yaş'],
        ['gender', 'Cinsiyet'],
        ['monthly_income', 'Aylık gelir (TL)'],
        ['income_basis', 'Gelir esası'],
        ['disability_rate', 'Sürekli maluliyet oranı (%)'],
        ['temporary_incapacity_months', 'Geçici iş göremezlik (ay)'],
        ['non_pecuniary_claim', 'Manevi tazminat talebi (TL)'],
        ['victim_role', 'Kazadaki sıfat / konum'],
        ['plaintiff_fault', 'Davacı kusur oranı (%)'],
      ];
      if (formData.victim_role !== 'yaya') {
        requiredFields.push(['seatbelt_or_helmet', 'Emniyet kemeri / kask']);
      }

      const missingLabels = requiredFields
        .filter(([key]) => String(formData[key] ?? '').trim() === '')
        .map(([, label]) => label);

      if (missingLabels.length > 0) {
        setError(`Hesaplama yapılabilmesi için tüm alanlar doldurulmalıdır. Eksik alanlar: ${missingLabels.join(', ')}.`);
        setResult(null);
        setProgress(null);
        return;
      }

      if (!PLAINTIFF_FAULT_OPTIONS.includes(String(formData.plaintiff_fault))) {
        setError('Davacı kusur oranı yalnızca 0, 25, 50, 75 veya 100 olabilir.');
        setResult(null);
        setProgress(null);
        return;
      }
    }

    setLoading(true);
    setError(null);
    setResult(null);
    setProgress(initialProgress(Date.now()));

    let seatbeltVal = null;
    if (formData.victim_role !== 'yaya' && formData.seatbelt_or_helmet !== '') {
      seatbeltVal = formData.seatbelt_or_helmet === 'true';
    }

    const payload = {
      case_type: formData.case_type || null,
      narrative: formData.narrative.trim() || null,
      include_summary: formData.include_summary,
      show_thinking: DEV_MODE && formData.include_summary && formData.show_thinking,
      accident_type: formData.accident_type || null,
      victim_role: formData.victim_role || null,
      seatbelt_or_helmet: seatbeltVal,
      age: formData.age === '' ? null : Number(formData.age),
      gender: formData.gender || null,
      monthly_income: formData.monthly_income === '' ? null : Number(formData.monthly_income),
      income_basis: formData.income_basis || null,
      non_pecuniary_claim:
        formData.non_pecuniary_claim === '' ? null : Number(formData.non_pecuniary_claim),
      disability_rate:
        formData.disability_rate === '' ? null : Number(formData.disability_rate) / 100,
      plaintiff_fault:
        formData.plaintiff_fault === '' ? null : Number(formData.plaintiff_fault) / 100,
      temporary_incapacity_months:
        formData.temporary_incapacity_months === ''
          ? null
          : Number(formData.temporary_incapacity_months),
      accident_date: formData.accident_date || null,
    };

    try {
      await streamAnalysis(`${API_BASE_URL}/api/analyze/stream`, payload, (event) => {
        setProgress((prev) => (prev ? applyEvent(prev, event, Date.now()) : prev));
        if (event.type === 'result') setResult(event.data);
        if (event.type === 'error') setError(event.message);
      });
    } catch (err) {
      setProgress(null);
      setError(err.message || 'Hesaplama servisine bağlanırken bir hata oluştu.');
    } finally {
      setLoading(false);
    }
  };

  const handlePrint = () => {
    document.querySelectorAll('details').forEach((d) => d.setAttribute('open', ''));
    window.print();
  };

  const comp = result?.calculation_results?.compensation;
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
  const todayFormatted = new Date().toLocaleDateString('tr-TR');

  return (
    <div className="min-h-screen bg-[var(--bg-page)] text-[var(--text-primary)] flex flex-col transition-colors duration-200">
      {/* Üst Başlık Çubuğu */}
      <header className="border-b border-[var(--border-default)] bg-[var(--bg-page)] no-print transition-colors duration-200">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 py-4 flex items-center justify-between gap-3">
          <div>
            <button
              type="button"
              onClick={() => setCurrentView('landing')}
              className="text-left focus:outline-none cursor-pointer"
            >
              <span className="font-serif-heading text-lg text-[var(--text-primary)] tracking-tight block">
                Trafik Kazası Bedensel Zarar Hesaplama
              </span>
              <span className="text-xs text-[var(--text-secondary)]">
                TRH-2010 Yaşam Tablosu, ZMSS Genel Şartları ve Yargıtay Aktüerya Esasları
              </span>
            </button>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={toggleTheme}
              aria-label={isDark ? 'Aydınlık moda geç' : 'Karanlık moda geç'}
              aria-pressed={isDark}
              title={isDark ? 'Aydınlık moda geç' : 'Karanlık moda geç'}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface-hover)] px-2.5 py-1.5 border border-[var(--border-default)] rounded-[4px] bg-[var(--bg-surface)] transition-colors cursor-pointer"
            >
              {isDark ? <Sun className="w-3.5 h-3.5" aria-hidden="true" /> : <Moon className="w-3.5 h-3.5" aria-hidden="true" />}
              <span className="hidden sm:inline">{isDark ? 'Aydınlık Mod' : 'Karanlık Mod'}</span>
            </button>
            {currentView === 'calculator' && (
              <button
                type="button"
                onClick={() => setCurrentView('landing')}
                className="text-xs font-medium text-[var(--accent)] hover:underline px-3 py-1.5 border border-[var(--border-default)] rounded-[4px] bg-[var(--bg-surface)] cursor-pointer"
              >
                Giriş Sayfasına Dön
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Yazdırma / PDF Başlığı */}
      <div className="hidden print:block border-b border-[var(--border-default)] pb-4 mb-6">
        <div className="flex items-baseline justify-between">
          <div>
            <h1 className="font-serif-heading text-xl text-[var(--text-primary)]">
              Hesaplama özeti (PDF)
            </h1>
            <p className="text-xs text-[var(--text-secondary)] mt-1">
              Trafik Kazası Bedensel Zarar Ön Hesaplama Dökümü
            </p>
          </div>
          <div className="text-right text-xs text-[var(--text-secondary)] tabular-nums">
            <div>Düzenleme Tarihi: {todayFormatted}</div>
            <div>Dayanak: TRH-2010 / 6098 s. TBK / 2918 s. KTK</div>
          </div>
        </div>
      </div>

      {/* EKRAN 1: AÇILIŞ SAYFASI */}
      {currentView === 'landing' && (
        <main className="flex-1 max-w-3xl mx-auto w-full px-4 sm:px-6 py-12 sm:py-16 space-y-12 no-print">
          <section className="space-y-4 border-b border-[var(--border-default)] pb-10">
            <h1 className="font-serif-heading text-2xl sm:text-3xl text-[var(--text-primary)] leading-snug">
              Trafik Kazası Bedensel Tazminat Ön Hesaplama Aracı
            </h1>
            <p className="text-sm sm:text-base text-[var(--text-secondary)] leading-relaxed">
              Yaralanmalı trafik kazalarında maluliyet, geçici iş göremezlik ve yargılama gideri
              kalemlerini aktüeryal esaslara göre hesaplayan ön değerlendirme aracıdır.
            </p>
            <div className="pt-2">
              <button
                type="button"
                onClick={() => setCurrentView('calculator')}
                className="inline-flex items-center justify-center px-5 py-2.5 text-sm font-medium text-[#FFFFFF] bg-[var(--accent-solid)] hover:bg-[var(--accent-solid-hover)] rounded-[4px] transition-colors cursor-pointer"
              >
                Hesaplama Formuna Geç
              </button>
            </div>
          </section>

          {/* 3 Adımlı Nasıl Çalışır */}
          <section className="space-y-4">
            <h2 className="font-serif-heading text-lg text-[var(--text-primary)]">Nasıl çalışır?</h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-1.5">
                <div className="text-xs font-semibold text-[var(--accent)] tabular-nums">Adım 1</div>
                <div className="text-sm font-semibold text-[var(--text-primary)]">Olay ve Kişi Bilgileri</div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                  Kaza tarihi, mağdurun yaşı, cinsiyeti, gelir durumu ve kusur oranı forma girilir.
                </p>
              </div>
              <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-1.5">
                <div className="text-xs font-semibold text-[var(--accent)] tabular-nums">Adım 2</div>
                <div className="text-sm font-semibold text-[var(--text-primary)]">Aktüeryal Hesaplama</div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                  TRH-2010 bakiye ömür tablosu, ZMSS Genel Şartları ve Yargıtay esaslarıyla zarar
                  kalemleri hesaplanır.
                </p>
              </div>
              <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-1.5">
                <div className="text-xs font-semibold text-[var(--accent)] tabular-nums">Adım 3</div>
                <div className="text-sm font-semibold text-[var(--text-primary)]">Kalem Dökümü ve Özet</div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                  Tazminat kalemleri, harç tutarları ve yasal dayanaklar tablo halinde görüntülenir.
                </p>
              </div>
            </div>
          </section>

          {/* Kapsam ve Sınırlar */}
          <section className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-5 space-y-2.5">
            <h2 className="font-serif-heading text-base text-[var(--text-primary)]">Kapsam ve sınırlar</h2>
            <ul className="list-disc pl-5 space-y-1.5 text-xs sm:text-sm text-[var(--text-secondary)] leading-relaxed">
              <li>
                Bu araç yalnızca <strong className="text-[var(--text-primary)] font-medium">yaralanmalı (bedensel zarar)</strong> trafik kazaları için ön hesaplama yapar; <strong className="text-[var(--text-primary)] font-medium">ölümlü kazalar ve destekten yoksun kalma tazminatı</strong> kapsam dışındadır.
              </li>
              <li>
                Sistem <strong className="text-[var(--text-primary)] font-medium">dava açma tavsiyesi veya kazanma olasılığı üretmez</strong>; sonuçlar resmi bilirkişi raporu yerine geçmez.
              </li>
              <li>
                Hesaplama yapılabilmesi için formdaki tüm alanların eksiksiz doldurulması
                zorunludur; davacı kusur oranı yalnızca %0, %25, %50, %75 veya %100 olarak seçilir.
              </li>
            </ul>
          </section>
        </main>
      )}

      {/* EKRAN 2 & 3: FORM VE SONUÇ RAPORU */}
      {currentView === 'calculator' && (
        <main className="flex-1 max-w-5xl mx-auto w-full px-4 sm:px-6 py-8 space-y-10 print-container">
          {/* FORM BÖLÜMÜ (4 Başlıklı Yapı) */}
          <section className="space-y-6 no-print">
            <div className="border-b border-[var(--border-default)] pb-3">
              <h1 className="font-serif-heading text-xl text-[var(--text-primary)]">
                Hesaplama Parametreleri
              </h1>
              <p className="text-xs text-[var(--text-secondary)] mt-1">
                Hesaplama yapılabilmesi için tüm alanların eksiksiz doldurulması zorunludur.
              </p>
            </div>

            <form onSubmit={handleSubmit} className="space-y-6">
              {/* Bölüm 1: Kaza */}
              <fieldset className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-5 space-y-4">
                <legend className="px-2 font-serif-heading text-base text-[var(--text-primary)]">
                  1. Kaza Bilgileri
                </legend>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
                  <div>
                    <label
                      htmlFor="accident_date"
                      className="block text-sm font-medium text-[var(--text-primary)]"
                    >
                      Kaza tarihi
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      Olayın meydana geldiği tarih (asgari ücret ve dönem hesabı için kullanılır).
                    </p>
                    <input
                      id="accident_date"
                      type="date"
                      name="accident_date"
                      required={!isDeathCase}
                      value={formData.accident_date}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)] tabular-nums"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="accident_type"
                      className="block text-sm font-medium text-[var(--text-primary)]"
                    >
                      Kaza oluş türü
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      Kaza tespit tutanağındaki temel çarpışma veya olay sınıfı.
                    </p>
                    <select
                      id="accident_type"
                      name="accident_type"
                      required={!isDeathCase}
                      value={formData.accident_type}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)]"
                    >
                      <option value="">Seçiniz</option>
                      <option value="carpisma">Araçların Çarpışması</option>
                      <option value="yaya_carpmasi">Yayaya Çarpma</option>
                      <option value="tek_tarafli">Tek Taraflı Kaza</option>
                      <option value="park_halindeki_arac">Park Halindeki Araca Çarpma</option>
                      <option value="diger">Diğer</option>
                    </select>
                  </div>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
                  <div>
                    <label htmlFor="case_type" className="block text-sm font-medium text-[var(--text-primary)]">
                      Dava türü
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      Emsal araması bu türdeki kararlarla sınırlandırılır.
                    </p>
                    <select
                      id="case_type"
                      name="case_type"
                      required
                      value={formData.case_type}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)]"
                    >
                      <option value="yaralanma">Yaralanmalı kaza</option>
                      <option value="olum">Ölümlü kaza (bu sürümde kapsam dışı)</option>
                    </select>
                  </div>
                </div>
                {isDeathCase && (
                  <div className="bg-[var(--warning-bg)] border border-[var(--warning-border)] rounded-[4px] p-3 text-xs text-[var(--warning-text)]">
                    Ölümlü trafik kazaları (destekten yoksun kalma tazminatı) bu sürümde kapsam dışıdır.
                    Diğer alanları doldurmadan devam edebilir veya yaralanmalı kaza seçerek hesaplama
                    yapabilirsiniz.
                  </div>
                )}
                <div>
                  <label htmlFor="narrative" className="block text-sm font-medium text-[var(--text-primary)]">
                    Olayın kısa anlatımı
                  </label>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                    Kazanın nasıl olduğu, yaralanma ve kusur durumu. Benzer kararlar bu metne göre aranır;
                    kişisel bilgi (ad, plaka, T.C. kimlik no) yazmayınız.
                  </p>
                  <textarea
                    id="narrative"
                    name="narrative"
                    rows={4}
                    maxLength={5000}
                    required={!isDeathCase}
                    value={formData.narrative}
                    onChange={handleChange}
                    className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)]"
                  />
                </div>
                <label className="flex items-start gap-2 text-xs text-[var(--text-secondary)]">
                  <input
                    type="checkbox"
                    name="include_summary"
                    checked={formData.include_summary}
                    onChange={handleChange}
                    className="mt-0.5"
                  />
                  <span>
                    Emsallerden kaynaklı özet üret (yerel dil modeliyle bir iki dakika sürebilir; tutarlar
                    bundan etkilenmez).
                  </span>
                </label>
                {DEV_MODE && formData.include_summary && (
                  <label className="flex items-start gap-2 text-xs text-[var(--text-secondary)] pl-5">
                    <input
                      type="checkbox"
                      name="show_thinking"
                      checked={formData.show_thinking}
                      onChange={handleChange}
                      className="mt-0.5"
                    />
                    <span>
                      Geliştirici: modelin düşünme metnini göster (özeti 1-3 dakika uzatır; metin doğrulanmaz).
                    </span>
                  </label>
                )}
              </fieldset>

              {/* Bölüm 2: Kişi ve Gelir */}
              <fieldset className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-5 space-y-4">
                <legend className="px-2 font-serif-heading text-base text-[var(--text-primary)]">
                  2. Kişi ve Gelir Bilgileri
                </legend>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
                  <div>
                    <label htmlFor="age" className="block text-sm font-medium text-[var(--text-primary)]">
                      Kaza tarihindeki yaş
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      TRH-2010 bakiye ömür ve aktif/pasif devre süresi için tam yıl.
                    </p>
                    <input
                      id="age"
                      type="number"
                      name="age"
                      min="0"
                      max="120"
                      required={!isDeathCase}
                      value={formData.age}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)] tabular-nums"
                    />
                  </div>

                  <div>
                    <label htmlFor="gender" className="block text-sm font-medium text-[var(--text-primary)]">
                      Cinsiyet
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      TRH-2010 kadın ve erkek yaşam süresi katsayıları farklıdır.
                    </p>
                    <select
                      id="gender"
                      name="gender"
                      required={!isDeathCase}
                      value={formData.gender}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)]"
                    >
                      <option value="">Seçiniz</option>
                      <option value="E">Erkek</option>
                      <option value="K">Kadın</option>
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor="monthly_income"
                      className="block text-sm font-medium text-[var(--text-primary)]"
                    >
                      Aylık gelir (TL)
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      Belgelenebilir aylık kazanç tutarı.
                    </p>
                    <input
                      id="monthly_income"
                      type="number"
                      name="monthly_income"
                      min="0"
                      step="0.01"
                      required={!isDeathCase}
                      value={formData.monthly_income}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)] tabular-nums"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="income_basis"
                      className="block text-sm font-medium text-[var(--text-primary)]"
                    >
                      Gelir esası
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      Girilen aylık tutarın net veya brüt olma durumu.
                    </p>
                    <select
                      id="income_basis"
                      name="income_basis"
                      required={!isDeathCase}
                      value={formData.income_basis}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)]"
                    >
                      <option value="">Seçiniz</option>
                      <option value="net">Net Gelir</option>
                      <option value="brut">Brüt Gelir</option>
                    </select>
                  </div>
                </div>
              </fieldset>

              {/* Bölüm 3: Yaralanma ve Masraflar */}
              <fieldset className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-5 space-y-4">
                <legend className="px-2 font-serif-heading text-base text-[var(--text-primary)]">
                  3. Yaralanma ve Masraf Bilgileri
                </legend>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
                  <div>
                    <label
                      htmlFor="disability_rate"
                      className="block text-sm font-medium text-[var(--text-primary)]"
                    >
                      Sürekli maluliyet oranı (%)
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      Sağlık kurulu raporundaki iş gücü kaybı yüzdesi (0–100).
                    </p>
                    <input
                      id="disability_rate"
                      type="number"
                      name="disability_rate"
                      min="0"
                      max="100"
                      step="0.1"
                      required={!isDeathCase}
                      value={formData.disability_rate}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)] tabular-nums"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="temporary_incapacity_months"
                      className="block text-sm font-medium text-[var(--text-primary)]"
                    >
                      Geçici iş göremezlik (ay)
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      İyileşme süresince çalışılamayan toplam ay sayısı.
                    </p>
                    <input
                      id="temporary_incapacity_months"
                      type="number"
                      name="temporary_incapacity_months"
                      min="0"
                      max="120"
                      step="0.5"
                      required={!isDeathCase}
                      value={formData.temporary_incapacity_months}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)] tabular-nums"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="non_pecuniary_claim"
                      className="block text-sm font-medium text-[var(--text-primary)]"
                    >
                      Manevi tazminat talebi (TL)
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      Talep edilen manevi tazminat tutarı (talep yoksa 0 giriniz).
                    </p>
                    <input
                      id="non_pecuniary_claim"
                      type="number"
                      name="non_pecuniary_claim"
                      min="0"
                      step="0.01"
                      required={!isDeathCase}
                      value={formData.non_pecuniary_claim}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)] tabular-nums"
                    />
                  </div>
                </div>
              </fieldset>

              {/* Bölüm 4: Kusur ve Poliçe */}
              <fieldset className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-5 space-y-4">
                <legend className="px-2 font-serif-heading text-base text-[var(--text-primary)]">
                  4. Kusur ve Konum Bilgileri
                </legend>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
                  <div>
                    <label
                      htmlFor="victim_role"
                      className="block text-sm font-medium text-[var(--text-primary)]"
                    >
                      Kazadaki sıfat / konum
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      Zarar görenin olay anındaki konumu (sürücü, yolcu, yaya).
                    </p>
                    <select
                      id="victim_role"
                      name="victim_role"
                      required={!isDeathCase}
                      value={formData.victim_role}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)]"
                    >
                      <option value="">Seçiniz</option>
                      <option value="surucu">Sürücü</option>
                      <option value="yolcu">Yolcu (Araç İçi)</option>
                      <option value="yaya">Yaya</option>
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor="plaintiff_fault"
                      className="block text-sm font-medium text-[var(--text-primary)]"
                    >
                      Davacı kusur oranı (%)
                    </label>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                      Zarar görenin kazadaki kendi kusur yüzdesi (yalnızca 0, 25, 50, 75 veya 100).
                    </p>
                    <select
                      id="plaintiff_fault"
                      name="plaintiff_fault"
                      required={!isDeathCase}
                      value={formData.plaintiff_fault}
                      onChange={handleChange}
                      className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)] tabular-nums"
                    >
                      <option value="">Seçiniz</option>
                      {PLAINTIFF_FAULT_OPTIONS.map((rate) => (
                        <option key={rate} value={rate}>
                          %{rate}
                        </option>
                      ))}
                    </select>
                  </div>

                  {formData.victim_role !== 'yaya' && (
                    <div>
                      <label
                        htmlFor="seatbelt_or_helmet"
                        className="block text-sm font-medium text-[var(--text-primary)]"
                      >
                        Emniyet kemeri / kask
                      </label>
                      <p className="text-xs text-[var(--text-secondary)] mt-0.5 mb-1.5">
                        Kaza sırasında koruyucu ekipman kullanımı bilgisi.
                      </p>
                      <select
                        id="seatbelt_or_helmet"
                        name="seatbelt_or_helmet"
                        required={!isDeathCase}
                        value={formData.seatbelt_or_helmet}
                        onChange={handleChange}
                        className="w-full bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] px-3 py-2 text-sm text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent)]"
                      >
                        <option value="">Seçiniz</option>
                        <option value="true">Takılıydı</option>
                        <option value="false">Takılı Değildi</option>
                      </select>
                    </div>
                  )}
                </div>
              </fieldset>

              <div className="flex items-center justify-end pt-1">
                <button
                  type="submit"
                  disabled={loading}
                  className="px-6 py-2.5 text-sm font-medium text-[#FFFFFF] bg-[var(--accent-solid)] hover:bg-[var(--accent-solid-hover)] disabled:opacity-50 rounded-[4px] transition-colors cursor-pointer"
                >
                  {loading ? 'Hesaplanıyor, emsaller aranıyor...' : 'Tazminat Hesapla'}
                </button>
              </div>
            </form>
          </section>

          {progress && <AnalysisProgress progress={progress} />}

          {/* HATA MESAJI */}
          {error && (
            <div className="bg-[var(--warning-bg)] border border-[var(--border-default)] rounded-[4px] p-4 text-sm text-[var(--warning-text)] no-print">
              <strong className="font-semibold">İşlem Hatası:</strong> {error}
            </div>
          )}

          {/* SONUÇ RAPORU BÖLÜMÜ (Rapor Düzeni) */}
          {result && comp && (
            <section className="space-y-8 pt-4 border-t border-[var(--border-default)]">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 no-print">
                <div>
                  <h2 className="font-serif-heading text-xl text-[var(--text-primary)]">
                    Hesaplama Sonuç Raporu
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    Aşağıdaki döküm girilen parametrelere göre oluşturulan ön hesaplama özetidir.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handlePrint}
                  className="px-4 py-2 text-xs font-medium text-[var(--accent)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-hover)] border border-[var(--border-default)] rounded-[4px] transition-colors cursor-pointer self-start sm:self-auto"
                >
                  Hesaplama özeti (PDF)
                </button>
              </div>

              {result.status === 'kapsam_disi' && (
                <div className="bg-[var(--warning-bg)] border border-[var(--warning-border)] rounded-[4px] p-4 text-xs text-[var(--warning-text)] print-block">
                  {result.message}
                </div>
              )}

              {/* Motor Doğrulama Hataları */}
              {engineErrors.length > 0 && (
                <div className="bg-[var(--warning-bg)] border border-[var(--warning-border)] rounded-[4px] p-4 space-y-2 text-[var(--warning-text)] print-block">
                  <h3 className="font-serif-heading text-sm text-[var(--warning-text)]">
                    Hesap yapılamadı: girilen bilgileri kontrol edin
                  </h3>
                  <ul className="list-disc pl-5 space-y-1 text-xs leading-relaxed">
                    {engineErrors.map((errMsg, idx) => (
                      <li key={idx}>{errMsg}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Sonuç özeti */}
              {engineErrors.length === 0 && result.status !== 'kapsam_disi' && (
                <div className="border border-[var(--accent)] rounded-[4px] p-5 space-y-4 print-block">
                  <h3 className="font-serif-heading text-lg text-[var(--text-primary)]">Sonuç özeti</h3>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                    <div>
                      <div className="text-xs text-[var(--text-secondary)]">Tahmini net maddi tazminat</div>
                      <div className="text-xl font-semibold text-[var(--accent)] tabular-nums mt-0.5">
                        {formatCurrencyTR(comp.net_total)}
                      </div>
                      <div className="text-[11px] text-[var(--text-secondary)] mt-0.5">{formatRuleVersion(comp.rule_version)}</div>
                    </div>
                    {methodRange && (
                      <div>
                        <div className="text-xs text-[var(--text-secondary)]">İki yöntemle hesaplanan aralık</div>
                        <div className="text-base font-medium text-[var(--text-primary)] tabular-nums mt-0.5">
                          {formatCurrencyTR(methodRange[0])} – {formatCurrencyTR(methodRange[1])}
                        </div>
                        <div className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                          <Term tip={TERMS.genel_sartlar}>Genel Şartlar</Term> ve{' '}
                          <Term tip={TERMS.yargitay}>Yargıtay</Term> yöntemleri
                        </div>
                      </div>
                    )}
                    {costs?.total_upfront_costs !== undefined && (
                      <div>
                        <div className="text-xs text-[var(--text-secondary)]">Dava açılırken ödenecek tahmini masraf</div>
                        <div className="text-base font-medium text-[var(--text-primary)] tabular-nums mt-0.5">
                          {formatCurrencyTR(costs.total_upfront_costs)}
                        </div>
                        <div className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                          Başvurma harcı, peşin harç ve tahmini bilirkişi ücreti. Peşin harç, dava değeri olarak
                          hesaplanan tutarın tamamı alınarak bulundu.
                        </div>
                      </div>
                    )}
                  </div>
                  <div className="text-xs text-[var(--text-primary)] leading-relaxed border-t border-[var(--border-default)] pt-3 space-y-1">
                    {Number(comp.excess_over_limit) > 0 && (
                      <p>
                        Zorunlu trafik sigortasının kişi başı teminat limiti {formatCurrencyTR(comp.policy_limit)}.
                        Sigorta şirketinden istenebilecek en yüksek tutar{' '}
                        <span className="tabular-nums">{formatCurrencyTR(comp.insurer_payable)}</span>; aşan{' '}
                        <span className="tabular-nums">{formatCurrencyTR(comp.excess_over_limit)}</span> için araç
                        işleteni ve sürücü sorumludur.
                      </p>
                    )}
                    {precedentLine && <p>{precedentLine}</p>}
                    {warningGroups.hesap.length > 0 && (
                      <p className="text-[var(--text-secondary)]">
                        Hesapta {warningGroups.hesap.length} varsayım veya kontrol notu var; aşağıda listelenmiştir.
                      </p>
                    )}
                  </div>
                </div>
              )}

              {warningGroups.hesap.length > 0 && (
                <Collapsible title="Hesapta yapılan varsayımlar ve kontrol edilecekler" count={warningGroups.hesap.length} defaultOpen>
                  <ul className="list-disc pl-5 space-y-1.5 text-xs text-[var(--warning-text)] leading-relaxed">
                    {warningGroups.hesap.map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                </Collapsible>
              )}

              {engineErrors.length === 0 && result.status !== 'kapsam_disi' && (
                <Collapsible title="Tazminat hesabı ayrıntısı" defaultOpen>
                <div className="overflow-x-auto border border-[var(--border-default)] rounded-[4px]">
                  <table className="w-full text-left border-collapse text-xs sm:text-sm">
                    <thead>
                      <tr className="bg-[var(--bg-surface)] border-b border-[var(--border-default)] text-[var(--text-primary)]">
                        <th className="py-2.5 px-4 font-semibold">Zarar Kalemi</th>
                        <th className="py-2.5 px-4 font-semibold">Hukuki / Aktüeryal Dayanak</th>
                        <th className="py-2.5 px-4 font-semibold text-right">Hesaplanan Tutar</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-default)]">
                      <tr>
                        <td className="py-3 px-4 font-medium text-[var(--text-primary)]">
                          Sürekli İş Göremezlik (Kalıcı Maluliyet)
                        </td>
                        <td className="py-3 px-4 text-xs text-[var(--text-secondary)]">
                          TBK m. 54/3 — {formatRuleVersion(comp.rule_version)}
                        </td>
                        <td className="py-3 px-4 text-right font-medium text-[var(--text-primary)] tabular-nums">
                          {formatCurrencyTR(comp.items?.permanent_disability?.amount)}
                        </td>
                      </tr>
                      <tr>
                        <td className="py-3 px-4 font-medium text-[var(--text-primary)]">
                          Geçici İş Göremezlik Tazminatı
                        </td>
                        <td className="py-3 px-4 text-xs text-[var(--text-secondary)]">
                          TBK m. 54/2, Tedavi ve İyileşme Süresi Gelir Kaybı Esası
                        </td>
                        <td className="py-3 px-4 text-right font-medium text-[var(--text-primary)] tabular-nums">
                          {caseSummary.temporary_incapacity_months === null ||
                          caseSummary.temporary_incapacity_months === undefined
                            ? <span className="text-[var(--text-secondary)] font-normal">Girilmedi</span>
                            : formatCurrencyTR(comp.items?.temporary_disability?.amount)}
                        </td>
                      </tr>
                      {caseSummary.non_pecuniary_claim !== null &&
                        caseSummary.non_pecuniary_claim !== undefined &&
                        Number(caseSummary.non_pecuniary_claim) > 0 && (
                          <tr>
                            <td className="py-3 px-4 font-medium text-[var(--text-primary)]">
                              Manevi Tazminat Talebi (Kullanıcı Beyanı)
                            </td>
                            <td className="py-3 px-4 text-xs text-[var(--text-secondary)]">
                              TBK m. 56 (Hâkimin takdir yetkisine tabidir; aktüeryal hesaba dahil değildir)
                            </td>
                            <td className="py-3 px-4 text-right font-medium text-[var(--text-secondary)] tabular-nums">
                              {formatCurrencyTR(caseSummary.non_pecuniary_claim)}
                            </td>
                          </tr>
                        )}
                      <tr className="bg-[var(--bg-surface)] font-semibold text-[var(--text-primary)]">
                        <td className="py-3 px-4" colSpan={2}>
                          Toplam Hesaplanan Net Maddi Tazminat
                        </td>
                        <td className="py-3 px-4 text-right text-[var(--accent)] tabular-nums">
                          {formatCurrencyTR(comp.net_total)}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                {methodComparison && Object.keys(methodComparison).length > 0 && (
                  <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 space-y-2 text-xs">
                    <div className="font-semibold text-[var(--text-primary)]">
                      Yöntem Karşılaştırması (Net Maddi Tazminat)
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      {Object.entries(methodComparison).map(([key, detail]) => (
                        <div
                          key={key}
                          className="bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px] p-3 flex items-center justify-between gap-2"
                        >
                          <span className="text-[var(--text-secondary)]">
                            <Term tip={TERMS[key] || ''}>{METHOD_COMPARISON_LABELS[key] || key}</Term>
                          </span>
                          <span className="font-semibold text-[var(--text-primary)] tabular-nums">
                            {formatCurrencyTR(detail?.net_total)}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
                </Collapsible>
              )}

              {costs && Object.keys(costs).length > 0 && (
                <Collapsible title="Yargılama giderleri ve harçlar">
                  <div className="overflow-x-auto border border-[var(--border-default)] rounded-[4px]">
                    <table className="w-full text-left border-collapse text-xs sm:text-sm">
                      <thead>
                        <tr className="bg-[var(--bg-surface)] border-b border-[var(--border-default)] text-[var(--text-primary)]">
                          <th className="py-2.5 px-4 font-semibold">Gider Kalemi</th>
                          <th className="py-2.5 px-4 font-semibold">Dayanak</th>
                          <th className="py-2.5 px-4 font-semibold text-right">Tutar</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--border-default)]">
                        <tr>
                          <td className="py-2.5 px-4 text-[var(--text-primary)]">Başvurma Harcı</td>
                          <td className="py-2.5 px-4 text-xs text-[var(--text-secondary)]">
                            492 sayılı Harçlar Kanunu Tarifesi
                          </td>
                          <td className="py-2.5 px-4 text-right tabular-nums">
                            {formatCurrencyTR(costs.basvurma_harci)}
                          </td>
                        </tr>
                        <tr>
                          <td className="py-2.5 px-4 text-[var(--text-primary)]">Peşin Karar ve İlam Harcı</td>
                          <td className="py-2.5 px-4 text-xs text-[var(--text-secondary)]">
                            Nispi Harç Oranı (Binde 68,31'in 1/4'ü)
                          </td>
                          <td className="py-2.5 px-4 text-right tabular-nums">
                            {formatCurrencyTR(costs.pesin_harc)}
                          </td>
                        </tr>
                        {costs.bilirkisi_ucreti !== undefined && (
                          <tr>
                            <td className="py-2.5 px-4 text-[var(--text-primary)]">Bilirkişi Ücreti (tahmini)</td>
                            <td className="py-2.5 px-4 text-xs text-[var(--text-secondary)]">
                              Kesin tutarı mahkeme belirler
                            </td>
                            <td className="py-2.5 px-4 text-right tabular-nums">
                              {formatCurrencyTR(costs.bilirkisi_ucreti)}
                            </td>
                          </tr>
                        )}
                        <tr className="bg-[var(--bg-surface)] font-semibold">
                          <td className="py-2.5 px-4 text-[var(--text-primary)]" colSpan={2}>
                            Dava Açılırken Ödenecek Toplam
                          </td>
                          <td className="py-2.5 px-4 text-right text-[var(--text-primary)] tabular-nums">
                            {formatCurrencyTR(costs.total_upfront_costs)}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </Collapsible>
              )}

              {result.status !== 'kapsam_disi' && (
                <Collapsible title="Emsal kararlar" defaultOpen>
                  <PrecedentSection
                    analysis={result?.precedent_analysis}
                    notes={warningGroups.emsal}
                    audit={warningGroups.denetim}
                  />
                </Collapsible>
              )}

              <Collapsible title="Girdi özeti">
                <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4">
                  <dl className="grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-3 text-xs">
                    <div>
                      <dt className="text-[var(--text-secondary)]">Kaza Tarihi</dt>
                      <dd className="font-medium text-[var(--text-primary)] mt-0.5 tabular-nums">
                        {formatDateTR(caseSummary.accident_date)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--text-secondary)]">Kaza Türü</dt>
                      <dd className="font-medium text-[var(--text-primary)] mt-0.5">
                        {ACCIDENT_TYPE_LABELS[caseSummary.accident_type] || 'Belirtilmedi'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--text-secondary)]">Kazadaki Konum</dt>
                      <dd className="font-medium text-[var(--text-primary)] mt-0.5">
                        {VICTIM_ROLE_LABELS[caseSummary.victim_role] || 'Belirtilmedi'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--text-secondary)]">Yaş / Cinsiyet</dt>
                      <dd className="font-medium text-[var(--text-primary)] mt-0.5 tabular-nums">
                        {caseSummary.age !== null && caseSummary.age !== undefined
                          ? `${caseSummary.age} yaş`
                          : 'Belirtilmedi'}{' '}
                        /{' '}
                        {GENDER_LABELS[caseSummary.gender] || 'Belirtilmedi'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--text-secondary)]">Aylık Gelir</dt>
                      <dd className="font-medium text-[var(--text-primary)] mt-0.5 tabular-nums">
                        {caseSummary.monthly_income !== null &&
                        caseSummary.monthly_income !== undefined
                          ? `${formatCurrencyTR(caseSummary.monthly_income)} (${
                              INCOME_BASIS_LABELS[caseSummary.income_basis] || 'Belirtilmedi'
                            })`
                          : 'Belirtilmedi'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--text-secondary)]">Maluliyet Oranı</dt>
                      <dd className="font-medium text-[var(--text-primary)] mt-0.5 tabular-nums">
                        {caseSummary.disability_rate !== null &&
                        caseSummary.disability_rate !== undefined
                          ? `%${(Number(caseSummary.disability_rate) * 100).toLocaleString('tr-TR')}`
                          : 'Belirtilmedi'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--text-secondary)]">Geçici İş Göremezlik</dt>
                      <dd className="font-medium text-[var(--text-primary)] mt-0.5 tabular-nums">
                        {caseSummary.temporary_incapacity_months !== null &&
                        caseSummary.temporary_incapacity_months !== undefined
                          ? `${Number(caseSummary.temporary_incapacity_months).toLocaleString('tr-TR')} ay`
                          : 'Belirtilmedi'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[var(--text-secondary)]">Davacı Kusur Oranı</dt>
                      <dd className="font-medium text-[var(--text-primary)] mt-0.5 tabular-nums">
                        {caseSummary.plaintiff_fault !== null &&
                        caseSummary.plaintiff_fault !== undefined
                          ? `%${(Number(caseSummary.plaintiff_fault) * 100).toLocaleString('tr-TR')}`
                          : 'Belirtilmedi'}
                      </dd>
                    </div>
                  </dl>
                </div>
              </Collapsible>

              <Collapsible title="Hesabın dayanakları ve bilgilendirme">
                <div className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-4 text-xs text-[var(--text-secondary)] leading-relaxed space-y-2">
                  <p>
                    <strong className="text-[var(--text-primary)] font-medium">
                      Uygulanan Yöntem ve Mevzuat:
                    </strong>{' '}
                    Hesaplamada 6098 sayılı TBK m. 54 ve 2918 sayılı KTK çerçevesinde{' '}
                    <strong className="text-[var(--text-primary)] font-medium">
                      {formatRuleVersion(comp.rule_version)}
                    </strong>{' '}
                    esas alınmıştır.
                    {comp.disability_regulation && (
                      <>
                        {' '}
                        Maluliyet tespit mevzuatı: {comp.disability_regulation}.
                      </>
                    )}
                    {comp.parameter_version && (
                      <>
                        {' '}
                        (Parametre sürümü: {comp.parameter_version})
                      </>
                    )}
                  </p>
                  <p>
                    <strong className="text-[var(--text-primary)] font-medium">Bilgilendirme Niteliği:</strong>{' '}
                    Bu döküm yalnızca girilen beyan verilerine dayalı teknik bir ön hesaplama
                    özetidir; kesin hüküm veya resmî adli bilirkişi raporu niteliği taşımaz. Nihai
                    tazminat tutarı yargılama sürecinde alınacak kusur ve sağlık kurulu raporlarıyla
                    belirlenir.
                  </p>
                </div>
              </Collapsible>
            </section>
          )}
        </main>
      )}
    </div>
  );
}