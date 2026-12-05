import { useState, useEffect, useCallback, useRef } from 'react';
import { api } from '../services/api';

export function useDashboardData() {
  const [dates, setDates] = useState([]);
  const [selectedDate, setSelectedDate] = useState('');
  const [dayData, setDayData] = useState(null);
  const [metrics, setMetrics] = useState(null);
  const [hourlyMetrics, setHourlyMetrics] = useState([]);
  const [qualityReport, setQualityReport] = useState(null);

  const [loadingGlobal, setLoadingGlobal] = useState(true);
  const [loadingDay, setLoadingDay] = useState(false);
  const [error, setError] = useState(null);

  // In-memory cache for day-ahead datasets
  const dayCache = useRef(new Map());

  // 1. Initial global data load (dates, monthly metrics summary, hourly distribution, quality report)
  const loadGlobalData = useCallback(async () => {
    setLoadingGlobal(true);
    setError(null);

    try {
      // Parallel fetch of core API endpoints
      const [datesRes, metricsRes, hourlyRes, qualityRes] = await Promise.all([
        api.getDates(),
        api.getMetricsSummary(),
        api.getMetricsHourly(),
        api.getDataQuality(),
      ]);

      setDates(datesRes);
      setMetrics(metricsRes);
      setHourlyMetrics(hourlyRes);
      setQualityReport(qualityRes);

      const initialDate = datesRes[0];
      if (!initialDate) {
        throw new Error('The API returned no dates for the configured analysis range.');
      }
      setSelectedDate(initialDate);

      // Fetch selected date
      setLoadingDay(true);
      const initialDayRes = await api.getDayAhead(initialDate);
      dayCache.current.set(initialDate, initialDayRes);
      setDayData(initialDayRes);
      setLoadingDay(false);

    } catch (err) {
      console.error('Global data load error:', err);
      setError(err.message || 'Failed to connect to Energy Analytics backend.');
    } finally {
      setLoadingGlobal(false);
    }
  }, []);

  // 2. Load day-ahead data when user changes selected date
  const changeDate = useCallback(async (newDate) => {
    setSelectedDate(newDate);
    setError(null);

    // If cached, display instantly
    if (dayCache.current.has(newDate)) {
      setDayData(dayCache.current.get(newDate));
      return;
    }

    setLoadingDay(true);
    setDayData(null);
    try {
      const res = await api.getDayAhead(newDate);
      dayCache.current.set(newDate, res);
      setDayData(res);
    } catch (err) {
      console.error(`Error loading day-ahead for ${newDate}:`, err);
      setError(`Failed to load day-ahead data for ${newDate}: ${err.message}`);
    } finally {
      setLoadingDay(false);
    }
  }, []);

  useEffect(() => {
    loadGlobalData();
  }, [loadGlobalData]);

  return {
    dates,
    selectedDate,
    dayData,
    metrics,
    hourlyMetrics,
    qualityReport,
    loadingGlobal,
    loadingDay,
    error,
    changeDate,
    retry: loadGlobalData,
  };
}
