(function () {
  'use strict';

  const CHART_STYLE_STORAGE_KEY = 'quant_chart_style_v1';
  const DEFAULT_CHART_STYLE = Object.freeze({
    bg: '#ffffff',
    grid: 'rgba(15, 23, 42, 0.045)',
    upColor: '#2563EB',
    downColor: '#000000',
    borderVisible: true,
    borderUpColor: '#000000',
    borderDownColor: '#000000',
    wickUpColor: '#000000',
    wickDownColor: '#000000',
  });

  const activeHandles = new Set();

  function getChartStyle() {
    try {
      const raw = window.localStorage && window.localStorage.getItem(CHART_STYLE_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === 'object') {
          return { ...DEFAULT_CHART_STYLE, ...parsed };
        }
      }
    } catch (_) {}
    return { ...DEFAULT_CHART_STYLE };
  }

  function applyChartStyleToHandle(h, style) {
    if (!h || !h.chart || !h.candleSeries) return;
    const st = style || getChartStyle();
    try {
      h.chart.applyOptions({
        layout: {
          background: { type: 'solid', color: st.bg || DEFAULT_CHART_STYLE.bg },
        },
        grid: {
          vertLines: { color: st.grid || DEFAULT_CHART_STYLE.grid },
          horzLines: { color: st.grid || DEFAULT_CHART_STYLE.grid },
        },
      });
      h.candleSeries.applyOptions({
        upColor: st.upColor || DEFAULT_CHART_STYLE.upColor,
        downColor: st.downColor || DEFAULT_CHART_STYLE.downColor,
        borderVisible: st.borderVisible !== false,
        borderUpColor: st.borderUpColor || DEFAULT_CHART_STYLE.borderUpColor,
        borderDownColor: st.borderDownColor || DEFAULT_CHART_STYLE.borderDownColor,
        wickUpColor: st.wickUpColor || DEFAULT_CHART_STYLE.wickUpColor,
        wickDownColor: st.wickDownColor || DEFAULT_CHART_STYLE.wickDownColor,
      });
      if (h.requestRepaint) h.requestRepaint();
    } catch (_) {}
  }

  function setChartStyle(patch) {
    const next = { ...getChartStyle(), ...(patch || {}) };
    try {
      if (window.localStorage) {
        window.localStorage.setItem(CHART_STYLE_STORAGE_KEY, JSON.stringify(next));
      }
    } catch (_) {}
    activeHandles.forEach((h) => applyChartStyleToHandle(h, next));
    return next;
  }

  function resetChartStyle() {
    try {
      if (window.localStorage) {
        window.localStorage.removeItem(CHART_STYLE_STORAGE_KEY);
      }
    } catch (_) {}
    const def = { ...DEFAULT_CHART_STYLE };
    activeHandles.forEach((h) => applyChartStyleToHandle(h, def));
    return def;
  }

  const NY_KZ_FMT = (typeof Intl !== 'undefined' && Intl.DateTimeFormat)
    ? new Intl.DateTimeFormat('en-US', {
        timeZone: 'America/New_York',
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
      })
    : null;

  const KILL_ZONE_DEFS = {
    ASIAN:     { title: 'Asian',        bg: 'rgba(99, 102, 241, 0.06)',  border: 'rgba(99, 102, 241, 0.42)',  fg: '#4338ca' },
    LONDON:    { title: 'London',       bg: 'rgba(14, 165, 233, 0.06)',  border: 'rgba(14, 165, 233, 0.42)',  fg: '#0369a1' },
    NY:        { title: 'NY',           bg: 'rgba(16, 185, 129, 0.06)',  border: 'rgba(16, 185, 129, 0.42)',  fg: '#047857' },
    LDN_CLOSE: { title: 'London Close', bg: 'rgba(245, 158, 11, 0.06)',  border: 'rgba(245, 158, 11, 0.42)',  fg: '#b45309' },
  };

  function getNyKillZoneInfo(unixSec) {
    if (!NY_KZ_FMT) return null;
    const parts = NY_KZ_FMT.formatToParts(new Date(Number(unixSec) * 1000));
    let yr = '', mo = '', dy = '', hr = -1;
    for (let i = 0; i < parts.length; i++) {
      const p = parts[i];
      if (p.type === 'year') yr = p.value;
      else if (p.type === 'month') mo = p.value;
      else if (p.type === 'day') dy = p.value;
      else if (p.type === 'hour') hr = Number(p.value);
    }
    if (hr === 24) hr = 0;
    let id = null;
    if (hr >= 19) id = 'ASIAN';
    else if (hr >= 2 && hr < 5) id = 'LONDON';
    else if (hr >= 7 && hr < 10) id = 'NY';
    else if (hr >= 10 && hr < 12) id = 'LDN_CLOSE';
    if (!id) return null;
    return { key: `${id}|${yr}-${mo}-${dy}`, id };
  }

  function buildKillZoneZones(candles, tfSec) {
    const s = Number(tfSec);
    if (!candles || !candles.length || (s !== 300 && s !== 900 && s !== 3600)) return [];
    const groups = new Map();
    for (let i = 0; i < candles.length; i++) {
      const c = candles[i];
      const info = getNyKillZoneInfo(c.time);
      if (!info) continue;
      let g = groups.get(info.key);
      if (!g) {
        g = { id: info.id, idx1: i, idx2: i, high: Number(c.high), low: Number(c.low) };
        groups.set(info.key, g);
      } else {
        g.idx2 = i;
        if (Number(c.high) > g.high) g.high = Number(c.high);
        if (Number(c.low) < g.low) g.low = Number(c.low);
      }
    }
    const out = [];
    groups.forEach((g) => {
      const def = KILL_ZONE_DEFS[g.id];
      if (!def) return;
      out.push({
        idx1: g.idx1,
        idx2: g.idx2,
        low: g.low,
        high: g.high,
        kind: 'kill_zone',
        label: def.title,
        kzBg: def.bg,
        kzBorder: def.border,
        kzFg: def.fg,
      });
    });
    return out;
  }

  const ltState = {
    main: null,
    mtf: {},
    mtfOrderKey: '',
    lastSymbol: null,
    lastTf: null,
    focusTf: null,
    lastArgs: null,
  };

  class ZoneBoxesPrimitive {
    constructor() {
      this._chart = null;
      this._series = null;
      this._requestUpdate = null;
      this._zones = [];
    }
    attached({ chart, series, requestUpdate }) {
      this._chart = chart;
      this._series = series;
      this._requestUpdate = requestUpdate;
    }
    detached() {
      this._chart = null;
      this._series = null;
      this._requestUpdate = null;
    }
    setZones(list) {
      this._zones = list || [];
      if (this._requestUpdate) this._requestUpdate();
    }
    requestUpdate() {
      if (this._requestUpdate) this._requestUpdate();
    }
    updateAllViews() {}
    paneViews() {
      const self = this;
      const computeDrawZones = (w) => {
        const ts = self._chart.timeScale();
        const series = self._series;
        const list = [];
        self._zones.forEach((z) => {
          const x1Raw = ts.logicalToCoordinate(z.idx1);
          const x2Raw = ts.logicalToCoordinate(z.idx2);
          const yHi = series.priceToCoordinate(z.high);
          const yLo = series.priceToCoordinate(z.low);
          if (x1Raw === null || x2Raw === null || yHi === null || yLo === null) return;
          const isSwing = z.kind === 'swing_hi' || z.kind === 'swing_lo';
          if (isSwing) {
            if (x1Raw < -20 || x1Raw > w + 20) return;
            list.push({ z, x1: x1Raw, x2: x1Raw, yHi, yLo, isSwing: true });
            return;
          }
          // Strictly cull off-screen primitives BEFORE clamping so old off-screen lines never pile up on the left edge
          const x2Adj = Math.max(x1Raw + 10, x2Raw);
          if (x2Adj < 0 || x1Raw > w) return;
          const x1 = Math.max(0, x1Raw);
          const x2 = Math.min(w, x2Adj);
          if (x2 - x1 < 4) return;
          list.push({ z, x1, x2, yHi, yLo, isSwing: false });
        });
        return list;
      };

      const drawCleanLabel = (ctx, text, cx, cy, fg) => {
        ctx.font = 'bold 10px JetBrains Mono, monospace';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.lineJoin = 'round';
        ctx.lineWidth = 4;
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.96)';
        ctx.strokeText(text, Math.round(cx), Math.round(cy));
        ctx.fillStyle = fg;
        ctx.fillText(text, Math.round(cx), Math.round(cy));
      };

      return [
        {
          zOrder() { return 'bottom'; },
          renderer() {
            return {
              draw(target) {
                if (!self._chart || !self._series || !self._zones.length) return;
                target.useMediaCoordinateSpace((scope) => {
                  const ctx = scope.context;
                  const w = scope.mediaSize.width;
                  const items = computeDrawZones(w);
                  items.forEach(({ z, x1, x2, yHi, yLo, isSwing }) => {
                    if (isSwing) return;
                    const isKillZone = z.kind === 'kill_zone';
                    if (isKillZone) {
                      const top = Math.min(yHi, yLo);
                      const boxH = Math.max(4, Math.abs(yLo - yHi));
                      const boxW = Math.max(6, x2 - x1);
                      ctx.save();
                    if (z.is_tapped) ctx.globalAlpha = 0.25;
                      ctx.fillStyle = z.kzBg || 'rgba(99, 102, 241, 0.06)';
                      ctx.fillRect(x1, top, boxW, boxH);
                      ctx.strokeStyle = z.kzBorder || 'rgba(99, 102, 241, 0.40)';
                      ctx.lineWidth = 1;
                      ctx.setLineDash([3, 3]);
                      ctx.beginPath();
                      ctx.moveTo(x1, yHi);
                      ctx.lineTo(x2, yHi);
                      ctx.moveTo(x1, yLo);
                      ctx.lineTo(x2, yLo);
                      ctx.stroke();
                      ctx.setLineDash([]);
                      ctx.restore();
                      return;
                    }
                    const isFibo = z.kind === 'fibo_zone';
                    if (isFibo) {
                      const top = Math.min(yHi, yLo);
                      const boxH = Math.max(4, Math.abs(yLo - yHi));
                      const boxW = Math.max(10, x2 - x1);
                      const y50 = Number.isFinite(Number(z.fibo_50)) ? self._series.priceToCoordinate(Number(z.fibo_50)) : ((yHi + yLo) * 0.5);
                      ctx.save();
                      ctx.fillStyle = 'rgba(124, 58, 237, 0.06)';
                      ctx.fillRect(x1, top, boxW, boxH);
                      ctx.strokeStyle = 'rgba(124, 58, 237, 0.45)';
                      ctx.lineWidth = 1;
                      ctx.setLineDash([3, 3]);
                      ctx.beginPath();
                      ctx.moveTo(x1, yHi);
                      ctx.lineTo(x1 + boxW, yHi);
                      ctx.moveTo(x1, yLo);
                      ctx.lineTo(x1 + boxW, yLo);
                      ctx.stroke();
                      if (y50 !== null && y50 !== undefined) {
                        ctx.strokeStyle = '#7C3AED';
                        ctx.lineWidth = 1.6;
                        ctx.setLineDash([5, 3]);
                        ctx.beginPath();
                        ctx.moveTo(x1, y50);
                        ctx.lineTo(x1 + boxW, y50);
                        ctx.stroke();
                      }
                      ctx.setLineDash([]);
                      ctx.restore();
                      return;
                    }
                    const isMss = z.kind === 'mss_bull' || z.kind === 'mss_bear';
                    const isFiboLbl = z.kind === 'fibo_zone';
                    const isLiq = z.kind === 'liq_bsl' || z.kind === 'liq_ssl';
                    const isStruct = z.kind === 'struct_hh' || z.kind === 'struct_ll';
                    const isFvg = z.kind === 'bull_fvg' || z.kind === 'bear_fvg';
                    const isBb = z.kind === 'bull_bb' || z.kind === 'bear_bb';
                    const isBull = z.kind === 'bull_ob' || z.kind === 'bull_fvg' || z.kind === 'bull_bb' || z.kind === 'mss_bull' || z.kind === 'liq_bsl' || z.kind === 'struct_ll';
                    const isIdm = String(z.label || '').includes('IDM');
                    const isSweep = String(z.label || '').includes('Sweep');
                    const isTemp = Boolean(z.is_temp || String(z.label || '').startsWith('t-'));

                    ctx.save();
                    if (z.is_tapped) ctx.globalAlpha = 0.25;
                    if (isMss || isLiq || isStruct) {
                      const y = (yHi + yLo) * 0.5;
                      if (isIdm || isSweep) {
                        ctx.strokeStyle = isSweep ? 'rgba(217, 119, 6, 0.90)' : (z.mitigated ? 'rgba(217, 119, 6, 0.52)' : 'rgba(217, 119, 6, 0.92)');
                        ctx.lineWidth = isSweep ? 1.5 : (z.mitigated ? 1.2 : 1.6);
                        ctx.setLineDash([4, 3]);
                      } else if ((isStruct || isMss) && z.color) {
                        ctx.strokeStyle = z.color;
                        ctx.lineWidth = isTemp ? 1.2 : 1.5;
                        ctx.setLineDash(isTemp ? [4, 3] : []);
                      } else if (isStruct && z.is_internal) {
                        const isHiStruct = z.kind === 'struct_hh';
                        ctx.strokeStyle = isHiStruct ? 'rgba(192, 38, 211, 0.72)' : 'rgba(2, 132, 199, 0.76)';
                        ctx.lineWidth = 1.1;
                        ctx.setLineDash([3, 3]);
                      } else if (isStruct) {
                        const isHiStruct = z.kind === 'struct_hh';
                        ctx.strokeStyle = isTemp
                          ? (isHiStruct ? 'rgba(225, 29, 72, 0.55)' : 'rgba(5, 150, 105, 0.55)')
                          : (isHiStruct ? 'rgba(225, 29, 72, 0.78)' : 'rgba(5, 150, 105, 0.78)');
                        ctx.lineWidth = isTemp ? 1.1 : 1.3;
                        ctx.setLineDash(isTemp ? [4, 3] : []);
                      } else if (isFiboLbl) {
                      const y50 = Number.isFinite(Number(z.fibo_50)) ? self._series.priceToCoordinate(Number(z.fibo_50)) : y;
                      drawCleanLabel(ctx, z.label || '50% FIBO', cx, y50 !== null && y50 !== undefined ? y50 : y, '#6d28d9');
                    } else if (isMss && z.is_poi_mss) {
                        ctx.strokeStyle = isTemp ? 'rgba(124, 58, 237, 0.92)' : (isBull ? 'rgba(5, 150, 105, 0.98)' : 'rgba(225, 29, 72, 0.98)');
                        ctx.lineWidth = isTemp ? 1.7 : 2.0;
                        ctx.setLineDash(isTemp ? [5, 3] : []);
                      } else if (isMss && z.is_mss_zone && isTemp) {
                        ctx.strokeStyle = isBull ? 'rgba(13, 148, 136, 0.85)' : 'rgba(234, 88, 12, 0.85)';
                        ctx.lineWidth = 1.4;
                        ctx.setLineDash([5, 3]);
                      } else if (isMss && z.is_internal) {
                        ctx.strokeStyle = isBull ? 'rgba(2, 132, 199, 0.86)' : 'rgba(192, 38, 211, 0.82)';
                        ctx.lineWidth = 1.2;
                        ctx.setLineDash([4, 3]);
                      } else {
                        ctx.strokeStyle = isMss
                          ? (isBull ? 'rgba(5, 150, 105, 0.95)' : 'rgba(225, 29, 72, 0.95)')
                          : (z.mitigated
                              ? (isBull ? 'rgba(5, 150, 105, 0.30)' : 'rgba(225, 29, 72, 0.30)')
                              : (isBull ? 'rgba(5, 150, 105, 0.68)' : 'rgba(225, 29, 72, 0.68)'));
                        ctx.lineWidth = isMss ? 1.6 : 1.1;
                        ctx.setLineDash(isMss ? [] : [2, 3]);
                      }
                      ctx.beginPath();
                      ctx.moveTo(x1, y);
                      ctx.lineTo(x2, y);
                      ctx.stroke();
                      ctx.setLineDash([]);
                      ctx.restore();
                      return;
                    }

                    if (z.kind === 'fibo_50' || z.kind === 'fibo_sl') {
                      const y = (yHi + yLo) * 0.5;
                      const isF50 = z.kind === 'fibo_50';
                      ctx.strokeStyle = isF50 ? 'rgba(124, 58, 237, 0.95)' : 'rgba(225, 29, 72, 0.90)';
                      ctx.lineWidth = isF50 ? 1.8 : 1.3;
                      ctx.setLineDash(isF50 ? [] : [4, 3]);
                      ctx.beginPath();
                      ctx.moveTo(x1, y);
                      ctx.lineTo(x2, y);
                      ctx.stroke();
                      ctx.setLineDash([]);
                      ctx.restore();
                      return;
                    }

                    const top = Math.min(yHi, yLo);
                    const boxH = Math.max(4, Math.abs(yLo - yHi));
                    const boxW = Math.max(6, x2 - x1);
                    if (isFvg) {
                      ctx.fillStyle = z.mitigated
                        ? (isBull ? 'rgba(14, 165, 233, 0.05)' : 'rgba(249, 115, 22, 0.05)')
                        : (isBull ? 'rgba(14, 165, 233, 0.17)' : 'rgba(249, 115, 22, 0.17)');
                      ctx.strokeStyle = z.mitigated
                        ? (isBull ? 'rgba(14, 165, 233, 0.25)' : 'rgba(249, 115, 22, 0.25)')
                        : (isBull ? 'rgba(2, 132, 199, 0.72)' : 'rgba(234, 88, 12, 0.72)');
                    } else if (isBb) {
                      ctx.fillStyle = z.mitigated
                        ? 'rgba(124, 58, 237, 0.04)'
                        : (isBull ? 'rgba(139, 92, 246, 0.17)' : 'rgba(168, 85, 247, 0.17)');
                      ctx.strokeStyle = z.mitigated
                        ? 'rgba(124, 58, 237, 0.25)'
                        : (isBull ? 'rgba(109, 40, 217, 0.75)' : 'rgba(147, 51, 234, 0.75)');
                    } else {
                      ctx.fillStyle = z.mitigated
                        ? (isBull ? 'rgba(16, 185, 129, 0.06)' : 'rgba(244, 63, 94, 0.06)')
                        : (isBull ? 'rgba(16, 185, 129, 0.18)' : 'rgba(244, 63, 94, 0.18)');
                      ctx.strokeStyle = z.mitigated
                        ? (isBull ? 'rgba(16, 185, 129, 0.28)' : 'rgba(244, 63, 94, 0.28)')
                        : (isBull ? 'rgba(5, 150, 105, 0.75)' : 'rgba(225, 29, 72, 0.75)');
                    }
                    ctx.fillRect(x1, top, boxW, boxH);
                    ctx.lineWidth = 1;
                    ctx.setLineDash(z.mitigated ? [2, 2] : (isBb ? [5, 2] : []));
                    ctx.strokeRect(x1, top, boxW, boxH);
                    ctx.setLineDash([]);
                    if (z.label && boxW >= 20 && !z.mitigated) {
                      ctx.font = 'bold 10px JetBrains Mono, monospace';
                      ctx.fillStyle = isFvg
                        ? (isBull ? 'rgba(3, 105, 161, 0.95)' : 'rgba(194, 65, 12, 0.95)')
                        : (isBb ? 'rgba(109, 40, 217, 0.95)' : (isBull ? 'rgba(4, 120, 87, 0.95)' : 'rgba(190, 18, 60, 0.95)'));
                      ctx.fillText(z.label, x1 + 3, top + 11);
                    }
                    ctx.restore();
                  });
                });
              },
            };
          },
        },
        {
          zOrder() { return 'top'; },
          renderer() {
            return {
              draw(target) {
                if (!self._chart || !self._series || !self._zones.length) return;
                target.useMediaCoordinateSpace((scope) => {
                  const ctx = scope.context;
                  const w = scope.mediaSize.width;
                  const items = computeDrawZones(w);
                  items.forEach(({ z, x1, x2, yHi, yLo, isSwing }) => {
                    if (isSwing && z.label) {
                      const isHi = z.kind === 'swing_hi';
                      const fg = (z.label.endsWith('HH') || z.label.endsWith('HL')) ? '#047857' : '#be123c';
                      const yPt = isHi ? yHi : yLo;
                      ctx.save();
                    if (z.is_tapped) ctx.globalAlpha = 0.25;
                      ctx.beginPath();
                      ctx.arc(x1, yPt, 2.5, 0, Math.PI * 2);
                      ctx.fillStyle = fg;
                      ctx.fill();
                      drawCleanLabel(ctx, z.label, x1, isHi ? (yPt - 10) : (yPt + 11), fg);
                      ctx.restore();
                      return;
                    }
                    if (z.kind === 'kill_zone' && z.label) {
                      const visLeft = Math.max(0, x1);
                      const visRight = Math.min(w, x2);
                      if (visRight - visLeft < 18) return;
                      const cx = Math.max(24, Math.min(w - 24, (visLeft + visRight) * 0.5));
                      const topY = Math.min(yHi, yLo) + 9;
                      ctx.save();
                    if (z.is_tapped) ctx.globalAlpha = 0.25;
                      drawCleanLabel(ctx, z.label, cx, topY, z.kzFg || '#4338ca');
                      ctx.restore();
                      return;
                    }
                    const isMss = z.kind === 'mss_bull' || z.kind === 'mss_bear';
                    const isFiboLbl = z.kind === 'fibo_zone' || z.kind === 'fibo_50' || z.kind === 'fibo_sl';
                    const isLiq = z.kind === 'liq_bsl' || z.kind === 'liq_ssl';
                    const isStruct = z.kind === 'struct_hh' || z.kind === 'struct_ll';
                    if ((!isMss && !isFiboLbl && !isLiq && !isStruct) || !z.label) return;
                    const isIdm = String(z.label || '').includes('IDM');
                    const isSweep = String(z.label || '').includes('Sweep');
                    const isTemp = Boolean(z.is_temp || String(z.label || '').startsWith('t-'));
                    if (z.mitigated && !isMss && !isIdm && !isSweep && !isStruct) return;
                    const visLeft = Math.max(0, x1);
                    const visRight = Math.min(w, x2);
                    const isLqLabel = (isLiq && !isIdm && !isSweep) || String(z.label || '').toUpperCase().includes('LQ');
                    const visSpan = visRight - visLeft;
                    if (visSpan < (isLqLabel ? 10 : 18)) return;
                    const isBull = z.kind === 'mss_bull' || z.kind === 'liq_bsl' || z.kind === 'struct_ll';
                    const y = (yHi + yLo) * 0.5;
                    const cx = Math.max(12, Math.min(w - 12, (visLeft + visRight) * 0.5));
                    ctx.save();
                    if (z.is_tapped) ctx.globalAlpha = 0.25;
                    if (isIdm || isSweep) {
                      drawCleanLabel(ctx, z.label, cx, y, '#b45309');
                    } else if (isLqLabel) {
                      const lqTxt = (z.label && (z.label.includes('BX') || z.label.includes('SX'))) ? z.label : 'X';
                      drawCleanLabel(ctx, lqTxt, cx, y, isBull ? '#047857' : '#be123c');
                    } else if ((isStruct || isMss) && z.color) {
                      drawCleanLabel(ctx, z.label, cx, y, z.color);
                    } else if (isStruct && z.is_internal) {
                      const fg = z.kind === 'struct_hh' ? '#a21caf' : '#0369a1';
                      drawCleanLabel(ctx, z.label, cx, y, fg);
                    } else if (isStruct) {
                      const fg = z.kind === 'struct_hh' ? (isTemp ? 'rgba(225, 29, 72, 0.78)' : '#be123c') : (isTemp ? 'rgba(5, 150, 105, 0.78)' : '#047857');
                      drawCleanLabel(ctx, z.label, cx, y, fg);
                    } else if (isFiboLbl) {
                      const y50 = Number.isFinite(Number(z.fibo_50)) ? self._series.priceToCoordinate(Number(z.fibo_50)) : y;
                      drawCleanLabel(ctx, z.label || '50% FIBO', cx, y50 !== null && y50 !== undefined ? y50 : y, '#6d28d9');
                    } else if (isMss && z.is_poi_mss) {
                      drawCleanLabel(ctx, z.label, cx, y, isTemp ? '#6d28d9' : (isBull ? '#047857' : '#be123c'));
                    } else if (isMss && z.is_mss_zone && isTemp) {
                      drawCleanLabel(ctx, z.label, cx, y, isBull ? '#0f766e' : '#c2410c');
                    } else if (isMss && z.is_internal) {
                      drawCleanLabel(ctx, z.label, cx, y, isBull ? '#0369a1' : '#a21caf');
                    } else {
                      drawCleanLabel(ctx, z.label, cx, y, isBull ? '#047857' : '#be123c');
                    }
                    ctx.restore();
                  });
                });
              },
            };
          },
        },
      ];
    }
  }

  class ForecastPositionsPrimitive {
    constructor() {
      this._chart = null;
      this._series = null;
      this._requestUpdate = null;
      this._positions = [];
    }
    attached({ chart, series, requestUpdate }) {
      this._chart = chart;
      this._series = series;
      this._requestUpdate = requestUpdate;
    }
    detached() {
      this._chart = null;
      this._series = null;
      this._requestUpdate = null;
    }
    setPositions(list) {
      this._positions = list || [];
      if (this._requestUpdate) this._requestUpdate();
    }
    requestUpdate() {
      if (this._requestUpdate) this._requestUpdate();
    }
    updateAllViews() {}
    paneViews() {
      const self = this;
      return [{
        zOrder() { return 'bottom'; },
        renderer() {
          return {
            draw(target) {
              if (!self._chart || !self._series || !self._positions.length) return;
              target.useMediaCoordinateSpace((scope) => {
                const ctx = scope.context;
                const w = scope.mediaSize.width;
                const h = scope.mediaSize.height;
                const ts = self._chart.timeScale();
                const series = self._series;
                self._positions.forEach((prim) => {
                  const x1 = ts.logicalToCoordinate(prim.idx1);
                  const x2Raw = ts.logicalToCoordinate(prim.idx2);
                  const yEntry = series.priceToCoordinate(prim.entry);
                  const ySl = series.priceToCoordinate(prim.sl);
                  const yTp = series.priceToCoordinate(prim.tp);
                  if (x1 === null || x2Raw === null || yEntry === null || ySl === null || yTp === null) return;
                  const spanW = Math.max(16, x2Raw - x1);
                  const xEnd = x1 + spanW;
                  if (xEnd < -10 || x1 > w + 10) return;

                  ctx.save();
                  ctx.fillStyle = 'rgba(8, 153, 129, 0.16)';
                  ctx.fillRect(x1, Math.min(yEntry, yTp), spanW, Math.max(2, Math.abs(yTp - yEntry)));
                  ctx.fillStyle = 'rgba(242, 54, 69, 0.16)';
                  ctx.fillRect(x1, Math.min(yEntry, ySl), spanW, Math.max(2, Math.abs(ySl - yEntry)));

                  [
                    [yTp, 'rgba(8, 153, 129, 0.85)'],
                    [ySl, 'rgba(242, 54, 69, 0.85)'],
                    [yEntry, 'rgba(79, 70, 229, 0.85)'],
                  ].forEach(([yy, col]) => {
                    ctx.strokeStyle = col;
                    ctx.lineWidth = 1.2;
                    ctx.beginPath();
                    ctx.moveTo(x1, yy);
                    ctx.lineTo(xEnd, yy);
                    ctx.stroke();
                  });

                  const dirLabel = prim.direction === 'BUY' ? 'LONG' : 'SHORT';
                  const tag = prim.isOpen
                    ? `${dirLabel} OPEN · ${prim.pnl >= 0 ? '+' : ''}$${Number(prim.pnl || 0).toFixed(2)}`
                    : `${dirLabel} ${prim.pnl >= 0 ? '+' : ''}$${Number(prim.pnl || 0).toFixed(2)}`;
                  ctx.font = 'bold 10px JetBrains Mono, monospace';
                  const tw = ctx.measureText(tag).width + 10;
                  const rawBadgeY = prim.direction === 'BUY' ? (yTp - 19) : (yTp + 4);
                  const badgeY = Math.max(4, Math.min(h - 21, rawBadgeY));
                  ctx.fillStyle = prim.isOpen ? 'rgba(79, 70, 229, 0.92)' : ((prim.pnl ?? 1) >= 0 ? 'rgba(8, 153, 129, 0.90)' : 'rgba(242, 54, 69, 0.90)');
                  ctx.beginPath();
                  ctx.roundRect(x1, badgeY, tw, 16, 3);
                  ctx.fill();
                  ctx.fillStyle = '#ffffff';
                  ctx.fillText(tag, x1 + 5, badgeY + 11.5);
                  ctx.restore();
                });
              });
            },
          };
        },
      }];
    }
  }

  function timeToLogicalIdx(candles, unixTime, tfSec) {
    if (!candles.length || unixTime == null) return 0;
    if (unixTime <= candles[0].time) {
      return -Math.min(45, Math.round((candles[0].time - unixTime) / Math.max(60, tfSec)));
    }
    let lo = 0;
    let hi = candles.length - 1;
    let ans = hi;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (candles[mid].time >= unixTime) {
        ans = mid;
        hi = mid - 1;
      } else {
        lo = mid + 1;
      }
    }
    return ans;
  }

  const NY_CROSSHAIR_FMT = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
  const NY_AXIS_TIME_FMT = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
  const NY_AXIS_DAY_FMT = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York',
    month: 'short',
    day: 'numeric',
  });
  const NY_AXIS_MONTH_FMT = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York',
    month: 'short',
    year: '2-digit',
  });
  const NY_AXIS_YEAR_FMT = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York',
    year: 'numeric',
  });

  function formatNyCrosshairTime(time) {
    if (typeof time === 'number') {
      return `${NY_CROSSHAIR_FMT.format(new Date(time * 1000))} NY`;
    }
    if (time && typeof time === 'object' && time.year) {
      return `${time.year}-${String(time.month).padStart(2, '0')}-${String(time.day).padStart(2, '0')}`;
    }
    return '';
  }

  function formatNyTickMark(time, tickMarkType) {
    if (typeof time !== 'number') {
      if (time && typeof time === 'object' && time.year) {
        return `${String(time.month).padStart(2, '0')}/${String(time.day).padStart(2, '0')}`;
      }
      return '';
    }
    const d = new Date(time * 1000);
    if (tickMarkType === 0) return NY_AXIS_YEAR_FMT.format(d);
    if (tickMarkType === 1) return NY_AXIS_MONTH_FMT.format(d);
    if (tickMarkType === 2) return NY_AXIS_DAY_FMT.format(d);
    return NY_AXIS_TIME_FMT.format(d);
  }

  function createChartHandle(container, height, barSpacing, withPositions) {
    if (!container || !window.LightweightCharts) return null;
    const st = getChartStyle();
    const w = Math.max(260, container.clientWidth || 340);
    const chart = window.LightweightCharts.createChart(container, {
      width: w,
      height,
      layout: {
        background: { type: 'solid', color: st.bg },
        textColor: '#334155',
        fontFamily: 'Inter, -apple-system, BlinkMacSystemFont, sans-serif',
        fontSize: barSpacing < 7 ? 10 : 11,
      },
      grid: {
        vertLines: { color: st.grid },
        horzLines: { color: st.grid },
      },
      localization: {
        timeFormatter: formatNyCrosshairTime,
      },
      crosshair: { mode: window.LightweightCharts.CrosshairMode.Normal },
      rightPriceScale: { borderColor: '#cbd5e1', scaleMargins: { top: 0.12, bottom: 0.12 } },
      timeScale: {
        borderColor: '#cbd5e1',
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 6,
        barSpacing,
        tickMarkFormatter: formatNyTickMark,
      },
    });
    const cs = chart.addCandlestickSeries({
      upColor: st.upColor,
      downColor: st.downColor,
      borderVisible: st.borderVisible !== false,
      borderUpColor: st.borderUpColor,
      borderDownColor: st.borderDownColor,
      wickUpColor: st.wickUpColor,
      wickDownColor: st.wickDownColor,
    });
    const zonesPrim = new ZoneBoxesPrimitive();
    cs.attachPrimitive(zonesPrim);
    let posPrim = null;
    if (withPositions) {
      posPrim = new ForecastPositionsPrimitive();
      cs.attachPrimitive(posPrim);
    }

    const requestRepaint = () => {
      zonesPrim.requestUpdate();
      if (posPrim) posPrim.requestUpdate();
    };
    chart.timeScale().subscribeVisibleLogicalRangeChange(requestRepaint);

    let ro = null;
    if (typeof ResizeObserver !== 'undefined') {
      ro = new ResizeObserver(() => {
        if (!container) return;
        const cw = container.clientWidth;
        if (cw > 50) {
          chart.applyOptions({ width: cw, height: container.clientHeight || height });
          requestAnimationFrame(requestRepaint);
        }
      });
      ro.observe(container);
    }

    const handle = {
      container,
      chart,
      candleSeries: cs,
      lineSeriesMap: {},
      zonesPrim,
      posPrim,
      pdhLine: null,
      pdlLine: null,
      lastCount: 0,
      defaultHeight: height,
      defaultBarSpacing: barSpacing,
      ro,
      requestRepaint,
      resetView(totalBars) {
        const count = Number(totalBars || handle.lastCount || 0);
        try {
          chart.priceScale('right').applyOptions({ autoScale: true });
        } catch (_) {}
        try {
          chart.timeScale().applyOptions({ rightOffset: 6, barSpacing: handle.defaultBarSpacing || 9 });
          if (count > 0) {
            const visibleBars = Math.min(count, (handle.defaultBarSpacing || 9) < 7 ? 50 : 75);
            chart.timeScale().setVisibleLogicalRange({
              from: Math.max(-1, count - visibleBars),
              to: count + 6,
            });
          } else {
            chart.timeScale().scrollToRealTime();
          }
        } catch (_) {
          try { chart.timeScale().scrollToRealTime(); } catch (__) {}
        }
        requestRepaint();
      },
    };
    activeHandles.add(handle);
    return handle;
  }

  function destroyChartHandle(h) {
    if (!h) return;
    activeHandles.delete(h);
    if (h.ro) { try { h.ro.disconnect(); } catch (_) {} }
    if (h.chart) { try { h.chart.remove(); } catch (_) {} }
  }

  function buildZonesList(candles, tfSec, analysisPrims, strategyPrims, filters, internalPrims, mssPrims, poiMssPrims) {
    if (!candles.length) return [];
    const lastIdx = candles.length - 1;
    const curTime = candles[lastIdx].time;
    const combinedRaw = [];

    const hasStratStruct = (strategyPrims || []).some(
      (p) => p && p.color && (p.kind === 'struct_hh' || p.kind === 'struct_ll' || p.kind === 'mss_bull' || p.kind === 'mss_bear')
    );
    const showHhLl = filters.showHhLl !== undefined ? Boolean(filters.showHhLl) : Boolean(filters.showMs);
    (analysisPrims || []).forEach((p) => {
      const lbl = String(p.label || '');
      const kind = p.kind || '';
      const isBsl = kind === 'liq_bsl' || (lbl.includes('LQ') && lbl.includes('BSL'));
      const isSsl = kind === 'liq_ssl' || (lbl.includes('LQ') && lbl.includes('SSL'));
      const isLq = isBsl || isSsl || lbl.includes('LQ');
      const isHhLl = kind === 'struct_hh' || kind === 'struct_ll' || kind === 'swing_hi' || kind === 'swing_lo';
      if (hasStratStruct && !isLq) return;
      if (isLq) {
        if (filters.showBsl !== undefined || filters.showSsl !== undefined) {
          if (isBsl && !filters.showBsl) return;
          if (isSsl && !filters.showSsl) return;
          if (!isBsl && !isSsl && !filters.showBsl && !filters.showSsl) return;
        } else if (!filters.showLiq) {
          return;
        }
      } else if (isHhLl) {
        if (!showHhLl) return;
      } else {
        if (!filters.showMs) return;
      }
      combinedRaw.push(p);
    });
    const showIntHhLl = filters.showInternalHhLl !== undefined ? Boolean(filters.showInternalHhLl) : Boolean(filters.showInternalMs);
    if (filters.showInternalMs || showIntHhLl) {
      (internalPrims || []).forEach((p) => {
        const kind = p.kind || '';
        const isIntHhLl = kind === 'struct_hh' || kind === 'struct_ll' || kind === 'swing_hi' || kind === 'swing_lo';
        if (isIntHhLl && !showIntHhLl) return;
        if (!isIntHhLl && !filters.showInternalMs) return;
        combinedRaw.push({ ...p, is_internal: true });
      });
    }
    if (filters.showMssFvg) {
      (mssPrims || []).forEach((p) => combinedRaw.push({ ...p, is_mss_zone: true }));
    }
    (poiMssPrims || []).forEach((p) => {
      if (filters.showMssFvg || p.kind === 'fibo_zone') {
        combinedRaw.push({ ...p, is_poi_mss: true });
      }
    });
    (strategyPrims || []).forEach((p) => {
      const isStratStruct = p && p.color && (p.kind === 'struct_hh' || p.kind === 'struct_ll' || p.kind === 'mss_bull' || p.kind === 'mss_bear');
      if (isStratStruct) {
        if (filters.showMs) combinedRaw.push(p);
      } else if (filters.showStrat) {
        combinedRaw.push(p);
      }
    });

    const zones = filters.showKillZones ? buildKillZoneZones(candles, tfSec) : [];
    combinedRaw.forEach((p) => {
      if (p.low === undefined || p.high === undefined) return;
      const conf = p.confirm_time ?? p.t1 ?? 0;
      if (!p.is_temp && !p.is_poi_mss && conf > curTime) return;
      const kind = p.kind || 'bull_ob';
      const isSwing = kind === 'swing_hi' || kind === 'swing_lo';
      const isStruct = kind === 'struct_hh' || kind === 'struct_ll';
      const isFvg = kind === 'bull_fvg' || kind === 'bear_fvg';
      const isEvent = isSwing || isStruct || kind === 'mss_bull' || kind === 'mss_bear' || String(p.label || '').includes('Sweep');
      const hasEnded = !!(p.end_time && p.end_time <= curTime);
      if (p.retire_on_end && hasEnded) return;
      const idx1 = timeToLogicalIdx(candles, p.t1, tfSec);
      const endTarget = hasEnded ? Math.max(Number(p.t1 || 0), Number(p.end_time) - tfSec) : 0;
      const idx2 = isSwing ? idx1 : (hasEnded ? timeToLogicalIdx(candles, endTarget, tfSec) : lastIdx);
      if (idx2 < 0) return;
      zones.push({
        idx1, idx2, low: Number(p.low), high: Number(p.high), kind,
        label: p.label || '', is_temp: !!p.is_temp, is_internal: !!p.is_internal,
        is_mss_zone: !!p.is_mss_zone, is_poi_mss: !!p.is_poi_mss, is_tapped: !!p.is_tapped,
        color: p.color || null,
        kzBg: p.kzBg || null, kzBorder: p.kzBorder || null, kzFg: p.kzFg || null,
        fibo_50: p.fibo_50 !== undefined ? Number(p.fibo_50) : null,
        mitigated: !isEvent && !isFvg && hasEnded,
      });
    });
    return zones;
  }

  function buildPositionsList(candles, tfSec, openPositions, closedTrades) {
    if (!candles.length) return [];
    const lastIdx = candles.length - 1;
    const curTime = candles[lastIdx].time;
    const posList = [];
    (openPositions || []).forEach((op) => {
      if (!op.entry_price || !op.sl || !op.tp) return;
      const tUnix = Number(op.open_time_unix || curTime);
      posList.push({
        idx1: Math.max(0, timeToLogicalIdx(candles, tUnix, tfSec)),
        idx2: lastIdx + 4,
        entry: Number(op.entry_price),
        sl: Number(op.sl),
        tp: Number(op.tp),
        direction: op.direction,
        pnl: Number(op.floating_pnl || 0),
        isOpen: true,
      });
    });
    const minT = candles[0].time;
    (closedTrades || []).slice(0, 15).forEach((tr) => {
      if (!tr.entry_price || !tr.sl_price || !tr.tp_price) return;
      const tOpen = Math.floor(Date.parse(tr.opened_at || tr.closed_at) / 1000);
      const tClose = Math.floor(Date.parse(tr.closed_at) / 1000);
      if (!Number.isFinite(tOpen) || tClose < minT) return;
      posList.push({
        idx1: Math.max(0, timeToLogicalIdx(candles, tOpen, tfSec)),
        idx2: Math.max(1, timeToLogicalIdx(candles, tClose, tfSec)),
        entry: Number(tr.entry_price),
        sl: Number(tr.sl_price),
        tp: Number(tr.tp_price),
        direction: tr.direction,
        pnl: Number(tr.pnl || 0),
        isOpen: false,
      });
    });
    return posList;
  }

  function updateChartPane(h, opts) {
    if (!h || !h.chart || !h.candleSeries || !opts.candles.length) return;
    const digits = opts.digits;
    const minMove = Number((1 / Math.pow(10, Math.max(0, digits))).toFixed(digits));
    h.candleSeries.applyOptions({ priceFormat: { type: 'price', precision: digits, minMove } });
    h.candleSeries.setData(opts.candles);

    const activeIds = new Set();
    (opts.series || []).forEach((s) => {
      activeIds.add(s.id);
      if (!h.lineSeriesMap[s.id]) {
        h.lineSeriesMap[s.id] = h.chart.addLineSeries({
          color: s.color || '#2563EB',
          lineWidth: s.lineWidth || 1,
          lineStyle: s.lineStyle || 0,
          priceLineVisible: false,
          lastValueVisible: false,
        });
      }
      h.lineSeriesMap[s.id].setData(s.data || []);
    });
    Object.keys(h.lineSeriesMap).forEach((k) => {
      if (!activeIds.has(k)) h.lineSeriesMap[k].setData([]);
    });

    if (h.pdhLine) { h.candleSeries.removePriceLine(h.pdhLine); h.pdhLine = null; }
    if (h.pdlLine) { h.candleSeries.removePriceLine(h.pdlLine); h.pdlLine = null; }
    if (Array.isArray(h.emLines)) {
      h.emLines.forEach((ln) => { try { h.candleSeries.removePriceLine(ln); } catch (_) {} });
    }
    h.emLines = [];

    const bLvl = opts.biasLevels || opts.d1Bias;
    if (opts.showD1 && bLvl) {
      const hiPx = bLvl.prev_high ?? bLvl.pdh;
      const loPx = bLvl.prev_low ?? bLvl.pdl;
      const hiTitle = bLvl.prev_high_label || 'PDH';
      const loTitle = bLvl.prev_low_label || 'PDL';
      if (hiPx !== null && hiPx !== undefined && Number.isFinite(Number(hiPx))) {
        h.pdhLine = h.candleSeries.createPriceLine({
          price: Number(hiPx), color: 'rgba(225, 29, 72, 0.72)', lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: hiTitle,
        });
      }
      if (loPx !== null && loPx !== undefined && Number.isFinite(Number(loPx))) {
        h.pdlLine = h.candleSeries.createPriceLine({
          price: Number(loPx), color: 'rgba(5, 150, 105, 0.72)', lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: loTitle,
        });
      }
    }

    // VPS Manual-Desk style Live Entry Module Price Lines (TOUCHED -> WAIT MSS -> WAIT 50% FIBO + EST SL/TP)
    const em = opts.entryMod;
    if (em && typeof em === 'object') {
      const st = String(em.status || '').toUpperCase();
      const dir = String(em.direction || '').toUpperCase();
      const mtfLbl = String(em.mss_tf || 'M1').toUpperCase();
      if (st === 'TOUCHED') {
        if (Number(em.poi_price) > 0) {
          h.emLines.push(h.candleSeries.createPriceLine({
            price: Number(em.poi_price), color: '#d97706', lineWidth: 2, lineStyle: 2, axisLabelVisible: true,
            title: `${em.poi_label || 'POI'} TOUCHED ${dir}`,
          }));
        }
        if (Number(em.watch_mss_level) > 0) {
          h.emLines.push(h.candleSeries.createPriceLine({
            price: Number(em.watch_mss_level), color: '#7c3aed', lineWidth: 2, lineStyle: 2, axisLabelVisible: true,
            title: `WAIT ${mtfLbl} ${dir} MSS`,
          }));
        }
      } else if (st === 'WAIT_FIBO') {
        if (Number(em.fibo_50) > 0) {
          h.emLines.push(h.candleSeries.createPriceLine({
            price: Number(em.fibo_50), color: '#7c3aed', lineWidth: 2, lineStyle: 0, axisLabelVisible: true,
            title: `50% FIBO ${dir} (${mtfLbl})`,
          }));
        }
        if (Number(em.sl_price) > 0) {
          h.emLines.push(h.candleSeries.createPriceLine({
            price: Number(em.sl_price), color: '#e11d48', lineWidth: 2, lineStyle: 2, axisLabelVisible: true,
            title: `EST SL (${em.sl_source || 'FVG'})`,
          }));
        }
        if (Number(em.est_tp) > 0) {
          h.emLines.push(h.candleSeries.createPriceLine({
            price: Number(em.est_tp), color: '#059669', lineWidth: 2, lineStyle: 2, axisLabelVisible: true,
            title: `EST TP 1:${Number(em.rr_ratio || 2).toFixed(1).replace(/\.0$/, '')}`,
          }));
        }
      }
    }

    h.zonesPrim.setZones(opts.zones || []);
    if (h.posPrim) h.posPrim.setPositions(opts.positions || []);

    const needReset = Boolean(opts.symbolChanged || h.lastCount === 0);
    h.lastCount = opts.candles.length;
    if (needReset && typeof h.resetView === 'function') {
      h.resetView(opts.candles.length);
    } else if (needReset) {
      try { h.chart.priceScale('right').applyOptions({ autoScale: true }); } catch (_) {}
      h.chart.timeScale().scrollToRealTime();
    }
    requestAnimationFrame(() => {
      const cw = h.container.clientWidth;
      if (cw > 50) h.chart.applyOptions({ width: cw, height: h.container.clientHeight || h.defaultHeight });
      if (needReset) {
        try { h.chart.priceScale('right').applyOptions({ autoScale: true }); } catch (_) {}
      }
      h.requestRepaint();
    });
  }

  function renderMtfRail(lt, filters, symbolChanged) {
    const rail = document.getElementById('ac-tracking-mtf-rail');
    if (!rail) return;
    const panes = Array.isArray(lt.mtf_panes) ? lt.mtf_panes : [];
    const digits = Number(lt.digits ?? 2);

    if (!panes.length) {
      Object.keys(ltState.mtf).forEach((k) => destroyChartHandle(ltState.mtf[k]));
      ltState.mtf = {};
      ltState.mtfOrderKey = '';
      rail.innerHTML = `<div class="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-4 text-center text-[11px] text-slate-400">Multi-Timeframe (M1 / H1 / D1) live panes will appear as soon as MTF bars sync.</div>`;
      return;
    }

    const orderKey = panes.map((p) => p.timeframe).join('|');
    const missingDom = panes.some((p) => !document.getElementById(`ac-lt-mtf-chart-${p.timeframe}`));
    if (ltState.mtfOrderKey !== orderKey || missingDom) {
      Object.keys(ltState.mtf).forEach((k) => destroyChartHandle(ltState.mtf[k]));
      ltState.mtf = {};
      rail.innerHTML = panes
        .map((p) => `
          <div class="rounded-xl border border-slate-200 bg-white overflow-hidden flex-1 min-h-0 flex flex-col">
            <div class="flex items-center justify-between px-2.5 py-1 bg-slate-50/90 border-b border-slate-100 text-[10px] font-mono shrink-0">
              <div class="flex items-center gap-1.5">
                <span class="px-1.5 py-0.5 rounded bg-slate-800 text-white font-bold">${p.timeframe}</span>
                <span id="ac-lt-mtf-badge-${p.timeframe}" class="text-slate-500">LIVE MTF</span>
              </div>
              <div class="flex items-center gap-1.5">
                <span id="ac-lt-mtf-px-${p.timeframe}" class="font-bold text-slate-700">—</span>
                <button type="button" data-lt-focus-tf="${p.timeframe}" class="px-1.5 py-0.5 rounded bg-indigo-50 hover:bg-indigo-600 text-indigo-700 hover:text-white border border-indigo-200 font-bold transition-colors" title="Open ${p.timeframe} in Big Chart">⤢</button>
              </div>
            </div>
            <div id="ac-lt-mtf-chart-${p.timeframe}" class="w-full flex-1 min-h-[140px]"></div>
          </div>`)
        .join('');
      panes.forEach((p) => {
        const el = document.getElementById(`ac-lt-mtf-chart-${p.timeframe}`);
        if (el) ltState.mtf[p.timeframe] = createChartHandle(el, 165, 7, false);
      });
      ltState.mtfOrderKey = orderKey;
    }

    const fmtPx = (v) => Number(v).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
    panes.forEach((p) => {
      const h = ltState.mtf[p.timeframe];
      const cList = Array.isArray(p.candles) ? p.candles : [];
      if (!h || !cList.length) return;
      const lastBar = cList[cList.length - 1];
      const pxEl = document.getElementById(`ac-lt-mtf-px-${p.timeframe}`);
      if (pxEl) pxEl.textContent = fmtPx(lastBar.close);
      const tfSec = Number(p.timeframe_seconds || 300);
      const zones = buildZonesList(cList, tfSec, p.analysis_primitives, p.strategy_primitives, { ...filters, showKillZones: false });
      const badgeEl = document.getElementById(`ac-lt-mtf-badge-${p.timeframe}`);
      if (badgeEl) badgeEl.textContent = `${zones.length} overlay${zones.length === 1 ? '' : 's'}`;
      updateChartPane(h, {
        candles: cList,
        series: p.series || [],
        zones,
        positions: (p.entry_mod && filters.showTrades) ? buildPositionsList(cList, tfSec, lt._openPositions || [], lt._closedTrades || []) : [],
        d1Bias: lt.d1_bias,
        showD1: filters.showD1 && (p.timeframe === 'D1' || p.timeframe === 'H1'),
        entryMod: p.entry_mod || null,
        digits,
        symbolChanged,
      });
    });

    rail.querySelectorAll('[data-lt-focus-tf]').forEach((btn) => {
      btn.onclick = () => {
        ltState.focusTf = btn.dataset.ltFocusTf;
        if (ltState.lastArgs) renderLiveTrackingChart(...ltState.lastArgs);
      };
    });
  }

  function renderLiveTrackingChart(lt, openPositions, closedTrades, filters) {
    const container = document.getElementById('ac-tracking-chart');
    if (!container) return;
    if (!lt || !Array.isArray(lt.candles) || !lt.candles.length || !window.LightweightCharts) {
      return;
    }

    ltState.lastArgs = [lt, openPositions, closedTrades, filters];
    const digits = Number(lt.digits ?? 2);
    const primaryTf = String(lt.timeframe || 'M5').toUpperCase();
    const panes = Array.isArray(lt.mtf_panes) ? lt.mtf_panes : [];
    const availableTfs = [
      {
        tf: primaryTf,
        tfSec: Number(lt.timeframe_seconds || 300),
        candles: lt.candles,
        series: lt.series || [],
        analysis_primitives: lt.analysis_primitives,
        strategy_primitives: lt.strategy_primitives,
        entry_mod: lt.entry_mod || null,
        isPrimary: true,
      },
      ...panes.map((p) => ({
        tf: String(p.timeframe || '').toUpperCase(),
        tfSec: Number(p.timeframe_seconds || 300),
        candles: p.candles || [],
        series: p.series || [],
        analysis_primitives: p.analysis_primitives,
        strategy_primitives: p.strategy_primitives,
        entry_mod: p.entry_mod || null,
        isPrimary: false,
      })),
    ].filter((item) => Array.isArray(item.candles) && item.candles.length);

    if (ltState.lastSymbol !== lt.symbol) {
      ltState.focusTf = primaryTf;
    }
    const activeItem = availableTfs.find((item) => item.tf === ltState.focusTf) || availableTfs[0];
    if (!activeItem) return;
    ltState.focusTf = activeItem.tf;

    // Render Big Chart Timeframe Switcher Pills (ordered lowest TF -> highest TF)
    const tfOrder = ['M1', 'M3', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1', 'W1', 'MN1'];
    const sortedTfs = [...availableTfs].sort((a, b) => tfOrder.indexOf(a.tf) - tfOrder.indexOf(b.tf));
    const swEl = document.getElementById('ac-lt-tf-switcher');
    if (swEl) {
      const mssTfName = (lt.entry_mod && lt.entry_mod.mss_tf) ? String(lt.entry_mod.mss_tf).toUpperCase() : '';
      swEl.innerHTML = sortedTfs.map((item) => {
        const isAct = item.tf === activeItem.tf;
        const tag = item.isPrimary ? 'Main' : (item.tf === mssTfName ? 'MSS' : '');
        const lbl = tag ? `${item.tf} (${tag})` : item.tf;
        return `<button type="button" data-lt-main-tf="${item.tf}" class="px-2 py-0.5 rounded-md text-[10px] font-bold transition-colors ${isAct ? 'bg-indigo-600 text-white shadow-xs' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'}">${lbl}</button>`;
      }).join('');
      swEl.querySelectorAll('[data-lt-main-tf]').forEach((btn) => {
        btn.addEventListener('click', () => {
          ltState.focusTf = btn.dataset.ltMainTf;
          if (ltState.lastArgs) renderLiveTrackingChart(...ltState.lastArgs);
        });
      });
    }

    const symbolChanged = ltState.lastSymbol !== lt.symbol || ltState.lastTf !== activeItem.tf;

    if (!ltState.main || ltState.main.container !== container) {
      destroyChartHandle(ltState.main);
      ltState.main = createChartHandle(container, 480, 9, true);
    }
    if (!ltState.main) return;

    const mainTfEl = document.getElementById('ac-lt-main-tf-label');
    const mainCloseEl = document.getElementById('ac-lt-main-close-label');
    const lastBar = activeItem.candles[activeItem.candles.length - 1];
    const fmtPx = (v) => Number(v).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
    if (mainTfEl) mainTfEl.textContent = `${lt.symbol || ''} · ${activeItem.tf}${activeItem.isPrimary ? ' (PRIMARY)' : ' (FOCUS)'}`;
    if (mainCloseEl) mainCloseEl.textContent = `Last ${fmtPx(lastBar.close)} (${activeItem.candles.length} bars)`;

    const zones = buildZonesList(activeItem.candles, activeItem.tfSec, activeItem.analysis_primitives, activeItem.strategy_primitives, filters);
    const positions = filters.showTrades ? buildPositionsList(activeItem.candles, activeItem.tfSec, openPositions, closedTrades) : [];
    lt._openPositions = openPositions;
    lt._closedTrades = closedTrades;

    updateChartPane(ltState.main, {
      candles: activeItem.candles,
      series: activeItem.series,
      zones,
      positions,
      d1Bias: lt.d1_bias,
      showD1: filters.showD1,
      entryMod: activeItem.entry_mod || lt.entry_mod || null,
      digits,
      symbolChanged,
    });

    renderMtfRail(lt, filters, symbolChanged);

    ltState.lastSymbol = lt.symbol;
    ltState.lastTf = activeItem.tf;
  }

  function resize() {
    const allHandles = [ltState.main, ...Object.values(ltState.mtf)].filter(Boolean);
    allHandles.forEach((h) => {
      if (h.chart && h.container && h.container.clientWidth > 50) {
        h.chart.applyOptions({ width: h.container.clientWidth, height: h.container.clientHeight || h.defaultHeight });
        h.requestRepaint();
      }
    });
  }

  function resetView() {
    ltState.lastSymbol = null;
    [ltState.main, ...Object.values(ltState.mtf)].filter(Boolean).forEach((h) => {
      if (h.chart) {
        h.chart.timeScale().scrollToRealTime();
        h.requestRepaint();
      }
    });
  }

  // ---------- Interactive Trade Snapshot Modal (PC-Backend Compressed 3-Day Cache) ----------
  let snapModalState = {
    handle: null,
    opts: null,
    reqSeq: 0,
  };

  function ensureSnapshotModalDom() {
    let el = document.getElementById('ltc-snapshot-modal');
    if (el) return el;
    el = document.createElement('div');
    el.id = 'ltc-snapshot-modal';
    el.className = 'hidden fixed inset-0 z-[95] bg-slate-900/75 backdrop-blur-sm items-center justify-center p-2 sm:p-4';
    el.innerHTML = `
      <div class="bg-white rounded-xl border border-slate-200 shadow-2xl w-full max-w-4xl overflow-hidden flex flex-col max-h-[92dvh]">
        <div class="px-3 py-2 bg-slate-900 text-white flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2 min-w-0 flex-wrap">
            <span id="ltc-snap-badge" class="px-1.5 py-0.5 rounded text-[9px] font-extrabold uppercase bg-indigo-600 text-white">MANUAL</span>
            <span id="ltc-snap-title" class="text-xs font-extrabold font-mono truncate">—</span>
            <span id="ltc-snap-pnl" class="px-1.5 py-0.5 rounded text-[10px] font-bold font-mono bg-slate-800 text-slate-200">—</span>
          </div>
          <div class="flex items-center gap-1.5 shrink-0">
            <div id="ltc-snap-tfs" class="inline-flex items-center gap-0.5 bg-slate-800 p-0.5 rounded border border-slate-700">
              <button type="button" data-snap-tf="M1"  class="ltc-snap-tf px-1.5 py-0.5 rounded text-[10px] font-mono font-bold text-slate-300 hover:text-white">M1</button>
              <button type="button" data-snap-tf="M5"  class="ltc-snap-tf px-1.5 py-0.5 rounded text-[10px] font-mono font-bold bg-indigo-600 text-white">M5</button>
              <button type="button" data-snap-tf="M15" class="ltc-snap-tf px-1.5 py-0.5 rounded text-[10px] font-mono font-bold text-slate-300 hover:text-white">M15</button>
              <button type="button" data-snap-tf="H1"  class="ltc-snap-tf px-1.5 py-0.5 rounded text-[10px] font-mono font-bold text-slate-300 hover:text-white">H1</button>
            </div>
            <button type="button" id="ltc-snap-save-png" class="h-6 px-2 rounded bg-emerald-600 hover:bg-emerald-500 text-[10px] font-bold text-white">⬇ Save PNG</button>
            <button type="button" id="ltc-snap-close" class="h-6 px-2 rounded bg-white/15 hover:bg-white/25 text-[10px] font-bold text-white">✕</button>
          </div>
        </div>
        <div id="ltc-snap-meta" class="px-3 py-1.5 bg-slate-50 border-b border-slate-200 text-[10.5px] font-mono text-slate-700 flex flex-wrap items-center justify-between gap-2">
          <span id="ltc-snap-levels">—</span>
          <span class="text-[9.5px] text-slate-400">PC Backend Cache (3-day auto-delete · 0 MB hosting)</span>
        </div>
        <div class="relative flex-1 min-h-[320px] sm:min-h-[400px] bg-white">
          <div id="ltc-snap-chart" class="w-full h-[340px] sm:h-[420px]"></div>
          <div id="ltc-snap-loader" class="hidden absolute inset-0 bg-white/80 backdrop-blur-[1px] flex items-center justify-center z-10">
            <div class="px-3 py-2 rounded-lg bg-white border border-slate-200 shadow-md text-xs font-mono font-bold text-slate-700" id="ltc-snap-loader-txt">Loading snapshot from PC backend…</div>
          </div>
        </div>
      </div>`;
    document.body.appendChild(el);

    const closeModal = () => {
      el.classList.add('hidden');
      el.classList.remove('flex');
      if (snapModalState.handle) {
        destroyChartHandle(snapModalState.handle);
        snapModalState.handle = null;
      }
    };
    el.querySelector('#ltc-snap-close').addEventListener('click', closeModal);
    el.addEventListener('click', (e) => {
      if (e.target === el) closeModal();
    });
    el.querySelectorAll('.ltc-snap-tf').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (!snapModalState.opts) return;
        loadTradeSnapshotIntoModal({ ...snapModalState.opts, timeframe: btn.dataset.snapTf || 'M5' });
      });
    });
    el.querySelector('#ltc-snap-save-png').addEventListener('click', () => {
      if (!snapModalState.handle || !snapModalState.handle.chart || !snapModalState.opts) return;
      try {
        const canvas = snapModalState.handle.chart.takeScreenshot();
        const url = canvas.toDataURL('image/png');
        const a = document.createElement('a');
        const o = snapModalState.opts;
        a.download = `snapshot_${o.symbol || 'TRADE'}_${o.ticket || '0'}_${o.timeframe || 'M5'}.png`;
        a.href = url;
        document.body.appendChild(a);
        a.click();
        a.remove();
      } catch (err) {
        alert('Screenshot failed: ' + (err && err.message ? err.message : err));
      }
    });
    return el;
  }

  async function fetchSnapshotFromPcBackend(opts) {
    const api = window.QuantShared && window.QuantShared.api;
    if (!api) throw new Error('API helper unavailable');
    const enq = await api('/manual-trade/command', {
      method: 'POST',
      body: { action: 'FETCH_TRADE_SNAPSHOT', payload: opts },
    });
    const cmdId = enq && enq.data && enq.data.command && enq.data.command.id;
    if (!cmdId) throw new Error('Failed to queue snapshot request');
    for (let i = 0; i < 35; i++) {
      await new Promise((r) => setTimeout(r, 280));
      const res = await api(`/manual-trade/command?id=${cmdId}`);
      const cmd = res && res.data && res.data.command;
      if (!cmd) continue;
      const st = String(cmd.status || '').toUpperCase();
      if (st === 'DONE') {
        const snap = cmd.result && cmd.result.trade_snapshot;
        if (!snap || !Array.isArray(snap.candles) || !snap.candles.length) {
          throw new Error(cmd.message || 'Empty snapshot returned');
        }
        return snap;
      }
      if (st === 'FAILED') {
        throw new Error(cmd.message || 'Snapshot fetch failed');
      }
    }
    throw new Error('PC backend snapshot timeout (is VPS sentinel online?)');
  }

  async function loadTradeSnapshotIntoModal(opts) {
    const el = ensureSnapshotModalDom();
    const mySeq = ++snapModalState.reqSeq;
    const tf = String(opts.timeframe || 'M5').toUpperCase();
    snapModalState.opts = { ...opts, timeframe: tf };

    el.classList.remove('hidden');
    el.classList.add('flex');

    el.querySelectorAll('.ltc-snap-tf').forEach((b) => {
      const act = b.dataset.snapTf === tf;
      b.className = act
        ? 'ltc-snap-tf px-1.5 py-0.5 rounded text-[10px] font-mono font-bold bg-indigo-600 text-white'
        : 'ltc-snap-tf px-1.5 py-0.5 rounded text-[10px] font-mono font-bold text-slate-300 hover:text-white';
    });

    const badge = el.querySelector('#ltc-snap-badge');
    const isAlgo = String(opts.source || '').toLowerCase() === 'algo';
    badge.textContent = isAlgo ? (opts.client_name ? `ALGO · ${opts.client_name}` : 'ALGO') : 'MANUAL';
    badge.className = `px-1.5 py-0.5 rounded text-[9px] font-extrabold uppercase ${isAlgo ? 'bg-violet-600 text-white' : 'bg-indigo-600 text-white'}`;

    const side = String(opts.side || 'BUY').toUpperCase();
    const status = String(opts.status || 'CLOSED').toUpperCase();
    el.querySelector('#ltc-snap-title').textContent = `${opts.symbol || '—'} · ${side} · #${opts.ticket || '—'} (${status})`;

    const pnlEl = el.querySelector('#ltc-snap-pnl');
    const pnlNum = Number(opts.pnl);
    if (Number.isFinite(pnlNum)) {
      pnlEl.textContent = `${pnlNum >= 0 ? '+' : '-'}$${Math.abs(pnlNum).toFixed(2)}`;
      pnlEl.className = `px-1.5 py-0.5 rounded text-[10px] font-bold font-mono ${pnlNum >= 0 ? 'bg-emerald-600 text-white' : 'bg-rose-600 text-white'}`;
    } else {
      pnlEl.textContent = 'LIVE';
      pnlEl.className = 'px-1.5 py-0.5 rounded text-[10px] font-bold font-mono bg-slate-700 text-slate-200';
    }

    const lv = [];
    if (opts.lot) lv.push(`Lot ${opts.lot}`);
    if (opts.entry_price) lv.push(`Entry ${opts.entry_price}`);
    if (opts.sl_price) lv.push(`SL ${opts.sl_price}`);
    if (opts.tp_price) lv.push(`TP ${opts.tp_price}`);
    if (opts.close_price) lv.push(`Exit ${opts.close_price}`);
    el.querySelector('#ltc-snap-levels').textContent = lv.join(' · ') || '—';

    const loader = el.querySelector('#ltc-snap-loader');
    const loaderTxt = el.querySelector('#ltc-snap-loader-txt');
    loader.classList.remove('hidden');
    loaderTxt.textContent = `Loading ${opts.symbol || ''} (${tf}) from PC backend…`;

    try {
      const snap = await fetchSnapshotFromPcBackend(snapModalState.opts);
      if (mySeq !== snapModalState.reqSeq) return;
      loader.classList.add('hidden');

      const chartBox = el.querySelector('#ltc-snap-chart');
      if (snapModalState.handle) {
        destroyChartHandle(snapModalState.handle);
        snapModalState.handle = null;
      }
      const h = createChartHandle(chartBox, chartBox.clientHeight || 380, 7, true);
      snapModalState.handle = h;
      if (!h) return;

      const tr = snap.trade || opts;
      const digits = Number(snap.digits || 2);
      const candles = snap.candles || [];
      const tfSec = Number(snap.timeframe_seconds || 300);

      // Update header levels with any SL/TP recovered from MT5 by PC backend
      const lv2 = [];
      if (tr.lot) lv2.push(`Lot ${tr.lot}`);
      if (tr.entry_price) lv2.push(`Entry ${tr.entry_price}`);
      if (tr.sl_price) lv2.push(`SL ${tr.sl_price}`);
      if (tr.tp_price) lv2.push(`TP ${tr.tp_price}`);
      if (tr.close_price) lv2.push(`Exit ${tr.close_price}`);
      el.querySelector('#ltc-snap-levels').textContent = lv2.join(' · ') || '—';

      const effOpenU = Number(tr.open_time_unix || (candles[0] ? candles[0].time : 0));
      const effCloseU = Number(tr.close_time_unix || (candles[candles.length - 1] ? candles[candles.length - 1].time : effOpenU));
      const effSl = tr.sl_price || (Number(tr.pnl || 0) < 0 && tr.close_price ? tr.close_price : null);
      const effTp = tr.tp_price || (Number(tr.pnl || 0) >= 0 && tr.close_price ? tr.close_price : null);

      const openPos = tr.status === 'OPEN' ? [{
        ticket: tr.ticket,
        direction: tr.side,
        entry_price: tr.entry_price,
        sl: effSl,
        tp: effTp,
        open_time_unix: effOpenU,
        floating_pnl: tr.pnl,
      }] : [];
      const histTr = (tr.status !== 'OPEN' && tr.entry_price && (effSl || effTp)) ? [{
        deal_ticket: tr.ticket,
        direction: tr.side,
        entry_price: tr.entry_price,
        exit_price: tr.close_price,
        sl_price: effSl || tr.entry_price,
        tp_price: effTp || tr.entry_price,
        opened_at: effOpenU ? new Date(effOpenU * 1000).toISOString() : tr.open_time,
        closed_at: effCloseU ? new Date(effCloseU * 1000).toISOString() : tr.close_time,
        pnl: tr.pnl,
      }] : [];

      const posList = buildPositionsList(candles, tfSec, openPos, histTr, true);
      updateChartPane(h, {
        candles,
        series: [],
        zones: [],
        positions: posList,
        digits,
        symbolChanged: true,
        isPrimary: true,
        hideTradeMarkers: false,
      });

      // Price lines & exact Entry / Exit bar markers on h.candleSeries
      if (h.candleSeries) {
        if (tr.entry_price) {
          h.candleSeries.createPriceLine({ price: Number(tr.entry_price), color: '#2563EB', lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: 'ENTRY' });
        }
        if (effSl) {
          h.candleSeries.createPriceLine({ price: Number(effSl), color: '#E11D48', lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: 'SL' });
        }
        if (effTp) {
          h.candleSeries.createPriceLine({ price: Number(effTp), color: '#059669', lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: 'TP' });
        }
        if (tr.close_price) {
          const isWin = Number(tr.pnl || 0) >= 0;
          h.candleSeries.createPriceLine({ price: Number(tr.close_price), color: isWin ? '#059669' : '#E11D48', lineWidth: 2, lineStyle: 3, axisLabelVisible: true, title: isWin ? 'WIN EXIT' : 'SL/EXIT' });
        }
        const markers = [];
        const isBuySide = String(tr.side || 'BUY').toUpperCase() === 'BUY';
        if (effOpenU && candles.length) {
          const oIdx = Math.max(0, Math.min(candles.length - 1, timeToLogicalIdx(candles, effOpenU, tfSec)));
          markers.push({
            time: candles[oIdx].time,
            position: isBuySide ? 'belowBar' : 'aboveBar',
            color: '#2563EB',
            shape: isBuySide ? 'arrowUp' : 'arrowDown',
            text: `EN ${tr.entry_price || ''}`,
          });
        }
        if (tr.status !== 'OPEN' && effCloseU && candles.length) {
          const cIdx = Math.max(0, Math.min(candles.length - 1, timeToLogicalIdx(candles, effCloseU, tfSec)));
          const isWin = Number(tr.pnl || 0) >= 0;
          markers.push({
            time: candles[cIdx].time,
            position: isBuySide ? 'aboveBar' : 'belowBar',
            color: isWin ? '#059669' : '#E11D48',
            shape: 'circle',
            text: `${isWin ? 'WIN' : 'LOSS'} ${Number(tr.pnl || 0) >= 0 ? '+' : '-'}$${Math.abs(Number(tr.pnl || 0)).toFixed(2)}`,
          });
        }
        if (markers.length) {
          markers.sort((a, b) => a.time - b.time);
          h.candleSeries.setMarkers(markers);
        }
      }
      if (candles.length && effOpenU) {
        const i1 = Math.max(0, timeToLogicalIdx(candles, effOpenU, tfSec) - 20);
        const i2 = Math.min(candles.length + 3, Math.max(i1 + 25, timeToLogicalIdx(candles, effCloseU, tfSec) + 12));
        h.chart.timeScale().setVisibleLogicalRange({ from: i1, to: i2 });
      } else {
        h.chart.timeScale().fitContent();
      }
      h.requestRepaint();
    } catch (err) {
      if (mySeq !== snapModalState.reqSeq) return;
      loaderTxt.textContent = `⚠ ${err && err.message ? err.message : 'Failed loading snapshot'}`;
    }
  }

  window.LiveTrackingChart = {
    render: renderLiveTrackingChart,
    resize,
    resetView,
    openTradeSnapshotModal: loadTradeSnapshotIntoModal,
    DEFAULT_CHART_STYLE,
    getChartStyle,
    setChartStyle,
    resetChartStyle,
    applyChartStyleToHandle,
    ZoneBoxesPrimitive,
    ForecastPositionsPrimitive,
    timeToLogicalIdx,
    createChartHandle,
    destroyChartHandle,
    buildZonesList,
    buildPositionsList,
    updateChartPane,
  };
})();
