import { useEffect, useRef, useState } from 'react';
import { draftStatements, formatSeconds, overallProgress } from './progressModel';

const PHASE_LABELS = {
  okuma: 'Model karar parçalarını okuyor',
  dusunme: 'Model düşünüyor',
  yazma: 'Model ifadeleri yazıyor',
  dogrulama: 'İfadeler karar metinleriyle doğrulanıyor',
};

function StageIcon({ status }) {
  const base = 'inline-flex items-center justify-center w-4 h-4 rounded-full text-[10px] shrink-0';
  if (status === 'done') return <span className={`${base} bg-[var(--accent-solid)] text-white`}>✓</span>;
  if (status === 'error') return <span className={`${base} bg-[var(--warning-border)] text-white`}>!</span>;
  if (status === 'running') {
    return <span className={`${base} border-2 border-[var(--accent)] border-t-transparent animate-spin`} />;
  }
  return <span className={`${base} border border-[var(--border-default)]`} />;
}

function useNow(active) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return undefined;
    const id = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(id);
  }, [active]);
  return now;
}

export default function AnalysisProgress({ progress }) {
  const running = !progress.finishedAt;
  const now = useNow(running);
  const thinkingRef = useRef(null);
  const clock = running ? now : progress.finishedAt;
  const overall = overallProgress(progress, clock);
  const elapsed = (clock - progress.startedAt) / 1000;
  const llm = progress.llm;
  const drafts = llm ? draftStatements(llm.content) : [];

  useEffect(() => {
    if (thinkingRef.current) thinkingRef.current.scrollTop = thinkingRef.current.scrollHeight;
  }, [llm?.thinking]);

  return (
    <section
      className="bg-[var(--bg-surface)] border border-[var(--border-default)] rounded-[4px] p-5 space-y-4 no-print"
      aria-live="polite"
    >
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="font-serif-heading text-base text-[var(--text-primary)]">
          {running ? 'Analiz yapılıyor' : 'Analiz tamamlandı'}
        </h2>
        <span className="text-xs text-[var(--text-secondary)] tabular-nums">
          Geçen süre {formatSeconds(elapsed)}
          {running && overall.remainingSec > 0 && <> · tahmini kalan ≈ {formatSeconds(overall.remainingSec)}</>}
        </span>
      </div>

      <div
        className="h-2 w-full bg-[var(--bg-progress-track)] rounded-full overflow-hidden"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(overall.fraction * 100)}
      >
        <div
          className="h-full bg-[var(--accent-solid)] transition-[width] duration-500"
          style={{ width: `${Math.round(overall.fraction * 100)}%` }}
        />
      </div>

      <ol className="space-y-2">
        {progress.stages.map((stage) => (
          <li key={stage.key} className="flex items-start gap-2.5 text-xs">
            <StageIcon status={stage.status} />
            <div className="flex-1">
              <div className="flex justify-between gap-3">
                <span className={stage.status === 'pending' ? 'text-[var(--text-subtle)]' : 'text-[var(--text-primary)]'}>
                  {stage.label}
                </span>
                <span className="text-[var(--text-secondary)] tabular-nums">
                  {stage.status === 'done' && stage.seconds !== undefined && formatSeconds(stage.seconds)}
                  {stage.status === 'running' &&
                    stage.startedAt &&
                    formatSeconds((clock - stage.startedAt) / 1000)}
                </span>
              </div>
              {stage.status === 'error' && <p className="text-[var(--warning-text)] mt-0.5">{stage.message}</p>}
              {stage.key === 'arama' && stage.detail?.decisions !== undefined && (
                <p className="text-[var(--text-secondary)] mt-0.5">{stage.detail.decisions} benzer karar bulundu.</p>
              )}
              {stage.key === 'ozet' && stage.status === 'running' && llm && (
                <p className="text-[var(--text-secondary)] mt-0.5">
                  {PHASE_LABELS[overall.phase] || 'Hazırlanıyor'}
                  {llm.promptEstimate && !llm.firstTokenAt && <> (yaklaşık {llm.promptEstimate} token)</>}
                  {llm.firstTokenAt && (
                    <>
                      {' '}
                      · {llm.thinkingTokens + llm.contentTokens} token üretildi
                      {overall.rate && <> ({overall.rate.toFixed(1)} token/sn)</>}
                    </>
                  )}
                </p>
              )}
            </div>
          </li>
        ))}
      </ol>

      {llm?.think && llm.thinking && (
        <details open={running} className="bg-[var(--bg-input)] border border-[var(--border-default)] rounded-[4px]">
          <summary className="cursor-pointer px-3 py-2 text-xs font-medium text-[var(--text-primary)]">
            Modelin düşünme metni (ham çıktı)
          </summary>
          <p className="px-3 text-[11px] text-[var(--dev-note-text)]">
            Geliştirici görünümü: bu metin doğrulanmaz, kararlarda olmayan çıkarımlar içerebilir ve çoğunlukla
            İngilizcedir. Sonuç ekranına yalnızca karar metniyle doğrulanan ifadeler girer.
          </p>
          <pre
            ref={thinkingRef}
            className="px-3 pb-3 pt-1 max-h-60 overflow-auto whitespace-pre-wrap text-[11px] leading-relaxed text-[var(--text-secondary)] font-mono"
          >
            {llm.thinking}
          </pre>
        </details>
      )}

      {running && drafts.length > 0 && (
        <div className="space-y-1.5">
          <h3 className="text-xs font-medium text-[var(--text-primary)]">Yazılan ifadeler (taslak, doğrulanıyor)</h3>
          <ul className="space-y-1 text-xs text-[var(--text-secondary)]">
            {drafts.map((text, idx) => (
              <li key={idx} className="border-l-2 border-[var(--border-default)] pl-2">
                {text}
              </li>
            ))}
          </ul>
        </div>
      )}

      {progress.error && <p className="text-xs text-[var(--warning-text)]">{progress.error}</p>}
    </section>
  );
}
