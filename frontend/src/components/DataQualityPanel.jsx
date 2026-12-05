import React, { useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronUp, Database, Info } from 'lucide-react';

export default function DataQualityPanel({ qualityReport, loading }) {
  const [isExpanded, setIsExpanded] = useState(false);

  if (!qualityReport) {
    return (
      <div className="bg-desk-900 border border-desk-border rounded-xl p-4 text-xs text-slate-400">
        {loading ? 'Loading configured-range data quality report…' : 'Data quality report is unavailable.'}
      </div>
    );
  }

  const {
    expectedDeliveryPeriods,
    actualRecords,
    forecastRecordsLoaded,
    alignedPeriods,
    missingActuals,
    missingEligibleForecasts,
    duplicateActualsRemoved,
    duplicateForecastsRemoved,
  } = qualityReport;

  const comparablePeriods = expectedDeliveryPeriods - missingEligibleForecasts;
  const actualCoveragePct = ((actualRecords / (expectedDeliveryPeriods || 1)) * 100).toFixed(1);
  const forecastCoveragePct = ((comparablePeriods / (expectedDeliveryPeriods || 1)) * 100).toFixed(1);

  return (
    <div className="bg-desk-900 border border-desk-border rounded-xl shadow-lg transition-all overflow-hidden">
      
      {/* Header bar (clickable to toggle expand/collapse) */}
      <button
        type="button"
        onClick={() => setIsExpanded(!isExpanded)}
        className="w-full p-4 flex items-center justify-between text-left hover:bg-desk-850/50 transition-colors focus:outline-none"
      >
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-emerald-400">
            <Database className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-xs font-bold text-white uppercase tracking-wider font-mono">
                Pipeline Data Quality & Ingestion Audit
              </h3>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-blue-500/10 text-blue-400 border border-blue-500/20">
                <CheckCircle2 className="w-3 h-3" />
                Counts Reported
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
              Configured-range FUELHH & WINDFOR record counts and 48-period alignment
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3 text-xs text-slate-400 font-mono">
          <span className="hidden sm:inline-block">
            Coverage: <strong className="text-white">{actualRecords}/{expectedDeliveryPeriods}</strong> periods
          </span>
          <span className="p-1 rounded bg-desk-800 text-slate-300">
            {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </span>
        </div>
      </button>

      {/* Expanded Quality Metrics Grid */}
      {isExpanded && (
        <div className="p-4 pt-0 border-t border-desk-border/80 space-y-4">
          
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs pt-3">
            
            {/* Expected Periods */}
            <div className="p-3 rounded-lg bg-desk-950 border border-desk-border">
              <span className="text-[10px] text-slate-500 uppercase tracking-wider block">Expected Periods</span>
              <span className="text-lg font-bold font-mono text-white mt-1 block">
                {expectedDeliveryPeriods.toLocaleString()}
              </span>
              <span className="text-[10px] text-slate-400">{alignedPeriods.toLocaleString()} aligned half-hour slots</span>
            </div>

            {/* Actual Records */}
            <div className="p-3 rounded-lg bg-desk-950 border border-desk-border">
              <span className="text-[10px] text-slate-500 uppercase tracking-wider block">Actual Records (FUELHH)</span>
              <span className="text-lg font-bold font-mono text-emerald-400 mt-1 block">
                {actualRecords.toLocaleString()}
              </span>
              <span className="text-[10px] text-emerald-400/80 font-mono">
                {actualCoveragePct}% coverage; {missingActuals.toLocaleString()} missing; {duplicateActualsRemoved.toLocaleString()} duplicates removed
              </span>
            </div>

            {/* Forecast Records Ingested */}
            <div className="p-3 rounded-lg bg-desk-950 border border-desk-border">
              <span className="text-[10px] text-slate-500 uppercase tracking-wider block">Raw Forecasts Stored</span>
              <span className="text-lg font-bold font-mono text-sky-400 mt-1 block">
                {forecastRecordsLoaded.toLocaleString()}
              </span>
              <span className="text-[10px] text-slate-400 font-mono">{duplicateForecastsRemoved} deduped</span>
            </div>

            {/* Comparable Periods */}
            <div className="p-3 rounded-lg bg-desk-950 border border-desk-border">
              <span className="text-[10px] text-slate-500 uppercase tracking-wider block">Hourly-forecast half-hours</span>
              <span className="text-lg font-bold font-mono text-amber-400 mt-1 block">
                {comparablePeriods.toLocaleString()}
              </span>
              <span className="text-[10px] text-amber-400/80 font-mono">
                {forecastCoveragePct}% have eligible forecasts ({missingEligibleForecasts.toLocaleString()} missing)
              </span>
            </div>

          </div>

          {/* Transparent Coverage & Zero Fabrication Policy Box */}
          <div className="p-3 rounded-lg bg-desk-850 border border-slate-700/60 flex items-start gap-2.5 text-xs text-slate-300">
            <Info className="w-4 h-4 text-sky-400 shrink-0 mt-0.5" />
            <div className="space-y-1 text-[11px] leading-relaxed">
              <p className="font-semibold text-slate-200">
                Transparent Data Governance: Zero Fabrication Policy
              </p>
              <p className="text-slate-400">
                WINDFOR forecasts are hourly while FUELHH actuals are half-hourly. This panel reports raw half-hour alignment; evaluation aggregates complete pairs of actuals into hourly observations.
              </p>
              <p className="text-slate-400">
                Missing values remain <code className="text-sky-300 bg-desk-950 px-1 py-0.5 rounded">null</code>; this report does not impute half-hour forecasts.
              </p>
            </div>
          </div>

        </div>
      )}

    </div>
  );
}
