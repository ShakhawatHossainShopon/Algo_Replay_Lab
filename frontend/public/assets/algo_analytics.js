/* Algo Analytics Dashboard JS (`algo_analytics.js`) */
(function () {
  'use strict';

  const ui = {
    open: false,
    bound: false,
    pollTimer: null,
    data: null,
    selectedAlgoId: null,
    chart: null,
  };

  const S = () => window.QuantShared || {};
  const esc = (v) => (S().esc ? S().esc(v) : String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
  const fmtUsd = (n) => {
    const x = Number(n) || 0;
    const sign = x < 0 ? '-' : '';
    return `${sign}$${Math.abs(x).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  };
  const fmtSignedUsd = (n) => {
    const x = Number(n) || 0;
    const sign = x > 0 ? '+' : (x < 0 ? '-' : '');
    return `${sign}$${Math.abs(x).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  };
  const setText = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.textContent = String(txt);
  };

  function renderSvgDonut(containerId, slices, centerLabel) {
    const el = document.getElementById(containerId);
    if (!el) return;
    const total = slices.reduce((acc, s) => acc + Math.max(0, Number(s.value || 0)), 0) || 1;
    const r = 56;
    const circ = 2 * Math.PI * r;
    let offset = 0;
    const arcs = slices.map((s) => {
      const val = Math.max(0, Number(s.value || 0));
      const len = (val / total) * circ;
      const svg = `<circle cx="75" cy="75" r="${r}" fill="none" stroke="${s.color}" stroke-width="18" stroke-dasharray="${len.toFixed(2)} ${(circ - len).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 75 75)" />`;
      offset += len;
      return svg;
    }).join('');
    el.innerHTML = `<svg viewBox="0 0 150 150" class="w-full h-full"><circle cx="75" cy="75" r="${r}" fill="none" stroke="#e2e8f0" stroke-width="18" />${arcs}<text x="75" y="79" text-anchor="middle" class="fill-slate-800 text-[13px] font-extrabold font-mono">${esc(centerLabel)}</text></svg>`;
  }

  function renderCurve() {
    const d = ui.data;
    const chEl = document.getElementById('aa-curve-chart');
    if (!d || !chEl || chEl.offsetParent === null || !window.LightweightCharts) return;

    let pts = [];
    let title = 'Combined Algo Cumulative PnL Curve';
    let color = '#4f46e5';

    if (ui.selectedAlgoId) {
      const c = (d.clients || []).find((x) => Number(x.id) === Number(ui.selectedAlgoId));
      if (c) {
        title = `Algo #${c.id} · ${c.name} (${c.symbol} ${c.timeframe}) Equity Curve`;
        color = Number(c.net_pnl) >= 0 ? '#059669' : '#e11d48';
        const raw = Array.isArray(c.equity_curve) ? c.equity_curve : [];
        const baseT = Math.floor(Date.now() / 1000) - Math.max(2, raw.length) * 3600;
        raw.forEach((p, idx) => {
          const val = Number(p.balance ?? p.equity ?? p.value ?? c.valuation ?? 0);
          let t = Number(p.ts || 0);
          if (!t && p.time) {
            const parsed = Date.parse(String(p.time));
            if (Number.isFinite(parsed)) t = Math.floor(parsed / 1000);
          }
          pts.push({ time: t || (baseT + idx * 3600), value: val });
        });
        if (!pts.length) {
          const nowT = Math.floor(Date.now() / 1000);
          pts = [
            { time: nowT - 3600, value: Number(c.allocated_capital || 0) },
            { time: nowT, value: Number(c.valuation || c.allocated_capital || 0) },
          ];
        }
      }
    } else {
      const comb = Array.isArray(d.combined_curve) ? d.combined_curve : [];
      color = Number((d.summary && d.summary.combined_net_pnl_usd) || 0) >= 0 ? '#059669' : '#e11d48';
      pts = comb.map((p) => ({ time: Number(p.ts || 0), value: Number(p.cum_pnl || 0) })).filter((p) => p.time > 0);
      if (!pts.length) {
        const nowT = Math.floor(Date.now() / 1000);
        const net = Number((d.summary && d.summary.combined_net_pnl_usd) || 0);
        pts = [{ time: nowT - 3600, value: 0 }, { time: nowT, value: net }];
      }
    }

    // Deduplicate & strictly sort timestamps for LightweightCharts
    pts.sort((a, b) => a.time - b.time);
    const clean = [];
    let lastT = 0;
    pts.forEach((p) => {
      const t = p.time <= lastT ? lastT + 1 : p.time;
      lastT = t;
      clean.push({ time: t, value: p.value });
    });

    setText('aa-curve-title', title);
    if (ui.chart) { ui.chart.remove(); ui.chart = null; }
    ui.chart = window.LightweightCharts.createChart(chEl, {
      width: chEl.clientWidth || 500,
      height: 215,
      layout: { background: { color: '#ffffff' }, textColor: '#334155', fontFamily: 'JetBrains Mono, monospace' },
      grid: { vertLines: { color: '#f1f5f9' }, horzLines: { color: '#f1f5f9' } },
      timeScale: { timeVisible: true, secondsVisible: false },
    });
    const ser = ui.chart.addAreaSeries({
      lineColor: color,
      topColor: color === '#059669' ? 'rgba(5,150,105,0.22)' : (color === '#e11d48' ? 'rgba(225,29,72,0.2)' : 'rgba(79,70,229,0.2)'),
      bottomColor: 'rgba(255,255,255,0.01)',
      lineWidth: 2,
    });
    ser.setData(clean);
    ui.chart.timeScale().fitContent();
  }

  function renderAll() {
    const d = ui.data;
    if (!d) return;
    const sum = d.summary || {};
    const allClients = Array.isArray(d.clients) ? d.clients : [];

    setText('aa-active-badge', `${sum.running_clients || 0} Running · ${sum.total_clients || 0} Total`);
    setText('aa-last-updated', `Updated ${new Date().toLocaleTimeString()}`);

    // 4 KPI Cards
    const kpiEl = document.getElementById('aa-kpi-cards');
    if (kpiEl) {
      const best = sum.best_algo;
      const worst = sum.worst_algo;
      const net = Number(sum.combined_net_pnl_usd || 0);
      const cards = [
        [
          'Algo Budget & Usage',
          `${fmtUsd(sum.algo_budget_used_usd)} / ${fmtUsd(sum.algo_budget_usd)}`,
          `Remaining: ${fmtUsd(sum.algo_budget_remaining_usd)} (${sum.utilization_pct || 0}% Used)`,
          'text-slate-900',
        ],
        [
          'Combined Net PnL & ROI',
          `${fmtSignedUsd(net)} (${Number(sum.combined_roi_pct || 0) >= 0 ? '+' : ''}${sum.combined_roi_pct || 0}%)`,
          `Realized ${fmtSignedUsd(sum.combined_realized_pnl_usd)} · Float ${fmtSignedUsd(sum.combined_floating_pnl_usd)}`,
          net >= 0 ? 'text-emerald-700' : 'text-rose-700',
        ],
        [
          'Win Rate & Profit Factor',
          `${sum.win_rate_pct || 0}% · PF ${sum.profit_factor || 0}`,
          `${sum.total_wins || 0}W / ${sum.total_losses || 0}L (${sum.total_trades || 0} Trades)`,
          'text-indigo-700',
        ],
        [
          'Top vs Lagging Algo',
          best ? `${best.name} (${fmtSignedUsd(best.net_pnl)})` : 'No Algos Yet',
          worst ? `Lagging: ${worst.name} (${fmtSignedUsd(worst.net_pnl)})` : (best ? `${best.symbol} · ROI ${best.roi_pct}%` : 'Create an Algo Client'),
          'text-slate-900',
        ],
      ];
      kpiEl.innerHTML = cards.map(([t, v, sub, cls]) => `
        <div class="bg-white rounded-xl border border-slate-200/90 p-4 space-y-1">
          <div class="text-[11px] font-bold uppercase text-slate-500">${esc(t)}</div>
          <div class="text-sm sm:text-base font-extrabold font-mono truncate ${cls}" title="${esc(v)}">${esc(v)}</div>
          <div class="text-[11px] font-mono text-slate-500 truncate">${esc(sub)}</div>
        </div>
      `).join('');
    }

    // Capital Split Donut & Per-Algo PnL Bars
    const palette = ['#4f46e5', '#059669', '#0ea5e9', '#f59e0b', '#ec4899', '#8b5cf6', '#14b8a6'];
    const activeForDonut = allClients.filter((c) => Number(c.allocated_capital || 0) > 0);
    if (activeForDonut.length) {
      renderSvgDonut(
        'aa-capital-donut',
        activeForDonut.map((c, i) => ({ value: Number(c.valuation || c.allocated_capital || 0), color: palette[i % palette.length] })),
        `${activeForDonut.length} Algos`
      );
    } else {
      renderSvgDonut('aa-capital-donut', [{ value: 1, color: '#e2e8f0' }], '0 Algos');
    }

    const barsEl = document.getElementById('aa-pnl-bars');
    if (barsEl) {
      if (!allClients.length) {
        barsEl.innerHTML = '<div class="text-slate-400">No Algo Clients found yet.</div>';
      } else {
        const maxAbs = Math.max(1, ...allClients.map((c) => Math.abs(Number(c.net_pnl || 0))));
        barsEl.innerHTML = allClients.slice(0, 6).map((c) => {
          const pnl = Number(c.net_pnl || 0);
          const w = Math.min(100, (Math.abs(pnl) / maxAbs) * 100);
          return `
            <div class="space-y-1">
              <div class="flex items-center justify-between gap-2">
                <span class="text-slate-700 font-semibold truncate">${esc(c.name)} <span class="text-slate-400">(${esc(c.symbol)})</span></span>
                <strong class="${pnl >= 0 ? 'text-emerald-700' : 'text-rose-700'} shrink-0">${fmtSignedUsd(pnl)}</strong>
              </div>
              <div class="h-1.5 rounded-full bg-slate-100 overflow-hidden"><div class="h-full ${pnl >= 0 ? 'bg-emerald-500' : 'bg-rose-500'}" style="width:${w.toFixed(1)}%"></div></div>
            </div>`;
        }).join('');
      }
    }

    // Breakdown by Strategy & Symbol
    const renderGroupBars = (elId, items, nameKey) => {
      const el = document.getElementById(elId);
      if (!el) return;
      if (!items.length) {
        el.innerHTML = '<div class="text-slate-400 text-center py-3">No data available yet.</div>';
        return;
      }
      const maxAbs = Math.max(1, ...items.map((x) => Math.abs(Number(x.net_pnl_usd || 0))));
      el.innerHTML = items.map((x) => {
        const pnl = Number(x.net_pnl_usd || 0);
        const w = Math.min(100, (Math.abs(pnl) / maxAbs) * 100);
        return `
          <div class="rounded-lg border border-slate-100 bg-slate-50/60 p-2.5 space-y-1.5">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div>
                <strong class="text-slate-900">${esc(x[nameKey])}</strong>
                <span class="ml-1.5 text-[10px] text-slate-500">${x.clients} Algo${x.clients > 1 ? 's' : ''} · ${x.trades}T · WR ${x.win_rate_pct}%</span>
              </div>
              <strong class="${pnl >= 0 ? 'text-emerald-700' : 'text-rose-700'}">${fmtSignedUsd(pnl)} (${x.roi_pct >= 0 ? '+' : ''}${x.roi_pct}%)</strong>
            </div>
            <div class="h-1.5 rounded-full bg-slate-200 overflow-hidden"><div class="h-full ${pnl >= 0 ? 'bg-emerald-500' : 'bg-rose-500'}" style="width:${w.toFixed(1)}%"></div></div>
          </div>`;
      }).join('');
    };
    renderGroupBars('aa-by-strategy', d.by_strategy || [], 'strategy');
    renderGroupBars('aa-by-symbol', d.by_symbol || [], 'symbol');

    // Filtered + Sorted Leaderboard
    const filterStatus = (document.getElementById('aa-filter-status') || {}).value || 'ALL';
    const sortBy = (document.getElementById('aa-sort-by') || {}).value || 'net_pnl';
    const filtered = allClients
      .filter((c) => filterStatus === 'ALL' || String(c.status).toUpperCase() === filterStatus)
      .slice()
      .sort((a, b) => Number(b[sortBy] || 0) - Number(a[sortBy] || 0));

    setText('aa-table-count', `${filtered.length} Algo${filtered.length === 1 ? '' : 's'}`);
    const lbEl = document.getElementById('aa-leaderboard');
    if (lbEl) {
      if (!filtered.length) {
        lbEl.innerHTML = '<div class="py-4 text-center text-slate-400">No Algo Clients match this filter.</div>';
      } else {
        lbEl.innerHTML = `
          <table class="w-full text-left border-collapse whitespace-nowrap">
            <thead>
              <tr class="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                <th class="py-2 pr-3">Algo Client</th>
                <th class="py-2 pr-3">Market</th>
                <th class="py-2 pr-3">Status</th>
                <th class="py-2 pr-3">Alloc / Val</th>
                <th class="py-2 pr-3">Real / Float</th>
                <th class="py-2 pr-3">Net PnL (ROI)</th>
                <th class="py-2 pr-3">WR / PF / Trades</th>
                <th class="py-2 pr-3">Max DD</th>
                <th class="py-2 text-right">Chart</th>
              </tr>
            </thead>
            <tbody>
              ${filtered.map((c) => {
                const stCls = c.status === 'RUNNING' ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                  : (c.status === 'PAUSED' ? 'bg-amber-50 text-amber-800 border-amber-200' : 'bg-slate-100 text-slate-600 border-slate-200');
                const pnlCls = Number(c.net_pnl) >= 0 ? 'text-emerald-700' : 'text-rose-700';
                const selCls = Number(ui.selectedAlgoId) === Number(c.id) ? 'bg-indigo-50/50' : '';
                return `
                  <tr class="border-b border-slate-100 ${selCls}">
                    <td class="py-2 pr-3">
                      <div class="font-bold text-slate-900 font-sans">#${c.id} ${esc(c.name)}</div>
                      <div class="text-[10px] text-slate-400">${esc(c.strategy_name)}</div>
                    </td>
                    <td class="py-2 pr-3 text-indigo-700 font-bold">${esc(c.symbol)} · ${esc(c.timeframe)}</td>
                    <td class="py-2 pr-3"><span class="px-1.5 py-0.5 rounded border text-[10px] font-bold ${stCls}">${esc(c.status)}</span></td>
                    <td class="py-2 pr-3">${fmtUsd(c.allocated_capital)} / <strong>${fmtUsd(c.valuation)}</strong></td>
                    <td class="py-2 pr-3">${fmtSignedUsd(c.realized_pnl)} / ${fmtSignedUsd(c.floating_pnl)}</td>
                    <td class="py-2 pr-3 font-bold ${pnlCls}">${fmtSignedUsd(c.net_pnl)} (${Number(c.roi_pct) >= 0 ? '+' : ''}${c.roi_pct}%)</td>
                    <td class="py-2 pr-3">${c.win_rate_pct}% · PF ${c.profit_factor} · ${c.total_trades}T</td>
                    <td class="py-2 pr-3 text-rose-700">${c.max_drawdown_pct}%</td>
                    <td class="py-2 text-right">
                      <button type="button" data-aa-curve-id="${c.id}" class="px-2 py-1 rounded border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 text-[10px] font-bold">Curve</button>
                    </td>
                  </tr>`;
              }).join('')}
            </tbody>
          </table>`;
      }
    }

    // Recent Closed Trades Ledger
    const trades = Array.isArray(d.recent_trades) ? d.recent_trades : [];
    setText('aa-trades-count', `${trades.length} Trades`);
    const trEl = document.getElementById('aa-recent-trades');
    if (trEl) {
      if (!trades.length) {
        trEl.innerHTML = '<div class="py-3 text-center text-slate-400">No closed algo trades recorded yet.</div>';
      } else {
        trEl.innerHTML = `
          <table class="w-full text-left border-collapse whitespace-nowrap">
            <thead>
              <tr class="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                <th class="py-1.5 pr-3">Algo</th>
                <th class="py-1.5 pr-3">Market</th>
                <th class="py-1.5 pr-3">Side</th>
                <th class="py-1.5 pr-3">PnL</th>
                <th class="py-1.5">Closed At</th>
              </tr>
            </thead>
            <tbody>
              ${trades.map((t) => `
                <tr class="border-b border-slate-100">
                  <td class="py-1.5 pr-3 font-semibold text-slate-900">${esc(t.algo_name)}</td>
                  <td class="py-1.5 pr-3">${esc(t.symbol)} · ${esc(t.timeframe)}</td>
                  <td class="py-1.5 pr-3">${esc(t.direction || '—')}</td>
                  <td class="py-1.5 pr-3 font-bold ${Number(t.pnl) >= 0 ? 'text-emerald-700' : 'text-rose-700'}">${fmtSignedUsd(t.pnl)}</td>
                  <td class="py-1.5 text-slate-500">${esc(String(t.closed_at || '').slice(0, 19).replace('T', ' '))}</td>
                </tr>`).join('')}
            </tbody>
          </table>`;
      }
    }

    renderCurve();
  }

  async function loadAnalytics(silent = false) {
    try {
      if (!S().api) return;
      const r = await S().api('/algo-clients/analytics');
      if (r && r.success && r.data) {
        ui.data = r.data;
        renderAll();
      }
    } catch (e) {
      if (!silent && S().showToast) S().showToast(e.message || 'Failed loading Algo Analytics', true);
    }
  }

  function bindEvents() {
    if (ui.bound) return;
    ui.bound = true;

    const refBtn = document.getElementById('btn-aa-refresh');
    if (refBtn) refBtn.addEventListener('click', () => loadAnalytics(false));

    const fSel = document.getElementById('aa-filter-status');
    if (fSel) fSel.addEventListener('change', renderAll);

    const sSel = document.getElementById('aa-sort-by');
    if (sSel) sSel.addEventListener('change', renderAll);

    const allBtn = document.getElementById('btn-aa-curve-all');
    if (allBtn) {
      allBtn.addEventListener('click', () => {
        ui.selectedAlgoId = null;
        renderAll();
      });
    }

    const tabEl = document.getElementById('tab-algo-analytics');
    if (tabEl) {
      tabEl.addEventListener('click', (e) => {
        const cBtn = e.target.closest('[data-aa-curve-id]');
        if (cBtn) {
          ui.selectedAlgoId = Number(cBtn.dataset.aaCurveId || 0) || null;
          renderAll();
        }
      });
    }
  }

  window.AlgoAnalyticsUI = {
    onOpen() {
      ui.open = true;
      bindEvents();
      loadAnalytics(true);
      clearInterval(ui.pollTimer);
      ui.pollTimer = setInterval(() => {
        if (ui.open) loadAnalytics(true);
      }, 10000);
    },
    onLeave() {
      ui.open = false;
      clearInterval(ui.pollTimer);
      ui.pollTimer = null;
    },
  };
})();
