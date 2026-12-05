"""Pydantic schemas for API request validation and response serialization."""

from typing import List, Optional
from pydantic import BaseModel, Field


class SettlementPeriodRecord(BaseModel):
    """Wind actual and aligned day-ahead forecast for a single settlement period."""
    settlementPeriod: int = Field(..., ge=1, le=48, description="Settlement period number (1-48)")
    startTime: str = Field(..., description="Target 30-minute delivery period start time in ISO 8601 UTC")
    actualMW: Optional[float] = Field(None, description="Actual wind generation in MW")
    actualPublishTime: Optional[str] = Field(None, description="Publication timestamp of the actual generation")
    forecastMW: Optional[float] = Field(None, description="Day-ahead forecast wind generation in MW")
    differenceMW: Optional[float] = Field(None, description="Actual minus forecast wind generation (MW)")
    forecastPublishTime: Optional[str] = Field(None, description="Publication timestamp of the selected day-ahead forecast")


class DayAheadResponse(BaseModel):
    """Response containing 48 settlement periods for a requested delivery date."""
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", description="Delivery date (YYYY-MM-DD)")
    settlementPeriods: List[SettlementPeriodRecord] = Field(..., description="Chronological settlement periods")


class HourlyAlignedRecord(BaseModel):
    """Hourly mean actual and day-ahead forecast for one UTC delivery hour."""
    hourUTC: int = Field(..., ge=0, le=23, description="UTC delivery hour (0-23)")
    startTime: str = Field(..., description="UTC start time of the delivery hour")
    actualMW: Optional[float] = Field(None, description="Mean of both FUELHH half-hours in the hour")
    actualPublishTime: Optional[str] = Field(None, description="Latest publication timestamp of the two FUELHH actuals")
    forecastMW: Optional[float] = Field(None, description="Eligible hourly WINDFOR forecast in MW")
    differenceMW: Optional[float] = Field(None, description="Hourly actual minus forecast in MW")
    forecastPublishTime: Optional[str] = Field(None, description="Publication timestamp of the selected forecast")


class HourlyDayAheadResponse(BaseModel):
    """Response containing 24 hourly aligned records for one delivery date."""
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", description="Delivery date (YYYY-MM-DD)")
    hourlyPeriods: List[HourlyAlignedRecord] = Field(..., description="Chronological UTC delivery hours")


class MetricsSummaryResponse(BaseModel):
    """Summary accuracy metrics for the configured range of hourly wind forecasts."""
    maeMW: Optional[float] = Field(None, description="Mean Absolute Error in MW")
    rmseMW: Optional[float] = Field(None, description="Root Mean Squared Error in MW")
    meanErrorMW: Optional[float] = Field(None, description="Mean Error / Directional Bias in MW (actual - forecast)")
    nMAEPercent: Optional[float] = Field(None, description="Normalized MAE as percentage of mean actual generation")
    comparablePeriods: int = Field(..., description="Count of periods where both actual and forecast are present")
    missingActualPeriods: int = Field(..., description="Count of periods missing actual generation")
    missingForecastPeriods: int = Field(..., description="Count of periods missing eligible day-ahead forecast")


class SettlementPeriodMetric(BaseModel):
    """Error metrics for an individual settlement period (1-48)."""
    settlementPeriod: int = Field(..., ge=1, le=48, description="Settlement period number (1-48)")
    averageErrorMW: Optional[float] = Field(None, description="Average directional error in MW (actual - forecast)")
    maeMW: Optional[float] = Field(None, description="Mean Absolute Error in MW")
    sampleCount: int = Field(..., description="Number of comparable samples for this settlement period")


class HourlyMetric(BaseModel):
    """Error metrics for one UTC delivery hour."""
    hourUTC: int = Field(..., ge=0, le=23, description="UTC delivery hour (0-23)")
    averageErrorMW: Optional[float] = Field(None, description="Mean hourly actual minus forecast in MW")
    maeMW: Optional[float] = Field(None, description="Mean absolute hourly error in MW")
    sampleCount: int = Field(..., description="Number of comparable days for this UTC hour")


class DataQualityReport(BaseModel):
    """Data quality and alignment report for the configured date range."""
    expectedDeliveryPeriods: int
    actualRecords: int
    forecastRecordsLoaded: int
    alignedPeriods: int
    missingActuals: int
    missingEligibleForecasts: int
    duplicateActualsRemoved: int
    duplicateForecastsRemoved: int


class BenchmarkEstimate(BaseModel):
    """Point estimate and day-cluster bootstrap 95% confidence interval."""
    value: float
    lower95: float
    upper95: float


class BenchmarkModelResult(BaseModel):
    """Out-of-fold metrics for one benchmark model."""
    modelName: str
    maeMW: BenchmarkEstimate
    rmseMW: BenchmarkEstimate
    meanErrorMW: BenchmarkEstimate
    skillScoreMAE: Optional[BenchmarkEstimate] = Field(
        None, description="MAE skill score: 1 - model MAE / Elexon WINDFOR MAE"
    )
    skillScoreRMSE: Optional[BenchmarkEstimate] = Field(
        None, description="RMSE skill score: 1 - model RMSE / Elexon WINDFOR RMSE"
    )
    skillScoreMAEVsRecalibrated: Optional[BenchmarkEstimate] = Field(
        None,
        description=(
            "MAE skill score: 1 - model MAE / WINDFOR linear recalibration MAE"
        ),
    )
    skillScoreRMSEVsRecalibrated: Optional[BenchmarkEstimate] = Field(
        None,
        description=(
            "RMSE skill score: 1 - model RMSE / WINDFOR linear recalibration RMSE"
        ),
    )


class BenchmarkFold(BaseModel):
    """One expanding-window, day-based validation fold."""
    trainStartDate: str
    trainEndDate: str
    testStartDate: str
    testEndDate: str
    trainDays: int
    testDays: int


class QuantileBenchmarkResult(BaseModel):
    """Out-of-fold LightGBM quantile scores and central interval calibration."""
    p10PinballLossMW: BenchmarkEstimate
    p50PinballLossMW: BenchmarkEstimate
    p90PinballLossMW: BenchmarkEstimate
    intervalCoverage80Percent: BenchmarkEstimate
    meanIntervalWidthMW: BenchmarkEstimate
    quantileCrossingHoursCorrected: int
    evaluatedHours: int
    correctionRule: str


class EvaluationBenchmarkResponse(BaseModel):
    """Rolling-origin model comparison against the eligible Elexon forecast."""
    analysisStartDate: str
    analysisEndDate: str
    outOfFoldStartDate: str
    outOfFoldEndDate: str
    trainingScheme: str
    featureSet: str
    cutoffRule: str
    nwpAvailabilityNote: str
    randomSeed: int
    bootstrapSamples: int
    minimumTrainingDays: int
    trainingWarmupHours: int
    testBlockDays: int
    foldCount: int
    evaluatedHours: int
    evaluatedDays: int
    excludedHours: int
    folds: List[BenchmarkFold]
    models: List[BenchmarkModelResult]
    quantileEvaluation: QuantileBenchmarkResult
