// Canlı analiz ilerleme paneli (Bootstrap 5 + saf DOM)

import { draftStatements, formatSeconds, overallProgress } from './progressModel.js';

const PHASE_LABELS = {
  okuma: 'Model karar parçalarını okuyor',
  dusunme: 'Model düşünüyor',
  yazma: 'Model ifadeleri yazıyor',
  dogrulama: 'İfadeler karar metinleriyle doğrulanıyor',
};

function createStageIcon(status) {
  const span = document.createElement('span');
  if (status === 'done') {
    span.className = 'stage-icon stage-icon-done';
    span.textContent = '✓';
  } else if (status === 'error') {
    span.className = 'stage-icon stage-icon-error';
    span.textContent = '!';
  } else if (status === 'running') {
    span.className = 'stage-icon stage-icon-running';
  } else {
    span.className = 'stage-icon stage-icon-pending';
  }
  return span;
}

export function createProgressController(container) {
  let state = null;
  let timerId = null;

  function stopTimer() {
    if (timerId !== null) {
      clearInterval(timerId);
      timerId = null;
    }
  }

  function render() {
    if (!state) {
      container.classList.add('d-none');
      container.innerHTML = '';
      stopTimer();
      return;
    }

    container.classList.remove('d-none');
    const running = !state.finishedAt;
    const clock = running ? Date.now() : state.finishedAt;
    const overall = overallProgress(state, clock);
    const elapsed = (clock - state.startedAt) / 1000;
    const llm = state.llm;
    const drafts = llm ? draftStatements(llm.content) : [];
    const pct = Math.round(overall.fraction * 100);

    // Düşünme <details> açık durumunu koru
    const prevDetails = container.querySelector('details[data-thinking-details]');
    const wasDetailsOpen = prevDetails ? prevDetails.open : running;

    const section = document.createElement('section');
    section.className = 'app-surface-box p-4 d-flex flex-column gap-3';
    section.setAttribute('aria-live', 'polite');

    // Başlık + Süre
    const headerRow = document.createElement('div');
    headerRow.className = 'd-flex align-items-baseline justify-content-between gap-3 flex-wrap';

    const title = document.createElement('h2');
    title.className = 'font-serif-heading fs-6 app-text-primary mb-0';
    title.textContent = running ? 'Analiz yapılıyor' : 'Analiz tamamlandı';

    const timeSpan = document.createElement('span');
    timeSpan.className = 'app-text-xs app-text-secondary tabular-nums';
    let timeText = `Geçen süre ${formatSeconds(elapsed)}`;
    if (running && overall.remainingSec > 0) {
      timeText += ` · tahmini kalan ≈ ${formatSeconds(overall.remainingSec)}`;
    }
    timeSpan.textContent = timeText;

    headerRow.append(title, timeSpan);
    section.appendChild(headerRow);

    // İlerleme çubuğu
    const track = document.createElement('div');
    track.className = 'app-progress-track';
    track.setAttribute('role', 'progressbar');
    track.setAttribute('aria-valuemin', '0');
    track.setAttribute('aria-valuemax', '100');
    track.setAttribute('aria-valuenow', String(pct));

    const fill = document.createElement('div');
    fill.className = 'app-progress-fill';
    fill.style.width = `${pct}%`;
    track.appendChild(fill);
    section.appendChild(track);

    // Aşamalar listesi
    if (state.stages.length > 0) {
      const ol = document.createElement('ol');
      ol.className = 'list-unstyled mb-0 d-flex flex-column gap-2';

      for (const stage of state.stages) {
        const li = document.createElement('li');
        li.className = 'd-flex align-items-start gap-2 app-text-xs';

        li.appendChild(createStageIcon(stage.status));

        const body = document.createElement('div');
        body.className = 'flex-grow-1';

        const top = document.createElement('div');
        top.className = 'd-flex justify-content-between gap-3';

        const labelSpan = document.createElement('span');
        labelSpan.className = stage.status === 'pending' ? 'app-text-subtle' : 'app-text-primary';
        labelSpan.textContent = stage.label;

        const durSpan = document.createElement('span');
        durSpan.className = 'app-text-secondary tabular-nums';
        if (stage.status === 'done' && stage.seconds !== undefined) {
          durSpan.textContent = formatSeconds(stage.seconds);
        } else if (stage.status === 'running' && stage.startedAt) {
          durSpan.textContent = formatSeconds((clock - stage.startedAt) / 1000);
        }

        top.append(labelSpan, durSpan);
        body.appendChild(top);

        if (stage.status === 'error' && stage.message) {
          const p = document.createElement('p');
          p.className = 'app-text-warning mt-1 mb-0';
          p.textContent = stage.message;
          body.appendChild(p);
        }

        if (stage.key === 'arama' && stage.detail?.decisions !== undefined) {
          const p = document.createElement('p');
          p.className = 'app-text-secondary mt-1 mb-0';
          p.textContent = `${stage.detail.decisions} benzer karar bulundu.`;
          body.appendChild(p);
        }

        if (stage.key === 'ozet' && stage.status === 'running' && llm) {
          const p = document.createElement('p');
          p.className = 'app-text-secondary mt-1 mb-0';
          let phaseText = PHASE_LABELS[overall.phase] || 'Hazırlanıyor';
          if (llm.promptEstimate && !llm.firstTokenAt) {
            phaseText += ` (yaklaşık ${llm.promptEstimate} token)`;
          }
          if (llm.firstTokenAt) {
            phaseText += ` · ${llm.thinkingTokens + llm.contentTokens} token üretildi`;
            if (overall.rate) {
              phaseText += ` (${overall.rate.toFixed(1)} token/sn)`;
            }
          }
          p.textContent = phaseText;
          body.appendChild(p);
        }

        li.appendChild(body);
        ol.appendChild(li);
      }

      section.appendChild(ol);
    }

    // Geliştirici: düşünme metni
    if (llm?.think && llm.thinking) {
      const details = document.createElement('details');
      details.setAttribute('data-thinking-details', '1');
      details.className = 'app-card-box';
      if (wasDetailsOpen) details.open = true;

      const summary = document.createElement('summary');
      summary.className = 'px-3 py-2 app-text-xs fw-medium app-text-primary';
      summary.style.cursor = 'pointer';
      summary.textContent = 'Modelin düşünme metni (ham çıktı)';

      const note = document.createElement('p');
      note.className = 'px-3 mb-1 app-text-2xs app-text-dev-note';
      note.textContent =
        'Geliştirici görünümü: bu metin doğrulanmaz, kararlarda olmayan çıkarımlar içerebilir ve çoğunlukla İngilizcedir. Sonuç ekranına yalnızca karar metniyle doğrulanan ifadeler girer.';

      const pre = document.createElement('pre');
      pre.className = 'px-3 pb-3 pt-1 mb-0 thinking-pre';
      pre.textContent = llm.thinking;

      details.append(summary, note, pre);
      section.appendChild(details);

      queueMicrotask(() => {
        pre.scrollTop = pre.scrollHeight;
      });
    }

    // Yazılan taslak ifadeler
    if (running && drafts.length > 0) {
      const wrap = document.createElement('div');
      wrap.className = 'd-flex flex-column gap-1';

      const h3 = document.createElement('h3');
      h3.className = 'app-text-xs fw-medium app-text-primary mb-0';
      h3.style.fontFamily = 'inherit';
      h3.textContent = 'Yazılan ifadeler (taslak, doğrulanıyor)';

      const ul = document.createElement('ul');
      ul.className = 'list-unstyled mb-0 d-flex flex-column gap-1 app-text-xs app-text-secondary';
      for (const text of drafts) {
        const li = document.createElement('li');
        li.className = 'app-blockquote';
        li.textContent = text;
        ul.appendChild(li);
      }

      wrap.append(h3, ul);
      section.appendChild(wrap);
    }

    if (state.error) {
      const errP = document.createElement('p');
      errP.className = 'app-text-xs app-text-warning mb-0';
      errP.textContent = state.error;
      section.appendChild(errP);
    }

    container.replaceChildren(section);

    if (running && timerId === null) {
      timerId = setInterval(() => {
        if (state && !state.finishedAt) {
          render();
        } else {
          stopTimer();
        }
      }, 500);
    } else if (!running) {
      stopTimer();
    }
  }

  return {
    setState(nextState) {
      state = nextState;
      render();
    },
    getState() {
      return state;
    },
    clear() {
      state = null;
      render();
    },
  };
}
