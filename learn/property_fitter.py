"""Property fitter — fit progressions across stages (Rule 5).

For every measurable property across the ordered stage set, determines
how it changes and stores the result as an evaluatable Progression:

1. Constant: same value across all stages
2. Linear: y = intercept + slope * i (checked via R²)
3. Geometric: y = start * ratio^i (checked via log-linear R²)
4. Sequence: repeating cycle of values
5. Control points: raw per-stage values for interpolation

All fitting is computational — no ML. Semantic context from vision
(color_progression type, visual_hierarchy) selects the fitting strategy
when pure math is ambiguous (Rule 5 + semantic routing).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .types import Progression


# ---------------------------------------------------------------------------
#  Public API
# ---------------------------------------------------------------------------

def fit_property(
    name: str,
    values: List[Any],
    semantic_hint: str = "",
) -> Progression:
    """Fit a progression to a sequence of per-stage values.

    Args:
        name: Property name (e.g., "fill_color", "position_x").
        values: Per-stage values in stage order.
        semantic_hint: Optional context from vision (e.g., "gradient",
            "palette_cycle") to guide strategy selection.

    Returns:
        Progression with the best fit.
    """
    if not values:
        return Progression(name, "constant", {"value": None},
                           source_values=[])

    if len(values) == 1:
        return Progression(name, "constant", {"value": values[0]},
                           source_values=list(values))

    # Color values get special handling
    if _is_color_sequence(values):
        return _fit_color_progression(name, values, semantic_hint)

    # Numeric values
    if all(isinstance(v, (int, float)) and v is not None for v in values):
        return _fit_numeric(name, values, semantic_hint)

    # String or mixed values
    return _fit_categorical(name, values, semantic_hint)


def fit_spatial(
    name: str,
    values: List[float],
    n_stages: int,
) -> Progression:
    """Fit a spatial progression (position or size) that guarantees roundtrip.

    Always uses control_points interpolation through original values:
    - Roundtrip (Rule 10): evaluating at source indices reproduces exact values
    - Extrapolation: target indices map to source space via
      t = index * (n_source-1) / (total-1), so all stages distribute
      within the source envelope — no overflow beyond slide bounds

    Linear fits are NOT used for spatial data because they extrapolate
    beyond the source range when target_n > source_n, causing stages
    to overflow the slide.

    Args:
        name: Property name (position_x, position_y, size_cx, size_cy).
        values: Per-stage spatial values in EMU.
        n_stages: Source stage count.

    Returns:
        Progression that passes through all original points.
    """
    if len(values) < 2:
        return Progression(name, "constant",
                           {"value": values[0] if values else 0},
                           source_values=list(values))

    return Progression(
        name, "control_points",
        {"points": list(values), "n_source": n_stages},
        r_squared=1.0,
        source_values=list(values),
    )


def evaluate_progression(
    prog: Progression,
    index: int,
    total: int,
) -> Any:
    """Evaluate a progression at a given stage index.

    Args:
        prog: The fitted progression.
        index: 0-based stage index to evaluate at.
        total: Total number of stages being generated.

    Returns:
        The property value at this index.
    """
    ft = prog.fit_type
    p = prog.params

    if ft == "constant":
        return p.get("value")

    if ft == "linear":
        return p["intercept"] + p["slope"] * index

    if ft == "geometric":
        return p["start"] * p["ratio"] ** index

    if ft == "sequence":
        vals = p["values"]
        return vals[index % len(vals)] if vals else None

    if ft == "control_points":
        points = p["points"]
        n_source = p.get("n_source", len(points))
        if not points:
            return None
        # Map target index to source index space
        if total <= 1 or n_source <= 1:
            return points[0]
        t = index * (n_source - 1) / (total - 1)

        # Cycle-based evaluation for periodic/alternating patterns
        # (Rule 5: repeating patterns). Uses modular indexing to extend
        # the pattern to any N, preserving the alternation.
        use_cycle = (
            getattr(prog, 'interpolation_mode', '') == 'cycle'
            or getattr(prog, 'variation_type', '') == 'periodic'
        )
        if use_cycle:
            cycle_idx = index % len(points)
            return points[cycle_idx]

        # R9: Discrete property handling — use nearest-neighbor for
        # progressions tagged as discrete or categorical (e.g., rotation
        # flips, boolean flags, color accents). Interpolation between
        # discrete states produces invalid intermediate values.
        use_nearest = (
            getattr(prog, 'interpolation_mode', '') == 'nearest'
            or getattr(prog, 'variation_type', '') in ('discrete', 'categorical')
        )

        if use_nearest:
            # Snap to nearest source value
            nearest = round(t)
            nearest = max(0, min(nearest, len(points) - 1))
            return points[nearest]
        elif points and isinstance(points[0], (int, float)):
            return _interpolate(points, t)
        else:
            # Non-numeric: always nearest-neighbor
            nearest = round(t)
            nearest = max(0, min(nearest, len(points) - 1))
            return points[nearest]

    return None


# ---------------------------------------------------------------------------
#  Numeric fitting
# ---------------------------------------------------------------------------

def _fit_numeric(
    name: str,
    values: List[float],
    hint: str = "",
) -> Progression:
    """Fit a numeric sequence using constant → linear → geometric → control."""
    # Constant check
    if _is_constant(values):
        return Progression(name, "constant", {"value": values[0]},
                           r_squared=1.0, source_values=list(values))

    # Linear fit
    prog = _fit_linear(name, values)
    if prog.r_squared >= 0.95:
        return prog

    # Geometric fit (only if all positive and ratio is consistent)
    if all(v > 0 for v in values):
        gprog = _fit_geometric(name, values)
        if gprog.r_squared >= 0.95:
            return gprog

    # Sequence check (repeating pattern)
    sprog = _fit_sequence(name, values)
    if sprog is not None:
        return sprog

    # Fallback: control points
    return Progression(
        name, "control_points",
        {"points": list(values), "n_source": len(values)},
        r_squared=1.0,
        source_values=list(values),
    )


def _is_constant(values: List) -> bool:
    """Check if all values are the same (within tolerance for floats)."""
    if not values:
        return True
    first = values[0]
    for v in values[1:]:
        if isinstance(v, float) and isinstance(first, float):
            if abs(v - first) > max(abs(first) * 1e-6, 1e-6):
                return False
        elif v != first:
            return False
    return True


def _fit_linear(name: str, values: List[float]) -> Progression:
    """Fit y = intercept + slope * i using least squares."""
    n = len(values)
    xs = list(range(n))
    x_mean = sum(xs) / n
    y_mean = sum(values) / n

    ss_xy = sum((xs[i] - x_mean) * (values[i] - y_mean) for i in range(n))
    ss_xx = sum((xs[i] - x_mean) ** 2 for i in range(n))

    if ss_xx == 0:
        return Progression(name, "constant", {"value": y_mean},
                           r_squared=1.0, source_values=list(values))

    slope = ss_xy / ss_xx
    intercept = y_mean - slope * x_mean

    # R²
    ss_tot = sum((values[i] - y_mean) ** 2 for i in range(n))
    ss_res = sum((values[i] - (intercept + slope * xs[i])) ** 2
                 for i in range(n))
    r_sq = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0

    return Progression(
        name, "linear",
        {"intercept": intercept, "slope": slope},
        r_squared=r_sq,
        source_values=list(values),
    )


def _fit_geometric(name: str, values: List[float]) -> Progression:
    """Fit y = start * ratio^i via log-linear regression."""
    n = len(values)
    if any(v <= 0 for v in values):
        return Progression(name, "control_points",
                           {"points": list(values), "n_source": n},
                           r_squared=0.0, source_values=list(values))

    log_values = [math.log(v) for v in values]
    log_fit = _fit_linear(name + "_log", log_values)

    if log_fit.r_squared < 0.9:
        return Progression(name, "control_points",
                           {"points": list(values), "n_source": n},
                           r_squared=0.0, source_values=list(values))

    start = math.exp(log_fit.params["intercept"])
    ratio = math.exp(log_fit.params["slope"])

    # Compute R² in original space
    y_mean = sum(values) / n
    ss_tot = sum((v - y_mean) ** 2 for v in values)
    predicted = [start * ratio ** i for i in range(n)]
    ss_res = sum((values[i] - predicted[i]) ** 2 for i in range(n))
    r_sq = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0

    return Progression(
        name, "geometric",
        {"start": start, "ratio": ratio},
        r_squared=r_sq,
        source_values=list(values),
    )


def _fit_sequence(name: str, values: List) -> Optional[Progression]:
    """Detect a repeating cycle in the values."""
    n = len(values)
    if n < 4:
        return None

    for period in range(2, n // 2 + 1):
        cycle = values[:period]
        matches = sum(1 for i in range(n) if values[i] == cycle[i % period])
        if matches == n:
            return Progression(
                name, "sequence",
                {"values": list(cycle)},
                r_squared=1.0,
                source_values=list(values),
            )

    return None


# ---------------------------------------------------------------------------
#  Color fitting
# ---------------------------------------------------------------------------

def _is_color_sequence(values: List) -> bool:
    """Check if values look like hex color strings."""
    return all(
        isinstance(v, str) and len(v) == 6
        and all(c in '0123456789ABCDEFabcdef' for c in v)
        for v in values if v is not None
    )


def _fit_color_progression(
    name: str,
    values: List[str],
    hint: str = "",
) -> Progression:
    """Fit a color progression using semantic-guided strategy.

    Strategy selection (from vision context, not guessing):
    - hint contains "gradient" or "progression" → extrapolate HSL
    - hint contains "cycle" or "palette" → sequence
    - All unique colors with consistent hue step → extrapolate HSL
    - Repeating pattern detected → sequence
    - Default → control points (safe)
    """
    if _is_constant(values):
        return Progression(name, "constant", {"value": values[0]},
                           r_squared=1.0, source_values=list(values))

    # Sequence detection (exact repeating pattern)
    sprog = _fit_sequence(name, values)
    if sprog is not None:
        return sprog

    # HSL decomposition for analysis
    hsls = [_hex_to_hsl(v) for v in values]
    h_vals = [hsl[0] for hsl in hsls]
    s_vals = [hsl[1] for hsl in hsls]
    l_vals = [hsl[2] for hsl in hsls]

    # Check if any HSL component has a strong linear fit
    h_fit = _fit_linear(name + "_h", h_vals)
    s_fit = _fit_linear(name + "_s", s_vals)
    l_fit = _fit_linear(name + "_l", l_vals)

    # If hint suggests gradient/progression, use HSL decomposition
    hint_lower = hint.lower()
    use_hsl = (
        "gradient" in hint_lower
        or "progression" in hint_lower
        or "darkening" in hint_lower
        or "lightening" in hint_lower
    )

    # Or if the HSL fits are strong enough
    best_r2 = max(h_fit.r_squared, s_fit.r_squared, l_fit.r_squared)
    if use_hsl or best_r2 >= 0.85:
        return Progression(
            name, "control_points",
            {
                "points": list(values),
                "n_source": len(values),
                "color_space": "hsl",
                "h_fit": {"type": h_fit.fit_type, "params": h_fit.params,
                          "r2": h_fit.r_squared},
                "s_fit": {"type": s_fit.fit_type, "params": s_fit.params,
                          "r2": s_fit.r_squared},
                "l_fit": {"type": l_fit.fit_type, "params": l_fit.params,
                          "r2": l_fit.r_squared},
            },
            r_squared=best_r2,
            source_values=list(values),
        )

    # Default: store raw colors for interpolation
    return Progression(
        name, "control_points",
        {"points": list(values), "n_source": len(values)},
        r_squared=1.0,
        source_values=list(values),
    )


# ---------------------------------------------------------------------------
#  Categorical fitting
# ---------------------------------------------------------------------------

def _fit_categorical(
    name: str,
    values: List[Any],
    hint: str = "",
) -> Progression:
    """Fit non-numeric values (strings, booleans, etc.)."""
    if _is_constant(values):
        return Progression(name, "constant", {"value": values[0]},
                           r_squared=1.0, source_values=list(values))

    sprog = _fit_sequence(name, values)
    if sprog is not None:
        return sprog

    return Progression(
        name, "control_points",
        {"points": list(values), "n_source": len(values)},
        r_squared=1.0,
        source_values=list(values),
    )


# ---------------------------------------------------------------------------
#  Interpolation
# ---------------------------------------------------------------------------

def _interpolate(points: List[float], t: float) -> float:
    """Linear interpolation through control points.

    Args:
        points: Source values at indices 0, 1, ..., n-1.
        t: Fractional index to evaluate at (may be non-integer).

    Returns:
        Interpolated value. Clamps to first/last for extrapolation.
    """
    n = len(points)
    if n == 0:
        return 0.0
    if n == 1:
        return points[0]

    # Clamp to range for safety
    t = max(0.0, min(t, n - 1.0))

    i = int(t)
    if i >= n - 1:
        return points[-1]

    frac = t - i
    return points[i] * (1.0 - frac) + points[i + 1] * frac


# ---------------------------------------------------------------------------
#  Color utilities
# ---------------------------------------------------------------------------

def _hex_to_hsl(hex_color: str) -> Tuple[float, float, float]:
    """Convert hex RGB to HSL (h=0-360, s=0-1, l=0-1)."""
    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0

    max_c = max(r, g, b)
    min_c = min(r, g, b)
    l = (max_c + min_c) / 2.0

    if max_c == min_c:
        h = s = 0.0
    else:
        d = max_c - min_c
        s = d / (2.0 - max_c - min_c) if l > 0.5 else d / (max_c + min_c)
        if max_c == r:
            h = (g - b) / d + (6.0 if g < b else 0.0)
        elif max_c == g:
            h = (b - r) / d + 2.0
        else:
            h = (r - g) / d + 4.0
        h *= 60.0

    return (h, s, l)
