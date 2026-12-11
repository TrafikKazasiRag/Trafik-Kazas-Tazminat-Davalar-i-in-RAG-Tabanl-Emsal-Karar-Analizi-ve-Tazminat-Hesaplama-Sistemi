// /api/analyze/stream olaylarından ilerleme durumu ve tahmini kalan süre.
//
// Tahminler ölçümlere dayanır (qwen3:8b, bu Mac): istem okuma ≈ 145 token/sn, üretim ≈ 12-17 token/sn.
// Üretim hızı akış sırasında ölçülen gerçek hızla güncellenir. Süreler kesin değildir; arayüzde "tahmini" yazılır.

export const PROMPT_TOKENS_PER_SEC = 145;
export const DEFAULT_OUTPUT_TOKENS_PER_SEC = 12;
export const EXPECTED_CONTENT_TOKENS = 1000; // en fazla 6 ifade, her biri alıntısıyla (gözlenen ≈ 1000)
const RATE_WINDOW = 120; // son N token'ın zaman damgası: hız düşerse tahmin hızla uyum sağlar
export const EXPECTED_THINKING_TOKENS = 1500;
const STAGE_WEIGHTS = { hesap: 5, arama: 15, dagilim: 5, ozet: 75 };
const NO_LLM_SECONDS = { hesap: 0.2, arama: 4, dagilim: 0.5 };

export function initialProgress(now) {
  return {
    startedAt: now,
    finishedAt: null,
    stages: [],
    llm: null,
    error: null,
  };
}

function emptyLlm(now, think) {
  return {
    think,
    startedAt: now,
    promptEstimate: null,
    firstTokenAt: null,
    thinking: '',
    content: '',
    thinkingTokens: 0,
    contentTokens: 0,
    recent: [],
    done: null,
  };
}

function updateStage(stages, key, patch) {
  return stages.map((s) => (s.key === key ? { ...s, ...patch } : s));
}

// Akıştan gelen bir olayı duruma uygular (saf fonksiyon).
export function applyEvent(state, event, now) {
  switch (event.type) {
    case 'plan':
      return { ...state, stages: event.stages.map((s) => ({ ...s, status: 'pending' })) };
    case 'stage': {
      if (event.status === 'start') {
        const next = { ...state, stages: updateStage(state.stages, event.key, { status: 'running', startedAt: now }) };
        if (event.key === 'ozet') next.llm = emptyLlm(now, Boolean(event.think));
        return next;
      }
      if (event.status === 'done') {
        return { ...state, stages: updateStage(state.stages, event.key, { status: 'done', seconds: event.seconds, detail: event }) };
      }
      if (event.status === 'error') {
        return { ...state, stages: updateStage(state.stages, event.key, { status: 'error', message: event.message }) };
      }
      return state;
    }
    case 'prompt':
      return state.llm ? { ...state, llm: { ...state.llm, promptEstimate: event.tokens_estimate } } : state;
    case 'thinking':
    case 'content': {
      if (!state.llm) return state;
      const llm = {
        ...state.llm,
        firstTokenAt: state.llm.firstTokenAt ?? now,
        recent: [...state.llm.recent.slice(-(RATE_WINDOW - 1)), now],
      };
      if (event.type === 'thinking') {
        llm.thinking += event.text;
        llm.thinkingTokens += 1; // Ollama her parçada bir token gönderir
      } else {
        llm.content += event.text;
        llm.contentTokens += 1;
      }
      return { ...state, llm };
    }
    case 'done':
      return state.llm ? { ...state, llm: { ...state.llm, done: event } } : state;
    case 'result':
      return {
        ...state,
        finishedAt: now,
        stages: state.stages.map((s) => (s.status === 'error' ? s : { ...s, status: 'done' })),
      };
    case 'error':
      return { ...state, finishedAt: now, error: event.message };
    default:
      return state;
  }
}

// Model JSON'u yazarken tamamlanan "text" alanlarını çıkarır (doğrulanmamış taslak ifadeler).
export function draftStatements(content) {
  const out = [];
  const re = /"text"\s*:\s*"((?:[^"\\]|\\.)*)"/g;
  let match;
  while ((match = re.exec(content)) !== null) {
    try {
      out.push(JSON.parse(`"${match[1]}"`));
    } catch {
      out.push(match[1]);
    }
  }
  return out;
}

function llmEstimate(llm, now) {
  // Dönüş: { fraction (0-1), remainingSec, phase }
  const promptTokens = llm.promptEstimate ?? 4000;
  const promptSec = promptTokens / PROMPT_TOKENS_PER_SEC;
  const expectedOut = EXPECTED_CONTENT_TOKENS + (llm.think ? EXPECTED_THINKING_TOKENS : 0);
  const generated = llm.thinkingTokens + llm.contentTokens;
  const window = llm.recent;
  const windowSec = window.length > 1 ? (window[window.length - 1] - window[0]) / 1000 : 0;
  const rate = window.length > 20 && windowSec > 2 ? (window.length - 1) / windowSec : DEFAULT_OUTPUT_TOKENS_PER_SEC;
  // Beklenen toplam aşamaya göre güncellenir: yazma başladıysa düşünme bitmiştir; düşünme ya da yazma
  // beklenenden uzun sürerse beklenen büyütülür (kalan süre hiçbir zaman sıfırın altına inmez)
  const expectedThinking = llm.contentTokens > 0
    ? llm.thinkingTokens
    : llm.think ? Math.max(EXPECTED_THINKING_TOKENS, llm.thinkingTokens + 200) : 0;
  const expectedContent = Math.max(EXPECTED_CONTENT_TOKENS, llm.contentTokens + 100);
  const expectedTotal = expectedThinking + expectedContent;
  const promptShare = promptSec / (promptSec + expectedTotal / rate);

  if (llm.done) return { fraction: 1, remainingSec: 0, phase: 'dogrulama' };
  if (!llm.firstTokenAt) {
    const elapsed = (now - llm.startedAt) / 1000;
    const pf = Math.min(elapsed / promptSec, 0.97);
    return {
      fraction: pf * promptShare,
      remainingSec: Math.max(promptSec - elapsed, 1) + expectedOut / rate,
      phase: 'okuma',
    };
  }
  const gf = Math.min(generated / expectedTotal, 0.97);
  return {
    fraction: promptShare + (1 - promptShare) * gf,
    remainingSec: Math.max(expectedTotal - generated, 0) / rate,
    phase: llm.contentTokens > 0 ? 'yazma' : 'dusunme',
    rate,
  };
}

// Çubuk için genel ilerleme ve kalan süre tahmini.
export function overallProgress(state, now) {
  if (state.finishedAt) return { fraction: 1, remainingSec: 0, phase: 'bitti' };
  const stages = state.stages;
  const total = stages.reduce((sum, s) => sum + (STAGE_WEIGHTS[s.key] ?? 5), 0) || 1;
  let done = 0;
  let remaining = 0;
  let phase = null;
  let rate;
  for (const s of stages) {
    const w = STAGE_WEIGHTS[s.key] ?? 5;
    if (s.status === 'done' || s.status === 'error') {
      done += w;
    } else if (s.status === 'running' && s.key === 'ozet' && state.llm) {
      const est = llmEstimate(state.llm, now);
      done += w * est.fraction;
      remaining += est.remainingSec;
      phase = est.phase;
      rate = est.rate;
    } else if (s.status === 'running') {
      done += w * 0.5;
      remaining += NO_LLM_SECONDS[s.key] ?? 1;
    } else if (s.key === 'ozet') {
      remaining += 4000 / PROMPT_TOKENS_PER_SEC + EXPECTED_CONTENT_TOKENS / DEFAULT_OUTPUT_TOKENS_PER_SEC;
    } else {
      remaining += NO_LLM_SECONDS[s.key] ?? 1;
    }
  }
  return { fraction: Math.min(done / total, 0.99), remainingSec: remaining, phase, rate };
}

export function formatSeconds(sec) {
  if (sec === null || sec === undefined || Number.isNaN(sec)) return '';
  const s = Math.max(0, Math.round(sec));
  if (s < 60) return `${s} sn`;
  return `${Math.floor(s / 60)} dk ${String(s % 60).padStart(2, '0')} sn`;
}

// fetch ile NDJSON akışını okur, her olay için onEvent çağırır. HTTP hatasında detail ile Error fırlatır.
export async function streamAnalysis(url, payload, onEvent, signal) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok) {
    let detail = 'Hesaplama servisine bağlanırken bir hata oluştu.';
    try {
      const body = await response.json();
      detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join(', ') : body.detail || detail;
    } catch {
      // gövde JSON değil
    }
    throw new Error(detail);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let newline;
    while ((newline = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, newline).trim();
      buffer = buffer.slice(newline + 1);
      if (line) onEvent(JSON.parse(line));
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer));
}
