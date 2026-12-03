"""Numerical building blocks: linear fit, residuals and error metrics."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.stats import t as student_t


class NumericsError(ValueError):
    """Raised when inputs are unsuitable for a calculation."""


@dataclass
class FitResult:
    slope: float
    intercept: float
    r2: float
    slope_stderr: float
    intercept_stderr: float
    n: int
    residuals: np.ndarray
    fitted: np.ndarray
    slope_ci95: tuple[float, float] = (float("nan"), float("nan"))

    @property
    def rmse(self) -> float:
        return float(np.sqrt(np.mean(self.residuals**2)))


def _as_1d(a, name: str) -> np.ndarray:
    arr = np.asarray(a, dtype=float)
    if arr.ndim != 1:
        raise NumericsError(f"{name} must be one-dimensional")
    if arr.size == 0:
        raise NumericsError(f"{name} is empty")
    if not np.all(np.isfinite(arr)):
        raise NumericsError(f"{name} contains non-finite values")
    return arr


def linear_fit(x, y) -> FitResult:
    """Ordinary least squares y = slope * x + intercept."""
    xa, ya = _as_1d(x, "x"), _as_1d(y, "y")
    if xa.size != ya.size:
        raise NumericsError("x and y must have the same length")
    n = xa.size
    if n < 3:
        raise NumericsError("at least 3 points are required for a fit")
    xm, ym = xa.mean(), ya.mean()
    sxx = float(np.sum((xa - xm) ** 2))
    if sxx <= 0.0 or np.isclose(sxx, 0.0):
        raise NumericsError("x values are all identical")
    slope = float(np.sum((xa - xm) * (ya - ym)) / sxx)
    intercept = float(ym - slope * xm)
    fitted = slope * xa + intercept
    resid = ya - fitted
    ss_res = float(np.sum(resid**2))
    ss_tot = float(np.sum((ya - ym) ** 2))
    r2 = 1.0 if ss_tot == 0.0 and ss_res == 0.0 else (1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0)
    dof = n - 2
    s2 = ss_res / dof
    slope_se = float(np.sqrt(s2 / sxx))
    intercept_se = float(np.sqrt(s2 * (1.0 / n + xm**2 / sxx)))
    t_crit = float(student_t.ppf(0.975, dof))
    ci = (slope - t_crit * slope_se, slope + t_crit * slope_se)
    return FitResult(slope, intercept, r2, slope_se, intercept_se, n, resid, fitted, ci)


def rmse(pred, obs) -> float:
    p, o = _as_1d(pred, "pred"), _as_1d(obs, "obs")
    if p.size != o.size:
        raise NumericsError("pred and obs must have the same length")
    return float(np.sqrt(np.mean((p - o) ** 2)))


def nrmse(pred, obs) -> float:
    """RMSE divided by the mean absolute observed value."""
    o = _as_1d(obs, "obs")
    scale = float(np.mean(np.abs(o)))
    if scale == 0.0:
        raise NumericsError("mean absolute observed value is zero, relative error undefined")
    return rmse(pred, o) / scale


def relative_errors(pred, obs, floor_fraction: float = 1e-3) -> tuple[np.ndarray, np.ndarray]:
    """Relative errors |pred-obs|/|obs| at points where |obs| > floor_fraction*max|obs|. Returns (errors, mask)."""
    p, o = _as_1d(pred, "pred"), _as_1d(obs, "obs")
    if p.size != o.size:
        raise NumericsError("pred and obs must have the same length")
    peak = float(np.max(np.abs(o)))
    if peak == 0.0:
        raise NumericsError("all observed values are zero")
    mask = np.abs(o) > floor_fraction * peak
    return np.abs(p[mask] - o[mask]) / np.abs(o[mask]), mask


def max_relative_error(pred, obs, floor_fraction: float = 1e-3) -> float:
    errs, _ = relative_errors(pred, obs, floor_fraction)
    return float(np.max(errs))


def relative_difference(value: float, reference: float) -> float:
    """|value-reference| / |reference|. Falls back to the absolute difference if reference is 0."""
    if reference == 0.0:
        return abs(value - reference)
    return abs(value - reference) / abs(reference)


def residual_summary(residuals) -> dict:
    r = _as_1d(residuals, "residuals")
    lag1 = 0.0
    if r.size > 2 and np.std(r) > 0:
        a, b = r[:-1] - r.mean(), r[1:] - r.mean()
        denom = float(np.sum((r - r.mean()) ** 2))
        lag1 = float(np.sum(a * b) / denom) if denom > 0 else 0.0
    return {
        "mean": float(np.mean(r)),
        "std": float(np.std(r, ddof=1)) if r.size > 1 else 0.0,
        "max_abs": float(np.max(np.abs(r))),
        "lag1_autocorrelation": lag1,
    }
