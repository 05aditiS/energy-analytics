import React, { useState } from 'react';
import { Sparkles, Send, Bot, Clock } from 'lucide-react';
import api from '../api';

export default function BentoRow3CopilotRisk({ selectedDate, dayData, hourlyMetrics }) {
  const [question, setQuestion] = useState('');
  const [chatLog, setChatLog] = useState([
    {
      sender: 'copilot',
      text: 'This prototype evaluates archived Elexon WINDFOR forecasts against hourly means of FUELHH actuals. It does not provide market-price estimates or operational dispatch recommendations.',
    },
  ]);
  const [loadingAnswer, setLoadingAnswer] = useState(false);

  const windowRisks = React.useMemo(() => {
    const windows = [
      { name: 'Overnight', time: '00:00–06:00 UTC', startHour: 0, endHour: 6 },
      { name: 'Morning ramp', time: '06:00–10:00 UTC', startHour: 6, endHour: 10 },
      { name: 'Midday', time: '10:00–16:00 UTC', startHour: 10, endHour: 16 },
      { name: 'Evening', time: '16:00–22:00 UTC', startHour: 16, endHour: 22 },
      { name: 'Late night', time: '22:00–24:00 UTC', startHour: 22, endHour: 24 },
    ];

    const grouped = windows.map((window) => {
      const points = (hourlyMetrics || []).filter(
        (metric) => metric.hourUTC >= window.startHour
          && metric.hourUTC < window.endHour
          && metric.maeMW !== null
          && metric.sampleCount > 0,
      );
      const samples = points.reduce((sum, point) => sum + point.sampleCount, 0);
      const weightedError = points.reduce((sum, point) => sum + point.maeMW * point.sampleCount, 0);
      return {
        ...window,
        maeMW: samples ? weightedError / samples : null,
        samples,
      };
    });
    const maxMAE = Math.max(0, ...grouped.map((window) => window.maeMW || 0));
    return grouped.map((window) => ({
      ...window,
      pct: maxMAE ? (window.maeMW / maxMAE) * 100 : 0,
    }));
  }, [hourlyMetrics]);

  // Handle Question Submission
  const handleAsk = async (promptText) => {
    const qText = promptText || question;
    if (!qText.trim() || loadingAnswer) return;

    // Append user question
    setChatLog(prev => [...prev, { sender: 'user', text: qText }]);
    setQuestion('');
    setLoadingAnswer(true);

    try {
      const res = await api.askCopilot(qText, selectedDate);
      setChatLog(prev => [...prev, { sender: 'copilot', text: res.answer }]);
    } catch (err) {
      setChatLog(prev => [
        ...prev,
        {
          sender: 'copilot',
          text: 'The data explanation service is unavailable. Check the backend connection and retry.',
        },
      ]);
    } finally {
      setLoadingAnswer(false);
    }
  };

  const suggestions = [
    'Why use the D-1 11:00 cutoff?',
    'What does MAE measure?',
    'How are hourly actuals computed?',
    'What does forecast coverage mean?',
  ];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      
      {/* LEFT: AI Dispatch Copilot (5 cols) */}
      <div className="lg:col-span-5 p-6 rounded-2xl sm:rounded-3xl bg-white dark:bg-dark-card border border-slate-200 dark:border-white/[0.08] shadow-bento-light dark:shadow-bento-dark flex flex-col justify-between transition-all">
        
        <div>
          {/* Header */}
          <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-white/[0.06]">
            <div className="flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-blue-50 dark:bg-blue-500/10 text-blue-600 dark:text-sky-400">
                <Sparkles className="w-4 h-4" />
              </span>
              <h3 className="text-sm font-bold text-slate-900 dark:text-white font-sans">
                Evaluation Metric Explainer
              </h3>
            </div>
            <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-semibold tracking-wide uppercase bg-blue-500/10 text-blue-600 dark:text-sky-400 border border-blue-500/20">
              EXPLANATIONS ONLY
            </span>
          </div>

          {/* Conversation Transcript */}
          <div className="my-3 space-y-2.5 max-h-56 overflow-y-auto pr-1 text-xs">
            {chatLog.map((msg, idx) => (
              <div
                key={idx}
                className={`p-3 rounded-2xl leading-relaxed text-xs ${
                  msg.sender === 'user'
                    ? 'bg-blue-600 text-white ml-6 font-medium'
                    : 'bg-slate-50 dark:bg-dark-bg text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-white/[0.06] mr-2'
                }`}
              >
                {msg.sender === 'copilot' && (
                  <span className="flex items-center gap-1.5 text-[10px] font-bold text-blue-600 dark:text-sky-400 uppercase tracking-wider mb-1 font-mono">
                    <Bot className="w-3.5 h-3.5" />
                    Project information
                  </span>
                )}
                <p>{msg.text}</p>
              </div>
            ))}
            {loadingAnswer && (
              <div className="p-3 rounded-2xl bg-slate-50 dark:bg-dark-bg text-slate-400 text-xs flex items-center gap-2 font-mono animate-pulse">
                <Bot className="w-3.5 h-3.5 text-sky-400" />
                Preparing explanation...
              </div>
            )}
          </div>

          {/* Suggestion Chips */}
          <div className="flex flex-wrap gap-1.5 pt-1 pb-2">
            {suggestions.map((s, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => handleAsk(s.replace(/^[^\w]+/, ''))}
                className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-dark-bg dark:hover:bg-dark-cardHover border border-slate-200 dark:border-white/[0.06] text-[11px] text-slate-600 dark:text-slate-300 transition-colors"
              >
                {s}
              </button>
            ))}
          </div>
        </div>

        {/* Input Bar */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleAsk();
          }}
          className="mt-2 pt-3 border-t border-slate-100 dark:border-white/[0.06] flex items-center gap-2"
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about metrics, alignment, or the cutoff..."
            className="flex-1 bg-slate-100 dark:bg-dark-bg text-slate-900 dark:text-white px-3.5 py-2 rounded-xl text-xs border border-slate-200 dark:border-white/[0.08] focus:outline-none focus:border-blue-500 font-sans"
          />
          <button
            type="submit"
            disabled={loadingAnswer || !question.trim()}
            className="p-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white disabled:opacity-50 transition-colors shadow-sm focus:outline-none"
          >
            <Send className="w-4 h-4" />
          </button>
        </form>

      </div>

      {/* RIGHT: Mean absolute error by delivery window (7 cols) */}
      <div className="lg:col-span-7 p-6 rounded-2xl sm:rounded-3xl bg-white dark:bg-dark-card border border-slate-200 dark:border-white/[0.08] shadow-bento-light dark:shadow-bento-dark flex flex-col justify-between transition-all">
        
        <div>
          {/* Header */}
          <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-white/[0.06]">
            <div>
              <div className="flex items-center gap-2">
                <Clock className="w-4 h-4 text-blue-600 dark:text-sky-400" />
                <h3 className="text-sm font-bold text-slate-900 dark:text-white font-sans">
                  Hourly MAE by Delivery Window
                </h3>
                <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-slate-100 dark:bg-dark-bg text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-white/[0.08]">
                  24 UTC Hours
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-dark-muted mt-0.5">
                Mean absolute forecast error grouped by UTC delivery window.
              </p>
            </div>
          </div>

          {/* Window-level metrics */}
          <div className="space-y-3.5 my-4">
            {windowRisks.map((w, idx) => {
              return (
                <div key={idx} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-slate-800 dark:text-slate-200">
                        {w.name}
                      </span>
                      <span className="text-[10px] font-mono text-slate-400">
                        ({w.time})
                      </span>
                    </div>

                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-slate-900 dark:text-white">
                        {w.maeMW === null ? 'No data' : `${w.maeMW.toLocaleString(undefined, { maximumFractionDigits: 1 })} MW`}
                      </span>
                      <span className="text-[10px] font-mono text-slate-400">
                        n={w.samples}
                      </span>
                    </div>
                  </div>

                  {/* Horizontal Progress Meter */}
                  <div className="w-full h-2 rounded-full bg-slate-100 dark:bg-dark-bg overflow-hidden border border-slate-200 dark:border-white/[0.06]">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-sky-400 to-blue-600 transition-all duration-700"
                      style={{ width: `${w.pct}%` }}
                    ></div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Footer Summary Insight */}
        <div className="pt-3 border-t border-slate-100 dark:border-white/[0.06] flex items-center justify-between text-xs font-mono">
          <span className="text-slate-500">
            Matched hourly observations: <strong className="text-slate-800 dark:text-slate-200">{(hourlyMetrics || []).reduce((sum, metric) => sum + metric.sampleCount, 0).toLocaleString()}</strong>
          </span>
          <span className="text-blue-600 dark:text-sky-400 font-semibold">
            {selectedDate || 'No date selected'}
          </span>
        </div>

      </div>

    </div>
  );
}
