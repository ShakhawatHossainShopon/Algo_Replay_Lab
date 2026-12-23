(function () {
  'use strict';

  const shared = () => window.QuantShared;

  const ac = {
    initialized: false,
    view: 'list', // 'list' | 'wizard' | 'detail'
    supTab: 'overview', // 'overview' | 'chart' | 'strategy' | 'positions' | 'risk' | 'performance' | 'history' | 'alerts' | 'missed'
    step: 1,
    clients: [],
    activeSymbols: [],
    totalAllocated: 0,
    totalAllocatedValuation: 0,
    totalStartingAllocated: 0,
    liveBalanceUsd: null,
    unallocatedUsd: null,
    accountMode: 'UNKNOWN',
    symbols: [],
    riskModels: [],
    ddModels: [],
    strategies: [],
    marketAnalysis: [],
    positionSizers: [],
    ltFilters: { showMs: false, showLiq: false, showStrat: true, showTrades: true, showD1: false, showKillZones: false },
    wizardMode: 'single', // 'single' | 'multi'
    multiSymbols: [],
    activeAssetView: 'ALL', // 'ALL' | specific symbol in Multi-Asset detail view
    activeClientId: null,
    activeClientData: null,
    nextCandleCloseUnix: 0,
    vpsHealth: { loaded: false, online: true, state: 'CHECKING', offlineSeconds: 0 },
    lastOfflineRendered: null,
    pollTimer: null,
    candleTimer: null,
  };

  function getVpsHealth() {
    if (shared() && typeof shared().getVpsHealth === 'function') {
      const h = shared().getVpsHealth();
      if (h && h.loaded) {
        ac.vpsHealth = h;
        return h;
      }
    }
    return ac.vpsHealth;
  }

  function isVpsOffline() {
    const h = getVpsHealth();
    return Boolean(h.loaded && !h.online);
  }

  function refreshVpsOfflineBanner() {
    const banner = document.getElementById('ac-vps-offline-banner');
    if (!banner) return;
    const h = getVpsHealth();
    const offline = Boolean(h.loaded && !h.online);
    banner.classList.toggle('hidden', !offline);
    if (offline) {
      const stateTxt = h.state || 'OFFLINE';
      document.getElementById('ac-vps-offline-title').textContent =
        `VPS Offline / Sleeping (${stateTxt}) — Live Algo Execution Suspended (Broker SL/TP remains active on any open MT5 trades)`;
      document.getElementById('ac-vps-offline-sub').textContent =
        h.offlineSeconds > 0
          ? `Last VPS heartbeat ${shared().fmtLiveTimer(h.offlineSeconds)} ago · Live timers frozen · Queued commands will execute immediately when VPS reconnects.`
          : 'Live timers frozen · Queued commands will execute immediately when VPS reconnects.';
      document.getElementById('ac-vps-offline-pill').textContent = stateTxt;
    }
  }

  async function ensureVpsHealthLoaded() {
    const h = getVpsHealth();
    if (h.loaded) return h;
    try {
      const res = await shared().api('/vps/status');
      if (res && res.success && res.data) {
        const s = res.data;
        const computed = String(s.computed_state || '').toUpperCase();
        const raw = String(s.raw_vps_status || '').toUpperCase();
        const offSec = Number(s.offline_seconds || 0);
        const sleepStates = ['OFFLINE', 'NIGHT_SLEEP', 'POWER_CUT_SLEEP', 'LOW_BATTERY_SHUTDOWN'];
        const online = computed === 'ONLINE' && offSec <= 25 && !sleepStates.includes(raw);
        ac.vpsHealth = {
          loaded: true,
          online,
          state: online ? 'ONLINE' : (sleepStates.includes(raw) ? raw : (computed || 'OFFLINE')),
          offlineSeconds: offSec,
          raw: s,
        };
      }
    } catch (_) {}
    return ac.vpsHealth;
  }

  function statusMeta(st, vpsOff = false) {
    const up = (st || '').toUpperCase();
    if (vpsOff && up === 'RUNNING') {
      return { text: 'VPS OFFLINE (Paused)', cls: 'pill-offline-paused' };
    }
    switch (up) {
      case 'RUNNING': return { text: 'Running Live', cls: 'pill-emerald' };
      case 'PAUSED': return { text: 'Paused (Option A)', cls: 'pill-amber' };
      case 'DAILY_PAUSED': return { text: 'Daily Safeguard Paused', cls: 'pill-amber' };
      case 'TARGET_HALTED': return { text: 'Profit Target Halted', cls: 'pill-indigo' };
      case 'FLOOR_HALTED': return { text: 'Terminal Floor Halted', cls: 'pill-rose' };
      default: return { text: 'Stopped', cls: 'pill-neutral' };
    }
  }

  function missedCauseMeta(code) {
    const c = String(code || '').toUpperCase();
    switch (c) {
      case 'VPS_OFFLINE_OR_SLEEP': return { label: 'VPS Offline / Sleep', short: 'VPS Offline', cls: 'pill-amber' };
      case 'RISK_RANGE_NOT_MATCHED': return { label: 'Risk Band Not Matched', short: 'Risk Band', cls: 'pill-rose' };
      case 'DAILY_SAFEGUARD_PAUSED': return { label: 'Daily Safeguard Paused', short: 'Safeguard', cls: 'pill-amber' };
      case 'SPREAD_TOO_HIGH': return { label: 'Spread Too High', short: 'Spread', cls: 'pill-indigo' };
      case 'MAX_OPEN_TRADES_REACHED': return { label: 'Max Open Trades', short: 'Open Cap', cls: 'pill-neutral' };
      case 'RISK_HALTED': return { label: 'Risk Model Halted', short: 'Risk Halted', cls: 'pill-rose' };
      case 'MT5_DISCONNECTED': return { label: 'MT5 Disconnected', short: 'MT5 Off', cls: 'pill-rose' };
      case 'CLIENT_PAUSED': return { label: 'Client Paused', short: 'Paused', cls: 'pill-neutral' };
      default: return { label: c || 'Skipped', short: c || 'Other', cls: 'pill-neutral' };
    }
  }

  function modeBadgeHtml(mode) {
    const m = (mode || 'UNKNOWN').toUpperCase();
    if (m === 'DEMO') return { text: 'MT5 DEMO ACCOUNT', cls: 'pill-emerald' };
    if (m === 'REAL') return { text: 'MT5 REAL ACCOUNT', cls: 'pill-rose' };
    return { text: `MT5 ${m}`, cls: 'pill-neutral' };
  }

  function stopPolling() {
    if (ac.pollTimer) {
      clearInterval(ac.pollTimer);
      ac.pollTimer = null;
    }
    if (ac.candleTimer) {
      clearInterval(ac.candleTimer);
      ac.candleTimer = null;
    }
  }

  function updateNextCandleCountdown() {
    const pill = document.getElementById('ac-next-candle-pill');
    if (!pill) return;
    if (isVpsOffline()) {
      pill.textContent = 'Next Close: Frozen (VPS Offline)';
      return;
    }
    if (!ac.nextCandleCloseUnix) {
      pill.textContent = 'Next Candle: —';
      return;
    }
    const rem = Math.max(0, ac.nextCandleCloseUnix - Math.floor(Date.now() / 1000));
    const mm = String(Math.floor(rem / 60)).padStart(2, '0');
    const ss = String(rem % 60).padStart(2, '0');
    pill.textContent = `Next Close: ${mm}:${ss}`;
  }

  function setView(v) {
    ac.view = v;
    document.getElementById('ac-list-view').classList.toggle('hidden', v !== 'list');
    document.getElementById('ac-wizard-card').classList.toggle('hidden', v !== 'wizard');
    document.getElementById('ac-detail-view').classList.toggle('hidden', v !== 'detail');
    document.getElementById('btn-ac-back-list').classList.toggle('hidden', v === 'list');
    document.getElementById('btn-ac-new-wizard').classList.toggle('hidden', v === 'wizard');
    if (v !== 'detail') stopPolling();
  }

  function setSupTab(tabName) {
    const allowed = new Set(['overview', 'chart', 'tracking', 'strategy', 'positions', 'risk', 'performance', 'history', 'alerts', 'missed']);
    const next = allowed.has(tabName) ? tabName : 'overview';
    ac.supTab = next;
    document.querySelectorAll('[data-ac-sup-tab]').forEach((btn) => {
      const isAct = btn.dataset.acSupTab === next;
      btn.classList.toggle('active', isAct);
      btn.setAttribute('aria-selected', String(isAct));
    });
    document.querySelectorAll('[data-ac-sup-pane]').forEach((pane) => {
      pane.classList.toggle('hidden', pane.dataset.acSupPane !== next);
    });
    if (next === 'tracking') {
      if (ac.activeClientData) renderLiveTrackingPanel(ac.activeClientData);
      if (window.LiveTrackingChart) setTimeout(() => window.LiveTrackingChart.resize(), 30);
    }
  }

  function updateSupTabBadge(id, count) {
    const el = document.getElementById(id);
    if (!el) return;
    const n = Number(count || 0);
    el.textContent = String(n);
    el.classList.toggle('hidden', n <= 0);
  }

  function setStep(n) {
    ac.step = Math.min(4, Math.max(1, n));
    document.querySelectorAll('[data-ac-pane]').forEach((el) => {
      el.classList.toggle('hidden', Number(el.dataset.acPane) !== ac.step);
    });
    document.querySelectorAll('[data-ac-step]').forEach((pill) => {
      const sn = Number(pill.dataset.acStep);
      pill.classList.toggle('active', sn === ac.step);
      pill.classList.toggle('done', sn < ac.step);
    });
    document.getElementById('btn-ac-prev').classList.toggle('hidden', ac.step === 1);
    document.getElementById('btn-ac-next').classList.toggle('hidden', ac.step === 4);
    document.getElementById('btn-ac-submit').classList.toggle('hidden', ac.step !== 4);
    if (ac.step === 2) updateAllocBadge();
    if (ac.step === 3) updateDdResetBadge();
    if (ac.step === 4) updateReviewStrip();
  }

  function updateHeaderAllocationBar() {
    const fmtMoney = shared().fmtMoney;
    const modePill = document.getElementById('ac-account-mode-pill');
    const mm = modeBadgeHtml(ac.accountMode);
    modePill.textContent = mm.text;
    modePill.className = `pill ${mm.cls}`;

    const algoBudget = ac.algoBudget !== undefined && ac.algoBudget !== null ? Number(ac.algoBudget) : null;
    const used = Number(ac.algoBudgetUsed ?? ac.totalAllocatedValuation ?? ac.totalAllocated ?? 0);
    const rem = ac.algoBudgetRemaining !== undefined && ac.algoBudgetRemaining !== null
      ? Number(ac.algoBudgetRemaining)
      : (algoBudget !== null ? Math.round(Math.max(0, algoBudget - used) * 100) / 100 : null);
    const pct = algoBudget && algoBudget > 0 ? Math.min(100, (used / algoBudget) * 100) : 0;

    document.getElementById('ac-alloc-summary').textContent =
      `Algo Budget: ${fmtMoney(used)} / ${algoBudget !== null ? fmtMoney(algoBudget) : '—'} (${pct.toFixed(1)}%)`;
    document.getElementById('ac-unalloc-summary').textContent =
      `${rem !== null ? fmtMoney(rem) : '—'} Remaining`;
    const bar = document.getElementById('ac-alloc-meter');
    bar.style.width = `${pct.toFixed(1)}%`;
    bar.className = `meter-fill ${pct >= 95 ? 'meter-rose' : pct > 80 ? 'meter-amber' : 'meter-emerald'}`;
  }

  function updateAllocBadge() {
    const fmtMoney = shared().fmtMoney;
    const cap = parseFloat(document.getElementById('ac-rm-capital').value) || 0;
    const algoBudget = ac.algoBudget !== undefined && ac.algoBudget !== null ? Number(ac.algoBudget) : null;
    const used = Number(ac.algoBudgetUsed ?? 0);
    const availBefore = ac.algoBudgetRemaining !== undefined && ac.algoBudgetRemaining !== null
      ? Number(ac.algoBudgetRemaining)
      : (algoBudget !== null ? Math.round(Math.max(0, algoBudget - used) * 100) / 100 : null);
    const badge = document.getElementById('ac-alloc-pct-badge');
    if (algoBudget !== null && algoBudget > 0 && availBefore !== null) {
      const pct = ((cap / algoBudget) * 100).toFixed(1);
      const remAfter = Math.round((availBefore - cap) * 100) / 100;
      if (remAfter < 0) {
        badge.textContent = `${pct}% of Algo Budget (Exceeds by ${fmtMoney(Math.abs(remAfter))})`;
        badge.className = 'pill pill-rose';
      } else {
        badge.textContent = `${pct}% of Algo Budget (${fmtMoney(remAfter)} Remaining)`;
        badge.className = remAfter === 0 ? 'pill pill-amber' : 'pill pill-emerald';
      }
    } else if (algoBudget === 0) {
      badge.textContent = 'Algo Budget is $0 — Increase in Capital';
      badge.className = 'pill pill-rose';
    } else {
      badge.textContent = `Allocated: ${fmtMoney(cap)}`;
      badge.className = 'pill pill-indigo';
    }
  }

  function updateDdResetBadge() {
    const hr = parseInt(document.getElementById('ac-dd-reset-hour').value, 10) || 0;
    document.getElementById('ac-dd-reset-badge').textContent = `Auto Reset: ${shared().fmtBdtHour(hr)}`;
  }

  function renderTierRows(tbodyId, tiers, type) {
    const esc = shared().esc;
    document.getElementById(tbodyId).innerHTML = (tiers || [])
      .map((t, idx) => {
        const step = Number(t.step ?? idx + 1);
        if (type === 'profit') {
          return `<tr data-ac-tier="profit" data-step="${step}">
            <td><span class="rm-step-badge">${esc(step)}</span></td>
            <td><input type="number" step="any" class="rm-table-input" data-f="min" value="${esc(t.min)}" /></td>
            <td><input type="number" step="any" class="rm-table-input" data-f="max" value="${esc(t.max)}" /></td>
            <td><input type="number" step="any" class="rm-table-input" data-f="cushion" value="${esc(t.cushion)}" /></td>
            <td><input type="number" step="any" min="0.01" class="rm-table-input" data-f="risk" value="${esc(t.risk)}" /></td>
          </tr>`;
        }
        return `<tr data-ac-tier="dd" data-step="${step}">
          <td><span class="rm-step-badge">${esc(step)}</span></td>
          <td><input type="number" step="any" class="rm-table-input" data-f="max" value="${esc(t.max)}" /></td>
          <td><input type="number" step="any" class="rm-table-input" data-f="min" value="${esc(t.min)}" /></td>
          <td><input type="number" step="any" class="rm-table-input" data-f="cushion" value="${esc(t.cushion)}" /></td>
          <td><input type="number" step="any" min="0.01" class="rm-table-input" data-f="risk" value="${esc(t.risk)}" /></td>
        </tr>`;
      })
      .join('');
  }

  function normalizeFourStepCfg(rawCfg) {
    const c = rawCfg || {};
    const isOld2000 = Number(c.allocated_capital) === 2000 && Number(c.profit_target) === 2200 && Number(c.terminal_floor) === 1800;
    const isOld600 = Number(c.allocated_capital) === 600 && Number(c.profit_target) === 1200 && Number(c.terminal_floor) === 0;
    if (isOld2000 || isOld600) {
      return {
        ...c,
        allocated_capital: 200,
        profit_target: 400,
        terminal_floor: 0,
        profit_tiers: [
          { step: 1, min: 200, max: 280, cushion: 80, risk: 20 },
          { step: 2, min: 280, max: 340, cushion: 60, risk: 15 },
          { step: 3, min: 340, max: 380, cushion: 40, risk: 10 },
          { step: 4, min: 380, max: 400, cushion: 20, risk: 5 },
        ],
        dd_tiers: [
          { step: 1, max: 200, min: 120, cushion: -80, risk: 20 },
          { step: 2, max: 120, min: 60, cushion: -60, risk: 15 },
          { step: 3, max: 60, min: 20, cushion: -40, risk: 10 },
          { step: 4, max: 20, min: 0, cushion: -20, risk: 5 },
        ],
      };
    }
    return c;
  }

  function autoScaleToCapital(silent = false) {
    const cap = parseFloat(document.getElementById('ac-rm-capital').value);
    if (!Number.isFinite(cap) || cap <= 0) return;
    const scale = cap / 200.0;
    const r2 = (v) => Math.round(v * 100) / 100;
    document.getElementById('ac-rm-target').value = r2(400 * scale);
    document.getElementById('ac-rm-floor').value = 0;
    renderTierRows('ac-profit-tiers-tbody', [
      { step: 1, min: r2(200 * scale), max: r2(280 * scale), cushion: r2(80 * scale), risk: r2(20 * scale) },
      { step: 2, min: r2(280 * scale), max: r2(340 * scale), cushion: r2(60 * scale), risk: r2(15 * scale) },
      { step: 3, min: r2(340 * scale), max: r2(380 * scale), cushion: r2(40 * scale), risk: r2(10 * scale) },
      { step: 4, min: r2(380 * scale), max: r2(400 * scale), cushion: r2(20 * scale), risk: r2(5 * scale) },
    ], 'profit');
    renderTierRows('ac-dd-tiers-tbody', [
      { step: 1, max: r2(200 * scale), min: r2(120 * scale), cushion: r2(-80 * scale), risk: r2(20 * scale) },
      { step: 2, max: r2(120 * scale), min: r2(60 * scale), cushion: r2(-60 * scale), risk: r2(15 * scale) },
      { step: 3, max: r2(60 * scale), min: r2(20 * scale), cushion: r2(-40 * scale), risk: r2(10 * scale) },
      { step: 4, max: r2(20 * scale), min: 0, cushion: r2(-20 * scale), risk: r2(5 * scale) },
    ], 'dd');
    updateAllocBadge();
    if (!silent) shared().showToast(`Scaled Risk Ladder proportionally to ${shared().fmtMoney(cap)}`);
  }

  function applyRiskBp(id) {
    const m = ac.riskModels.find((x) => x.model_id === id) || ac.riskModels[0];
    if (!m) return;
    const c = m.model_id === 'four_step_dynamic_risk_model' ? normalizeFourStepCfg(m.default_config) : (m.default_config || {});
    const bal = ac.liveBalanceUsd ?? shared().getLiveBalanceUsd();
    const rem = bal !== null ? Math.max(0, bal - Number(ac.totalAllocated || 0)) : null;
    const defCap = Number(c.allocated_capital ?? 200);
    const chosenCap = rem !== null && rem > 0 && defCap > rem ? Math.floor(rem) : defCap;
    document.getElementById('ac-rm-capital').value = chosenCap;
    document.getElementById('ac-rm-max-open').value = c.max_open_trades ?? 1;
    const haltSel = document.getElementById('ac-rm-halt-on-target');
    if (haltSel) haltSel.value = (c.halt_on_target === false) ? 'false' : 'true';
    if (chosenCap !== defCap) {
      autoScaleToCapital(true);
    } else {
      document.getElementById('ac-rm-target').value = c.profit_target ?? 400;
      document.getElementById('ac-rm-floor').value = c.terminal_floor ?? 0;
      renderTierRows('ac-profit-tiers-tbody', c.profit_tiers || [], 'profit');
      renderTierRows('ac-dd-tiers-tbody', c.dd_tiers || [], 'dd');
    }
    updateAllocBadge();
  }

  function applyDdBp(id) {
    const m = ac.ddModels.find((x) => x.model_id === id) || ac.ddModels[0];
    if (!m) return;
    const c = m.default_config || {};
    document.getElementById('ac-dd-reset-hour').value = c.reset_hour_bdt ?? 3;
    document.getElementById('ac-dd-max-trades').value = c.max_trades_daily ?? 6;
    document.getElementById('ac-dd-max-losses').value = c.max_daily_losses ?? 4;
    document.getElementById('ac-dd-min-trades-wr').value = c.min_trades_for_win_rate ?? 5;
    document.getElementById('ac-dd-min-wr').value = c.min_win_rate_pct ?? 40;
    updateDdResetBadge();
  }

  function applyStratBp(id) {
    const esc = shared().esc;
    const m = ac.strategies.find((x) => x.model_id === id) || ac.strategies[0];
    const container = document.getElementById('ac-strategy-fields');
    if (!m || !container) return;
    const c = m.default_config || m.saved_config || {};
    let fields = (m.config_schema && Array.isArray(m.config_schema.fields)) ? m.config_schema.fields : [];
    if (!fields.length) {
      fields = Object.entries(c).map(([key, val]) => ({
        key,
        label: key.replace(/_/g, ' '),
        type: typeof val === 'number' ? (Number.isInteger(val) ? 'integer' : 'number') : 'text',
        default: val,
      }));
    }
    container.innerHTML = fields.map((f) => {
      const val = c[f.key] !== undefined ? c[f.key] : (f.default ?? '');
      const fType = f.type === 'integer' || f.type === 'number' ? 'number' : 'text';
      const stepAttr = f.step !== undefined ? `step="${esc(f.step)}"` : (f.type === 'integer' ? 'step="1"' : 'step="any"');
      const minAttr = f.min !== undefined ? `min="${esc(f.min)}"` : '';
      return `
        <div class="rm-field" title="${esc(f.help || '')}">
          <label>${esc(f.label || f.key)}</label>
          <input type="${fType}" id="ac-st-field-${esc(f.key)}" data-ac-st-key="${esc(f.key)}" data-ac-st-type="${esc(f.type || 'number')}" ${fType === 'number' ? `${stepAttr} ${minAttr}` : ''} value="${esc(val)}" />
        </div>`;
    }).join('');
  }

  function collectAcStrategyConfig() {
    const cfg = {};
    document.querySelectorAll('#ac-strategy-fields [data-ac-st-key]').forEach((el) => {
      const k = el.dataset.acStKey;
      const t = el.dataset.acStType || 'number';
      if (t === 'integer') cfg[k] = parseInt(el.value, 10);
      else if (t === 'number') cfg[k] = parseFloat(el.value);
      else cfg[k] = String(el.value || '').trim();
    });
    return cfg;
  }

  // ---------- Multi-Asset Wizard Helpers (v10.1) ----------
  function setWizardAssetMode(mode) {
    ac.wizardMode = mode === 'multi' ? 'multi' : 'single';
    const isMulti = ac.wizardMode === 'multi';
    const btnSingle = document.getElementById('btn-ac-mode-single');
    const btnMulti = document.getElementById('btn-ac-mode-multi');
    const singleWrap = document.getElementById('ac-single-symbol-wrap');
    const multiWrap = document.getElementById('ac-multi-symbol-wrap');
    const hint = document.getElementById('ac-mode-hint');
    if (btnSingle && btnMulti) {
      btnSingle.className = isMulti
        ? 'px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 hover:text-slate-900 transition-colors'
        : 'px-3 py-1.5 rounded-lg text-xs font-bold bg-indigo-600 text-white shadow-sm transition-colors';
      btnMulti.className = isMulti
        ? 'px-3 py-1.5 rounded-lg text-xs font-bold bg-indigo-600 text-white shadow-sm transition-colors'
        : 'px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 hover:text-slate-900 transition-colors';
    }
    if (singleWrap) singleWrap.classList.toggle('hidden', isMulti);
    if (multiWrap) multiWrap.classList.toggle('hidden', !isMulti);
    if (hint) {
      hint.textContent = isMulti
        ? 'Multi-Asset (2–5): 1 strategy & shared capital pool across 2–5 symbols · Max 1 open/asset · Universal Daily Safeguard.'
        : 'Single-Asset: 1 isolated strategy on 1 MT5 symbol (classic mode).';
    }
    const maxOpenEl = document.getElementById('ac-rm-max-open');
    if (maxOpenEl) {
      if (isMulti) {
        maxOpenEl.max = '5';
        const cur = parseInt(maxOpenEl.value, 10) || 1;
        if (cur < 2) maxOpenEl.value = Math.min(5, Math.max(2, ac.multiSymbols.length || 3));
      } else {
        maxOpenEl.removeAttribute('max');
        maxOpenEl.value = 1;
      }
    }
    renderMultiChips();
    updateReviewStrip();
  }

  function renderMultiChips() {
    const esc = shared().esc;
    const chipsEl = document.getElementById('ac-multi-chips');
    const badgeEl = document.getElementById('ac-multi-count-badge');
    if (!chipsEl) return;
    if (badgeEl) badgeEl.textContent = `${ac.multiSymbols.length} / 5`;
    if (!ac.multiSymbols.length) {
      chipsEl.innerHTML = '<span class="text-[11px] text-slate-400 px-1">Select 2 to 5 symbols below...</span>';
      return;
    }
    chipsEl.innerHTML = ac.multiSymbols
      .map((s) => `
        <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-indigo-50 border border-indigo-200 text-[11px] font-mono font-bold text-indigo-700">
          ${esc(s)}
          <button type="button" data-ac-rm-multi-sym="${esc(s)}" class="text-indigo-500 hover:text-rose-600 font-bold leading-none ml-0.5" aria-label="Remove ${esc(s)}">&times;</button>
        </span>`)
      .join('');
  }

  function addMultiSymbol(sym) {
    const clean = String(sym || '').trim();
    if (!clean) return;
    const activeSet = new Set((ac.activeSymbols || []).map((s) => s.toUpperCase()));
    if (activeSet.has(clean.toUpperCase())) {
      shared().showToast(`${clean} is already active on another Algo Client.`, true);
      return;
    }
    if (ac.multiSymbols.some((s) => s.toUpperCase() === clean.toUpperCase())) return;
    if (ac.multiSymbols.length >= 5) {
      shared().showToast('Maximum 5 unique symbols allowed in Multi-Asset mode.', true);
      return;
    }
    ac.multiSymbols.push(clean);
    renderMultiChips();
    const maxOpenEl = document.getElementById('ac-rm-max-open');
    if (maxOpenEl && ac.wizardMode === 'multi') {
      maxOpenEl.value = Math.min(5, Math.max(1, ac.multiSymbols.length));
    }
    updateReviewStrip();
  }

  function removeMultiSymbol(sym) {
    const up = String(sym || '').toUpperCase();
    ac.multiSymbols = ac.multiSymbols.filter((s) => s.toUpperCase() !== up);
    renderMultiChips();
    updateReviewStrip();
  }

  function renderMultiSymbolDropdown(query) {
    const esc = shared().esc;
    const dd = document.getElementById('ac-multi-symbol-dropdown');
    if (!dd) return;
    const activeSet = new Set((ac.activeSymbols || []).map((s) => s.toUpperCase()));
    const pickedSet = new Set(ac.multiSymbols.map((s) => s.toUpperCase()));
    const q = (query || '').trim().toLowerCase();
    const filtered = q
      ? ac.symbols.filter(
          (s) =>
            (s.name || '').toLowerCase().includes(q) ||
            (s.description || '').toLowerCase().includes(q) ||
            (s.category || '').toLowerCase().includes(q)
        )
      : ac.symbols.slice(0, 40);

    if (!filtered.length) {
      dd.innerHTML = '<div class="bt-sym-option"><span>No matching MT5 symbols</span></div>';
    } else {
      dd.innerHTML = filtered
        .slice(0, 40)
        .map((s) => {
          const up = (s.name || '').toUpperCase();
          const inUse = activeSet.has(up);
          const picked = pickedSet.has(up);
          const disabled = inUse || picked;
          return `
            <div class="bt-sym-option ${disabled ? 'ac-sym-disabled' : ''}" ${disabled ? '' : `data-ac-pick-multi-sym="${esc(s.name)}"`}>
              <div><strong>${esc(s.name)}</strong><span class="bt-sym-desc">${esc(s.description || '')}</span></div>
              ${inUse ? '<span class="pill pill-rose">In Use</span>' : picked ? '<span class="pill pill-indigo">Added</span>' : s.category ? `<span class="pill pill-neutral">${esc(s.category)}</span>` : ''}
            </div>`;
        })
        .join('');
    }
    dd.classList.remove('hidden');
  }

  function updateReviewStrip() {
    const esc = shared().esc;
    const isMulti = ac.wizardMode === 'multi';
    const sym = isMulti
      ? (ac.multiSymbols.length ? `Multi (${ac.multiSymbols.length}): ${ac.multiSymbols.join(', ')}` : '—')
      : (document.getElementById('ac-symbol-search').value.trim() || '—');
    const tf = document.getElementById('ac-timeframe').value;
    const cap = parseFloat(document.getElementById('ac-rm-capital').value) || 0;
    const sc = collectAcStrategyConfig();
    const rr = Number(sc.rr_ratio || 2.0);
    const tol = parseFloat(document.getElementById('ac-ps-tolerance').value) || 2.0;
    document.getElementById('ac-review-strip').innerHTML = `
      <div class="rm-summary-chip"><span>${isMulti ? 'Multi-Asset Pool' : 'Asset'}</span><strong>${esc(sym)} (${esc(tf)})</strong></div>
      <div class="rm-summary-chip"><span>Allocated Capital</span><strong>${esc(shared().fmtMoney(cap))}</strong></div>
      <div class="rm-summary-chip"><span>R:R / Sizer Tol</span><strong>1:${esc(rr)} · &plusmn;${esc(shared().fmtMoney(tol))}</strong></div>
      <div class="rm-summary-chip"><span>Account Mode</span><strong>${esc(ac.accountMode)}</strong></div>
    `;
  }

  function renderSymbolDropdown(query) {
    const esc = shared().esc;
    const dd = document.getElementById('ac-symbol-dropdown');
    const activeSet = new Set((ac.activeSymbols || []).map((s) => s.toUpperCase()));
    const q = (query || '').trim().toLowerCase();
    const filtered = q
      ? ac.symbols.filter(
          (s) =>
            (s.name || '').toLowerCase().includes(q) ||
            (s.description || '').toLowerCase().includes(q) ||
            (s.category || '').toLowerCase().includes(q)
        )
      : ac.symbols.slice(0, 40);

    if (!filtered.length) {
      dd.innerHTML = '<div class="bt-sym-option"><span>No matching MT5 symbols</span></div>';
    } else {
      dd.innerHTML = filtered
        .slice(0, 40)
        .map((s) => {
          const inUse = activeSet.has((s.name || '').toUpperCase());
          return `
            <div class="bt-sym-option ${inUse ? 'ac-sym-disabled' : ''}" ${inUse ? '' : `data-ac-pick-sym="${esc(s.name)}"`}>
              <div><strong>${esc(s.name)}</strong><span class="bt-sym-desc">${esc(s.description || '')}</span></div>
              ${inUse ? '<span class="pill pill-rose">In Use</span>' : s.category ? `<span class="pill pill-neutral">${esc(s.category)}</span>` : ''}
            </div>`;
        })
        .join('');
    }
    dd.classList.remove('hidden');
  }

  function collectWizardPayload() {
    const readTiers = (type) =>
      Array.from(document.querySelectorAll(`tr[data-ac-tier="${type}"]`)).map((tr) => ({
        step: parseInt(tr.dataset.step, 10),
        min: parseFloat(tr.querySelector('[data-f="min"]').value),
        max: parseFloat(tr.querySelector('[data-f="max"]').value),
        cushion: parseFloat(tr.querySelector('[data-f="cushion"]').value),
        risk: parseFloat(tr.querySelector('[data-f="risk"]').value),
      }));
    const stratCfg = collectAcStrategyConfig();
    const rr = Number(stratCfg.rr_ratio || 2.0);
    const biasMode = document.getElementById('ac-bias-mode')?.value || 'enforce';
    const isMulti = ac.wizardMode === 'multi';
    const syms = isMulti ? [...ac.multiSymbols] : [document.getElementById('ac-symbol-search').value.trim()].filter(Boolean);
    return {
      name: document.getElementById('ac-name').value.trim(),
      asset_mode: isMulti ? 'multi' : 'single',
      symbol: syms[0] || '',
      symbols: syms,
      timeframe: document.getElementById('ac-timeframe').value,
      allocated_capital: parseFloat(document.getElementById('ac-rm-capital').value) || 200,
      date_from: document.getElementById('ac-replay-date-from')?.value || '',
      date_to: document.getElementById('ac-replay-date-to')?.value || '',
      replay_step_tf: document.getElementById('ac-replay-step-tf')?.value || 'M1',
      risk_model_id: document.getElementById('ac-risk-model-select').value || 'four_step_dynamic_risk_model',
      risk_config: {
        allocated_capital: parseFloat(document.getElementById('ac-rm-capital').value),
        profit_target: parseFloat(document.getElementById('ac-rm-target').value),
        terminal_floor: parseFloat(document.getElementById('ac-rm-floor').value),
        rr_ratio: rr,
        max_open_trades: parseInt(document.getElementById('ac-rm-max-open').value, 10),
        max_open_per_asset: 1,
        halt_on_target: (document.getElementById('ac-rm-halt-on-target')?.value ?? 'true') !== 'false',
        profit_tiers: readTiers('profit'),
        dd_tiers: readTiers('dd'),
      },
      position_sizer_id: (ac.positionSizers[0] && ac.positionSizers[0].model_id) || 'universal_position_sizer',
      position_sizer_config: { risk_tolerance: parseFloat(document.getElementById('ac-ps-tolerance').value) },
      daily_drawdown_id: document.getElementById('ac-dd-model-select').value || 'daily_trade_safeguard',
      daily_drawdown_config: {
        reset_hour_bdt: parseInt(document.getElementById('ac-dd-reset-hour').value, 10),
        max_trades_daily: parseInt(document.getElementById('ac-dd-max-trades').value, 10),
        max_daily_losses: parseInt(document.getElementById('ac-dd-max-losses').value, 10),
        min_trades_for_win_rate: parseInt(document.getElementById('ac-dd-min-trades-wr').value, 10),
        min_win_rate_pct: parseFloat(document.getElementById('ac-dd-min-wr').value),
      },
      daily_bias_id: biasMode === 'none' ? 'none' : 'ict_d1_daily_bias',
      daily_bias_config: { enforce_filter: biasMode === 'enforce' ? 1 : 0 },
      market_analysis_id: document.getElementById('ac-market-analysis-select')?.value || 'market_structure_liquidity_marking',
      market_analysis_config: {},
      strategy_id: document.getElementById('ac-strategy-select').value || 'ema_pullback_ms_mss_less_dd',
      strategy_config: stratCfg,
    };
  }

  function validateWizard(p) {
    const activeSet = new Set((ac.activeSymbols || []).map((s) => s.toUpperCase()));
    if (p.asset_mode === 'multi') {
      const syms = Array.isArray(p.symbols) ? p.symbols : [];
      if (syms.length < 2 || syms.length > 5) {
        return { step: 1, focusId: 'ac-multi-symbol-search', msg: 'Multi-Asset mode requires between 2 and 5 unique MT5 symbols.' };
      }
      for (const s of syms) {
        if (activeSet.has(s.toUpperCase())) {
          return { step: 1, focusId: 'ac-multi-symbol-search', msg: `1 Asset = 1 Active Algo: ${s} is already in use.` };
        }
      }
    } else {
      if (!p.symbol) return { step: 1, focusId: 'ac-symbol-search', msg: 'Select an MT5 Asset symbol.' };
      if (activeSet.has(p.symbol.toUpperCase())) {
        return { step: 1, focusId: 'ac-symbol-search', msg: `1 Asset = 1 Active Algo: ${p.symbol} is already in use.` };
      }
    }
    const rc = p.risk_config;
    if (!Number.isFinite(rc.allocated_capital) || rc.allocated_capital <= 0) {
      return { step: 2, focusId: 'ac-rm-capital', msg: 'Allocated Capital must be > 0.' };
    }
    const bal = ac.liveBalanceUsd ?? shared().getLiveBalanceUsd();
    const usedVal = Number(ac.totalAllocatedValuation ?? ac.totalAllocated ?? 0);
    const remAvail = ac.unallocatedUsd !== null && ac.unallocatedUsd !== undefined
      ? Number(ac.unallocatedUsd)
      : (bal !== null ? Math.round(Math.max(0, bal - usedVal) * 100) / 100 : null);
    if (remAvail !== null && rc.allocated_capital > remAvail + 0.01) {
      return {
        step: 2,
        focusId: 'ac-rm-capital',
        msg: `Exceeds Remaining Unallocated (${shared().fmtMoney(remAvail)}). Active Algo Equity: ${shared().fmtMoney(usedVal)} / Live MT5 Balance: ${shared().fmtMoney(bal)}.`,
      };
    }
    if (!Number.isFinite(rc.profit_target) || rc.profit_target <= rc.allocated_capital) {
      return { step: 2, focusId: 'ac-rm-target', msg: 'Profit Target must exceed Allocated Capital.' };
    }
    if (!Number.isFinite(rc.terminal_floor) || rc.terminal_floor < 0 || rc.terminal_floor >= rc.allocated_capital) {
      return { step: 2, focusId: 'ac-rm-floor', msg: 'Terminal Floor must be >= 0 and < Allocated Capital.' };
    }
    for (const t of [...(rc.profit_tiers || []), ...(rc.dd_tiers || [])]) {
      if (!Number.isFinite(t.min) || !Number.isFinite(t.max) || !Number.isFinite(t.risk) || t.risk <= 0 || t.max <= t.min) {
        return { step: 2, focusId: 'ac-rm-capital', msg: `Invalid Risk Tier Step ${t.step} (click Auto-Scale to Capital).` };
      }
    }
    const sc = p.strategy_config;
    if (sc.fast_ema !== undefined && sc.slow_ema !== undefined && (!Number.isFinite(sc.slow_ema) || sc.slow_ema <= sc.fast_ema)) {
      return { step: 4, focusId: 'ac-st-field-slow_ema', msg: 'Slow EMA must exceed Fast EMA.' };
    }
    return null;
  }

  // ---------- Render Clients List (Card-Based Grid — Desktop & Mobile) ----------
  function renderClientsList() {
    const esc = shared().esc;
    const fmtMoney = shared().fmtMoney;
    const container = document.getElementById('ac-clients-container');
    document.getElementById('ac-count-pill').textContent = `${ac.clients.length} Client${ac.clients.length === 1 ? '' : 's'}`;

    if (!ac.clients.length) {
      container.innerHTML = `<div class="bg-white rounded-2xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">No Live Algo Clients running yet. Click <strong class="text-slate-800">+ Create Algo Client</strong> to deploy an isolated 4-pillar trading client on MT5.</div>`;
      return;
    }

    container.innerHTML = `
      <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5">
        ${ac.clients
          .map((c) => {
            const t = c.telemetry || {};
            const vpsOff = isVpsOffline();
            const rawStatus = String(t.status || c.status || 'RUNNING').toUpperCase();
            const sm = statusMeta(rawStatus, vpsOff);
            const eq = Number(t.valuation_equity ?? c.allocated_capital);
            const startCap = Number(t.allocated_capital ?? c.allocated_capital ?? 0);
            const net = Number(t.net_pnl ?? 0);
            const openN = Number(t.open_trades_count ?? 0);
            const stats = t.stats || { total_trades: 0, wins: 0, losses: 0, win_rate_pct: 0 };
            const missedTot = Number((t.missed_trades_summary && t.missed_trades_summary.total) || 0);
            const dur = shared().fmtLiveTimer(t.active_seconds || 0) + (vpsOff && rawStatus === 'RUNNING' ? ' (Frozen)' : '');
            const canDel = rawStatus === 'STOPPED' && openN === 0;
            const netSign = net >= 0 ? '+' : '-';
            const netCls = net > 0 ? 'text-emerald-600' : net < 0 ? 'text-rose-600' : 'text-slate-600';
            const netBg = net > 0 ? 'bg-emerald-50 border-emerald-200/80 text-emerald-700' : net < 0 ? 'bg-rose-50 border-rose-200/80 text-rose-700' : 'bg-slate-100 border-slate-200/80 text-slate-600';
            const borderAccent = rawStatus === 'RUNNING' && !vpsOff ? 'hover:border-indigo-300' : 'hover:border-slate-300';

            return `
              <article class="bg-white rounded-xl border border-slate-200/90 ${borderAccent} shadow-sm hover:shadow-md transition-all p-3.5 flex flex-col justify-between gap-3">
                <!-- Card Top Header -->
                <div class="flex items-start justify-between gap-2">
                  <div class="min-w-0">
                    <div class="flex items-center gap-1.5 min-w-0">
                      <span class="inline-flex items-center px-1.5 py-0.5 rounded bg-slate-900 text-white text-[10px] font-mono font-bold shrink-0">#${esc(c.id)}</span>
                      <h4 class="text-[13px] font-extrabold text-slate-900 truncate">${esc(c.name)}</h4>
                    </div>
                    <div class="flex flex-wrap items-center gap-1 mt-1.5">
                      ${
                        (c.asset_mode === 'multi' || (Array.isArray(c.symbols) && c.symbols.length > 1))
                          ? `<span class="inline-flex items-center px-1.5 py-0.5 rounded bg-violet-600 text-[10px] font-mono font-bold text-white">MULTI · ${(c.symbols || []).length} Assets · ${esc(c.timeframe)}</span>` +
                            (c.symbols || []).map((s) => `<span class="inline-flex items-center px-1.5 py-0.5 rounded bg-indigo-50 border border-indigo-200/80 text-[10px] font-mono font-semibold text-indigo-700">${esc(s)}</span>`).join('')
                          : `<span class="inline-flex items-center px-1.5 py-0.5 rounded bg-indigo-50 border border-indigo-200/80 text-[10px] font-mono font-bold text-indigo-700">${esc(c.symbol)} · ${esc(c.timeframe)}</span>`
                      }
                      <span class="inline-flex items-center px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200/80 text-[10px] font-mono font-medium text-slate-600">M#${esc(c.magic_number)}</span>
                      ${missedTot > 0 ? `<span class="inline-flex items-center px-1.5 py-0.5 rounded bg-amber-50 border border-amber-200/80 text-[10px] font-mono font-semibold text-amber-700">${esc(missedTot)} Missed</span>` : ''}
                    </div>
                  </div>
                  <span class="pill ${sm.cls} shrink-0 text-[10px]">${esc(sm.text)}</span>
                </div>

                <!-- Compact 2x2 Key Metrics Grid -->
                <div class="grid grid-cols-2 gap-2">
                  <div class="rounded-lg bg-slate-50/90 border border-slate-200/70 p-2.5">
                    <div class="text-[9px] font-bold uppercase tracking-wider text-slate-400">Valuation Equity</div>
                    <div class="text-sm font-extrabold font-mono text-slate-900 mt-0.5 tabular-nums">${esc(fmtMoney(eq))}</div>
                    <div class="flex flex-wrap items-center gap-1 mt-1">
                      <span class="inline-flex items-center px-1.5 py-0.2 rounded border text-[10px] font-mono font-bold ${netBg}">${netSign}${esc(fmtMoney(Math.abs(net)))}</span>
                      <span class="text-[10px] font-mono text-slate-400">/${esc(fmtMoney(startCap))}</span>
                    </div>
                  </div>

                  <div class="rounded-lg bg-slate-50/90 border border-slate-200/70 p-2.5">
                    <div class="text-[9px] font-bold uppercase tracking-wider text-slate-400">Risk Stage</div>
                    <div class="text-[11px] font-extrabold text-slate-900 mt-0.5 leading-snug truncate" title="${esc(t.current_tier || 'Initializing')}">${esc(t.current_tier || 'Initializing')}</div>
                    <div class="text-[10px] font-mono text-slate-500 mt-1">Next: <strong class="text-slate-800">${esc(fmtMoney(t.next_trade_risk || 0))}</strong></div>
                  </div>

                  <div class="rounded-lg bg-slate-50/90 border border-slate-200/70 p-2.5">
                    <div class="text-[9px] font-bold uppercase tracking-wider text-slate-400">Running</div>
                    <div class="text-xs font-bold font-mono text-slate-800 mt-0.5 tabular-nums truncate">${esc(dur)}</div>
                    <div class="text-[10px] text-slate-500 mt-0.5">${esc(stats.total_trades || 0)}T (${esc(stats.wins || 0)}W/${esc(stats.losses || 0)}L)</div>
                  </div>

                  <div class="rounded-lg bg-slate-50/90 border border-slate-200/70 p-2.5">
                    <div class="text-[9px] font-bold uppercase tracking-wider text-slate-400">Open Trades</div>
                    <div class="flex items-baseline gap-1 mt-0.5">
                      <span class="text-sm font-extrabold font-mono ${openN > 0 ? 'text-indigo-600' : 'text-slate-800'} tabular-nums">${esc(openN)}</span>
                      <span class="text-[10px] text-slate-500">open</span>
                    </div>
                    <div class="text-[10px] font-mono ${netCls} mt-0.5">WR ${esc(stats.win_rate_pct ?? 0)}%</div>
                  </div>
                </div>

                <!-- Compact Card Footer -->
                <div class="flex items-center justify-between gap-2 pt-2.5 border-t border-slate-100">
                  <span class="text-[10px] font-mono text-slate-400">Open Risk: <strong class="text-slate-700">${esc(fmtMoney(t.open_risk_amount || 0))}</strong></span>
                  <div class="flex items-center gap-1.5">
                    ${canDel ? `<button type="button" class="px-2.5 py-1 rounded-lg bg-rose-50 border border-rose-200 hover:bg-rose-100 text-[11px] font-semibold text-rose-700 transition-colors" data-ac-del="${c.id}">Delete</button>` : ''}
                    <button type="button" class="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-[11px] font-semibold text-white shadow-sm transition-colors" data-ac-open="${c.id}">
                      Supervise &rarr;
                    </button>
                  </div>
                </div>
              </article>`;
          })
          .join('')}
      </div>`;
  }

  // ---------- Render Live SVG Equity Chart ----------
  function renderLiveEquitySvg(points, allocated) {
    const svg = document.getElementById('ac-equity-svg');
    const tooltip = document.getElementById('ac-chart-tooltip');
    const esc = shared().esc;
    const fmtMoney = shared().fmtMoney;
    tooltip.classList.add('hidden');

    if (!Array.isArray(points) || points.length < 2) {
      svg.innerHTML = `<text x="410" y="140" text-anchor="middle" fill="#64748B" font-size="13">Waiting for first reconciled closed trade on MT5...</text>`;
      return;
    }

    const W = 820, H = 280, padL = 66, padR = 20, padT = 20, padB = 32;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const eqs = points.map((p) => Number(p.equity));
    eqs.push(Number(allocated));
    let minY = Math.min(...eqs), maxY = Math.max(...eqs);
    const span = Math.max(10, maxY - minY);
    minY -= span * 0.1; maxY += span * 0.1;

    const xOf = (i) => padL + (i / Math.max(1, points.length - 1)) * plotW;
    const yOf = (v) => padT + (1 - (v - minY) / (maxY - minY)) * plotH;

    let grid = '';
    for (let g = 0; g <= 4; g++) {
      const val = minY + ((maxY - minY) * g) / 4;
      const y = yOf(val).toFixed(1);
      grid += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#E2E8F0" stroke-width="1" />`;
      grid += `<text x="${padL - 8}" y="${Number(y) + 4}" text-anchor="end" fill="#64748B" font-size="11">${esc(fmtMoney(val))}</text>`;
    }

    const coords = points.map((p, idx) => ({ x: xOf(idx), y: yOf(Number(p.equity)), p, idx }));
    const linePath = coords.map((c, i) => `${i === 0 ? 'M' : 'L'}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
    const baseLineY = yOf(Number(allocated)).toFixed(1);
    const dots = coords
      .map((c) => {
        const fill = c.p.outcome === 'START' ? '#4F46E5' : Number(c.p.pnl) > 0 ? '#059669' : '#E11D48';
        return `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="5" fill="${fill}" stroke="#FFFFFF" stroke-width="1.5" style="cursor:pointer;" data-ac-pt="${c.idx}" />`;
      })
      .join('');

    svg.innerHTML = `${grid}<line x1="${padL}" y1="${baseLineY}" x2="${W - padR}" y2="${baseLineY}" stroke="#94A3B8" stroke-dasharray="4 4" /><path d="${linePath}" fill="none" stroke="#4F46E5" stroke-width="2.2" />${dots}`;

    const wrap = document.getElementById('ac-equity-chart-wrap');
    svg.querySelectorAll('[data-ac-pt]').forEach((el) => {
      el.addEventListener('mouseenter', () => {
        const idx = Number(el.dataset.acPt);
        const pt = points[idx];
        const pnl = Number(pt.pnl || 0);
        tooltip.innerHTML =
          pt.outcome === 'START'
            ? `<strong>Start</strong><br/>Equity: <strong>${esc(fmtMoney(pt.equity))}</strong>`
            : `<strong>Trade #${esc(pt.trade_no)} · ${esc(pt.direction)} (${esc(pt.outcome)})</strong><br/>Stage: ${esc(pt.tier)}<br/>Lot: ${esc(pt.lot)} | PnL: <strong class="${pnl >= 0 ? 'bt-pos' : 'bt-neg'}">${pnl >= 0 ? '+' : '-'}${esc(fmtMoney(Math.abs(pnl)))}</strong><br/>Equity: <strong>${esc(fmtMoney(pt.equity))}</strong>`;
        const rect = wrap.getBoundingClientRect();
        const cx = (coords[idx].x / W) * rect.width;
        const cy = (coords[idx].y / H) * rect.height;
        tooltip.classList.remove('hidden');
        tooltip.style.left = `${Math.min(Math.max(8, cx + 12), Math.max(8, rect.width - 205))}px`;
        tooltip.style.top = `${Math.max(8, cy - 68)}px`;
      });
      el.addEventListener('mouseleave', () => tooltip.classList.add('hidden'));
    });
  }

  // ---------- Step 14.1 Renderers: Strategy Gates + Live MT5 Price SVG Chart + Broad Risk Panel ----------
  function renderStrategyGates(tel) {
    const esc = shared().esc;
    const sup = tel.strategy_supervision || null;
    const rg = tel.readiness_gates || null;

    document.getElementById('ac-strat-headline').textContent =
      (sup && sup.headline) || 'Waiting for strategy supervision telemetry...';
    document.getElementById('ac-strat-waiting').textContent =
      (sup && sup.waiting_for) || (rg && rg.master_reason) || 'Syncing live MT5 closed bars...';

    ac.nextCandleCloseUnix = sup && sup.next_candle_close_unix ? Number(sup.next_candle_close_unix) : 0;
    updateNextCandleCountdown();

    const canPill = document.getElementById('ac-can-trade-pill');
    if (rg) {
      canPill.textContent = `Can Trade: ${rg.label}`;
      canPill.className = `pill ${rg.can_trade_now ? 'pill-emerald' : 'pill-rose'}`;
    } else {
      canPill.textContent = 'Can Trade: —';
      canPill.className = 'pill pill-neutral';
    }

    // Prominent Position Sizing Band Bar
    const bandBar = document.getElementById('ac-sizing-band-bar');
    const bandPill = document.getElementById('ac-sizing-band-pill');
    const bandDetail = document.getElementById('ac-sizing-band-detail');
    const pb = rg && rg.position_sizing_band;
    if (pb) {
      bandBar.className = `ac-sizing-band-bar ${pb.in_band ? 'is-ok' : 'is-bad'}`;
      bandPill.className = `pill ${pb.in_band ? 'pill-emerald' : 'pill-rose'}`;
      bandPill.textContent = pb.in_band
        ? `Lot Sizing in Band: YES (${pb.lot_size} lot)`
        : `Lot Sizing in Band: NO — ${pb.alert_code}`;
      bandDetail.textContent = pb.message || '';
    } else {
      bandBar.className = 'ac-sizing-band-bar';
      bandPill.className = 'pill pill-neutral';
      bandPill.textContent = 'Lot Sizing in Band: —';
      bandDetail.textContent = 'Waiting for live ATR stop-loss...';
    }

    // 5 Real-Time Execution Gates
    const gatesEl = document.getElementById('ac-gates-grid');
    const gates = (rg && Array.isArray(rg.gates)) ? rg.gates : [];
    gatesEl.innerHTML = gates
      .map(
        (g) => `
        <div class="ac-gate-card ${g.passed ? 'gate-yes' : 'gate-no'}">
          <div class="ac-gate-top">
            <span class="ac-gate-name">${esc(g.name)}</span>
            <span class="pill ${g.passed ? 'pill-emerald' : 'pill-rose'}">${esc(g.label)}</span>
          </div>
          <div class="ac-gate-detail">${esc(g.detail || '')}</div>
        </div>`
      )
      .join('');

    // Strategy Setup Conditions
    const scEl = document.getElementById('ac-strat-checks-strip');
    const schecks = (sup && Array.isArray(sup.strategy_checks)) ? sup.strategy_checks : [];
    scEl.innerHTML = schecks
      .map((c) => {
        const cls = c.status === 'YES' ? 'pill-emerald' : c.status === 'NO' ? 'pill-rose' : 'pill-amber';
        return `
          <div class="ac-scheck-chip">
            <div class="ac-scheck-top">
              <span>${esc(c.label)}</span>
              <span class="pill ${cls}">${esc(c.status)}</span>
            </div>
            <div class="ac-gate-detail">${esc(c.detail || '')}</div>
          </div>`;
      })
      .join('');
  }

  function getClientSymbols(client) {
    const t = (client && client.telemetry) || {};
    const cfg = (client && client.config) || {};
    const raw = (Array.isArray(t.symbols) && t.symbols.length)
      ? t.symbols
      : (Array.isArray(client && client.symbols) && client.symbols.length)
      ? client.symbols
      : (Array.isArray(cfg.symbols) && cfg.symbols.length)
      ? cfg.symbols
      : (client && client.symbol ? [client.symbol] : []);
    return raw.filter(Boolean);
  }

  function isClientMultiAsset(client) {
    const t = (client && client.telemetry) || {};
    const syms = getClientSymbols(client);
    return (client && client.asset_mode === 'multi') || t.asset_mode === 'multi' || syms.length > 1;
  }

  function getActiveAssetPayload(client) {
    const t = (client && client.telemetry) || {};
    const isMulti = isClientMultiAsset(client);
    const syms = getClientSymbols(client);
    const assetsData = (t.assets_data && typeof t.assets_data === 'object') ? t.assets_data : {};
    if (!isMulti) {
      return { isMulti: false, syms, selected: 'ALL', chartSym: client.symbol, assetData: null };
    }
    const sel = (ac.activeAssetView && ac.activeAssetView !== 'ALL' && syms.includes(ac.activeAssetView))
      ? ac.activeAssetView
      : 'ALL';
    const chartSym = sel === 'ALL' ? (syms[0] || client.symbol) : sel;
    const assetData = assetsData[chartSym] || null;
    return { isMulti: true, syms, selected: sel, chartSym, assetData };
  }

  function renderLiveTrackingPanel(client) {
    const t = (client && client.telemetry) || {};
    const ctx = getActiveAssetPayload(client);
    const ad = ctx.assetData;
    const lt = (ctx.isMulti && ad && ad.live_tracking) ? ad.live_tracking : (t.live_tracking || null);
    const sup = (ctx.isMulti && ad && ad.strategy_supervision) ? ad.strategy_supervision : (t.strategy_supervision || {});
    const openPos = (ctx.isMulti && ad && Array.isArray(ad.open_positions)) ? ad.open_positions : (t.open_positions || []);
    const tradesList = (ctx.isMulti && ad && Array.isArray(ad.trade_history)) ? ad.trade_history : (t.trades || []);
    const displaySym = ctx.chartSym || client.symbol;
    const esc = shared().esc;
    const biasPill = document.getElementById('ac-lt-bias-pill');
    const pricePill = document.getElementById('ac-lt-price-pill');
    const headEl = document.getElementById('ac-lt-headline');
    const hudEl = document.getElementById('ac-lt-hud');
    if (!biasPill || !pricePill || !headEl || !hudEl) return;

    if (!lt) {
      biasPill.textContent = 'D1 Bias: —';
      biasPill.className = 'pill pill-neutral text-[10px]';
      pricePill.textContent = 'Bid — / Ask —';
      headEl.textContent = `Waiting for live MTF market tracking telemetry for ${displaySym} (syncs every 3s)...`;
      hudEl.innerHTML = '<span class="text-slate-500">Telemetry will populate on the next sync heartbeat.</span>';
      return;
    }

    const digits = Number(lt.digits ?? 2);
    const fmtPx = (v) => Number(v).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
    const d1 = lt.d1_bias || {};
    const bStr = String(d1.bias || 'NEUTRAL').toUpperCase();
    biasPill.textContent = `D1 Bias: ${bStr}`;
    biasPill.className = `pill ${bStr === 'BULLISH' ? 'pill-emerald' : bStr === 'BEARISH' ? 'pill-rose' : 'pill-neutral'} text-[10px]`;
    pricePill.textContent = `${displaySym} · Bid ${fmtPx(lt.live_bid)} · Ask ${fmtPx(lt.live_ask)} · Sp ${fmtPx(lt.spread || 0)}`;
    headEl.textContent = (ctx.isMulti ? `[${displaySym}] ` : '') + (sup.headline || `${displaySym} (${client.timeframe}) · ${lt.status_text || 'LIVE'}`);

    const checksHtml = (lt.checks || []).map((c) => {
      const ok = !!c.ok;
      return `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded border font-mono text-[10px] ${ok ? 'bg-emerald-50 border-emerald-200 text-emerald-700' : 'bg-slate-100 border-slate-200 text-slate-600'}"><strong>${esc(c.lbl)}:</strong> ${esc(c.val)}</span>`;
    }).join('');
    const indHtml = Object.entries(lt.ind || {}).slice(0, 14).map(([k, v]) =>
      `<span class="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-white border border-slate-200 font-mono text-[10px] text-slate-600"><span class="text-slate-400">${esc(k)}:</span><strong class="text-slate-800">${esc(v)}</strong></span>`
    ).join('');
    hudEl.innerHTML = `${checksHtml}${indHtml ? `<span class="text-slate-300 mx-1">|</span>${indHtml}` : ''}`;

    if (ac.supTab === 'tracking' && window.LiveTrackingChart) {
      window.LiveTrackingChart.render(lt, openPos, tradesList, ac.ltFilters);
    }
  }

  function renderLivePriceChartSvg(pc, symbol, tf) {
    const svg = document.getElementById('ac-price-svg');
    const tooltip = document.getElementById('ac-price-tooltip');
    const pill = document.getElementById('ac-live-price-pill');
    const legend = document.getElementById('ac-price-legend');
    const esc = shared().esc;
    tooltip.classList.add('hidden');

    if (!pc || !Array.isArray(pc.times) || pc.times.length < 3 || !Array.isArray(pc.close)) {
      pill.textContent = 'Bid — / Ask —';
      legend.innerHTML = '';
      svg.innerHTML = `<text x="430" y="150" text-anchor="middle" fill="#64748B" font-size="13">Waiting for real MT5 live bars (${esc(symbol)} ${esc(tf)})...</text>`;
      return;
    }

    const digits = Number(pc.digits ?? 2);
    const fmtPx = (v) => Number(v).toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
    pill.textContent = `Bid ${fmtPx(pc.live_bid)} · Ask ${fmtPx(pc.live_ask)}`;

    const overlays = Array.isArray(pc.overlays) ? pc.overlays : [];
    const openLevels = Array.isArray(pc.open_levels) ? pc.open_levels : [];
    const markers = Array.isArray(pc.trade_markers) ? pc.trade_markers : [];

    legend.innerHTML =
      `<span><i class="dot" style="background:#0F172A;"></i>Price</span>` +
      overlays
        .map((ov) => `<span><i class="dot" style="background:${esc(ov.color || '#2563EB')};"></i>${esc(ov.label)}</span>`)
        .join('');

    const W = 860, H = 300, padL = 78, padR = 24, padT = 18, padB = 30;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const n = pc.close.length;

    const allVals = [...pc.close];
    overlays.forEach((ov) => (ov.values || []).forEach((v) => allVals.push(Number(v))));
    openLevels.forEach((lv) => {
      if (lv.entry) allVals.push(Number(lv.entry));
      if (lv.sl) allVals.push(Number(lv.sl));
      if (lv.tp) allVals.push(Number(lv.tp));
    });
    let minY = Math.min(...allVals);
    let maxY = Math.max(...allVals);
    const span = Math.max(1e-5, maxY - minY);
    minY -= span * 0.08;
    maxY += span * 0.08;

    const xOf = (i) => padL + (i / Math.max(1, n - 1)) * plotW;
    const yOf = (v) => padT + (1 - (v - minY) / (maxY - minY)) * plotH;

    let grid = '';
    for (let g = 0; g <= 4; g++) {
      const val = minY + ((maxY - minY) * g) / 4;
      const y = yOf(val).toFixed(1);
      grid += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#E2E8F0" stroke-width="1" />`;
      grid += `<text x="${padL - 8}" y="${Number(y) + 4}" text-anchor="end" fill="#64748B" font-size="11">${esc(fmtPx(val))}</text>`;
    }

    const buildPath = (arr) =>
      arr.map((v, i) => `${i === 0 ? 'M' : 'L'}${xOf(i).toFixed(1)},${yOf(Number(v)).toFixed(1)}`).join(' ');

    const pricePath = buildPath(pc.close);
    const overlayPaths = overlays
      .map((ov) => `<path d="${buildPath(ov.values || [])}" fill="none" stroke="${esc(ov.color || '#2563EB')}" stroke-width="1.8" stroke-linejoin="round" />`)
      .join('');

    // Open position horizontal Entry / SL / TP dashed lines
    const levelLines = openLevels
      .map((lv) => {
        let out = '';
        if (lv.entry) {
          const y = yOf(Number(lv.entry)).toFixed(1);
          out += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#4F46E5" stroke-dasharray="4 3" stroke-width="1.3" />`;
          out += `<text x="${W - padR - 4}" y="${Number(y) - 4}" text-anchor="end" fill="#4F46E5" font-size="10" font-weight="700">ENTRY ${esc(fmtPx(lv.entry))}</text>`;
        }
        if (lv.sl) {
          const y = yOf(Number(lv.sl)).toFixed(1);
          out += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#E11D48" stroke-dasharray="4 3" stroke-width="1.3" />`;
          out += `<text x="${W - padR - 4}" y="${Number(y) - 4}" text-anchor="end" fill="#E11D48" font-size="10" font-weight="700">SL ${esc(fmtPx(lv.sl))}</text>`;
        }
        if (lv.tp) {
          const y = yOf(Number(lv.tp)).toFixed(1);
          out += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#059669" stroke-dasharray="4 3" stroke-width="1.3" />`;
          out += `<text x="${W - padR - 4}" y="${Number(y) - 4}" text-anchor="end" fill="#059669" font-size="10" font-weight="700">TP ${esc(fmtPx(lv.tp))}</text>`;
        }
        return out;
      })
      .join('');

    // Executed BUY/SELL triangle markers
    const t0 = Number(pc.times[0]);
    const tLast = Number(pc.times[n - 1]);
    const tSpan = Math.max(1, tLast - t0);
    const markerSvg = markers
      .map((m) => {
        const frac = Math.min(1, Math.max(0, (Number(m.time_unix) - t0) / tSpan));
        const mx = padL + frac * plotW;
        const my = yOf(Number(m.price));
        const isBuy = m.direction === 'BUY';
        const col = isBuy ? '#059669' : '#E11D48';
        const pts = isBuy
          ? `${mx.toFixed(1)},${(my - 7).toFixed(1)} ${(mx - 6).toFixed(1)},${(my + 5).toFixed(1)} ${(mx + 6).toFixed(1)},${(my + 5).toFixed(1)}`
          : `${mx.toFixed(1)},${(my + 7).toFixed(1)} ${(mx - 6).toFixed(1)},${(my - 5).toFixed(1)} ${(mx + 6).toFixed(1)},${(my - 5).toFixed(1)}`;
        return `<polygon points="${pts}" fill="${col}" stroke="#FFFFFF" stroke-width="1.2" />`;
      })
      .join('');

    // Time axis labels (start, mid, end BDT)
    const midIdx = Math.floor((n - 1) / 2);
    const timeLabels = `
      <text x="${padL}" y="${H - 8}" fill="#64748B" font-size="10">${esc(shared().fmtBdtTime(pc.times[0]))}</text>
      <text x="${xOf(midIdx).toFixed(1)}" y="${H - 8}" text-anchor="middle" fill="#64748B" font-size="10">${esc(shared().fmtBdtTime(pc.times[midIdx]))}</text>
      <text x="${W - padR}" y="${H - 8}" text-anchor="end" fill="#64748B" font-size="10">Live (${esc(shared().fmtBdtTime(pc.times[n - 1]))})</text>
    `;

    // Live bid marker dot on right edge
    const lastX = xOf(n - 1).toFixed(1);
    const lastY = yOf(Number(pc.close[n - 1])).toFixed(1);

    svg.innerHTML = `
      ${grid}
      ${levelLines}
      ${overlayPaths}
      <path d="${pricePath}" fill="none" stroke="#0F172A" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
      <circle cx="${lastX}" cy="${lastY}" r="4" fill="#0F172A" stroke="#FFFFFF" stroke-width="1.5" />
      ${markerSvg}
      <line id="ac-price-xhair" x1="0" y1="${padT}" x2="0" y2="${H - padB}" stroke="#94A3B8" stroke-dasharray="3 3" stroke-width="1" visibility="hidden" />
      <rect id="ac-price-hit" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;" />
      ${timeLabels}
    `;

    const wrap = document.getElementById('ac-price-chart-wrap');
    const hit = document.getElementById('ac-price-hit');
    const xhair = document.getElementById('ac-price-xhair');
    hit.addEventListener('mousemove', (e) => {
      const rect = wrap.getBoundingClientRect();
      const relX = e.clientX - rect.left;
      const svgX = (relX / rect.width) * W;
      const idx = Math.max(0, Math.min(n - 1, Math.round(((svgX - padL) / plotW) * (n - 1))));
      const cx = xOf(idx);
      xhair.setAttribute('x1', cx.toFixed(1));
      xhair.setAttribute('x2', cx.toFixed(1));
      xhair.setAttribute('visibility', 'visible');

      const ovLines = overlays
        .map((ov) => {
          const val = (ov.values || [])[idx];
          return `<div><span style="color:${esc(ov.color)};font-weight:700;">${esc(ov.label)}:</span> ${esc(fmtPx(val))}</div>`;
        })
        .join('');
      tooltip.innerHTML = `
        <strong>${esc(shared().fmtBdtTime(pc.times[idx]))} BDT</strong>
        <div>Price: <strong>${esc(fmtPx(pc.close[idx]))}</strong></div>
        ${ovLines}
      `;
      tooltip.classList.remove('hidden');
      const tipX = Math.min(Math.max(8, relX + 14), Math.max(8, rect.width - 195));
      tooltip.style.left = `${tipX}px`;
      tooltip.style.top = `12px`;
    });
    hit.addEventListener('mouseleave', () => {
      xhair.setAttribute('visibility', 'hidden');
      tooltip.classList.add('hidden');
    });
  }

  function renderBroadRiskPanel(ro) {
    const esc = shared().esc;
    const fmtMoney = shared().fmtMoney;
    if (!ro) return;

    const activeBadge = document.getElementById('ac-risk-active-badge');
    const modeCls =
      ro.active_tier_type === 'profit' || ro.active_tier_type === 'target'
        ? 'pill-emerald'
        : ro.active_tier_type === 'dd'
        ? 'pill-amber'
        : ro.active_tier_type === 'floor'
        ? 'pill-rose'
        : 'pill-indigo';
    activeBadge.className = `pill ${modeCls}`;
    activeBadge.textContent = `${ro.active_step_name} · ${ro.active_mode}`;
    document.getElementById('ac-risk-cycle-pill').textContent = `Cycle #${ro.cycle_number} · Locked ${fmtMoney(ro.locked_profit_total)}`;

    document.getElementById('ac-risk-metrics-grid').innerHTML = `
      <div class="rounded-xl bg-slate-50/90 border border-slate-200/80 p-3.5">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Valuation Balance</div>
        <div class="text-lg sm:text-xl font-extrabold font-mono text-slate-900 mt-1 tabular-nums">${esc(fmtMoney(ro.current_balance))}</div>
        <div class="text-[11px] font-mono text-slate-500 mt-1">Cycle Bal: ${esc(fmtMoney(ro.cycle_balance))} · Float: ${ro.floating_pnl >= 0 ? '+' : '-'}${esc(fmtMoney(Math.abs(ro.floating_pnl)))}</div>
      </div>
      <div class="rounded-xl bg-slate-50/90 border border-slate-200/80 p-3.5">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Effective Balance (After Open Risk)</div>
        <div class="text-lg sm:text-xl font-extrabold font-mono text-slate-900 mt-1 tabular-nums">${esc(fmtMoney(ro.effective_balance))}</div>
        <div class="text-[11px] font-mono text-slate-500 mt-1">Committed Open Risk: <strong class="text-slate-800">${esc(fmtMoney(ro.open_risk_amount))}</strong></div>
      </div>
      <div class="rounded-xl bg-slate-50/90 border border-slate-200/80 p-3.5">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Next Risk &amp; Target Reward</div>
        <div class="text-lg sm:text-xl font-extrabold font-mono text-slate-900 mt-1 tabular-nums">${esc(fmtMoney(ro.next_trade_risk))} &rarr; <span class="text-emerald-600">+${esc(fmtMoney(ro.next_target_reward))}</span></div>
        <div class="text-[11px] font-mono text-slate-500 mt-1">R:R 1:${esc(ro.rr_ratio)} · Open ${esc(ro.open_trades_count)}/${esc(ro.max_open_trades)}</div>
      </div>
    `;

    // Floor-to-Target Progress Bar
    const floor = Number(ro.terminal_floor);
    const target = Number(ro.profit_target);
    const base = Number(ro.allocated_capital);
    const cur = Number(ro.cycle_balance);
    const pctPos = target > floor ? Math.min(100, Math.max(0, ((cur - floor) / (target - floor)) * 100)) : 50;

    document.getElementById('ac-ft-floor-lbl').textContent = `Terminal Floor: ${fmtMoney(floor)}`;
    document.getElementById('ac-ft-base-lbl').textContent = `Base Capital: ${fmtMoney(base)}${ro.pct_of_main_balance ? ` (${ro.pct_of_main_balance}% MT5)` : ''}`;
    document.getElementById('ac-ft-target-lbl').textContent = `Profit Target: ${fmtMoney(target)}`;
    document.getElementById('ac-ft-cushion-floor').textContent = `Cushion Above Floor: ${fmtMoney(ro.distance_to_floor)}`;
    document.getElementById('ac-ft-rem-target').textContent = `Remaining to Target: ${fmtMoney(ro.distance_to_target)}`;

    document.getElementById('ac-ft-dot').style.left = `${pctPos.toFixed(1)}%`;
    const fill = document.getElementById('ac-ft-fill');
    if (pctPos >= 50) {
      fill.style.left = '50%';
      fill.style.width = `${(pctPos - 50).toFixed(1)}%`;
      fill.style.background = 'rgba(5, 150, 105, 0.35)';
    } else {
      fill.style.left = `${pctPos.toFixed(1)}%`;
      fill.style.width = `${(50 - pctPos).toFixed(1)}%`;
      fill.style.background = 'rgba(217, 119, 6, 0.35)';
    }

    // Profit Scaling & Drawdown Defense Ladders with ACTIVE Row Highlight
    document.getElementById('ac-live-profit-ladder').innerHTML = (ro.profit_tiers || [])
      .map(
        (t) => `
        <tr class="${t.is_active ? 'ac-tier-active-profit' : ''}">
          <td><span class="rm-step-badge">${esc(t.step)}</span></td>
          <td>${esc(fmtMoney(t.min))} – ${esc(fmtMoney(t.max))}</td>
          <td>+${esc(fmtMoney(t.cushion))}</td>
          <td><strong>${esc(fmtMoney(t.risk))}</strong></td>
          <td class="rm-reward-cell">+${esc(fmtMoney(t.reward))}</td>
          <td>${t.is_active ? '<span class="pill pill-emerald">ACTIVE</span>' : '<span style="color:var(--text-muted);font-size:0.75rem;">Standby</span>'}</td>
        </tr>`
      )
      .join('');

    document.getElementById('ac-live-dd-ladder').innerHTML = (ro.dd_tiers || [])
      .map(
        (t) => `
        <tr class="${t.is_active ? 'ac-tier-active-dd' : ''}">
          <td><span class="rm-step-badge">${esc(t.step)}</span></td>
          <td>${esc(fmtMoney(t.min))} – ${esc(fmtMoney(t.max))}</td>
          <td>${esc(fmtMoney(t.cushion))}</td>
          <td><strong>${esc(fmtMoney(t.risk))}</strong></td>
          <td class="rm-reward-cell">+${esc(fmtMoney(t.reward))}</td>
          <td>${t.is_active ? '<span class="pill pill-amber">ACTIVE</span>' : '<span style="color:var(--text-muted);font-size:0.75rem;">Standby</span>'}</td>
        </tr>`
      )
      .join('');
  }

  // ---------- Step 15: Missed Trades & Causes Audit Renderer ----------
  function renderMissedTradesAudit(tel) {
    const esc = shared().esc;
    const summary = tel.missed_trades_summary || { total: 0, by_cause: {} };
    const total = Number(summary.total || 0);
    const byCause = summary.by_cause || {};
    const rows = Array.isArray(tel.missed_trades) ? tel.missed_trades : [];

    const countPill = document.getElementById('ac-missed-count-pill');
    if (countPill) {
      countPill.textContent = `${total} Missed`;
      countPill.className = `pill ${total > 0 ? 'pill-amber' : 'pill-neutral'}`;
    }

    const bdEl = document.getElementById('ac-missed-breakdown');
    if (bdEl) {
      const order = [
        'VPS_OFFLINE_OR_SLEEP',
        'RISK_RANGE_NOT_MATCHED',
        'DAILY_SAFEGUARD_PAUSED',
        'SPREAD_TOO_HIGH',
        'MAX_OPEN_TRADES_REACHED',
        'RISK_HALTED',
        'MT5_DISCONNECTED',
        'CLIENT_PAUSED',
      ];
      const extras = Object.keys(byCause).filter((k) => !order.includes(k));
      const keys = [...order.filter((k) => Number(byCause[k] || 0) > 0), ...extras.filter((k) => Number(byCause[k] || 0) > 0)];
      if (!keys.length) {
        bdEl.innerHTML = '';
      } else {
        bdEl.innerHTML = keys
          .map((k) => {
            const meta = missedCauseMeta(k);
            return `<span class="ac-missed-mini">${esc(meta.short)}: <strong>${esc(byCause[k])}</strong></span>`;
          })
          .join('');
      }
    }

    const tbody = document.getElementById('ac-missed-tbody');
    if (!tbody) return;
    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="5" class="empty-cell">No missed trades recorded — all valid signals processed cleanly</td></tr>';
      return;
    }
    tbody.innerHTML = rows
      .map((m) => {
        const cm = missedCauseMeta(m.cause_code);
        const sideCls = m.direction === 'BUY' ? 'pill-emerald' : 'pill-rose';
        const pxStr = m.signal_price != null ? String(m.signal_price) : '—';
        const slStr = m.sl_price != null ? String(m.sl_price) : '—';
        const tpStr = m.tp_price != null ? String(m.tp_price) : '—';
        return `
          <tr>
            <td>${esc(shared().fmtIsoToBdt(m.candle_time))}</td>
            <td><span class="pill ${sideCls}">${esc(m.direction)}</span></td>
            <td><strong>${esc(pxStr)}</strong><div style="font-size:0.72rem;color:var(--text-muted);">SL ${esc(slStr)} · TP ${esc(tpStr)}</div></td>
            <td><span class="pill ${cm.cls}" title="${esc(m.cause_code)}">${esc(cm.label)}</span></td>
            <td style="max-width:340px;white-space:normal;">${esc(m.reason_detail || m.cause_code)}</td>
          </tr>`;
      })
      .join('');
  }

  // ---------- Render Live Supervision Dashboard ----------
  function renderSupervision(client) {
    ac.activeClientData = client;
    refreshVpsOfflineBanner();
    const esc = shared().esc;
    const fmtMoney = shared().fmtMoney;
    const t = client.telemetry || {};
    const status = String(t.status || client.status || 'RUNNING').toUpperCase();
    const vpsOff = isVpsOffline();
    const sm = statusMeta(status, vpsOff);
    const mm = modeBadgeHtml(ac.accountMode);

    document.getElementById('ac-sup-title').textContent = `#${client.id} · ${client.name}`;
    const sp = document.getElementById('ac-sup-status-pill');
    sp.textContent = sm.text;
    sp.className = `pill ${sm.cls}`;
    const mp = document.getElementById('ac-sup-mode-pill');
    mp.textContent = mm.text;
    mp.className = `pill ${mm.cls}`;
    document.getElementById('ac-sup-magic-pill').textContent = `Magic #${client.magic_number}`;
    const runSuffix = vpsOff ? ' (Frozen — VPS Offline)' : '';
    const ctx = getActiveAssetPayload(client);
    const isMulti = ctx.isMulti;
    const syms = ctx.syms;
    const selAsset = ctx.selected; // 'ALL' or symbol
    const chartSym = ctx.chartSym;
    const ad = ctx.assetData;
    const symHeadline = isMulti ? `MULTI (${syms.length}): ${syms.join(', ')}` : client.symbol;
    document.getElementById('ac-sup-meta').textContent =
      `${symHeadline} (${client.timeframe}) · Sim Elapsed: ${shared().fmtLiveTimer(t.active_seconds || 0)}${runSuffix} · Replay: ${(t.replay && t.replay.sim_iso) ? t.replay.sim_iso.replace('T', ' ').slice(0, 16) + ' UTC' : shared().fmtIsoToBdt(t.updated_at || client.updated_at)}`;

    renderReplayBar(client);

    // Render Central Asset Switcher Bar for Multi-Asset Clients
    const swBar = document.getElementById('ac-asset-switcher-bar');
    const swPills = document.getElementById('ac-asset-switcher-pills');
    if (swBar && swPills) {
      swBar.classList.toggle('hidden', !isMulti);
      if (isMulti) {
        const centralStats = (t.central_summary && Array.isArray(t.central_summary.per_asset_stats))
          ? t.central_summary.per_asset_stats
          : [];
        const statBySym = new Map(centralStats.map((x) => [x.symbol, x]));
        const allActive = selAsset === 'ALL';
        const allPill = `<button type="button" data-ac-pick-asset-view="ALL" class="px-3 py-1.5 rounded-xl text-xs font-bold transition-colors ${allActive ? 'bg-indigo-600 text-white shadow-sm' : 'bg-slate-100 text-slate-700 hover:bg-slate-200'}">ALL (Central · ${syms.length})</button>`;
        const symPills = syms
          .map((sym) => {
            const st = statBySym.get(sym) || {};
            const isAct = selAsset === sym;
            const openCnt = Number(st.open_positions_count || 0);
            const netV = Number(st.net_pnl || 0);
            const dot = openCnt > 0 ? '<span class="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>' : '';
            const pnlBadge = st.trades || openCnt
              ? `<span class="text-[10px] font-mono ${isAct ? 'text-indigo-100' : (netV >= 0 ? 'text-emerald-600' : 'text-rose-600')}">${netV >= 0 ? '+' : '-'}${esc(fmtMoney(Math.abs(netV)))}</span>`
              : '';
            return `<button type="button" data-ac-pick-asset-view="${esc(sym)}" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-mono font-bold transition-colors ${isAct ? 'bg-indigo-600 text-white shadow-sm' : 'bg-slate-100 text-slate-700 hover:bg-slate-200'}">${dot}${esc(sym)}${pnlBadge}</button>`;
          })
          .join('');
        swPills.innerHTML = allPill + symPills;
      }
    }

    const openN = Number(t.open_trades_count || 0);
    const isHalted = status === 'TARGET_HALTED' || status === 'FLOOR_HALTED' || Boolean(t.risk_halted);
    document.getElementById('btn-ac-pause').classList.toggle('hidden', status !== 'RUNNING' && status !== 'DAILY_PAUSED');
    document.getElementById('btn-ac-resume').classList.toggle('hidden', (status !== 'PAUSED' && status !== 'STOPPED') || isHalted);
    document.getElementById('btn-ac-stop').classList.toggle('hidden', status === 'STOPPED');
    document.getElementById('btn-ac-force-close').classList.toggle('hidden', openN === 0);
    document.getElementById('btn-ac-rollover').classList.toggle('hidden', !isHalted);
    document.getElementById('btn-ac-delete').classList.toggle('hidden', !(status === 'STOPPED' && openN === 0));

    // Context-aware Strategy Gates, Price Chart & Live Tracking (switches per selected Asset!)
    const activeGatesTel = (isMulti && ad)
      ? { ...t, strategy_supervision: ad.strategy_supervision || t.strategy_supervision, readiness_gates: ad.readiness_gates || t.readiness_gates }
      : t;
    const activePriceChart = (isMulti && ad && ad.price_chart) ? ad.price_chart : (t.price_chart || null);

    // Position Sizing Live Alert Banner
    const ls = t.last_sizing || null;
    const pbLive = activeGatesTel.readiness_gates && activeGatesTel.readiness_gates.position_sizing_band;
    const alertBanner = document.getElementById('ac-sizer-alert-banner');
    if (pbLive && pbLive.alert_code === 'RISK_RANGE_NOT_MATCHED') {
      document.getElementById('ac-sizer-alert-detail').textContent = `${isMulti ? `[${chartSym}] ` : ''}${pbLive.message} (Live ATR SL check)`;
      alertBanner.classList.remove('hidden');
    } else if (ls && ls.alert_code === 'RISK_RANGE_NOT_MATCHED') {
      document.getElementById('ac-sizer-alert-detail').textContent = `${ls.message} (${shared().fmtIsoToBdt(ls.time)})`;
      alertBanner.classList.remove('hidden');
    } else {
      alertBanner.classList.add('hidden');
    }

    // Step 14.1 Rich Panels: Live Strategy Gates + Live MT5 Price SVG Chart + Live Tracking Candlestick + Broad 4-Step Risk Panel
    renderStrategyGates(activeGatesTel);
    const chartSubEl = document.getElementById('ac-price-chart-sub');
    if (chartSubEl) {
      chartSubEl.textContent = isMulti
        ? `Showing ${chartSym} (${client.timeframe})${selAsset === 'ALL' ? ' — switch any asset pill above to view its chart' : ' — isolated asset view'}`
        : 'Real MetaTrader 5 closed bars + live tick + Entry / SL / TP overlays (hover for crosshair)';
    }
    renderLivePriceChartSvg(activePriceChart, chartSym, client.timeframe);
    renderLiveTrackingPanel(client);
    renderBroadRiskPanel(t.risk_overview || null);

    // 6 Live KPI Cards
    const eq = Number(t.valuation_equity ?? client.allocated_capital);
    const net = Number(t.net_pnl ?? 0);
    const real = Number(t.realized_pnl ?? 0);
    const flt = Number(t.floating_pnl ?? 0);
    const band = Array.isArray(t.next_risk_band) ? t.next_risk_band : [0, 0];
    const dd = t.daily_safeguard || {};
    const stats = t.stats || { total_trades: 0, wins: 0, losses: 0, win_rate_pct: 0 };

    // Overview KPI Cards (Tab 1: Overview)
    const msSummary = t.missed_trades_summary || { total: 0, by_cause: {} };
    const missedTotal = Number(msSummary.total || 0);
    const bc = msSummary.by_cause || {};
    const missedParts = [
      `VPS Offline: ${Number(bc.VPS_OFFLINE_OR_SLEEP || 0)}`,
      `Risk Band: ${Number(bc.RISK_RANGE_NOT_MATCHED || 0)}`,
      `Safeguard: ${Number(bc.DAILY_SAFEGUARD_PAUSED || 0)}`,
      `Spread: ${Number(bc.SPREAD_TOO_HIGH || 0)}`,
    ];
    if (Number(bc.MAX_OPEN_TRADES_REACHED || 0) > 0) missedParts.push(`Open Cap: ${bc.MAX_OPEN_TRADES_REACHED}`);
    if (Number(bc.CLIENT_PAUSED || 0) > 0) missedParts.push(`Paused: ${bc.CLIENT_PAUSED}`);
    if (Number(bc.MT5_DISCONNECTED || 0) > 0) missedParts.push(`MT5 Off: ${bc.MT5_DISCONNECTED}`);
    if (Number(bc.RISK_HALTED || 0) > 0) missedParts.push(`Halted: ${bc.RISK_HALTED}`);

    document.getElementById('ac-sup-kpis').innerHTML = `
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Valuation Balance &amp; Net PnL</div>
        <div class="text-xl sm:text-2xl font-extrabold font-mono mt-1.5 tabular-nums ${net >= 0 ? 'text-emerald-600' : 'text-rose-600'}">${esc(fmtMoney(eq))}</div>
        <div class="text-xs font-mono text-slate-500 mt-1.5 leading-relaxed">Net <strong class="${net >= 0 ? 'text-emerald-600' : 'text-rose-600'}">${net >= 0 ? '+' : '-'}${esc(fmtMoney(Math.abs(net)))}</strong> · Real: ${real >= 0 ? '+' : '-'}${esc(fmtMoney(Math.abs(real)))} · Float: ${flt >= 0 ? '+' : '-'}${esc(fmtMoney(Math.abs(flt)))}</div>
      </div>
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Current 4-Step Risk Stage</div>
        <div class="text-lg sm:text-xl font-extrabold text-slate-900 mt-1.5 leading-tight">${esc(t.current_tier || 'Initializing')}</div>
        <div class="text-xs font-mono text-slate-500 mt-1.5">Cycle #${esc(t.cycle_number || 1)} · Locked: <strong class="text-slate-800">${esc(fmtMoney(t.locked_profit_total || 0))}</strong>${t.halt_reason ? ` · ${esc(t.halt_reason)}` : ''}</div>
      </div>
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Next Trade Risk &amp; Sizer Band</div>
        <div class="text-xl sm:text-2xl font-extrabold font-mono text-slate-900 mt-1.5 tabular-nums">${esc(fmtMoney(t.next_trade_risk || 0))}</div>
        <div class="text-xs font-mono text-slate-500 mt-1.5">Band: <strong class="text-slate-800">${esc(fmtMoney(band[0]))} – ${esc(fmtMoney(band[1]))}</strong> (&plusmn;${esc(fmtMoney(t.risk_tolerance ?? 2))})</div>
      </div>
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Allocated % of Main Balance</div>
        <div class="text-xl sm:text-2xl font-extrabold font-mono text-slate-900 mt-1.5 tabular-nums">${esc(fmtMoney(t.allocated_capital ?? client.allocated_capital))}</div>
        <div class="text-xs font-mono text-slate-500 mt-1.5">${t.allocated_pct_of_main ? `${esc(t.allocated_pct_of_main)}% of Live MT5 (${esc(fmtMoney(t.live_balance_usd))})` : 'Isolated Capital'}</div>
      </div>
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Daily Safeguard Live</div>
        <div class="text-xl sm:text-2xl font-extrabold font-mono text-slate-900 mt-1.5 tabular-nums">${esc(dd.trades_today ?? 0)}/${esc(dd.max_trades_daily ?? 6)}T · ${esc(dd.losses_today ?? 0)}/${esc(dd.max_daily_losses ?? 4)}L</div>
        <div class="text-xs font-mono text-slate-500 mt-1.5">WR ${esc(dd.win_rate_pct ?? 0)}% · Reset ${esc(shared().fmtBdtHour(dd.reset_hour_bdt ?? 3))} · <strong class="text-slate-700">${esc(dd.reason || 'SAFE')}</strong></div>
      </div>
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Closed Performance</div>
        <div class="text-xl sm:text-2xl font-extrabold font-mono text-slate-900 mt-1.5 tabular-nums">${esc(stats.win_rate_pct)}% WR</div>
        <div class="text-xs font-mono text-slate-500 mt-1.5">${esc(stats.total_trades)} Closed (${esc(stats.wins)}W / ${esc(stats.losses)}L) · Open Risk: <strong class="text-slate-800">${esc(fmtMoney(t.open_risk_amount || 0))}</strong></div>
      </div>
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:col-span-2 xl:col-span-3">
        <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div>
            <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Missed Trades (Audit Summary)</div>
            <div class="text-lg sm:text-xl font-extrabold font-mono mt-1 tabular-nums ${missedTotal > 0 ? 'text-amber-600' : 'text-slate-900'}">${esc(missedTotal)} Missed</div>
          </div>
          <div class="text-xs font-mono text-slate-500">${esc(missedParts.join(' · '))}</div>
        </div>
      </div>
    `;

    // Multi-Asset Per-Asset Performance Breakdown Table (shown in ALL Central view)
    const perAssetCard = document.getElementById('ac-multi-per-asset-card');
    const perAssetTbody = document.getElementById('ac-multi-per-asset-tbody');
    const poolBadge = document.getElementById('ac-multi-pool-badge');
    if (perAssetCard && perAssetTbody) {
      const showPerAsset = isMulti && selAsset === 'ALL';
      perAssetCard.classList.toggle('hidden', !showPerAsset);
      if (showPerAsset) {
        const cs = t.central_summary || {};
        if (poolBadge) {
          poolBadge.textContent = `Effective Bal: ${fmtMoney(cs.effective_balance ?? Math.max(0, Number(t.cycle_balance ?? eq) - Number(t.open_risk_amount ?? 0)))} · PF ${cs.profit_factor ?? 0}`;
        }
        const rows = Array.isArray(cs.per_asset_stats)
          ? cs.per_asset_stats
          : syms.map((s) => ({ symbol: s, trades: 0, wins: 0, losses: 0, win_rate: 0, realized_pnl: 0, floating_pnl: 0, profit_factor: 0, open_positions_count: 0 }));
        perAssetTbody.innerHTML = rows
          .map((r) => {
            const rp = Number(r.realized_pnl || 0);
            const fp = Number(r.floating_pnl || 0);
            return `
              <tr>
                <td><strong class="font-mono text-indigo-700">${esc(r.symbol)}</strong></td>
                <td class="font-mono">${esc(r.trades || 0)}</td>
                <td class="font-mono">${esc(r.wins || 0)}W / ${esc(r.losses || 0)}L</td>
                <td class="font-mono">${esc(r.win_rate ?? 0)}%</td>
                <td class="font-mono font-bold ${rp >= 0 ? 'bt-pos' : 'bt-neg'}">${rp >= 0 ? '+' : '-'}${esc(fmtMoney(Math.abs(rp)))}</td>
                <td class="font-mono font-bold ${fp >= 0 ? 'bt-pos' : 'bt-neg'}">${fp >= 0 ? '+' : '-'}${esc(fmtMoney(Math.abs(fp)))}</td>
                <td class="font-mono">${esc(r.profit_factor ?? 0)}</td>
                <td class="font-mono">${Number(r.open_positions_count || 0) > 0 ? `<span class="pill pill-indigo">${esc(r.open_positions_count)} Open</span>` : '0'}</td>
                <td><button type="button" data-ac-pick-asset-view="${esc(r.symbol)}" class="px-2.5 py-1 rounded-lg bg-indigo-50 border border-indigo-200 hover:bg-indigo-100 text-[11px] font-bold text-indigo-700">Inspect &rarr;</button></td>
              </tr>`;
          })
          .join('');
      }
    }

    // Step 15: Missed Trades & Causes Scrollable Audit Table
    renderMissedTradesAudit(t);

    // Live Open Positions Table (filtered when viewing an individual asset in Multi-Asset mode)
    const allOpenPos = Array.isArray(t.open_positions) ? t.open_positions : [];
    const openPos = (isMulti && selAsset !== 'ALL' && ad && Array.isArray(ad.open_positions))
      ? ad.open_positions
      : allOpenPos;
    const fltView = (isMulti && selAsset !== 'ALL' && ad && ad.stats) ? Number(ad.stats.floating_pnl || 0) : flt;
    const riskView = (isMulti && selAsset !== 'ALL' && ad && ad.stats) ? Number(ad.stats.open_risk_usd || 0) : Number(t.open_risk_amount || 0);
    document.getElementById('ac-open-sub').textContent =
      `${isMulti ? `[${selAsset}] ` : ''}${openPos.length} open position(s) · Committed Open Risk: ${fmtMoney(riskView)} · Floating PnL: ${fltView >= 0 ? '+' : '-'}${fmtMoney(Math.abs(fltView))}`;
    const openTbody = document.getElementById('ac-open-tbody');
    window.__acSnapCtx = window.__acSnapCtx || {};
    window.__acSnapCtx.client = client;
    window.__acSnapCtx.openPos = openPos;
    if (!openPos.length) {
      openTbody.innerHTML = `<tr><td colspan="10" class="empty-cell">No open positions on MT5${isMulti && selAsset !== 'ALL' ? ` for ${esc(selAsset)}` : ' for this Magic Number'}</td></tr>`;
    } else {
      openTbody.innerHTML = openPos
        .map((p, idx) => {
          const fp = Number(p.floating_pnl || 0);
          return `
            <tr>
              <td><strong>#${esc(p.ticket)}</strong>${isMulti && p.symbol ? `<div class="text-[10px] font-mono font-bold text-indigo-600">${esc(p.symbol)}</div>` : ''}</td>
              <td><span class="pill ${p.direction === 'BUY' ? 'pill-emerald' : 'pill-rose'}">${esc(p.direction)}</span></td>
              <td>${esc(p.lot)}</td>
              <td>${esc(p.entry_price)}</td>
              <td><strong>${esc(p.current_price)}</strong></td>
              <td>${esc(p.sl)}</td>
              <td>${esc(p.tp)}</td>
              <td><strong>${esc(fmtMoney(p.open_risk_usd))}</strong></td>
              <td class="${fp >= 0 ? 'bt-pos' : 'bt-neg'}"><strong>${fp >= 0 ? '+' : '-'}${esc(fmtMoney(Math.abs(fp)))}</strong></td>
              <td><button type="button" data-ac-snap-open="${idx}" class="px-2 py-0.5 rounded border border-violet-200 bg-violet-50 hover:bg-violet-100 text-[10px] font-bold text-violet-700">Snap</button></td>
            </tr>`;
        })
        .join('');
    }
    if (openTbody && !openTbody.dataset.snapBound) {
      openTbody.dataset.snapBound = '1';
      openTbody.addEventListener('click', (e) => {
        const b = e.target.closest('[data-ac-snap-open]');
        if (!b || !window.LiveTrackingChart || !window.LiveTrackingChart.openTradeSnapshotModal) return;
        const ctx = window.__acSnapCtx || {};
        const p = (ctx.openPos || [])[Number(b.dataset.acSnapOpen)];
        const c = ctx.client || {};
        if (!p) return;
        window.LiveTrackingChart.openTradeSnapshotModal({
          source: 'algo',
          client_name: c.name || '',
          ticket: p.ticket,
          symbol: p.symbol || c.symbol,
          side: p.direction,
          lot: p.lot,
          entry_price: p.entry_price,
          sl_price: p.sl,
          tp_price: p.tp,
          pnl: p.floating_pnl,
          open_time_unix: p.open_time_unix || null,
          status: 'OPEN',
          timeframe: c.timeframe || 'M5',
        });
      });
    }

    // Live Strategy & Market Brain (context-aware per asset)
    const mk = (isMulti && ad && ad.market) ? ad.market : (t.market || {});
    const dec = (isMulti && ad && ad.last_decision && Object.keys(ad.last_decision).length) ? ad.last_decision : (t.last_decision || {});
    const trendPill = document.getElementById('ac-brain-trend-pill');
    trendPill.textContent = mk.trend ? `${isMulti ? `${chartSym} · ` : ''}Trend: ${mk.trend}` : 'Waiting for bar...';
    trendPill.className = `pill ${mk.trend === 'BULLISH' ? 'pill-emerald' : mk.trend === 'BEARISH' ? 'pill-rose' : 'pill-neutral'}`;
    document.getElementById('ac-brain-grid').innerHTML = `
      <div class="rounded-xl bg-slate-50/90 border border-slate-200/80 p-3">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Last Closed Candle</div>
        <div class="text-xs sm:text-[13px] font-bold font-mono text-slate-900 mt-1">${esc(mk.candle_time ? shared().fmtIsoToBdt(mk.candle_time) : '—')}</div>
      </div>
      <div class="rounded-xl bg-slate-50/90 border border-slate-200/80 p-3">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">EMA Fast / Slow &amp; ATR</div>
        <div class="text-xs sm:text-[13px] font-bold font-mono text-slate-900 mt-1">${esc(mk.ema_fast ?? '—')} / ${esc(mk.ema_slow ?? '—')} · ATR ${esc(mk.atr ?? '—')}</div>
      </div>
      <div class="rounded-xl bg-slate-50/90 border border-slate-200/80 p-3">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Live Bid / Ask &amp; Spread</div>
        <div class="text-xs sm:text-[13px] font-bold font-mono text-slate-900 mt-1">${esc(mk.bid ?? '—')} / ${esc(mk.ask ?? '—')} (${esc(mk.spread ?? '—')} · ${esc(mk.spread_pct_of_sl ?? 0)}% SL)</div>
      </div>
      <div class="rounded-xl bg-slate-50/90 border border-slate-200/80 p-3">
        <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Last Engine Decision</div>
        <div class="text-xs sm:text-[13px] font-bold font-mono text-slate-900 mt-1">${esc(dec.action || 'WAITING')} · ${esc(dec.reason || '—')}</div>
      </div>
    `;

    // Equity Curve (combined in ALL mode, per-asset contribution in Asset mode)
    const eqPoints = (isMulti && selAsset !== 'ALL' && ad && Array.isArray(ad.equity_curve))
      ? ad.equity_curve
      : (t.equity_curve || []);
    renderLiveEquitySvg(eqPoints, t.allocated_capital ?? client.allocated_capital);

    // Reconciled Trade History (combined in ALL mode, filtered per-asset in Asset mode)
    const trades = (isMulti && selAsset !== 'ALL' && ad && Array.isArray(ad.trade_history))
      ? ad.trade_history
      : (Array.isArray(t.trades) ? t.trades : []);
    const trTbody = document.getElementById('ac-trades-tbody');
    window.__acSnapCtx = window.__acSnapCtx || {};
    window.__acSnapCtx.trades = trades;
    if (!trades.length) {
      trTbody.innerHTML = `<tr><td colspan="9" class="empty-cell">No closed trades reconciled yet${isMulti && selAsset !== 'ALL' ? ` for ${esc(selAsset)}` : ''}</td></tr>`;
    } else {
      trTbody.innerHTML = trades
        .map((tr, idx) => {
          const p = Number(tr.pnl || 0);
          return `
            <tr>
              <td>#${esc(tr.deal_ticket)}${isMulti && tr.symbol ? `<div class="text-[10px] font-mono font-bold text-indigo-600">${esc(tr.symbol)}</div>` : ''}</td>
              <td>${esc(shared().fmtIsoToBdt(tr.closed_at))}</td>
              <td><span class="pill ${tr.direction === 'BUY' ? 'pill-emerald' : 'pill-rose'}">${esc(tr.direction)}</span></td>
              <td>${esc(tr.lot)}</td>
              <td>${esc(tr.entry_price)} &rarr; ${esc(tr.exit_price)}</td>
              <td>${esc(tr.risk_tier || '—')}</td>
              <td class="${p >= 0 ? 'bt-pos' : 'bt-neg'}"><strong>${p >= 0 ? '+' : '-'}${esc(fmtMoney(Math.abs(p)))}</strong></td>
              <td><strong>${esc(fmtMoney(tr.balance_after))}</strong></td>
              <td>
                <div class="inline-flex items-center gap-1">
                  <button type="button" data-ac-replay-trade="${idx}" class="px-2 py-0.5 rounded border border-emerald-200 bg-emerald-50 hover:bg-emerald-100 text-[10px] font-bold text-emerald-700" title="Jump Live Tracking chart to 5 bars before this trade opened">👁 Replay</button>
                  <button type="button" data-ac-snap-hist="${idx}" class="px-2 py-0.5 rounded border border-violet-200 bg-violet-50 hover:bg-violet-100 text-[10px] font-bold text-violet-700">Snap</button>
                </div>
              </td>
            </tr>`;
        })
        .join('');
    }
    if (trTbody && !trTbody.dataset.snapBound) {
      trTbody.dataset.snapBound = '1';
      trTbody.addEventListener('click', async (e) => {
        const rb = e.target.closest('[data-ac-replay-trade]');
        if (rb) {
          const ctx = window.__acSnapCtx || {};
          const tr = (ctx.trades || [])[Number(rb.dataset.acReplayTrade)];
          if (!tr) return;
          rb.disabled = true;
          rb.textContent = '...';
          try {
            await sendReplayAction('REPLAY_SEEK_TIME', { iso: tr.opened_at || tr.closed_at, lead_bars: 5 });
            const trackTab = document.querySelector('[data-ac-sup-tab="tracking"]');
            if (trackTab) trackTab.click();
          } finally {
            rb.disabled = false;
            rb.textContent = '👁 Replay';
          }
          return;
        }
        const b = e.target.closest('[data-ac-snap-hist]');
        if (!b || !window.LiveTrackingChart || !window.LiveTrackingChart.openTradeSnapshotModal) return;
        const ctx = window.__acSnapCtx || {};
        const tr = (ctx.trades || [])[Number(b.dataset.acSnapHist)];
        const c = ctx.client || {};
        if (!tr) return;
        window.LiveTrackingChart.openTradeSnapshotModal({
          source: 'algo',
          client_name: c.name || '',
          ticket: tr.deal_ticket || tr.position_id || 0,
          symbol: tr.symbol || c.symbol,
          side: tr.direction,
          lot: tr.lot,
          entry_price: tr.entry_price,
          sl_price: tr.sl,
          tp_price: tr.tp,
          close_price: tr.exit_price,
          pnl: tr.pnl,
          open_time_unix: tr.open_time_unix || tr.opened_at || null,
          close_time_unix: tr.closed_at_unix || tr.closed_at || null,
          status: 'CLOSED',
          timeframe: c.timeframe || 'M5',
        });
      });
    }

    // Live Decision & Alert Log
    const events = Array.isArray(t.events) ? t.events : [];
    const evEl = document.getElementById('ac-events-list');
    if (!events.length) {
      evEl.innerHTML = '<div class="rounded-xl bg-slate-50 border border-slate-200/80 p-6 text-center text-xs text-slate-500">No engine events or alerts logged yet.</div>';
    } else {
      evEl.innerHTML = events
        .map((ev) => {
          const cls = ev.severity === 'error' ? 'pill-rose' : ev.severity === 'warn' ? 'pill-amber' : ev.severity === 'success' ? 'pill-emerald' : 'pill-neutral';
          return `
            <div class="rounded-xl bg-slate-50/80 border border-slate-200/80 px-3.5 py-2.5 flex flex-col sm:flex-row sm:items-center gap-2 text-xs">
              <div class="flex items-center gap-2 shrink-0">
                <span class="pill ${cls}">${esc(ev.event_type)}</span>
                <span class="font-mono text-[11px] text-slate-500">${esc(shared().fmtIsoToBdt(ev.created_at))}</span>
              </div>
              <span class="text-slate-800 leading-relaxed">${esc(ev.message)}</span>
            </div>`;
        })
        .join('');
    }

    // Sync Live Sub-Tab Count Badges
    updateSupTabBadge('ac-tab-badge-positions', openPos.length);
    updateSupTabBadge('ac-tab-badge-history', trades.length);
    updateSupTabBadge('ac-tab-badge-alerts', events.length);
    updateSupTabBadge('ac-tab-badge-missed', missedTotal);
  }

  // ---------- Excel Export for Live Algo Client ----------
  function exportClientExcel(client) {
    const t = client.telemetry || {};
    const xmlEsc = (v) => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    const sheet = (name, hdrs, rows) => {
      const cell = (val, h) =>
        `<Cell${h ? ' ss:StyleID="h"' : ''}><Data ss:Type="${!h && typeof val === 'number' && Number.isFinite(val) ? 'Number' : 'String'}">${xmlEsc(val)}</Data></Cell>`;
      return `<Worksheet ss:Name="${xmlEsc(name)}"><Table><Row>${hdrs.map((x) => cell(x, true)).join('')}</Row>${rows.map((r) => `<Row>${r.map((c) => cell(c, false)).join('')}</Row>`).join('')}</Table></Worksheet>`;
    };
    const trades = (t.trades || []).map((tr) => [
      Number(tr.deal_ticket), shared().fmtIsoToBdt(tr.closed_at), tr.direction, Number(tr.lot), Number(tr.entry_price), Number(tr.exit_price), tr.risk_tier || '', Number(tr.pnl), Number(tr.balance_after),
    ]);
    const missed = (t.missed_trades || []).map((m) => [
      shared().fmtIsoToBdt(m.candle_time),
      m.direction || '',
      m.signal_price != null ? Number(m.signal_price) : '',
      m.sl_price != null ? Number(m.sl_price) : '',
      m.tp_price != null ? Number(m.tp_price) : '',
      m.cause_code || '',
      m.reason_detail || '',
      shared().fmtIsoToBdt(m.created_at),
    ]);
    const events = (t.events || []).map((ev) => [shared().fmtIsoToBdt(ev.created_at), ev.event_type, ev.severity, ev.message]);
    const missedTotal = Number((t.missed_trades_summary && t.missed_trades_summary.total) || missed.length || 0);
    const xml = `<?xml version="1.0"?><?mso-application progid="Excel.Sheet"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><Styles><Style ss:ID="h"><Font ss:Bold="1"/></Style></Styles>${sheet('Summary', ['Metric', 'Value'], [['Client', `#${client.id} ${client.name}`], ['Symbol / TF', `${client.symbol} ${client.timeframe}`], ['Magic Number', client.magic_number], ['Status', t.status || client.status], ['Allocated Capital', Number(client.allocated_capital)], ['Valuation Equity', Number(t.valuation_equity ?? client.allocated_capital)], ['Net PnL', Number(t.net_pnl ?? 0)], ['Current Risk Stage', t.current_tier || ''], ['Total Missed Trades', missedTotal]])}${sheet('Live Trades', ['Deal #', 'Closed (BDT)', 'Direction', 'Lot', 'Entry', 'Exit', 'Stage', 'PnL ($)', 'Balance After ($)'], trades)}${sheet('Missed Trades', ['Candle Time (BDT)', 'Direction', 'Signal Price', 'SL Price', 'TP Price', 'Cause Code', 'Reason Detail', 'Logged At (BDT)'], missed)}${sheet('Events', ['Time (BDT)', 'Type', 'Severity', 'Message'], events)}</Workbook>`;
    const blob = new Blob([xml], { type: 'application/vnd.ms-excel;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `AlgoClient_${client.id}_${client.symbol}.xls`.replace(/[^a-zA-Z0-9._-]/g, '_');
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    shared().showToast(`Exported Live Algo #${client.id} Excel report`);
  }

  function renderReplayBar(client) {
    const t = (client && client.telemetry) || {};
    const rep = t.replay || client.replay;
    const barEl = document.getElementById('ac-replay-bar');
    if (!barEl || !rep) return;

    const repStatus = String(rep.status || '').toUpperCase();
    const isPlaying = repStatus === 'PLAYING';
    const isFastRunning = repStatus === 'FAST_RUNNING';
    const playBtn = document.getElementById('btn-ac-replay-play');
    if (playBtn) {
      playBtn.textContent = isPlaying ? '⏸ Pause' : '▶ Play';
      playBtn.className = isPlaying
        ? 'px-3 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-500 text-slate-950 text-xs font-extrabold transition-colors'
        : 'px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-600 text-slate-950 text-xs font-extrabold transition-colors';
    }
    const runAllBtn = document.getElementById('btn-ac-replay-run-all');
    if (runAllBtn) {
      runAllBtn.disabled = isFastRunning;
      runAllBtn.textContent = isFastRunning ? `⏳ Running ${Number(rep.pct || 0).toFixed(1)}%...` : '🚀 Full Backtest';
    }
    const spdEl = document.getElementById('ac-replay-speed');
    if (spdEl && rep.speed) {
      const targetV = String(Math.round(Number(rep.speed)));
      if (Array.from(spdEl.options).some((o) => o.value === targetV)) spdEl.value = targetV;
    }
    const clockEl = document.getElementById('ac-replay-clock');
    if (clockEl) {
      clockEl.textContent = rep.sim_iso ? `${rep.sim_iso.replace('T', ' ').slice(0, 16)} UTC (${rep.step_tf || 'M1'})` : '—';
    }
    const progEl = document.getElementById('ac-replay-progress');
    if (progEl) {
      progEl.textContent = `Bar ${rep.bar_idx || 0} / ${rep.total_bars || 0} (${Number(rep.pct || 0).toFixed(1)}%)`;
    }
    const rangeEl = document.getElementById('ac-replay-range-lbl');
    if (rangeEl) rangeEl.textContent = `${rep.date_from || ''} → ${rep.date_to || ''}`;
    const stEl = document.getElementById('ac-replay-status-lbl');
    if (stEl) {
      stEl.textContent = repStatus || 'PAUSED';
      stEl.className = (isPlaying || isFastRunning)
        ? 'text-[10px] font-mono font-bold uppercase tracking-wider text-emerald-400 shrink-0'
        : 'text-[10px] font-mono font-bold uppercase tracking-wider text-amber-300 shrink-0';
    }
    const scrub = document.getElementById('ac-replay-scrubber');
    if (scrub && document.activeElement !== scrub) {
      scrub.max = String(Math.max(1, Number(rep.total_bars || 1) - 1));
      scrub.value = String(Math.max(0, Number(rep.bar_idx || 0)));
    }
    const emPill = document.getElementById('ac-replay-em-pill');
    const em = (t.live_tracking && t.live_tracking.entry_mod) || (t.strategy_supervision && t.strategy_supervision.entry_mod);
    if (emPill) {
      if (em && em.status && em.status !== 'IDLE') {
        const st = String(em.status).toUpperCase();
        if (st === 'WAIT_FIBO') {
          emPill.textContent = `EntryMod: WAIT 50% FIBO @ ${em.fibo_50} (${em.sl_source || 'FVG'} SL=${em.sl_price})`;
          emPill.className = 'px-2 py-0.5 rounded bg-violet-600 border border-violet-400 text-white font-bold';
        } else if (st === 'TOUCHED') {
          emPill.textContent = `EntryMod: POI TOUCHED · WAIT ${em.mss_tf || 'M1'} ${em.direction} MSS` + (em.watch_mss_level ? ` @ ${em.watch_mss_level}` : '');
          emPill.className = 'px-2 py-0.5 rounded bg-amber-500 border border-amber-300 text-slate-950 font-bold';
        } else {
          emPill.textContent = `EntryMod: ${st}`;
          emPill.className = 'px-2 py-0.5 rounded bg-emerald-600 border border-emerald-400 text-white font-bold';
        }
      } else {
        emPill.textContent = 'EntryMod: IDLE';
        emPill.className = 'px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 font-bold';
      }
    }
  }

  async function sendReplayAction(actionName, extra = {}) {
    if (!ac.activeClientId) return;
    try {
      const res = await shared().api(`/algo-clients/${ac.activeClientId}/action`, {
        method: 'POST',
        body: { action: actionName, ...extra },
      });
      if (res.success && res.data && res.data.client) {
        renderSupervision(res.data.client);
      }
    } catch (err) {
      shared().showToast(err.message || `Replay ${actionName} failed`, true);
    }
  }

  // ---------- API Loaders ----------
  async function loadClients() {
    try {
      await ensureVpsHealthLoaded();
      refreshVpsOfflineBanner();
      const res = await shared().api('/algo-clients');
      if (res.success && res.data) {
        ac.clients = res.data.clients || [];
        ac.activeSymbols = res.data.active_symbols || [];
        ac.algoBudget = res.data.algo_budget ?? null;
        ac.algoBudgetUsed = Number(res.data.algo_budget_used ?? 0);
        ac.algoBudgetRemaining = res.data.algo_budget_remaining ?? null;
        ac.totalAllocatedValuation = Number(res.data.total_allocated_valuation ?? res.data.total_allocated ?? 0);
        ac.totalStartingAllocated = Number(res.data.total_starting_allocated ?? ac.totalAllocatedValuation);
        ac.totalAllocated = ac.totalAllocatedValuation;
        ac.liveBalanceUsd = res.data.live_balance_usd;
        ac.unallocatedUsd = res.data.remaining_unallocated ?? res.data.unallocated_balance_usd ?? null;
        ac.accountMode = res.data.mt5_account_mode || 'UNKNOWN';
        updateHeaderAllocationBar();
        renderClientsList();
      }
    } catch (err) {
      shared().showToast(err.message || 'Failed loading Algo Clients', true);
    }
  }

  async function openSupervision(clientId) {
    const isSwitchingClient = ac.activeClientId !== clientId || ac.view !== 'detail';
    ac.activeClientId = clientId;
    if (isSwitchingClient) {
      ac.activeAssetView = 'ALL';
      setSupTab('tracking');
    }
    setView('detail');
    stopPolling();
    await ensureVpsHealthLoaded();
    refreshVpsOfflineBanner();

    const fetchOne = async () => {
      try {
        refreshVpsOfflineBanner();
        const res = await shared().api(`/algo-clients/${clientId}`);
        if (res.success && res.data && res.data.client) {
          ac.liveBalanceUsd = res.data.live_balance_usd;
          if (res.data.algo_budget !== undefined) ac.algoBudget = res.data.algo_budget;
          if (res.data.algo_budget_used !== undefined) ac.algoBudgetUsed = Number(res.data.algo_budget_used);
          if (res.data.algo_budget_remaining !== undefined) ac.algoBudgetRemaining = res.data.algo_budget_remaining;
          if (res.data.total_allocated_valuation !== undefined) {
            ac.totalAllocatedValuation = Number(res.data.total_allocated_valuation);
            ac.totalAllocated = ac.totalAllocatedValuation;
          }
          if (res.data.total_starting_allocated !== undefined) {
            ac.totalStartingAllocated = Number(res.data.total_starting_allocated);
          }
          if (res.data.remaining_unallocated !== undefined) {
            ac.unallocatedUsd = res.data.remaining_unallocated;
          }
          ac.accountMode = res.data.mt5_account_mode || ac.accountMode;
          updateHeaderAllocationBar();
          renderSupervision(res.data.client);
        }
      } catch (err) {
        stopPolling();
        shared().showToast(err.message || 'Failed loading client supervision', true);
      }
    };

    await fetchOne();
    ac.pollTimer = setInterval(() => {
      const rep = ac.activeClientData && ((ac.activeClientData.telemetry && ac.activeClientData.telemetry.replay) || ac.activeClientData.replay);
      const st = rep ? String(rep.status || '').toUpperCase() : '';
      if (st === 'PLAYING' || st === 'FAST_RUNNING') {
        fetchOne();
      }
    }, 650);
    ac.candleTimer = setInterval(updateNextCandleCountdown, 1000);
  }

  async function sendAction(clientId, actionName, extra = {}) {
    try {
      const res = await shared().api(`/algo-clients/${clientId}/action`, {
        method: 'POST',
        body: { action: actionName, ...extra },
      });
      if (isVpsOffline()) {
        shared().showToast('Command queued — will execute immediately when VPS reconnects.');
      } else {
        shared().showToast(res.message || `Action ${actionName} queued`);
      }
      if (ac.view === 'detail' && ac.activeClientId === clientId) {
        setTimeout(() => openSupervision(clientId), 1200);
      }
      await loadClients();
    } catch (err) {
      shared().showToast(err.message || `Failed ${actionName}`, true);
    }
  }

  async function openNewClientWizard() {
    await loadClients();
    await loadBlueprintsAndSymbols();
    document.getElementById('ac-name').value = '';
    ac.multiSymbols = [];
    setWizardAssetMode('single');
    setStep(1);
    setView('wizard');
  }

  async function deleteAndStartNew(clientId) {
    if (!confirm(`Delete Algo Client #${clientId} and start from new?`)) return;
    const btn = document.getElementById('btn-ac-delete-restart');
    if (btn) { btn.disabled = true; btn.textContent = 'Deleting...'; }
    try {
      stopPolling();
      await shared().api(`/algo-clients/${clientId}`, { method: 'DELETE' });
      if (ac.activeClientId === clientId) ac.activeClientId = null;
      ac.activeClientData = null;
      shared().showToast(`Deleted Algo Client #${clientId} — ready for new setup`);
      await openNewClientWizard();
    } catch (err) {
      shared().showToast(err.message || 'Failed deleting Algo Client', true);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Delete this & start from new'; }
    }
  }

  async function deleteClient(clientId) {
    if (!confirm(`Permanently delete stopped Algo Client #${clientId}?`)) return;
    try {
      await shared().api(`/algo-clients/${clientId}`, { method: 'DELETE' });
      shared().showToast(`Deleted Algo Client #${clientId}`);
      if (ac.activeClientId === clientId) {
        ac.activeClientId = null;
        setView('list');
      }
      await loadClients();
    } catch (err) {
      shared().showToast(err.message || 'Failed deleting Algo Client', true);
    }
  }

  async function loadBlueprintsAndSymbols() {
    const api = shared().api;
    const [symRes, rmRes, ddRes, stRes, maRes, psRes] = await Promise.all([
      api('/mt5/symbols').catch(() => ({ data: [] })),
      api('/risk-models').catch(() => ({ data: [] })),
      api('/daily-drawdown-models').catch(() => ({ data: [] })),
      api('/strategies').catch(() => ({ data: [] })),
      api('/market-analysis').catch(() => ({ data: [] })),
      api('/position-sizers').catch(() => ({ data: [] })),
    ]);
    ac.symbols = symRes.data || [];
    ac.riskModels = rmRes.data || [];
    ac.ddModels = ddRes.data || [];
    ac.strategies = stRes.data || [];
    ac.marketAnalysis = maRes.data || [];
    ac.positionSizers = psRes.data || [];

    const fillSel = (id, list) => {
      const el = document.getElementById(id);
      if (el) el.innerHTML = list.map((m) => `<option value="${shared().esc(m.model_id)}">${shared().esc(m.display_name)}</option>`).join('');
    };
    const fillStratSel = (id, list) => {
      const el = document.getElementById(id);
      if (!el) return;
      const groups = {};
      list.forEach((m) => {
        const fam = m.strategy_family || 'Other Strategies';
        if (!groups[fam]) groups[fam] = [];
        groups[fam].push(m);
      });
      el.innerHTML = Object.keys(groups).map((fam) => {
        const opts = groups[fam].map((m) => {
          const verTag = m.version ? `[${m.version}] ` : '';
          return `<option value="${shared().esc(m.model_id)}">${shared().esc(verTag + m.display_name)}</option>`;
        }).join('');
        return `<optgroup label="${shared().esc(fam)}">${opts}</optgroup>`;
      }).join('');
    };
    fillSel('ac-risk-model-select', ac.riskModels);
    fillSel('ac-dd-model-select', ac.ddModels);
    fillStratSel('ac-strategy-select', ac.strategies);
    fillSel('ac-market-analysis-select', ac.marketAnalysis);
    const maSel = document.getElementById('ac-market-analysis-select');
    if (maSel && ac.marketAnalysis.some((m) => m.model_id === 'market_structure_liquidity_marking')) {
      maSel.value = 'market_structure_liquidity_marking';
    }

    applyRiskBp(document.getElementById('ac-risk-model-select').value);
    applyDdBp(document.getElementById('ac-dd-model-select').value);
    applyStratBp(document.getElementById('ac-strategy-select').value);
    const ps = ac.positionSizers[0];
    if (ps && ps.default_config) document.getElementById('ac-ps-tolerance').value = ps.default_config.risk_tolerance ?? 2.0;

    // Pick first available non-active symbol (preferring BTCUSDm if free)
    const activeSet = new Set((ac.activeSymbols || []).map((s) => s.toUpperCase()));
    const symInput = document.getElementById('ac-symbol-search');
    const freeBtc = ac.symbols.find((s) => /^BTCUSD/i.test(s.name) && !activeSet.has(s.name.toUpperCase()));
    const firstFree = ac.symbols.find((s) => !activeSet.has(s.name.toUpperCase()));
    symInput.value = (freeBtc && freeBtc.name) || (firstFree && firstFree.name) || '';
  }

  function wireEvents() {
    document.querySelectorAll('[data-ac-sup-tab]').forEach((b) => {
      b.addEventListener('click', () => setSupTab(b.dataset.acSupTab));
    });
    document.querySelectorAll('[data-ac-step]').forEach((b) => b.addEventListener('click', () => setStep(Number(b.dataset.acStep))));
    document.getElementById('btn-ac-prev').addEventListener('click', () => setStep(ac.step - 1));
    document.getElementById('btn-ac-next').addEventListener('click', () => setStep(ac.step + 1));

    const symInput = document.getElementById('ac-symbol-search');
    const symDd = document.getElementById('ac-symbol-dropdown');
    symInput.addEventListener('focus', () => renderSymbolDropdown(symInput.value));
    symInput.addEventListener('input', () => renderSymbolDropdown(symInput.value));
    symDd.addEventListener('click', (e) => {
      const opt = e.target.closest('[data-ac-pick-sym]');
      if (!opt) return;
      symInput.value = opt.dataset.acPickSym;
      symDd.classList.add('hidden');
      updateReviewStrip();
    });
    document.addEventListener('click', (e) => {
      if (!e.target.closest('.ac-symbol-field')) symDd.classList.add('hidden');
      const mDd = document.getElementById('ac-multi-symbol-dropdown');
      if (mDd && !e.target.closest('.ac-multi-symbol-field')) mDd.classList.add('hidden');
    });

    // Multi-Asset Mode Toggle & Multi-Symbol Picker Events (v10.1)
    document.querySelectorAll('[data-ac-asset-mode]').forEach((b) => {
      b.addEventListener('click', () => setWizardAssetMode(b.dataset.acAssetMode));
    });
    const multiSymInput = document.getElementById('ac-multi-symbol-search');
    const multiSymDd = document.getElementById('ac-multi-symbol-dropdown');
    if (multiSymInput && multiSymDd) {
      multiSymInput.addEventListener('focus', () => renderMultiSymbolDropdown(multiSymInput.value));
      multiSymInput.addEventListener('input', () => renderMultiSymbolDropdown(multiSymInput.value));
      multiSymDd.addEventListener('click', (e) => {
        const opt = e.target.closest('[data-ac-pick-multi-sym]');
        if (!opt) return;
        addMultiSymbol(opt.dataset.acPickMultiSym);
        multiSymInput.value = '';
        renderMultiSymbolDropdown('');
      });
    }
    const multiChips = document.getElementById('ac-multi-chips');
    if (multiChips) {
      multiChips.addEventListener('click', (e) => {
        const rm = e.target.closest('[data-ac-rm-multi-sym]');
        if (rm) removeMultiSymbol(rm.dataset.acRmMultiSym);
      });
    }

    // Central Asset Switcher Bar & Per-Asset Table Click Delegation
    const handleAssetViewPick = (e) => {
      const btn = e.target.closest('[data-ac-pick-asset-view]');
      if (!btn || !ac.activeClientData) return;
      ac.activeAssetView = btn.dataset.acPickAssetView || 'ALL';
      renderSupervision(ac.activeClientData);
    };
    const swPillsEl = document.getElementById('ac-asset-switcher-pills');
    if (swPillsEl) swPillsEl.addEventListener('click', handleAssetViewPick);
    const perAssetTbodyEl = document.getElementById('ac-multi-per-asset-tbody');
    if (perAssetTbodyEl) perAssetTbodyEl.addEventListener('click', handleAssetViewPick);

    document.getElementById('ac-rm-capital').addEventListener('input', updateAllocBadge);
    document.getElementById('btn-ac-autoscale').addEventListener('click', () => autoScaleToCapital(false));
    document.getElementById('ac-dd-reset-hour').addEventListener('input', updateDdResetBadge);
    document.getElementById('ac-risk-model-select').addEventListener('change', (e) => applyRiskBp(e.target.value));
    document.getElementById('ac-dd-model-select').addEventListener('change', (e) => applyDdBp(e.target.value));
    document.getElementById('ac-strategy-select').addEventListener('change', (e) => applyStratBp(e.target.value));

    const bindLtFilter = (id, key) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener('change', () => {
        ac.ltFilters[key] = el.checked;
        if (ac.activeClientData) renderLiveTrackingPanel(ac.activeClientData);
      });
    };
    bindLtFilter('ac-lt-f-ms', 'showMs');
    bindLtFilter('ac-lt-f-liq', 'showLiq');
    bindLtFilter('ac-lt-f-strat', 'showStrat');
    bindLtFilter('ac-lt-f-d1', 'showD1');
    bindLtFilter('ac-lt-f-trades', 'showTrades');
    bindLtFilter('ac-lt-f-kz', 'showKillZones');
    const resetLtBtn = document.getElementById('btn-ac-lt-reset');
    if (resetLtBtn) resetLtBtn.addEventListener('click', () => {
      if (window.LiveTrackingChart) window.LiveTrackingChart.resetView();
      if (ac.activeClientData) renderLiveTrackingPanel(ac.activeClientData);
    });

    // Split Mode (default OFF) & Full Screen Mode toggles
    let ltSplitOn = false;
    let ltFullscreenOn = false;
    const syncLtLayout = () => {
      const card = document.getElementById('ac-tracking-card');
      const rail = document.getElementById('ac-tracking-mtf-rail');
      const splitBtn = document.getElementById('btn-ac-lt-split');
      const fsBtn = document.getElementById('btn-ac-lt-fullscreen');
      const fsSlot = document.getElementById('ac-lt-fs-replay-slot');
      const rpHome = document.getElementById('ac-replay-bar-home');
      const rpBar = document.getElementById('ac-replay-bar');
      const chartsRow = document.getElementById('ac-lt-charts-row');
      const mainChart = document.getElementById('ac-tracking-chart');

      if (rail) rail.classList.toggle('hidden', !ltSplitOn);
      if (splitBtn) {
        splitBtn.textContent = ltSplitOn ? 'Split Mode: ON' : 'Split Mode: OFF';
        splitBtn.className = ltSplitOn
          ? 'px-2.5 py-1 rounded-lg border border-indigo-600 bg-indigo-600 hover:bg-indigo-700 font-bold text-white transition-colors'
          : 'px-2.5 py-1 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 font-semibold text-slate-600 transition-colors';
      }
      if (card) card.classList.toggle('lt-fullscreen-active', ltFullscreenOn);
      if (fsBtn) {
        fsBtn.textContent = ltFullscreenOn ? '✕ Exit Full Screen' : '⛶ Full Screen';
        fsBtn.className = ltFullscreenOn
          ? 'px-2.5 py-1 rounded-lg border border-rose-600 bg-rose-600 hover:bg-rose-700 font-bold text-white transition-colors'
          : 'px-2.5 py-1 rounded-lg border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 font-bold text-indigo-700 transition-colors';
      }
      if (fsSlot && rpHome && rpBar) {
        if (ltFullscreenOn) {
          fsSlot.classList.remove('hidden');
          fsSlot.appendChild(rpBar);
        } else {
          rpHome.appendChild(rpBar);
          fsSlot.classList.add('hidden');
        }
      }
      if (chartsRow) {
        chartsRow.classList.toggle('flex-1', ltFullscreenOn);
        chartsRow.classList.toggle('min-h-0', ltFullscreenOn);
      }
      if (mainChart) {
        mainChart.classList.toggle('h-[540px]', !ltFullscreenOn);
        mainChart.classList.toggle('flex-1', ltFullscreenOn);
        mainChart.classList.toggle('min-h-0', ltFullscreenOn);
      }
      document.body.style.overflow = ltFullscreenOn ? 'hidden' : '';

      setTimeout(() => {
        if (window.LiveTrackingChart) {
          window.LiveTrackingChart.resize();
          if (ltSplitOn && ac.activeClientData) renderLiveTrackingPanel(ac.activeClientData);
        }
      }, 60);
    };

    const splitBtnEl = document.getElementById('btn-ac-lt-split');
    if (splitBtnEl) splitBtnEl.addEventListener('click', () => {
      ltSplitOn = !ltSplitOn;
      syncLtLayout();
    });
    const fsBtnEl = document.getElementById('btn-ac-lt-fullscreen');
    if (fsBtnEl) fsBtnEl.addEventListener('click', () => {
      ltFullscreenOn = !ltFullscreenOn;
      syncLtLayout();
    });
    window.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && ltFullscreenOn) {
        ltFullscreenOn = false;
        syncLtLayout();
      }
    });
    window.addEventListener('resize', () => {
      if (ltFullscreenOn && window.LiveTrackingChart) window.LiveTrackingChart.resize();
    });

    document.getElementById('btn-ac-new-wizard').addEventListener('click', openNewClientWizard);
    document.getElementById('btn-ac-cancel-wizard').addEventListener('click', () => setView('list'));
    document.getElementById('btn-ac-back-list').addEventListener('click', async () => {
      setView('list');
      await loadClients();
    });
    document.getElementById('btn-ac-refresh').addEventListener('click', () => {
      if (ac.view === 'detail' && ac.activeClientId) openSupervision(ac.activeClientId);
      else loadClients();
    });

    document.getElementById('ac-wizard-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = collectWizardPayload();
      const err = validateWizard(payload);
      if (err) {
        setStep(err.step);
        shared().showToast(err.msg, true);
        const f = document.getElementById(err.focusId);
        if (f) setTimeout(() => f.focus(), 60);
        return;
      }
      const btn = document.getElementById('btn-ac-submit');
      const loader = document.getElementById('ac-submit-loader');
      btn.disabled = true;
      btn.textContent = 'Starting...';
      loader.classList.remove('hidden');
      try {
        const res = await shared().api('/algo-clients', { method: 'POST', body: payload });
        shared().showToast(res.message || 'Algo Client started');
        await loadClients();
        if (res.data && res.data.client && res.data.client.id) {
          openSupervision(res.data.client.id);
        }
      } catch (errResp) {
        shared().showToast(errResp.message || 'Failed creating Algo Client', true);
      } finally {
        btn.disabled = false;
        btn.textContent = 'Create & Start Algo Client';
        loader.classList.add('hidden');
      }
    });

    document.getElementById('ac-clients-container').addEventListener('click', (e) => {
      const openBtn = e.target.closest('[data-ac-open]');
      if (openBtn) { openSupervision(Number(openBtn.dataset.acOpen)); return; }
      const delBtn = e.target.closest('[data-ac-del]');
      if (delBtn) deleteClient(Number(delBtn.dataset.acDel));
    });

    document.getElementById('btn-ac-pause').addEventListener('click', () => ac.activeClientId && sendAction(ac.activeClientId, 'pause'));
    document.getElementById('btn-ac-resume').addEventListener('click', () => ac.activeClientId && sendAction(ac.activeClientId, 'resume'));
    document.getElementById('btn-ac-stop').addEventListener('click', () => {
      if (ac.activeClientId && confirm('Stop this Algo Client? (Option A: halts new entries; existing open trades remain managed by broker SL/TP.)')) {
        sendAction(ac.activeClientId, 'stop');
      }
    });
    document.getElementById('btn-ac-force-close').addEventListener('click', () => {
      if (ac.activeClientId && confirm('FORCE CLOSE all open MT5 positions for this Algo Client Magic Number at market price?')) {
        sendAction(ac.activeClientId, 'force_close');
      }
    });
    document.getElementById('btn-ac-rollover').addEventListener('click', () => {
      if (ac.activeClientId && confirm('Execute Manual Rollover to lock cycle profits and restart fresh cycle?')) {
        sendAction(ac.activeClientId, 'rollover');
      }
    });
    document.getElementById('btn-ac-delete').addEventListener('click', () => ac.activeClientId && deleteClient(ac.activeClientId));
    const btnDelRestart = document.getElementById('btn-ac-delete-restart');
    if (btnDelRestart) btnDelRestart.addEventListener('click', () => ac.activeClientId && deleteAndStartNew(ac.activeClientId));
    document.getElementById('btn-ac-excel').addEventListener('click', () => ac.activeClientData && exportClientExcel(ac.activeClientData));
    const btnJson = document.getElementById('btn-ac-export-json');
    if (btnJson) btnJson.addEventListener('click', () => {
      const d = ac.activeClientData;
      if (!d) return;
      const c = d.client || d;
      const t = d.telemetry || c.telemetry || {};
      const rep = t.replay || {};
      const st = t.stats || {};
      const trades = Array.isArray(t.trades) ? t.trades : [];
      const startCap = Number(c.allocated_capital || 200);
      const netPnl = trades.reduce((acc, tr) => acc + Number(tr.pnl || 0), 0);
      const finalBal = startCap + netPnl;
      const totalT = Number(st.total_trades || trades.length);
      const wins = Number(st.wins ?? trades.filter((tr) => Number(tr.pnl || 0) > 0).length);
      const losses = Number(st.losses ?? (totalT - wins));
      const wr = Number(st.win_rate_pct ?? (totalT ? (wins * 100 / totalT) : 0)).toFixed(2);
      const pf = Number(st.profit_factor || 0).toFixed(2);
      const maxDd = Number(st.max_drawdown || 0).toFixed(2);

      // Day-by-day breakdown & actual calendar/active days
      const dayMap = {};
      trades.forEach((tr) => {
        const dk = String(tr.opened_at || tr.closed_at || '').slice(0, 10);
        if (!dk) return;
        if (!dayMap[dk]) dayMap[dk] = { t: 0, w: 0, l: 0, pnl: 0 };
        const p = Number(tr.pnl || 0);
        dayMap[dk].t += 1;
        if (p > 0) dayMap[dk].w += 1; else dayMap[dk].l += 1;
        dayMap[dk].pnl += p;
      });
      const sortedDays = Object.keys(dayMap).sort();
      const days = sortedDays.map((dk) => {
        const item = dayMap[dk];
        const pStr = (item.pnl >= 0 ? '+$' : '-$') + Math.abs(item.pnl).toFixed(2);
        return `${dk.slice(5)}: ${item.t}T (${item.w}W/${item.l}L) ${pStr}`;
      });
      let actualDays = rep.date_from && rep.date_to ? '30d (0 trades)' : '—';
      if (sortedDays.length) {
        const d0 = new Date(sortedDays[0] + 'T00:00:00Z');
        const d1 = new Date(sortedDays[sortedDays.length - 1] + 'T00:00:00Z');
        const cal = Math.round((d1 - d0) / 86400000) + 1;
        actualDays = `${cal}d (${sortedDays.length} active)`;
      }

      const sym = String(c.symbol || 'UNKNOWN').toUpperCase();
      const assetCode = sym.replace(/USD[M]?$/, (m) => (sym.startsWith('BTC') ? '' : m)).replace(/M$/, '');
      const status = String(c.status || 'COMPLETED').toUpperCase();
      let verdict = 'Keep';
      if (status === 'TARGET_HALTED') verdict = `Target Hit (${actualDays.split(' ')[0]})`;
      else if (status.includes('HALTED')) verdict = 'Floor Hit';
      else if (netPnl <= 0) verdict = totalT ? 'Drop' : 'No Trades';
      else if (Number(pf) < 1.3) verdict = 'Tweak';

      const tfMain = String(c.timeframe || 'M5').toUpperCase();
      const rawMode = String((c.strategy_config && c.strategy_config.mode) || '').trim().toLowerCase();
      const modeLabel = rawMode
        ? rawMode.charAt(0).toUpperCase() + rawMode.slice(1)
        : (tfMain === 'M15' || tfMain === 'M30' ? 'Intraday' : (tfMain === 'H1' || tfMain === 'H4' || tfMain === 'D1' ? 'Swing' : 'Scalp'));

      const payload = {
        schema: 'strategy_info_backtest_v1',
        exported_at: new Date().toISOString(),
        asset: assetCode,
        symbol: c.symbol || sym,
        mode: modeLabel,
        timeframe: `${tfMain} / ${(rep.step_tf || 'M1')}`,
        range: rep.date_from && rep.date_to ? `${rep.date_from} to ${rep.date_to}` : '30D',
        actualDays,
        capital: `$${startCap.toFixed(0)} -> $${finalBal.toFixed(2)}`,
        trades: totalT,
        wins,
        losses,
        winRate: `${wr}%`,
        netPnl: (netPnl >= 0 ? '+$' : '-$') + Math.abs(netPnl).toFixed(2),
        pf,
        maxDd: `$${maxDd}`,
        verdict,
        note: `${c.strategy_id || 'custom_alpha_v1'} on ${c.symbol || sym} · ${status} · $${startCap.toFixed(0)} -> $${finalBal.toFixed(2)}`,
        days,
      };
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `backtest_${assetCode}_${c.timeframe || 'M5'}_${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
    });

    // Historical Replay Bar Controls
    const rpPlay = document.getElementById('btn-ac-replay-play');
    if (rpPlay) rpPlay.addEventListener('click', () => {
      const rep = ac.activeClientData && ((ac.activeClientData.telemetry && ac.activeClientData.telemetry.replay) || ac.activeClientData.replay);
      const isPlaying = rep && String(rep.status).toUpperCase() === 'PLAYING';
      sendReplayAction(isPlaying ? 'REPLAY_PAUSE' : 'REPLAY_PLAY');
    });
    const rpB5 = document.getElementById('btn-ac-replay-back5');
    if (rpB5) rpB5.addEventListener('click', () => sendReplayAction('REPLAY_STEP', { steps: -5 }));
    const rpB1 = document.getElementById('btn-ac-replay-back1');
    if (rpB1) rpB1.addEventListener('click', () => sendReplayAction('REPLAY_STEP', { steps: -1 }));
    const rpS1 = document.getElementById('btn-ac-replay-step1');
    if (rpS1) rpS1.addEventListener('click', () => sendReplayAction('REPLAY_STEP', { steps: 1 }));
    const rpS5 = document.getElementById('btn-ac-replay-step5');
    if (rpS5) rpS5.addEventListener('click', () => sendReplayAction('REPLAY_STEP', { steps: 5 }));
    const rpNext = document.getElementById('btn-ac-replay-next-event');
    if (rpNext) rpNext.addEventListener('click', async () => {
      rpNext.disabled = true;
      rpNext.textContent = 'Scanning...';
      try { await sendReplayAction('REPLAY_JUMP_EVENT', { max_bars: 600 }); }
      finally { rpNext.disabled = false; rpNext.textContent = '⚡ Next Event'; }
    });
    const rpAll = document.getElementById('btn-ac-replay-run-all');
    if (rpAll) rpAll.addEventListener('click', async () => {
      rpAll.disabled = true;
      rpAll.textContent = '⏳ Starting...';
      try {
        await sendReplayAction('REPLAY_RUN_ALL', { from_start: true });
      } catch (err) {
        rpAll.disabled = false;
        rpAll.textContent = '🚀 Full Backtest';
      }
    });
    const rpSpd = document.getElementById('ac-replay-speed');
    if (rpSpd) rpSpd.addEventListener('change', () => sendReplayAction('REPLAY_SPEED', { speed: Number(rpSpd.value || 2) }));
    const rpReset = document.getElementById('btn-ac-replay-reset');
    if (rpReset) rpReset.addEventListener('click', () => {
      if (confirm('Reset historical replay back to start date with fresh capital?')) sendReplayAction('REPLAY_RESET');
    });
    const rpScrub = document.getElementById('ac-replay-scrubber');
    if (rpScrub) rpScrub.addEventListener('change', () => sendReplayAction('REPLAY_SEEK', { bar_idx: parseInt(rpScrub.value, 10) || 0 }));

    // Quick Date Range Presets (4D / 7D / 14D / 30D / 3M / 6M)
    document.querySelectorAll('[data-replay-days]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const days = Math.max(1, parseInt(btn.dataset.replayDays || '4', 10));
        const end = new Date();
        const start = new Date(end.getTime() - days * 86400 * 1000);
        const fmt = (d) => d.toISOString().slice(0, 10);
        const fEl = document.getElementById('ac-replay-date-from');
        const tEl = document.getElementById('ac-replay-date-to');
        if (fEl) fEl.value = fmt(start);
        if (tEl) tEl.value = fmt(end);
        document.querySelectorAll('[data-replay-days]').forEach((b) => {
          b.className = b === btn
            ? 'px-2 py-1 rounded-md text-[11px] font-bold bg-indigo-600 text-white'
            : 'px-2 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:text-indigo-700';
        });
      });
    });

    // 3-Mode Quick Presets in Step 1 (Scalp / Intraday / Swing)
    document.querySelectorAll('[data-replay-mode]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const mode = btn.dataset.replayMode;
        const map = { scalp: { tf: 'M5', step: 'M1' }, intraday: { tf: 'M15', step: 'M3' }, swing: { tf: 'H1', step: 'M15' } };
        const p = map[mode];
        if (!p) return;
        const tfEl = document.getElementById('ac-timeframe');
        const stEl = document.getElementById('ac-replay-step-tf');
        if (tfEl) tfEl.value = p.tf;
        if (stEl) stEl.value = p.step;
        document.querySelectorAll('[data-replay-mode]').forEach((b) => {
          b.className = b === btn
            ? 'px-2.5 py-1 rounded-md text-[11px] font-bold bg-indigo-600 text-white'
            : 'px-2.5 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:text-indigo-700';
        });
      });
    });

    // Edit Config Modal
    document.getElementById('btn-ac-edit-cfg').addEventListener('click', () => {
      const c = ac.activeClientData;
      if (!c) return;
      const cfg = c.config || {};
      const rc = cfg.risk_config || {};
      const dd = cfg.daily_drawdown_config || {};
      const st = cfg.strategy_config || {};
      const ps = cfg.position_sizer_config || {};
      document.getElementById('edit-ac-capital').value = rc.allocated_capital ?? c.allocated_capital;
      document.getElementById('edit-ac-target').value = rc.profit_target ?? 400;
      document.getElementById('edit-ac-floor').value = rc.terminal_floor ?? 0;
      document.getElementById('edit-ac-max-open').value = rc.max_open_trades ?? 1;
      document.getElementById('edit-ac-tol').value = ps.risk_tolerance ?? 2.0;
      document.getElementById('edit-ac-rr').value = st.rr_ratio ?? 1.5;
      document.getElementById('edit-ac-max-trades').value = dd.max_trades_daily ?? 6;
      document.getElementById('edit-ac-max-losses').value = dd.max_daily_losses ?? 4;
      const editHalt = document.getElementById('edit-ac-halt-on-target');
      if (editHalt) editHalt.value = (rc.halt_on_target === false) ? 'false' : 'true';
      document.getElementById('modal-edit-algo').classList.remove('hidden');
    });

    document.getElementById('form-edit-algo').addEventListener('submit', async (e) => {
      e.preventDefault();
      const c = ac.activeClientData;
      if (!c) return;
      const cfg = JSON.parse(JSON.stringify(c.config || {}));
      cfg.risk_config = cfg.risk_config || {};
      cfg.daily_drawdown_config = cfg.daily_drawdown_config || {};
      cfg.strategy_config = cfg.strategy_config || {};
      cfg.position_sizer_config = cfg.position_sizer_config || {};

      cfg.risk_config.allocated_capital = parseFloat(document.getElementById('edit-ac-capital').value);
      cfg.risk_config.profit_target = parseFloat(document.getElementById('edit-ac-target').value);
      cfg.risk_config.terminal_floor = parseFloat(document.getElementById('edit-ac-floor').value);
      cfg.risk_config.max_open_trades = parseInt(document.getElementById('edit-ac-max-open').value, 10);
      cfg.risk_config.rr_ratio = parseFloat(document.getElementById('edit-ac-rr').value);
      cfg.strategy_config.rr_ratio = parseFloat(document.getElementById('edit-ac-rr').value);
      cfg.position_sizer_config.risk_tolerance = parseFloat(document.getElementById('edit-ac-tol').value);
      cfg.daily_drawdown_config.max_trades_daily = parseInt(document.getElementById('edit-ac-max-trades').value, 10);
      cfg.daily_drawdown_config.max_daily_losses = parseInt(document.getElementById('edit-ac-max-losses').value, 10);
      const editHalt = document.getElementById('edit-ac-halt-on-target');
      if (editHalt) cfg.risk_config.halt_on_target = editHalt.value !== 'false';

      try {
        const res = await shared().api(`/algo-clients/${c.id}/config`, { method: 'POST', body: cfg });
        document.getElementById('modal-edit-algo').classList.add('hidden');
        shared().showToast(res.message || 'Client config updated');
        await loadClients();
        openSupervision(c.id);
      } catch (err) {
        shared().showToast(err.message || 'Failed updating client config', true);
      }
    });
  }

  window.AlgoClientsUI = {
    async onOpen() {
      if (!ac.initialized) {
        ac.initialized = true;
        wireEvents();
      }
      setView('list');
      await loadClients();
    },
    onLeave() {
      stopPolling();
    },
    onVpsStatusUpdate() {
      const off = isVpsOffline();
      refreshVpsOfflineBanner();
      updateNextCandleCountdown();
      if (ac.lastOfflineRendered !== off) {
        ac.lastOfflineRendered = off;
        if (ac.view === 'list' && ac.clients.length) renderClientsList();
        if (ac.view === 'detail' && ac.activeClientData) renderSupervision(ac.activeClientData);
      }
    },
    async startWizardWithBlueprint(kind, modelId) {
      if (!ac.initialized) {
        ac.initialized = true;
        wireEvents();
      }
      await loadClients();
      await loadBlueprintsAndSymbols();
      if (kind === 'risk' && modelId) {
        document.getElementById('ac-risk-model-select').value = modelId;
        applyRiskBp(modelId);
      } else if (kind === 'dd' && modelId) {
        document.getElementById('ac-dd-model-select').value = modelId;
        applyDdBp(modelId);
      } else if (kind === 'strategy' && modelId) {
        document.getElementById('ac-strategy-select').value = modelId;
        applyStratBp(modelId);
      }
      document.getElementById('ac-name').value = '';
      setStep(1);
      setView('wizard');
    },
  };
})();
