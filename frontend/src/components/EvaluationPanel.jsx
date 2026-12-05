import { useState } from 'react';
import { Activity, AlertTriangle, Play, RefreshCw } from 'lucide-react';
import api from '../api';

const oneDecimal = new Intl.NumberFormat('en-GB', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

function estimateText(estimate, suffix = ' MW') {
  if (!estimate) return 'Unavailable';
  return `${oneDecimal.format(estimate.value)}${suffix}`;
}

function intervalText(estimate, suffix = ' MW') {
  if (!estimate) return '95% CI unavailable';
  return `95% CI ${oneDecimal.format(estimate.lower95)}–${oneDecimal.format(estimate.upper95)}${suffix}`;
}

function signedEstimateText(estimate) {
  if (!estimate) return 'Unavailable';
  const sign = estimate.value > 0 ? '+' : '';
  return `${sign}${oneDecimal.format(estimate.value)} MW`;
}

function skillText(estimate) {
  if (!estimate) return '—';
  const sign = estimate.value > 0 ? '+' : '';
  return `${sign}${oneDecimal.format(estimate.value * 100)}%`;
}

function SkillValue({ estimate }) {
  return (
    <div>
      <div className="font-mono font-semibold text-slate-900 dark:text-white">
        {skillText(estimate)}
      </div>
      {estimate && (
        <div className="mt-1 text-[10px] text-slate-500 dark:text-dark-muted">
          95% CI {skillText({ value: estimate.lower95 })}–{skillText({ value: estimate.upper95 })}
        </div>
      )}
    </div>
  );
}

function MetricValue({ estimate, suffix = ' MW' }) {
  return (
    <div>
      <div className="font-mono font-semibold text-slate-900 dark:text-white">
        {estimateText(estimate, suffix)}
      </div>
      <div className="mt-1 text-[10px] text-slate-500 dark:text-dark-muted">
        {intervalText(estimate, suffix)}
      </div>
    </div>
  );
}

export default function EvaluationPanel() {
  const [benchmark, setBenchmark] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const loadBenchmark = async () => {
    setLoading(true);
    setError('');
    try {
      setBenchmark(await api.getEvaluationBenchmark());
    } catch (requestError) {
      setError(requestError.message || 'The benchmark request failed.');
    } finally {
      setLoading(false);
    }
  };

  const quantiles = benchmark?.quantileEvaluation;
  const coverage = quantiles?.intervalCoverage80Percent;
  const coverageValue = coverage?.value;
  const coverageUnderTarget = coverageValue !== undefined && coverageValue < 80;
  const coverageBarWidth = Math.max(0, Math.min(100, coverageValue || 0));

  return (
    <div className="overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-bento-light dark:border-white/[0.08] dark:bg-dark-card dark:shadow-bento-dark">
      <div className="flex flex-col gap-4 border-b border-slate-100 p-5 dark:border-white/[0.06] sm:flex-row sm:items-center sm:justify-between sm:p-6">
        <div>
          <div className="mb-2 flex items-center gap-2 text-[10px] font-bold uppercase tracking-[0.16em] text-blue-600 dark:text-sky-400">
            <Activity className="h-4 w-4" />
            Out-of-sample model comparison
          </div>
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">
            Rolling-origin evaluation
          </h2>
          <p className="mt-1 max-w-3xl text-xs leading-relaxed text-slate-500 dark:text-dark-muted">
            Compares archived WINDFOR with rolling bias correction, linear recalibration, weather-only,
            and weather-plus-WINDFOR models. Runs on demand because each request fits the rolling folds.
          </p>
        </div>
        <button
          type="button"
          onClick={loadBenchmark}
          disabled={loading}
          className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl border border-blue-600 bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-wait disabled:opacity-60"
        >
          {loading
            ? <RefreshCw className="h-3.5 w-3.5 animate-spin" />
            : <Play className="h-3.5 w-3.5" />}
          {loading ? 'Running benchmark…' : benchmark ? 'Refresh benchmark' : 'Run benchmark'}
        </button>
      </div>

      <div className="space-y-5 p-5 sm:p-6">
        {error && (
          <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300">
            Benchmark unavailable: {error}
          </div>
        )}

        {loading && (
          <p role="status" aria-live="polite" className="text-xs text-slate-500 dark:text-dark-muted">
            Training folds and calculating day-cluster confidence intervals…
          </p>
        )}

        {!benchmark && !loading && !error && (
          <div className="rounded-xl border border-dashed border-slate-300 p-5 text-center text-xs text-slate-500 dark:border-white/10 dark:text-dark-muted">
            Run the benchmark to load measured out-of-fold results and uncertainty intervals.
          </div>
        )}

        {benchmark && (
          <>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-xl bg-slate-50 p-3 dark:bg-dark-bg">
                <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-dark-muted">Data range</div>
                <div className="mt-1 font-mono text-xs font-semibold text-slate-900 dark:text-white">
                  {benchmark.analysisStartDate} – {benchmark.analysisEndDate}
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 p-3 dark:bg-dark-bg">
                <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-dark-muted">Out-of-fold dates</div>
                <div className="mt-1 font-mono text-xs font-semibold text-slate-900 dark:text-white">
                  {benchmark.outOfFoldStartDate} – {benchmark.outOfFoldEndDate}
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 p-3 dark:bg-dark-bg">
                <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-dark-muted">Validation</div>
                <div className="mt-1 text-xs font-semibold text-slate-900 dark:text-white">
                  {benchmark.foldCount} folds · {benchmark.evaluatedDays.toLocaleString()} test days
                </div>
                <div className="mt-1 text-[10px] text-slate-500 dark:text-dark-muted">
                  {benchmark.evaluatedHours.toLocaleString()} hours · {benchmark.trainingWarmupHours.toLocaleString()} warmup hours · seed {benchmark.randomSeed}
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 p-3 dark:bg-dark-bg">
                <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-dark-muted">Excluded comparable hours</div>
                <div className="mt-1 font-mono text-xs font-semibold text-slate-900 dark:text-white">
                  {benchmark.excludedHours.toLocaleString()}
                </div>
                <div className="mt-1 text-[10px] text-slate-500 dark:text-dark-muted">
                  Missing actual or eligible baseline forecast
                </div>
              </div>
            </div>

            <div className="overflow-hidden rounded-xl border border-slate-200 dark:border-white/[0.08]">
              <div className="border-b border-slate-200 px-4 py-3 dark:border-white/[0.08]">
                <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800 dark:text-slate-200">
                  Point forecast scores
                </h3>
                <p className="mt-1 text-[10px] text-slate-500 dark:text-dark-muted">
                  MAE skill = 1 − model MAE / reference MAE. Compare with both raw WINDFOR and training-fold linear recalibration.
                </p>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-[980px] w-full text-left text-xs">
                  <thead className="bg-slate-50 text-[10px] uppercase tracking-wide text-slate-500 dark:bg-dark-bg dark:text-dark-muted">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Model</th>
                      <th className="px-4 py-3 font-semibold">MAE</th>
                      <th className="px-4 py-3 font-semibold">RMSE</th>
                      <th className="px-4 py-3 font-semibold">Mean error</th>
                      <th className="px-4 py-3 font-semibold">MAE skill vs. WINDFOR</th>
                      <th className="px-4 py-3 font-semibold">MAE skill vs. recalibrated</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-white/[0.06]">
                    {benchmark.models.map((model) => (
                      <tr key={model.modelName}>
                        <th className="px-4 py-3 font-semibold text-slate-800 dark:text-slate-200">
                          {model.modelName}
                        </th>
                        <td className="px-4 py-3"><MetricValue estimate={model.maeMW} /></td>
                        <td className="px-4 py-3"><MetricValue estimate={model.rmseMW} /></td>
                        <td className="px-4 py-3">
                          <div className="font-mono font-semibold text-slate-900 dark:text-white">
                            {signedEstimateText(model.meanErrorMW)}
                          </div>
                          <div className="mt-1 text-[10px] text-slate-500 dark:text-dark-muted">
                            {intervalText(model.meanErrorMW)}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <SkillValue estimate={model.skillScoreMAE} />
                        </td>
                        <td className="px-4 py-3">
                          <SkillValue estimate={model.skillScoreMAEVsRecalibrated} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {quantiles && (
              <div className="rounded-2xl border border-slate-200 p-4 dark:border-white/[0.08] sm:p-5">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div>
                    <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800 dark:text-slate-200">
                      LightGBM quantile forecast evaluation
                    </h3>
                    <p className="mt-1 text-[10px] text-slate-500 dark:text-dark-muted">
                      Pinball loss for P10/P50/P90; empirical coverage and width for the nominal P10–P90 interval.
                    </p>
                  </div>
                  <span className="rounded-lg bg-slate-100 px-2 py-1 font-mono text-[10px] text-slate-600 dark:bg-dark-bg dark:text-slate-300">
                    {quantiles.evaluatedHours.toLocaleString()} out-of-fold hours
                  </span>
                </div>

                <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
                  {[
                    ['P10 pinball loss', quantiles.p10PinballLossMW],
                    ['P50 pinball loss', quantiles.p50PinballLossMW],
                    ['P90 pinball loss', quantiles.p90PinballLossMW],
                    ['Mean P10–P90 width', quantiles.meanIntervalWidthMW],
                  ].map(([label, estimate]) => (
                    <div key={label} className="rounded-xl bg-slate-50 p-3 dark:bg-dark-bg">
                      <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-dark-muted">{label}</div>
                      <div className="mt-2 font-mono text-sm font-bold text-slate-900 dark:text-white">
                        {estimateText(estimate)}
                      </div>
                      <div className="mt-1 text-[10px] text-slate-500 dark:text-dark-muted">{intervalText(estimate)}</div>
                    </div>
                  ))}

                  <div className={`rounded-xl border p-3 ${coverageUnderTarget ? 'border-amber-500/30 bg-amber-500/5' : 'border-emerald-500/30 bg-emerald-500/5'}`}>
                    <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-dark-muted">P10–P90 coverage</div>
                    <div className={`mt-2 font-mono text-sm font-bold ${coverageUnderTarget ? 'text-amber-700 dark:text-amber-300' : 'text-emerald-700 dark:text-emerald-300'}`}>
                      {estimateText(coverage, '%')}
                    </div>
                    <div className="mt-1 text-[10px] text-slate-500 dark:text-dark-muted">{intervalText(coverage, '%')} · nominal 80%</div>
                    <div
                      className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700"
                      role="progressbar"
                      aria-label="Empirical prediction interval coverage"
                      aria-valuemin="0"
                      aria-valuemax="100"
                      aria-valuenow={coverageValue}
                    >
                      <div
                        className={`h-full rounded-full ${coverageUnderTarget ? 'bg-amber-500' : 'bg-emerald-500'}`}
                        style={{ width: `${coverageBarWidth}%` }}
                      />
                    </div>
                  </div>
                </div>

                {coverageUnderTarget && (
                  <div className="mt-3 flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-800 dark:text-amber-200">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                    <p>
                      The measured interval coverage is below its nominal 80% level. Treat these quantile intervals as under-calibrated; no post-hoc calibration has been applied.
                    </p>
                  </div>
                )}

                <p className="mt-3 text-[10px] leading-relaxed text-slate-500 dark:text-dark-muted">
                  {quantiles.correctionRule} {quantiles.quantileCrossingHoursCorrected.toLocaleString()} rows required reordering.
                </p>
              </div>
            )}

            <details className="rounded-xl border border-slate-200 p-4 text-xs dark:border-white/[0.08]">
              <summary className="cursor-pointer font-semibold text-slate-700 dark:text-slate-200">
                Features, validation, and availability assumptions
              </summary>
              <div className="mt-3 space-y-2 leading-relaxed text-slate-500 dark:text-dark-muted">
                <p>{benchmark.featureSet}</p>
                <p>{benchmark.trainingScheme}; minimum training history {benchmark.minimumTrainingDays} days, test blocks {benchmark.testBlockDays} days, seed {benchmark.randomSeed}, and {benchmark.bootstrapSamples.toLocaleString()} day-cluster bootstrap replicates.</p>
                <p>{benchmark.cutoffRule}</p>
                <p>{benchmark.nwpAvailabilityNote}</p>
              </div>
            </details>
          </>
        )}
      </div>
    </div>
  );
}
