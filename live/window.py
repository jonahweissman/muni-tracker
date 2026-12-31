"""Turn a predicted distribution into what to show."""
import numpy as np
QS = [.05, .15, .25, .35, .5, .65, .75, .85, .95]


def spread(h, qv):
    """Quantiles of seconds-until-arrival: sorted, never negative."""
    return np.maximum(np.asarray(h, float)[:, None] + np.sort(qv, axis=1), 0)


def cdf(arr, t):
    """Chance of arriving by t, interpolating between quantiles."""
    pad = (arr[:, -1] - arr[:, 0] + 60) * .5
    A = np.column_stack([arr[:, 0] - pad, arr, arr[:, -1] + pad]); lo = np.array([0, *QS, 1.])
    k = (A <= t[:, None]).sum(1).clip(1, A.shape[1] - 1); i = np.arange(len(t)); a, b = A[i, k - 1], A[i, k]
    return lo[k - 1] + (lo[k] - lo[k - 1]) * np.clip((t - a) / np.maximum(b - a, 1), 0, 1)


def limits(m):
    """Contract window for a prediction of m whole minutes: seconds allowed early, late."""
    return (np.select([m <= 5, m <= 10, m <= 45], [60, 90, 120], 180),
            np.select([m <= 5, m <= 10, m <= 15, m <= 20, m <= 30, m <= 45], [120, 150, 180, 240, 300, 360], 420))


def aim(arr):
    """Whole minute with the best chance of landing in the contract window, and that chance."""
    m0 = np.floor(arr[:, QS.index(.5)] / 60); best = np.zeros(len(arr)); val = np.full(len(arr), -1.)
    for s in range(-7, 4):
        m = np.maximum(m0 + s, 0); e, l = limits(m); p = cdf(arr, m * 60 + l) - cdf(arr, m * 60 - e)
        w = p > val; best[w], val[w] = m[w], p[w]
    return best, val
