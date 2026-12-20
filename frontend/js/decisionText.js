// Emsal kartında "Kararın tam metnini göster" bileşeni (saf DOM)

const SECTION_TITLES = { olay: 'Olay', gerekce: 'Gerekçe', hukum: 'Hüküm' };
const MIN_QUOTE_WORDS = 3;

function escapeRegex(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// Alıntıları karar metninde bulmak için tek bir desen: sözcükler arası boşluk farkı önemsenmez.
// Kesitin sonundaki "…" (kısaltma işareti) karar metninde yoktur, atılır.
function quotePattern(quotes) {
  const parts = (quotes || [])
    .map((q) => (q || '').replace(/\s*…\s*$/, '').trim().split(/\s+/).filter(Boolean))
    .filter((words) => words.length >= MIN_QUOTE_WORDS)
    .sort((a, b) => b.length - a.length)
    .map((words) => words.map(escapeRegex).join('\\s+'));
  return parts.length ? new RegExp(`(${parts.join('|')})`, 'g') : null;
}

function appendHighlightedText(parent, text, pattern) {
  if (!pattern) {
    parent.textContent = text;
    return;
  }
  const parts = String(text || '').split(pattern);
  parts.forEach((part, idx) => {
    if (idx % 2 === 1) {
      const mark = document.createElement('mark');
      mark.setAttribute('data-quote', '');
      mark.className = 'app-quote-mark';
      mark.textContent = part;
      parent.appendChild(mark);
    } else if (part) {
      parent.appendChild(document.createTextNode(part));
    }
  });
}

export function createDecisionTextElement({ apiBaseUrl, decisionId, quotes }) {
  const wrapper = document.createElement('div');
  wrapper.className = 'app-text-xs no-print';

  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'decision-link-btn';
  button.setAttribute('aria-expanded', 'false');
  button.textContent = 'Kararın tam metnini göster';

  const panel = document.createElement('div');
  panel.className = 'mt-2 app-surface-box d-none';

  let open = false;
  let status = 'idle'; // 'idle' | 'loading' | 'done' | 'error'
  let decision = null;
  let errorMsg = null;

  const pattern = quotePattern(quotes);

  function renderPanel() {
    button.setAttribute('aria-expanded', String(open));
    button.textContent = open ? 'Karar metnini gizle' : 'Kararın tam metnini göster';

    if (!open) {
      panel.classList.add('d-none');
      return;
    }

    panel.classList.remove('d-none');
    panel.innerHTML = '';

    if (status === 'loading') {
      const p = document.createElement('p');
      p.className = 'px-3 py-2 mb-0 app-text-secondary';
      p.textContent = 'Karar metni yükleniyor…';
      panel.appendChild(p);
      return;
    }

    if (status === 'error') {
      const p = document.createElement('p');
      p.className = 'px-3 py-2 mb-0 app-text-warning';
      p.textContent = errorMsg || 'Karar metni alınamadı.';
      panel.appendChild(p);
      return;
    }

    if (status === 'done' && decision) {
      const scrollBox = document.createElement('div');
      scrollBox.className = 'decision-scroll-box px-3 py-2 d-flex flex-column gap-3';

      if (pattern) {
        const hint = document.createElement('p');
        hint.className = 'app-text-2xs app-text-secondary mb-0';
        hint.appendChild(document.createTextNode('Kartta gösterilen alıntılar metinde '));
        const sampleMark = document.createElement('mark');
        sampleMark.className = 'app-quote-mark';
        sampleMark.textContent = 'işaretlidir';
        hint.appendChild(sampleMark);
        hint.appendChild(document.createTextNode('.'));
        scrollBox.appendChild(hint);
      }

      const sections = decision.sections || [];
      if (sections.length === 0) {
        const empty = document.createElement('p');
        empty.className = 'app-text-secondary mb-0';
        empty.textContent = 'Bu kararın metni kayıtlı değil.';
        scrollBox.appendChild(empty);
      } else {
        sections.forEach((sec) => {
          const secEl = document.createElement('section');
          const h5 = document.createElement('h5');
          h5.className = 'font-serif-heading small app-text-primary mb-1';
          h5.textContent = SECTION_TITLES[sec.kind] || sec.kind || 'Metin';

          const p = document.createElement('p');
          p.className = 'mb-0 app-text-primary lh-base';
          p.style.whiteSpace = 'pre-wrap';
          appendHighlightedText(p, sec.text, pattern);

          secEl.append(h5, p);
          scrollBox.appendChild(secEl);
        });
      }

      if (decision.source_url) {
        const src = document.createElement('p');
        src.className = 'app-text-2xs app-text-secondary mb-0';
        src.textContent = `Kaynak: ${decision.source_url}`;
        scrollBox.appendChild(src);
      }

      panel.appendChild(scrollBox);

      // Metin açılınca ilk işaretli alıntıya kaydır
      queueMicrotask(() => {
        const first = scrollBox.querySelector('mark[data-quote]');
        if (first) {
          scrollBox.scrollTop = Math.max(0, first.offsetTop - 24);
        }
      });
    }
  }

  button.addEventListener('click', async () => {
    if (open) {
      open = false;
      renderPanel();
      return;
    }

    open = true;
    if (decision) {
      renderPanel();
      return;
    }

    status = 'loading';
    errorMsg = null;
    renderPanel();

    try {
      const response = await fetch(`${apiBaseUrl}/api/decisions/${encodeURIComponent(decisionId)}`);
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(body.detail || `Karar metni alınamadı (HTTP ${response.status}).`);
      }
      decision = body;
      status = 'done';
    } catch (err) {
      errorMsg = err.message || 'Karar metni alınamadı.';
      status = 'error';
    }
    renderPanel();
  });

  wrapper.append(button, panel);
  return wrapper;
}
