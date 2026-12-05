"""FastAPI Application for UK National Wind Generation Day-Ahead Analysis."""

import logging
import os
import re
from datetime import date, timedelta
from typing import List, Optional
from pydantic import BaseModel

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware

from contextlib import asynccontextmanager

from app.config import ANALYSIS_END, ANALYSIS_MONTH, ANALYSIS_START, ANALYSIS_YEAR
from app.database import get_db_connection, init_db
from app.schemas import (
    DataQualityReport,
    DayAheadResponse,
    EvaluationBenchmarkResponse,
    HourlyDayAheadResponse,
    HourlyMetric,
    MetricsSummaryResponse,
)
from app.services.alignment import AlignmentService
from app.services.evaluation import EvaluationDataError, EvaluationService
from app.services.metrics import MetricsService

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    """Lifespan context manager to ensure database is initialized on startup."""
    init_db()
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM actual_wind")
            count = cursor.fetchone()[0]
            if count == 0:
                logger.info("Database is empty on startup. Triggering ingestion pipeline...")
                from app.services.ingestion import IngestionService
                service = IngestionService()
                service.run_ingestion()
                logger.info("Startup raw data ingestion completed.")
    except Exception as e:
        logger.warning(f"Startup database check/ingestion notice: {e}")
    yield


app = FastAPI(
    title="UK Wind Energy Analytics API",
    description="Day-ahead wind generation forecast and actuals analysis API for the configured date range.",
    version="1.0.0",
    lifespan=lifespan,
)

# Configure CORS for local development and production Vercel origins
cors_origins_env = os.getenv("ALLOWED_ORIGINS", os.getenv("CORS_ORIGINS", ""))
allowed_origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
if cors_origins_env:
    for origin in cors_origins_env.split(","):
        clean_origin = origin.strip()
        if clean_origin and clean_origin not in allowed_origins:
            allowed_origins.append(clean_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins if "*" not in allowed_origins else ["*"],
    allow_origin_regex=r"^https://.*\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

aligner = AlignmentService()
evaluation_service = EvaluationService(aligner=aligner)


@app.get("/", tags=["Health"])
def root_endpoint():
    """Root health check and welcome endpoint."""
    return {
        "status": "healthy",
        "service": "UK Wind Energy Analytics API",
        "version": "1.0.0",
        "analysis_period": f"{ANALYSIS_YEAR:04d}-{ANALYSIS_MONTH:02d}",
        "analysis_start": ANALYSIS_START,
        "analysis_end": ANALYSIS_END,
    }


@app.get("/health", tags=["Health"])
def health():
    """Service health check."""
    return {"status": "ok"}


@app.get("/api/health", tags=["Health"])
def health_check():
    """Service health check."""
    return {"status": "ok"}


@app.get(
    "/api/dates",
    response_model=List[str],
    tags=["Analysis"],
    summary="List configured delivery dates",
)
def get_available_dates():
    """Return configured delivery dates in ascending order (YYYY-MM-DD)."""
    return aligner.get_available_dates()


def parse_analysis_date(date_str: str) -> date:
    """Validate a request date and ensure it is within the configured analysis range."""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid date format: '{date_str}'. Expected YYYY-MM-DD.",
        )

    try:
        delivery_date = date.fromisoformat(date_str)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid calendar date: {exc}",
        ) from exc

    if not date.fromisoformat(ANALYSIS_START) <= delivery_date <= date.fromisoformat(ANALYSIS_END):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Date '{date_str}' is outside the analysis period ({ANALYSIS_START} to {ANALYSIS_END}).",
        )
    return delivery_date


@app.get(
    "/api/day-ahead",
    response_model=DayAheadResponse,
    tags=["Analysis"],
    summary="Get 48 settlement periods for a delivery date",
)
def get_day_ahead(
    date_str: str = Query(..., alias="date", description="Delivery date (YYYY-MM-DD)")
):
    """Return exactly 48 chronological settlement periods for the specified delivery date.

    Each period contains actual generation, day-ahead forecast (published <= D-1 11:00 UTC),
    the generation difference (actual - forecast), and the forecast publication timestamp.
    """
    d = parse_analysis_date(date_str)
    periods = aligner.get_day_ahead_periods(d)
    return DayAheadResponse(date=date_str, settlementPeriods=periods)


@app.get(
    "/api/day-ahead/hourly",
    response_model=HourlyDayAheadResponse,
    tags=["Analysis"],
    summary="Get 24 hourly-aligned records for a delivery date",
)
def get_hourly_day_ahead(
    date_str: str = Query(..., alias="date", description="Delivery date (YYYY-MM-DD)")
):
    """Return hourly means of FUELHH actuals aligned to eligible hourly WINDFOR forecasts."""
    delivery_date = parse_analysis_date(date_str)
    periods = aligner.get_day_ahead_hourly_periods(delivery_date)
    return HourlyDayAheadResponse(date=date_str, hourlyPeriods=periods)


@app.get(
    "/api/metrics/summary",
    response_model=MetricsSummaryResponse,
    tags=["Metrics"],
    summary="Overall configured-range hourly day-ahead forecast accuracy metrics",
)
def get_metrics_summary():
    """Calculate metrics on hourly means of the half-hourly actual generation:
    
    - MAE: Mean Absolute Error (MW)
    - RMSE: Root Mean Squared Error (MW)
    - Mean Error / Directional Bias: Mean(actual - forecast) (MW)
    - nMAE: Normalized MAE (% of mean actual generation)
    - Sample counts for comparable and missing periods
    """
    records = aligner.get_all_hourly_aligned_periods()
    return MetricsService.calculate_summary_metrics(records)


@app.get(
    "/api/metrics/hourly",
    response_model=List[HourlyMetric],
    tags=["Metrics"],
    summary="UTC hour (0-23) forecast error distribution",
)
def get_hourly_metrics():
    """Calculate forecast error metrics grouped by UTC delivery hour."""
    records = aligner.get_all_hourly_aligned_periods()
    return MetricsService.calculate_utc_hour_distribution(records)


@app.get(
    "/api/evaluation/benchmark",
    response_model=EvaluationBenchmarkResponse,
    tags=["Evaluation"],
    summary="Compare rolling-origin models with eligible WINDFOR forecasts",
)
def get_evaluation_benchmark():
    """Evaluate the weather-driven models on chronologically held-out delivery days."""
    try:
        return evaluation_service.benchmark()
    except EvaluationDataError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get(
    "/api/data-quality",
    response_model=DataQualityReport,
    tags=["Quality"],
    summary="Configured-range data quality and alignment report",
)
def get_data_quality():
    """Return pipeline data quality statistics: record counts, missing periods, duplicates."""
    return aligner.get_data_quality_report()


class CopilotChatRequest(BaseModel):
    question: str
    date: str = ANALYSIS_START


@app.post(
    "/api/copilot/chat",
    tags=["Evaluation"],
    summary="Explain the forecast cutoff and measured evaluation metrics",
)
def copilot_chat(req: CopilotChatRequest):
    """Explain evaluation metrics and the forecast cutoff without operational advice."""
    q = req.question.lower()
    delivery_date = parse_analysis_date(req.date)
    selected_date = delivery_date.isoformat()

    if "cutoff" in q or "d-1" in q or "11:00" in q or "gate" in q or "zero-leakage" in q:
        cutoff_date = delivery_date - timedelta(days=1)
        answer = (
            f"For delivery on {selected_date}, the evaluation cutoff is "
            f"{cutoff_date.isoformat()} 11:00 UTC. The hourly alignment selects a WINDFOR "
            "forecast published at or before that cutoff; later publications are not eligible."
        )
    elif any(term in q for term in ("accuracy", "bias", "mae", "rmse")):
        metrics = MetricsService.calculate_summary_metrics(
            aligner.get_day_ahead_hourly_periods(delivery_date)
        )
        if metrics.comparablePeriods == 0:
            answer = f"No comparable hourly forecast and actual observations are available for {selected_date}."
        else:
            answer = (
                f"For {selected_date}, {metrics.comparablePeriods} hourly observations are comparable. "
                f"MAE: {metrics.maeMW:.1f} MW; RMSE: {metrics.rmseMW:.1f} MW; "
                f"mean error (actual minus forecast): {metrics.meanErrorMW:.1f} MW."
            )
    else:
        answer = (
            "This prototype evaluates archived forecasts; it does not estimate cashout prices "
            "or recommend dispatch or procurement actions. Ask about the cutoff or evaluation metrics."
        )

    return {
        "answer": answer,
        "date": selected_date,
        "status": "success",
    }
