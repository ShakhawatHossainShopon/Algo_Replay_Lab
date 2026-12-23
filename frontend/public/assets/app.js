(function () {
  'use strict';

  const API_BASE = 'http://127.0.0.1:8001/api';

  const TAB_TITLES = {
    'algo-clients': 'Algo Clients (Replay)',
    'algo-analytics': 'Algo Analytics',
    strategies: 'Strategies (Blueprints)',
    'market-analysis': 'Market Analysis (Indicators)',
    'risk-models': 'Risk Models (Blueprints)',
    'daily-drawdown': 'Daily Drawdown (Blueprints)',
    'entry-module': 'Entry Module Rules',
  };

  const state = {
    activeTab: document.body.dataset.initialTab || 'algo-clients',
    online: true,
    mt5Connected: true,
    strategies: [],
    riskModels: [],
    positionSizers: [],
    dailyDrawdown: [],
    marketAnalysis: [],
  };

  async function api(path, options = {}) {
    const cleanPath = path.startsWith('/') ? path : `/${path}`;
    const res = await fetch(`${API_BASE}${cleanPath}`, {
      method: options.method || 'GET',
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
      body: options.body ? JSON.stringify(options.body) : undefined,
    });
    const data = await res.json().catch(() => null);
    if (!res.ok || !data) {
      const msg = (data && (data.detail || data.message)) || `HTTP ${res.status}`;
      throw new Error(msg);
    }
    return data;
  }

  function esc(val) {
    return String(val ?? '').replace(/[&<>"']/g, (ch) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[ch]));
  }

  function fmtMoney(v) {
    const n = Number(v || 0);
    if (!Number.isFinite(n)) return '$0.00';
    return `${n < 0 ? '-' : ''}$${Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function fmtDuration(totalSec) {
    const s = Math.max(0, Math.floor(Number(totalSec) || 0));
    if (s === 0) return '0m';
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    if (d > 0) return `${d}d ${h}h ${m}m`;
    if (h > 0) return `${h}h ${m}m`;
    if (m > 0) return `${m}m ${sec}s`;
    return `${sec}s`;
  }

  function fmtLiveTimer(totalSec) {
    const s = Math.max(0, Math.floor(Number(totalSec) || 0));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    if (h > 0) return `${h}h ${m}m ${sec}s`;
    if (m > 0) return `${m}m ${sec}s`;
    return `${sec}s`;
  }

  function fmtBdtTime(unixSec) {
    if (!unixSec) return '—';
    const d = new Date((Number(unixSec) + 21600) * 1000);
    const mon = d.toUTCString().slice(8, 11);
    const day = String(d.getUTCDate()).padStart(2, '0');
    const hh24 = d.getUTCHours();
    const ampm = hh24 >= 12 ? 'PM' : 'AM';
    const hh = String(hh24 % 12 === 0 ? 12 : hh24 % 12).padStart(2, '0');
    const mm = String(d.getUTCMinutes()).padStart(2, '0');
    const ss = String(d.getUTCSeconds()).padStart(2, '0');
    return `${day} ${mon} ${hh}:${mm}:${ss} ${ampm}`;
  }

  function fmtIsoToBdt(isoStr) {
    if (!isoStr) return '—';
    const ms = Date.parse(String(isoStr));
    if (!Number.isFinite(ms)) return String(isoStr);
    return fmtBdtTime(Math.floor(ms / 1000));
  }

  function fmtBdtHour(h) {
    const hr = ((Number(h) || 0) % 24 + 24) % 24;
    const ampm = hr >= 12 ? 'PM' : 'AM';
    const h12 = hr % 12 === 0 ? 12 : hr % 12;
    return `${h12}:00 ${ampm} BDT`;
  }

  let toastTimer = null;
  function showToast(msg, isErr = false) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.className = `toast ${isErr ? 'toast-err' : 'toast-ok'}`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add('hidden'), 4200);
  }

  async function checkEngineHealth() {
    const pill = document.getElementById('lab-engine-pill');
    const topBadge = document.getElementById('vps-status-badge');
    try {
      const res = await api('/vps/status');
      const d = res.data || {};
      state.online = true;
      state.mt5Connected = !!d.mt5_connected;
      if (pill) {
        pill.textContent = d.mt5_connected ? '● Engine + MT5 OK' : '● Engine OK (No MT5)';
        pill.className = `inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full font-bold ${d.mt5_connected ? 'bg-emerald-50 border border-emerald-200 text-emerald-700' : 'bg-amber-50 border border-amber-200 text-amber-700'}`;
      }
      if (topBadge) {
        topBadge.textContent = d.mt5_connected ? '● Replay Lab Online · MT5 Ready' : '⚠ Replay Lab Online · MT5 Offline';
        topBadge.className = `inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-mono font-bold ${d.mt5_connected ? 'bg-emerald-50 border border-emerald-200 text-emerald-700' : 'bg-amber-50 border border-amber-200 text-amber-700'}`;
      }
      if (window.AlgoClientsUI && typeof window.AlgoClientsUI.onVpsStatusUpdate === 'function') {
        window.AlgoClientsUI.onVpsStatusUpdate();
      }
    } catch (_) {
      state.online = false;
      state.mt5Connected = false;
      if (pill) {
        pill.textContent = '● Backend Offline';
        pill.className = 'inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-rose-50 border border-rose-200 text-rose-700 font-bold';
      }
      if (topBadge) {
        topBadge.textContent = '● Start backend/main.py (Port 8001)';
        topBadge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-rose-50 border border-rose-200 text-[11px] font-mono font-bold text-rose-700';
      }
    }
  }

  // ---------- Blueprint Catalog Renderers ----------
  let stratViewMode = 'grid';

  function formatReadableParams(m) {
    const cfg = m.default_config || {};
    const fields = (m.config_schema && Array.isArray(m.config_schema.fields)) ? m.config_schema.fields : [];
    const labelMap = {};
    fields.forEach((f) => { if (f && f.key) labelMap[f.key] = f.label || f.key; });
    const keys = Object.keys(cfg);
    if (!keys.length) return '<span class="text-[11px] text-slate-400">No configurable parameters</span>';
    return keys.map((k) => {
      const lbl = labelMap[k] || k.replace(/_/g, ' ');
      return `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-50 border border-slate-200/80 text-[11px] text-slate-700"><span class="text-slate-500">${esc(lbl)}:</span> <strong class="font-mono text-slate-900">${esc(cfg[k])}</strong></span>`;
    }).join(' ');
  }

  function renderBlueprintCards(containerId, list, kind) {
    const el = document.getElementById(containerId);
    if (!el) return;
    if (!list.length) {
      el.className = '';
      el.innerHTML = `<div class="p-6 text-center text-xs text-slate-400 font-mono bg-white rounded-2xl border border-slate-200">No ${esc(kind)} blueprints match this filter.</div>`;
      return;
    }

    if (kind === 'strategy' && stratViewMode === 'table') {
      el.className = 'bg-white rounded-2xl border border-slate-200/90 shadow-sm overflow-hidden';
      el.innerHTML = `
        <div class="overflow-x-auto">
          <table class="w-full text-left border-collapse">
            <thead>
              <tr class="bg-slate-50 border-b border-slate-200 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                <th class="px-4 py-3">Strategy</th>
                <th class="px-4 py-3">Family</th>
                <th class="px-4 py-3">Version</th>
                <th class="px-4 py-3">Parameters</th>
                <th class="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100 text-xs">
              ${list.map((m) => `
                <tr class="hover:bg-slate-50/70 transition-colors">
                  <td class="px-4 py-3.5 align-top">
                    <div class="font-extrabold text-slate-900 text-[13px]">${esc(m.display_name || m.model_id)}</div>
                    <div class="text-[11px] font-mono text-indigo-600 mt-0.5">${esc(m.model_id)}</div>
                    <div class="text-[11.5px] text-slate-500 mt-1 max-w-md">${esc(m.description || '')}</div>
                  </td>
                  <td class="px-4 py-3.5 align-top whitespace-nowrap">
                    <span class="px-2 py-0.5 rounded-md bg-slate-100 border border-slate-200 text-[11px] font-bold text-slate-700">${esc(m.strategy_family || '—')}</span>
                  </td>
                  <td class="px-4 py-3.5 align-top whitespace-nowrap">
                    <span class="px-2 py-0.5 rounded-md bg-indigo-50 border border-indigo-200 text-[11px] font-mono font-extrabold text-indigo-700">${esc(m.version || 'v1')}</span>
                  </td>
                  <td class="px-4 py-3.5 align-top">
                    <div class="flex flex-wrap gap-1.5 max-w-md">${formatReadableParams(m)}</div>
                  </td>
                  <td class="px-4 py-3.5 align-top text-right whitespace-nowrap">
                    <button type="button" data-use-algo-blueprint="${esc(kind)}" data-model-id="${esc(m.model_id)}"
                      class="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-bold">
                      Use in Replay →
                    </button>
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      `;
      return;
    }

    el.className = 'grid grid-cols-1 md:grid-cols-2 gap-3.5';
    el.innerHTML = list.map((m) => `
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 space-y-2.5 flex flex-col justify-between">
        <div class="space-y-2.5">
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="flex flex-wrap items-center gap-1.5 mb-1">
                ${m.strategy_family ? `<span class="px-2 py-0.5 rounded-md bg-slate-100 border border-slate-200 text-[10px] font-bold text-slate-700">${esc(m.strategy_family)}</span>` : ''}
                ${m.version ? `<span class="px-2 py-0.5 rounded-md bg-indigo-50 border border-indigo-200 text-[10px] font-mono font-extrabold text-indigo-700">${esc(m.version)}</span>` : ''}
              </div>
              <div class="text-sm font-extrabold text-slate-900">${esc(m.display_name || m.model_id)}</div>
              <div class="text-[11px] font-mono text-indigo-600">${esc(m.model_id)}</div>
            </div>
            <button type="button" data-use-algo-blueprint="${esc(kind)}" data-model-id="${esc(m.model_id)}"
              class="px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-bold shrink-0">
              Use in Replay →
            </button>
          </div>
          <p class="text-xs text-slate-600 leading-relaxed">${esc(m.description || '')}</p>
        </div>
        <div class="flex flex-wrap gap-1.5 pt-2 border-t border-slate-100">${formatReadableParams(m)}</div>
      </div>
    `).join('');
  }

  function applyStrategyFilters() {
    const famSel = document.getElementById('strat-family-filter');
    const verSel = document.getElementById('strat-ver-filter');
    const famVal = famSel ? famSel.value : 'ALL';
    const verVal = verSel ? verSel.value : 'ALL';
    const filtered = (state.strategies || []).filter((m) =>
      (famVal === 'ALL' || m.strategy_family === famVal) &&
      (verVal === 'ALL' || m.version === verVal)
    );
    const pill = document.getElementById('strat-count-pill');
    if (pill) pill.textContent = `${filtered.length} / ${(state.strategies || []).length}`;
    renderBlueprintCards('strategies-list', filtered, 'strategy');
  }

  async function loadTabData(tab) {
    const hideEl = (id) => { const el = document.getElementById(id); if (el) el.classList.add('hidden'); };
    if (tab === 'strategies') {
      const r = await api('/strategies').catch(() => ({ data: [] }));
      state.strategies = Array.isArray(r.data) ? r.data : [];
      hideEl('strategies-loading');
      const famSel = document.getElementById('strat-family-filter');
      const verSel = document.getElementById('strat-ver-filter');
      if (famSel) {
        const fams = Array.from(new Set(state.strategies.map((m) => m.strategy_family).filter(Boolean)));
        famSel.innerHTML = `<option value="ALL">All Strategies (${fams.length})</option>` +
          fams.map((f) => `<option value="${esc(f)}">${esc(f)}</option>`).join('');
        famSel.onchange = applyStrategyFilters;
      }
      if (verSel) {
        const vers = Array.from(new Set(state.strategies.map((m) => m.version).filter(Boolean)));
        verSel.innerHTML = `<option value="ALL">All Versions</option>` +
          vers.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join('');
        verSel.onchange = applyStrategyFilters;
      }
      applyStrategyFilters();
    } else if (tab === 'risk-models') {
      const [rm, ps] = await Promise.all([
        api('/risk-models').catch(() => ({ data: [] })),
        api('/position-sizers').catch(() => ({ data: [] })),
      ]);
      state.riskModels = Array.isArray(rm.data) ? rm.data : [];
      state.positionSizers = Array.isArray(ps.data) ? ps.data : [];
      hideEl('risk-models-loading');
      hideEl('position-sizers-loading');
      renderBlueprintCards('risk-models-list', state.riskModels, 'risk');
      renderBlueprintCards('position-sizers-list', state.positionSizers, 'position_sizer');
    } else if (tab === 'daily-drawdown') {
      const r = await api('/daily-drawdown-models').catch(() => ({ data: [] }));
      state.dailyDrawdown = Array.isArray(r.data) ? r.data : [];
      hideEl('daily-drawdown-loading');
      renderBlueprintCards('daily-drawdown-list', state.dailyDrawdown, 'dd');
    } else if (tab === 'market-analysis') {
      const r = await api('/market-analysis').catch(() => ({ data: [] }));
      state.marketAnalysis = Array.isArray(r.data) ? r.data : [];
      hideEl('market-analysis-loading');
      renderBlueprintCards('market-analysis-list', state.marketAnalysis, 'market_analysis');
    } else if (tab === 'algo-clients' && window.AlgoClientsUI) {
      window.AlgoClientsUI.onOpen();
    } else if (tab === 'algo-analytics' && window.AlgoAnalyticsUI) {
      window.AlgoAnalyticsUI.onOpen();
    }
  }

  function switchToTab(tab) {
    const valid = TAB_TITLES[tab] ? tab : 'algo-clients';
    state.activeTab = valid;

    Object.keys(TAB_TITLES).forEach((k) => {
      const pane = document.getElementById(`tab-${k}`);
      if (pane) pane.classList.toggle('hidden', k !== valid);
    });
    document.querySelectorAll('[data-tab]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.tab === valid);
    });
    const titleEl = document.getElementById('topbar-page-title');
    if (titleEl) titleEl.textContent = TAB_TITLES[valid];

    if (valid !== 'algo-clients' && window.AlgoClientsUI && window.AlgoClientsUI.onLeave) {
      window.AlgoClientsUI.onLeave();
    }
    if (valid !== 'algo-analytics' && window.AlgoAnalyticsUI && window.AlgoAnalyticsUI.onLeave) {
      window.AlgoAnalyticsUI.onLeave();
    }
    loadTabData(valid);
  }

  document.addEventListener('click', (e) => {
    const viewBtn = e.target.closest('[data-strat-view]');
    if (viewBtn) {
      stratViewMode = viewBtn.dataset.stratView === 'table' ? 'table' : 'grid';
      document.querySelectorAll('[data-strat-view]').forEach((b) => {
        const active = b.dataset.stratView === stratViewMode;
        b.className = active
          ? 'px-2.5 py-1 rounded-lg bg-white shadow-xs text-[11px] font-bold text-slate-900'
          : 'px-2.5 py-1 rounded-lg text-[11px] font-semibold text-slate-500 hover:text-slate-800';
      });
      applyStrategyFilters();
      return;
    }
    const navBtn = e.target.closest('[data-tab]');
    if (navBtn) {
      switchToTab(navBtn.dataset.tab);
      return;
    }
    const closeBtn = e.target.closest('[data-close-modal]');
    if (closeBtn) {
      const m = document.getElementById(closeBtn.dataset.closeModal);
      if (m) m.classList.add('hidden');
      return;
    }
    const acBtn = e.target.closest('[data-use-algo-blueprint]');
    if (acBtn) {
      switchToTab('algo-clients');
      if (window.AlgoClientsUI && window.AlgoClientsUI.startWizardWithBlueprint) {
        window.AlgoClientsUI.startWizardWithBlueprint(acBtn.dataset.useAlgoBlueprint, acBtn.dataset.modelId);
      }
    }
  });

  window.QuantShared = {
    api,
    esc,
    showToast,
    fmtMoney,
    fmtDuration,
    fmtLiveTimer,
    fmtBdtTime,
    fmtIsoToBdt,
    fmtBdtHour,
    setWorkspace: () => {},
    switchToTab,
    getLiveBalanceUsd: () => 10000.0,
    getVpsHealth: () => ({
      loaded: true,
      online: state.online,
      state: state.online ? 'ONLINE' : 'OFFLINE',
      offlineSeconds: 0,
      raw: { status: state.online ? 'ONLINE' : 'OFFLINE', mt5_connected: state.mt5Connected },
    }),
  };

  window.QuantApp = { switchTab: switchToTab };

  document.addEventListener('DOMContentLoaded', () => {
    checkEngineHealth();
    setInterval(checkEngineHealth, 6000);
    switchToTab(state.activeTab);
  });
})();
