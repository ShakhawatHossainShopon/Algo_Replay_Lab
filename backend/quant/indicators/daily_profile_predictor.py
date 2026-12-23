"""
Asset-Wise AI Daily Profile Predictor (Ported from AI KillZONE)
---------------------------------------------------------------
Combines ICT Kill Zone session metric extraction (NY Time: America/New_York),
9-case rule scoring (`CASES` + `score_case`), and a Calibrated RandomForest
archetype classifier (65% Rule + 35% ML blend) to predict today's Daily Profile
independently for any active asset.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import numpy as np

try:
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.ensemble import RandomForestClassifier
    _HAS_SKLEARN = True
except Exception:
    _HAS_SKLEARN = False

NY_TZ = ZoneInfo("America/New_York")

CASES: List[Dict[str, Any]] = [
    {
        "id": 1,
        "n": "Expansion",
        "a": "Asian expands strongly.",
        "l": "London continues in the same direction with protected pullbacks.",
        "ny": "Continuation: London breaks its high or low, pulls back without taking the opposite London extreme, then expands again.",
        "am": ["expand"],
        "lm": ["expand", "continue"],
        "sweep": "no",
        "strong": "yes",
        "bias_action": "continuation",
        "target_type": "trend_expansion",
    },
    {
        "id": 2,
        "n": "LN Range, NY Manipulation",
        "a": "Asian expands strongly.",
        "l": "London consolidates in a range.",
        "ny": "New York takes London-session liquidity, a market structure shift (MSS) follows, then price expands.",
        "am": ["expand"],
        "lm": ["range"],
        "sweep": "no",
        "strong": "no",
        "bias_action": "manipulation_reversal",
        "target_type": "london_liquidity_sweep",
    },
    {
        "id": 3,
        "n": "LN Exp & NY Continuation",
        "a": "Asian consolidates.",
        "l": "London takes Asian liquidity and expands.",
        "ny": "New York pulls back; price resumes expansion outside the Kill Zones.",
        "am": ["range"],
        "lm": ["expand", "continue"],
        "sweep": "yes",
        "strong": "yes",
        "bias_action": "continuation",
        "target_type": "asian_liquidity_expansion",
    },
    {
        "id": 4,
        "n": "LN Exp, NY Consolidation",
        "a": "Asian consolidates.",
        "l": "London takes Asian liquidity and expands very strongly.",
        "ny": "New York consolidates after the major London expansion.",
        "am": ["range"],
        "lm": ["expand"],
        "sweep": "yes",
        "strong": "yes",
        "bias_action": "consolidation_caution",
        "target_type": "range_bound",
    },
    {
        "id": 5,
        "n": "Asn & Ln Exp, NY Consolidation",
        "a": "Asian expands directionally.",
        "l": "London continues expanding in the same direction.",
        "ny": "New York consolidates after the Asian and London expansions.",
        "am": ["expand", "directional"],
        "lm": ["expand", "continue"],
        "sweep": "no",
        "strong": "yes",
        "bias_action": "consolidation_caution",
        "target_type": "exhaustion_range",
    },
    {
        "id": 6,
        "n": "NY Manipulation",
        "a": "Asian consolidates.",
        "l": "London also consolidates.",
        "ny": "New York takes liquidity from both Asian and London sessions, then expands directionally.",
        "am": ["range"],
        "lm": ["range"],
        "sweep": "no",
        "strong": "no",
        "bias_action": "dual_sweep_reversal",
        "target_type": "dual_session_liquidity",
    },
    {
        "id": 7,
        "n": "NY Full Reversal",
        "a": "Asian consolidates.",
        "l": "London takes Asian liquidity and expands strongly.",
        "ny": "New York fully reverses the London move and expands in the opposite direction, following the directional bias.",
        "am": ["range"],
        "lm": ["expand", "continue"],
        "sweep": "yes",
        "strong": "yes",
        "bias_action": "full_reversal",
        "target_type": "macro_bias_reversal",
    },
    {
        "id": 8,
        "n": "Outside Expansion",
        "a": "Asian consolidates.",
        "l": "London consolidates.",
        "ny": "Expansion occurs outside the defined Kill Zones.",
        "am": ["range"],
        "lm": ["range"],
        "sweep": "no",
        "strong": "no",
        "bias_action": "delayed_expansion",
        "target_type": "late_session_trend",
    },
    {
        "id": 9,
        "n": "Seek And Destroy",
        "a": "Asian price moves directionally.",
        "l": "London takes Asian liquidity.",
        "ny": "New York takes London liquidity; no significant expansion is recorded.",
        "am": ["directional", "expand"],
        "lm": ["liquidity"],
        "sweep": "yes",
        "strong": "no",
        "bias_action": "avoid_chop",
        "target_type": "liquidity_hunt",
    },
]

_ARCHETYPE_FEATURES: Dict[int, List[float]] = {
    1: [1.8, 1, 2.2, 1, 0, 1, 1],
    2: [1.8, 1, 0.6, 0, 0, 0, 1],
    3: [0.6, 0, 2.0, 1, 1, 1, 1],
    4: [0.5, 0, 2.8, 1, 1, 1, 0],
    5: [1.5, 1, 1.8, 1, 0, 1, 1],
    6: [0.5, 0, 0.6, 0, 0, 0, 0],
    7: [0.6, 0, 2.2, -1, 1, 1, 1],
    8: [0.5, 0, 0.5, 0, 0, 0, 0],
    9: [1.4, 1, 0.8, -1, 1, 0, 0],
}


def score_case(c: Dict[str, Any], s: Dict[str, Any]) -> Dict[str, Any]:
    earned = 0
    total = 0

    def test(known: bool, match: bool, weight: int) -> None:
        nonlocal earned, total
        if not known:
            return
        total += weight
        if match:
            earned += weight

    test(s.get("asia") != "unknown", s.get("asia") in c["am"], 3)
    test(s.get("london") != "unknown", s.get("london") in c["lm"], 3)
    test(s.get("sweep") != "unknown", s.get("sweep") == c["sweep"], 1)
    test(s.get("strong") != "unknown", s.get("strong") == c["strong"], 1)

    asia_dir = s.get("asiaDir", "unknown")
    london_dir = s.get("londonDir", "unknown")
    if asia_dir != "unknown" and london_dir != "unknown":
        if c["id"] in (1, 3, 5):
            test(True, asia_dir == london_dir, 1)
        if c["id"] == 7:
            test(True, asia_dir != london_dir, 1)

    bias = s.get("bias", "unknown")
    if bias != "unknown" and london_dir != "unknown" and c["id"] in (1, 3, 5):
        test(True, bias == london_dir, 1)

    score = round((earned / total) * 100) if total > 0 else 0
    return {"case": c, "score": score, "earned": earned, "total": total}


class DailyProfilePredictor:
    def __init__(self) -> None:
        self.model = None
        if _HAS_SKLEARN:
            self._train_classifier()

    def _train_classifier(self) -> None:
        X: List[np.ndarray] = []
        y: List[int] = []
        rng = np.random.RandomState(42)
        for cid, feat in _ARCHETYPE_FEATURES.items():
            base = np.array(feat, dtype=float)
            for _ in range(80):
                X.append(base + rng.normal(0, 0.15, size=len(feat)))
                y.append(cid)
        base_rf = RandomForestClassifier(n_estimators=100, max_depth=6, random_state=42)
        self.model = CalibratedClassifierCV(base_rf, method="sigmoid", cv=3)
        self.model.fit(np.array(X), np.array(y))

    @staticmethod
    def extract_session_inputs(candles: List[Dict[str, Any]], d1_bias: Optional[str] = None) -> Dict[str, Any]:
        if not candles or len(candles) < 16:
            return {
                "asia": "unknown", "asiaDir": "unknown",
                "london": "unknown", "londonDir": "unknown",
                "sweep": "unknown", "strong": "unknown", "bias": "unknown",
                "atr": None, "asian_range": None, "london_range": None,
            }

        highs = np.array([float(c["high"]) for c in candles])
        lows = np.array([float(c["low"]) for c in candles])
        closes = np.array([float(c["close"]) for c in candles])
        tr = np.maximum(highs[1:] - lows[1:], np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])))
        atr = float(np.mean(tr[-14:])) if len(tr) >= 14 else (float(np.mean(tr)) if len(tr) > 0 else 1.0)
        if atr <= 0:
            atr = max(1e-6, float(closes[-1]) * 0.002)

        latest_u = int(candles[-1]["time"])
        asia_c: List[Dict[str, Any]] = []
        london_c: List[Dict[str, Any]] = []
        for c in candles:
            u = int(c["time"])
            if (latest_u - u) > 86400:
                continue
            ny_dt = datetime.fromtimestamp(u, tz=timezone.utc).astimezone(NY_TZ)
            hr = ny_dt.hour
            # NY Time: Asian 19:00-00:00 (and 00:00-02:00 pre-London), London 02:00-07:00
            if hr >= 19 or hr < 2:
                asia_c.append(c)
            elif 2 <= hr < 7:
                london_c.append(c)

        asia_hi = max(float(c["high"]) for c in asia_c) if asia_c else None
        asia_lo = min(float(c["low"]) for c in asia_c) if asia_c else None
        asia_rng = (asia_hi - asia_lo) if (asia_hi is not None and asia_lo is not None) else 0.0

        asia_dir = "unknown"
        asia_beh = "unknown"
        if len(asia_c) >= 3 and asia_rng > 0:
            a_net = float(asia_c[-1]["close"]) - float(asia_c[0]["open"])
            if abs(a_net) > 0.4 * asia_rng:
                asia_dir = "bull" if a_net > 0 else "bear"
            if asia_rng > 1.8 * atr:
                asia_beh = "expand"
            elif abs(a_net) > 0.6 * asia_rng:
                asia_beh = "directional"
            else:
                asia_beh = "range"

        ln_hi = max(float(c["high"]) for c in london_c) if london_c else None
        ln_lo = min(float(c["low"]) for c in london_c) if london_c else None
        ln_rng = (ln_hi - ln_lo) if (ln_hi is not None and ln_lo is not None) else 0.0

        ln_dir = "unknown"
        ln_beh = "unknown"
        sweep = "no"
        strong = "no"
        if len(london_c) >= 2 and ln_rng > 0:
            l_net = float(london_c[-1]["close"]) - float(london_c[0]["open"])
            if abs(l_net) > 0.3 * ln_rng:
                ln_dir = "bull" if l_net > 0 else "bear"
            if asia_hi is not None and asia_lo is not None and (ln_hi > asia_hi or ln_lo < asia_lo):
                sweep = "yes"
            if ln_rng > 2.0 * atr or abs(l_net) > 1.5 * atr:
                strong = "yes"
            if sweep == "yes" and asia_dir != "unknown" and ln_dir != asia_dir:
                ln_beh = "reverse"
            elif sweep == "yes" and strong == "no":
                ln_beh = "liquidity"
            elif asia_dir != "unknown" and ln_dir == asia_dir and strong == "yes":
                ln_beh = "continue"
            elif strong == "yes":
                ln_beh = "expand"
            else:
                ln_beh = "range"

        bias = "unknown"
        if d1_bias and str(d1_bias).upper() in ("BULLISH", "BULL", "BUY"):
            bias = "bull"
        elif d1_bias and str(d1_bias).upper() in ("BEARISH", "BEAR", "SELL"):
            bias = "bear"
        elif len(closes) >= 50:
            bias = "bull" if float(closes[-1]) > float(np.mean(closes[-50:])) else "bear"

        return {
            "asia": asia_beh,
            "asiaDir": asia_dir,
            "london": ln_beh,
            "londonDir": ln_dir,
            "sweep": sweep,
            "strong": strong,
            "bias": bias,
            "atr": round(atr, 5),
            "asian_range": {"high": asia_hi, "low": asia_lo, "range_points": round(asia_rng, 5) if asia_rng else None},
            "london_range": {"high": ln_hi, "low": ln_lo, "range_points": round(ln_rng, 5) if ln_rng else None},
        }

    def predict(self, symbol: str, candles: List[Dict[str, Any]], d1_bias: Optional[str] = None) -> Dict[str, Any]:
        s = self.extract_session_inputs(candles, d1_bias=d1_bias)
        f_asia_r = 1.8 if s["asia"] == "expand" else (1.2 if s["asia"] == "directional" else 0.6)
        f_asia_d = 1.0 if s["asiaDir"] == "bull" else (-1.0 if s["asiaDir"] == "bear" else 0.0)
        f_ln_r = 2.2 if s["strong"] == "yes" else 0.8
        f_ln_d = 1.0 if s["londonDir"] == "bull" else (-1.0 if s["londonDir"] == "bear" else 0.0)
        f_sw = 1.0 if s["sweep"] == "yes" else 0.0
        f_st = 1.0 if s["strong"] == "yes" else 0.0
        f_bi = 1.0 if s["bias"] == "bull" else (-1.0 if s["bias"] == "bear" else 0.0)
        vec = np.array([[f_asia_r, f_asia_d, f_ln_r, f_ln_d, f_sw, f_st, f_bi]], dtype=float)

        ml_prob_map: Dict[int, float] = {}
        if self.model is not None:
            probs = self.model.predict_proba(vec)[0]
            for cls, prob in zip(self.model.classes_, probs):
                ml_prob_map[int(cls)] = float(prob)
        else:
            # Gaussian distance fallback if sklearn unavailable
            dists = {cid: float(np.exp(-0.5 * np.sum((vec[0] - np.array(f)) ** 2))) for cid, f in _ARCHETYPE_FEATURES.items()}
            tot_d = sum(dists.values()) or 1.0
            ml_prob_map = {cid: val / tot_d for cid, val in dists.items()}

        ranked: List[Dict[str, Any]] = []
        for c in CASES:
            cid = int(c["id"])
            r_res = score_case(c, s)
            r_prob = r_res["score"] / 100.0
            m_prob = ml_prob_map.get(cid, 0.0)
            blended = round(((r_prob * 0.65) + (m_prob * 0.35)) * 100, 1)
            ranked.append({
                "id": cid,
                "name": c["n"],
                "a": c["a"],
                "l": c["l"],
                "ny": c["ny"],
                "bias_action": c["bias_action"],
                "score": blended,
                "rule_score": round(r_prob * 100),
                "ml_prob": round(m_prob * 100, 1),
            })
        ranked.sort(key=lambda x: (-x["score"], x["id"]))
        return {
            "symbol": symbol,
            "engine": "RF+Calibrated" if self.model is not None else "Gaussian",
            "session_inputs": {k: s[k] for k in ("asia", "asiaDir", "london", "londonDir", "sweep", "strong", "bias")},
            "asian_range": s["asian_range"],
            "london_range": s["london_range"],
            "atr": s["atr"],
            "top_case": ranked[0] if ranked else None,
            "top_3": ranked[:3],
            "cases": ranked,
        }


daily_profile_predictor = DailyProfilePredictor()
