import { useEffect, useRef, useState } from 'react';

const SECTION_TITLES = { olay: 'Olay', gerekce: 'Gerekçe', hukum: 'Hüküm' };
const MIN_QUOTE_WORDS = 3;

function escapeRegex(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// Alıntıları karar metninde bulmak için tek bir desen: sözcükler arası boşluk farkı önemsenmez.
// Kesitin sonundaki "…" (kısaltma işareti) karar metninde yoktur, atılır.
function quotePattern(quotes) {
  const parts = quotes
    .map((q) => (q || '').replace(/\s*…\s*$/, '').trim().split(/\s+/).filter(Boolean))
    .filter((words) => words.length >= MIN_QUOTE_WORDS)
    .sort((a, b) => b.length - a.length)
    .map((words) => words.map(escapeRegex).join('\\s+'));
  return parts.length ? new RegExp(`(${parts.join('|')})`, 'g') : null;
}

function Highlighted({ text, pattern }) {
  if (!pattern) return text;
  return text.split(pattern).map((part, idx) =>
    idx % 2 === 1 ? (
      <mark key={idx} data-quote className="bg-[var(--highlight-bg)] text-[var(--text-primary)] rounded-[2px]">
        {part}
      </mark>
    ) : (
      part
    ),
  );
}

/**
 * Emsal kartında "Kararın tam metnini göster": metni /api/decisions/{id} ucundan ister,
 * kartta gösterilen alıntıları (kesit ve dayanak cümleleri) metin içinde işaretler.
 */
export default function DecisionText({ apiBaseUrl, decisionId, quotes }) {
  const [state, setState] = useState({ status: 'idle', decision: null, error: null });
  const [open, setOpen] = useState(false);
  const scrollRef = useRef(null);

  // Metin açılınca ilk işaretli alıntıya kaydır (alıntı çoğu zaman gerekçenin ortasındadır)
  useEffect(() => {
    const box = scrollRef.current;
    if (!open || state.status !== 'done' || !box) return;
    const first = box.querySelector('mark[data-quote]');
    if (first) box.scrollTop = first.offsetTop - 24; // kutu relative: offsetTop kutuya göredir
  }, [open, state.status]);

  const toggle = async () => {
    if (open) {
      setOpen(false);
      return;
    }
    setOpen(true);
    if (state.decision) return;
    setState({ status: 'loading', decision: null, error: null });
    try {
      const response = await fetch(`${apiBaseUrl}/api/decisions/${encodeURIComponent(decisionId)}`);
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || `Karar metni alınamadı (HTTP ${response.status}).`);
      setState({ status: 'done', decision: body, error: null });
    } catch (err) {
      setState({ status: 'error', decision: null, error: err.message || 'Karar metni alınamadı.' });
    }
  };

  const pattern = quotePattern(quotes || []);
  const sections = state.decision?.sections || [];

  return (
    <div className="text-xs no-print">
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        className="text-[var(--accent)] underline underline-offset-2 hover:opacity-80"
      >
        {open ? 'Karar metnini gizle' : 'Kararın tam metnini göster'}
      </button>
      {open && (
        <div className="mt-2 border border-[var(--border-default)] rounded-[4px] bg-[var(--bg-surface)]">
          {state.status === 'loading' && <p className="px-3 py-2 text-[var(--text-secondary)]">Karar metni yükleniyor…</p>}
          {state.status === 'error' && <p className="px-3 py-2 text-[var(--warning-text)]">{state.error}</p>}
          {state.status === 'done' && (
            <div ref={scrollRef} className="relative max-h-96 overflow-auto px-3 py-2 space-y-3">
              {pattern && (
                <p className="text-[11px] text-[var(--text-secondary)]">
                  Kartta gösterilen alıntılar metinde <mark className="bg-[var(--highlight-bg)] text-[var(--text-primary)] rounded-[2px]">işaretlidir</mark>.
                </p>
              )}
              {sections.length === 0 && <p className="text-[var(--text-secondary)]">Bu kararın metni kayıtlı değil.</p>}
              {sections.map((section, idx) => (
                <section key={idx}>
                  <h5 className="font-serif-heading text-sm text-[var(--text-primary)] mb-1">
                    {SECTION_TITLES[section.kind] || section.kind || 'Metin'}
                  </h5>
                  <p className="whitespace-pre-wrap leading-relaxed text-[var(--text-primary)]">
                    <Highlighted text={section.text} pattern={pattern} />
                  </p>
                </section>
              ))}
              {state.decision.source_url && (
                <p className="text-[11px] text-[var(--text-secondary)]">Kaynak: {state.decision.source_url}</p>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
