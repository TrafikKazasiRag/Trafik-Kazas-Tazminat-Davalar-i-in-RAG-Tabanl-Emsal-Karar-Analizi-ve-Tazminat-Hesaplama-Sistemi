// Canlı analiz ilerleme paneli (Bootstrap 5 + saf DOM)

import { draftStatements, formatSeconds, overallProgress } from './progressModel.js';

const PHASE_LABELS = {
  okuma: 'Model karar parçalarını okuyor',
  dusunme: 'Model düşünüyor',
  yazma: 'Model ifadeleri yazıyor',
  dogrulama: 'İfadeler karar metinleriyle doğrulanıyor',
};

function applyStageIcon(span, status) {
  if (span.dataset.status === status) return;
  span.dataset.status = status;
  if (status === 'done') {
    span.className = 'stage-icon stage-icon-done';
    span.textContent = '✓';
  } else if (status === 'error') {
    span.className = 'stage-icon stage-icon-error';
    span.textContent = '!';
  } else if (status === 'running') {
    span.className = 'stage-icon stage-icon-running';
    span.textContent = '';
  } else {
    span.className = 'stage-icon stage-icon-pending';
    span.textContent = '';
  }
}

export function createProgressController(container) {
  let state = null;
  let timerId = null;
  let rafId = null;
  let dom = null;

  function stopTimer() {
    if (timerId !== null) {
      clearInterval(timerId);
      timerId = null;
    }
  }

  function cancelFrame() {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
  }

  function ensureDom() {
    if (dom) return dom;

    const section = document.createElement('section');
    section.className = 'app-surface-box p-4 d-flex flex-column gap-3';
    section.setAttribute('aria-live', 'polite');

    // Başlık + Süre
    const headerRow = document.createElement('div');
    headerRow.className = 'd-flex align-items-baseline justify-content-between gap-3 flex-wrap';

    const title = document.createElement('h2');
    title.className = 'font-serif-heading fs-6 app-text-primary mb-0';

    const timeSpan = document.createElement('span');
    timeSpan.className = 'app-text-xs app-text-secondary tabular-nums';

    headerRow.append(title, timeSpan);
    section.appendChild(headerRow);

    // İlerleme çubuğu
    const track = document.createElement('div');
    track.className = 'app-progress-track';
    track.setAttribute('role', 'progressbar');
    track.setAttribute('aria-valuemin', '0');
    track.setAttribute('aria-valuemax', '100');

    const fill = document.createElement('div');
    fill.className = 'app-progress-fill';
    track.appendChild(fill);
    section.appendChild(track);

    // Aşamalar listesi
    const stagesList = document.createElement('ol');
    stagesList.className = 'list-unstyled mb-0 d-flex flex-column gap-2 d-none';
    section.appendChild(stagesList);

    // Geliştirici: düşünme metni
    const thinkingDetails = document.createElement('details');
    thinkingDetails.setAttribute('data-thinking-details', '1');
    thinkingDetails.className = 'app-card-box d-none';

    const thinkingSummary = document.createElement('summary');
    thinkingSummary.className = 'px-3 py-2 app-text-xs fw-medium app-text-primary';
    thinkingSummary.style.cursor = 'pointer';
    thinkingSummary.textContent = 'Modelin düşünme metni (ham çıktı)';

    const thinkingNote = document.createElement('p');
    thinkingNote.className = 'px-3 mb-1 app-text-2xs app-text-dev-note';
    thinkingNote.textContent =
      'Geliştirici görünümü: bu metin doğrulanmaz, kararlarda olmayan çıkarımlar içerebilir ve çoğunlukla İngilizcedir. Sonuç ekranına yalnızca karar metniyle doğrulanan ifadeler girer.';

    const thinkingPre = document.createElement('pre');
    thinkingPre.className = 'px-3 pb-3 pt-1 mb-0 thinking-pre';

    thinkingDetails.append(thinkingSummary, thinkingNote, thinkingPre);
    section.appendChild(thinkingDetails);

    // Yazılan taslak ifadeler
    const draftsWrap = document.createElement('div');
    draftsWrap.className = 'd-flex flex-column gap-1 d-none';

    const draftsHeading = document.createElement('h3');
    draftsHeading.className = 'app-text-xs fw-medium app-text-primary mb-0';
    draftsHeading.style.fontFamily = 'inherit';
    draftsHeading.textContent = 'Yazılan ifadeler (taslak, doğrulanıyor)';

    const draftsList = document.createElement('ul');
    draftsList.className = 'list-unstyled mb-0 d-flex flex-column gap-1 app-text-xs app-text-secondary';

    draftsWrap.append(draftsHeading, draftsList);
    section.appendChild(draftsWrap);

    // Hata mesajı
    const errorEl = document.createElement('p');
    errorEl.className = 'app-text-xs app-text-warning mb-0 d-none';
    section.appendChild(errorEl);

    container.replaceChildren(section);

    dom = {
      title,
      timeSpan,
      track,
      fill,
      stagesList,
      stageItems: new Map(),
      stageKeysSig: '',
      thinkingDetails,
      thinkingPre,
      thinkingShown: false,
      lastThinkingLen: 0,
      draftsWrap,
      draftsList,
      lastDraftsSig: '',
      errorEl,
    };
    return dom;
  }

  function createStageItem(stage) {
    const li = document.createElement('li');
    li.className = 'd-flex align-items-start gap-2 app-text-xs';

    const icon = document.createElement('span');
    applyStageIcon(icon, stage.status);

    const body = document.createElement('div');
    body.className = 'flex-grow-1';

    const top = document.createElement('div');
    top.className = 'd-flex justify-content-between gap-3';

    const labelSpan = document.createElement('span');
    const durSpan = document.createElement('span');
    durSpan.className = 'app-text-secondary tabular-nums';

    top.append(labelSpan, durSpan);
    body.appendChild(top);

    const detailP = document.createElement('p');
    detailP.className = 'mt-1 mb-0 d-none';
    body.appendChild(detailP);

    li.append(icon, body);
    return { li, icon, labelSpan, durSpan, detailP };
  }

  function render() {
    rafId = null;

    if (!state) {
      container.classList.add('d-none');
      container.innerHTML = '';
      dom = null;
      stopTimer();
      return;
    }

    container.classList.remove('d-none');
    const ui = ensureDom();
    const running = !state.finishedAt;
    const clock = running ? Date.now() : state.finishedAt;
    const overall = overallProgress(state, clock);
    const elapsed = (clock - state.startedAt) / 1000;
    const llm = state.llm;
    const drafts = llm ? draftStatements(llm.content) : [];
    const pct = Math.round(overall.fraction * 100);

    // Başlık + Süre
    ui.title.textContent = running ? 'Analiz yapılıyor' : 'Analiz tamamlandı';
    let timeText = `Geçen süre ${formatSeconds(elapsed)}`;
    if (running && overall.remainingSec > 0) {
      timeText += ` · tahmini kalan ≈ ${formatSeconds(overall.remainingSec)}`;
    }
    ui.timeSpan.textContent = timeText;

    // İlerleme çubuğu
    ui.track.setAttribute('aria-valuenow', String(pct));
    ui.fill.style.width = `${pct}%`;

    // Aşamalar listesi (mevcut düğümleri koruyarak güncelle)
    const stages = state.stages;
    ui.stagesList.classList.toggle('d-none', stages.length === 0);
    if (stages.length > 0) {
      const keysSig = stages.map((s) => s.key).join('|');
      if (keysSig !== ui.stageKeysSig) {
        ui.stageKeysSig = keysSig;
        ui.stageItems.clear();
        const frag = document.createDocumentFragment();
        for (const stage of stages) {
          const item = createStageItem(stage);
          ui.stageItems.set(stage.key, item);
          frag.appendChild(item.li);
        }
        ui.stagesList.replaceChildren(frag);
      }

      for (const stage of stages) {
        const item = ui.stageItems.get(stage.key);
        if (!item) continue;

        applyStageIcon(item.icon, stage.status);
        item.labelSpan.className = stage.status === 'pending' ? 'app-text-subtle' : 'app-text-primary';
        item.labelSpan.textContent = stage.label;

        if (stage.status === 'done' && stage.seconds !== undefined) {
          item.durSpan.textContent = formatSeconds(stage.seconds);
        } else if (stage.status === 'running' && stage.startedAt) {
          item.durSpan.textContent = formatSeconds((clock - stage.startedAt) / 1000);
        } else {
          item.durSpan.textContent = '';
        }

        let detailText = '';
        let detailClass = 'app-text-secondary mt-1 mb-0';
        if (stage.status === 'error' && stage.message) {
          detailText = stage.message;
          detailClass = 'app-text-warning mt-1 mb-0';
        } else if (stage.key === 'arama' && stage.detail?.decisions !== undefined) {
          detailText = `${stage.detail.decisions} benzer karar bulundu.`;
        } else if (stage.key === 'ozet' && stage.status === 'running' && llm) {
          detailText = PHASE_LABELS[overall.phase] || 'Hazırlanıyor';
          if (llm.promptEstimate && !llm.firstTokenAt) {
            detailText += ` (yaklaşık ${llm.promptEstimate} token)`;
          }
          if (llm.firstTokenAt) {
            detailText += ` · ${llm.thinkingTokens + llm.contentTokens} token üretildi`;
            if (overall.rate) {
              detailText += ` (${overall.rate.toFixed(1)} token/sn)`;
            }
          }
        }

        if (detailText) {
          item.detailP.className = detailClass;
          item.detailP.textContent = detailText;
        } else {
          item.detailP.className = 'mt-1 mb-0 d-none';
          item.detailP.textContent = '';
        }
      }
    }

    // Geliştirici: düşünme metni
    const hasThinking = Boolean(llm?.think && llm.thinking);
    ui.thinkingDetails.classList.toggle('d-none', !hasThinking);
    if (hasThinking) {
      if (!ui.thinkingShown) {
        ui.thinkingShown = true;
        ui.thinkingDetails.open = running;
      }
      if (llm.thinking.length !== ui.lastThinkingLen) {
        const pre = ui.thinkingPre;
        const nearBottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 24;
        pre.textContent = llm.thinking;
        ui.lastThinkingLen = llm.thinking.length;
        if (nearBottom) {
          pre.scrollTop = pre.scrollHeight;
        }
      }
    }

    // Yazılan taslak ifadeler
    const showDrafts = running && drafts.length > 0;
    ui.draftsWrap.classList.toggle('d-none', !showDrafts);
    if (showDrafts) {
      const draftsSig = drafts.join('\n');
      if (draftsSig !== ui.lastDraftsSig) {
        ui.lastDraftsSig = draftsSig;
        const frag = document.createDocumentFragment();
        for (const text of drafts) {
          const li = document.createElement('li');
          li.className = 'app-blockquote';
          li.textContent = text;
          frag.appendChild(li);
        }
        ui.draftsList.replaceChildren(frag);
      }
    }

    // Hata mesajı
    if (state.error) {
      ui.errorEl.textContent = state.error;
      ui.errorEl.classList.remove('d-none');
    } else {
      ui.errorEl.textContent = '';
      ui.errorEl.classList.add('d-none');
    }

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

  function scheduleRender() {
    if (!state || state.finishedAt || typeof requestAnimationFrame !== 'function') {
      cancelFrame();
      render();
      return;
    }
    if (rafId === null) {
      rafId = requestAnimationFrame(render);
    }
  }

  return {
    setState(nextState) {
      state = nextState;
      scheduleRender();
    },
    getState() {
      return state;
    },
    clear() {
      state = null;
      cancelFrame();
      render();
    },
  };
}
