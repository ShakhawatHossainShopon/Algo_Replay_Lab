<?php declare(strict_types=1); ?>
<div id="tab-algo-clients" class="space-y-5<?= ($activeTab === 'algo-clients' ? '' : ' hidden') ?>">

  <!-- VPS Offline / Sleeping Safety Warning Banner -->
  <div id="ac-vps-offline-banner" class="hidden rounded-2xl bg-amber-50 border border-amber-300/90 px-4 py-3.5 shadow-sm flex flex-col sm:flex-row sm:items-center gap-3" role="alert">
    <div class="flex items-start gap-3 min-w-0 flex-1">
      <span class="ac-offline-icon inline-flex items-center justify-center w-9 h-9 rounded-xl bg-amber-100 text-amber-700 text-lg shrink-0">&#9888;</span>
      <div class="ac-offline-body min-w-0">
        <strong id="ac-vps-offline-title" class="block text-sm font-bold text-amber-900">VPS Offline / Sleeping — Live Algo Execution Suspended</strong>
        <div id="ac-vps-offline-sub" class="text-xs text-amber-800/90 mt-0.5 leading-relaxed">Broker SL/TP remains active on any open MT5 trades. Queued commands will execute automatically once VPS reconnects.</div>
      </div>
    </div>
    <span id="ac-vps-offline-pill" class="pill pill-amber shrink-0 self-start sm:self-center">VPS OFFLINE</span>
  </div>

  <!-- Top Live Algo Clients Control & Capital Allocation Card -->
  <section class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
    <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-base sm:text-lg font-extrabold tracking-tight text-slate-900">Live Algo Clients</h2>
          <span id="ac-account-mode-pill" class="pill pill-neutral">MT5: Checking...</span>
        </div>
        <p class="text-xs sm:text-[13px] text-slate-500 mt-1">
          Strict 1 Asset = 1 Active Algo Client · Unique MT5 Magic Number Isolation · Option A Pause/Stop
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2 shrink-0">
        <button type="button" id="btn-ac-back-list" class="hidden inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition-colors">
          &larr; All Algo Clients
        </button>
        <button type="button" id="btn-ac-new-wizard" class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-xs font-semibold text-white shadow-sm transition-colors">
          + Create Algo Client
        </button>
        <button type="button" id="btn-ac-refresh" class="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition-colors">
          Refresh
        </button>
      </div>
    </div>

    <!-- Algo Department Budget Progress Bar -->
    <div class="mt-4 pt-3.5 border-t border-slate-100">
      <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span id="ac-alloc-summary" class="font-medium text-slate-700 font-mono">Algo Budget: — / —</span>
        <div class="flex items-center gap-2.5">
          <strong id="ac-unalloc-summary" class="font-bold text-slate-900 font-mono">Remaining: —</strong>
          <button type="button" data-go-capital class="text-[11px] font-semibold text-indigo-600 hover:text-indigo-800 hover:underline">Manage in Capital &rarr;</button>
        </div>
      </div>
      <div class="mt-2 h-2 w-full rounded-full bg-slate-100 overflow-hidden">
        <div id="ac-alloc-meter" class="meter-fill meter-emerald h-full rounded-full transition-all duration-300" style="width:0%"></div>
      </div>
    </div>
  </section>

  <!-- VIEW 1: ALGO CLIENTS LIST (CARD-BASED GRID) -->
  <section id="ac-list-view" class="space-y-4">
    <div class="flex items-center justify-between gap-3 px-0.5">
      <div>
        <h3 class="text-sm sm:text-[15px] font-bold text-slate-900 tracking-tight">Active &amp; Saved Algo Clients</h3>
        <p class="text-xs text-slate-500 mt-0.5">Select any client card to open its live tabbed supervision terminal</p>
      </div>
      <span id="ac-count-pill" class="pill pill-indigo shrink-0">0 Clients</span>
    </div>
    <div id="ac-clients-container">
      <div class="bg-white rounded-2xl border border-slate-200/90 p-8 text-center text-sm text-slate-500">Loading live Algo Clients...</div>
    </div>
  </section>

  <!-- VIEW 2: 4-STEP ALGO CLIENT CREATION WIZARD -->
  <section id="ac-wizard-card" class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-6 hidden">
    <div class="flex items-start justify-between gap-3 pb-4 border-b border-slate-100">
      <div>
        <h3 class="text-base font-bold text-slate-900 tracking-tight">Create New Live Algo Client</h3>
        <p class="text-xs text-slate-500 mt-0.5">Independent per-client configuration · Enforces 1 Asset = 1 Active Algo &amp; Total Allocation &le; Live MT5 Balance</p>
      </div>
      <button type="button" id="btn-ac-cancel-wizard" class="px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-600 shrink-0">Cancel</button>
    </div>

    <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 my-4 pb-4 border-b border-slate-100">
      <button type="button" class="bt-step-pill active" data-ac-step="1"><span>1</span> Asset &amp; TF</button>
      <button type="button" class="bt-step-pill" data-ac-step="2"><span>2</span> Risk &amp; Sizing</button>
      <button type="button" class="bt-step-pill" data-ac-step="3"><span>3</span> Daily Drawdown</button>
      <button type="button" class="bt-step-pill" data-ac-step="4"><span>4</span> Strategy &amp; Start</button>
    </div>

    <form id="ac-wizard-form" novalidate class="space-y-4">
      <!-- STEP 1 -->
      <div class="ac-step-pane space-y-4" data-ac-pane="1">
        <!-- Asset Mode Toggle (v10.1) -->
        <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 rounded-xl bg-slate-50 border border-slate-200/80 p-3">
          <div>
            <div class="text-xs font-bold text-slate-800">Execution Asset Mode</div>
            <div id="ac-mode-hint" class="text-[11px] text-slate-500 mt-0.5">Single-Asset: 1 isolated strategy on 1 MT5 symbol (classic mode).</div>
          </div>
          <div class="inline-flex rounded-xl bg-white border border-slate-200 p-1 shrink-0" role="group" aria-label="Asset Mode">
            <button type="button" id="btn-ac-mode-single" data-ac-asset-mode="single" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-indigo-600 text-white shadow-sm transition-colors">Single-Asset</button>
            <button type="button" id="btn-ac-mode-multi" data-ac-asset-mode="multi" class="px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 hover:text-slate-900 transition-colors">Multi-Asset (2–5)</button>
          </div>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div class="rm-field">
            <label>Algo Client Name</label>
            <input type="text" id="ac-name" placeholder="e.g. BTC M5 Core Alpha" maxlength="120" />
            <small>Optional (auto-named if blank)</small>
          </div>
          <!-- Single-Asset Picker (default) -->
          <div id="ac-single-symbol-wrap" class="rm-field ac-symbol-field relative">
            <label>MT5 Asset (1 Asset = 1 Active Algo)</label>
            <input type="text" id="ac-symbol-search" autocomplete="off" placeholder="Search available MT5 symbol..." />
            <div id="ac-symbol-dropdown" class="bt-symbol-dropdown hidden"></div>
            <small id="ac-symbol-meta">Active symbols are marked In Use</small>
          </div>
          <!-- Multi-Asset Picker (2..5 unique symbols) -->
          <div id="ac-multi-symbol-wrap" class="rm-field ac-multi-symbol-field relative hidden">
            <label class="flex items-center justify-between">
              <span>Selected Assets (2–5 Unique)</span>
              <span id="ac-multi-count-badge" class="text-[10px] font-mono font-bold text-indigo-600">0 / 5</span>
            </label>
            <div id="ac-multi-chips" class="flex flex-wrap gap-1.5 mb-1.5 min-h-[28px] p-1.5 rounded-lg border border-slate-200 bg-slate-50/70"></div>
            <input type="text" id="ac-multi-symbol-search" autocomplete="off" placeholder="Type to add symbol (up to 5)..." />
            <div id="ac-multi-symbol-dropdown" class="bt-symbol-dropdown hidden"></div>
            <small>Shared capital pool · Max 1 open/asset · Universal Daily Safeguard</small>
          </div>
          <div class="rm-field">
            <label>Timeframe</label>
            <select id="ac-timeframe" class="bt-select">
              <option value="M1">M1 (1 Minute)</option>
              <option value="M5" selected>M5 (5 Minutes)</option>
              <option value="M15">M15 (15 Minutes)</option>
              <option value="M30">M30 (30 Minutes)</option>
              <option value="H1">H1 (1 Hour)</option>
              <option value="H4">H4 (4 Hours)</option>
              <option value="D1">D1 (Daily)</option>
            </select>
            <small>Evaluated on closed candle only</small>
          </div>
        </div>

        <!-- Historical Replay Window (Algo Replay Lab) -->
        <div class="rounded-xl bg-indigo-50/60 border border-indigo-200/80 p-3.5 space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div class="text-xs font-extrabold text-indigo-950">Historical Replay Window &amp; 3-Mode Preset</div>
              <div class="text-[11px] text-indigo-700/80">Replays real MT5 historical candles through the exact VPS Algo Engine (zero live orders)</div>
            </div>
            <div class="inline-flex flex-wrap items-center gap-1.5">
              <div class="inline-flex items-center gap-1 bg-white border border-indigo-200 rounded-lg p-1" role="group" aria-label="Quick Date Presets">
                <button type="button" data-replay-days="4" class="px-2 py-1 rounded-md text-[11px] font-bold bg-indigo-600 text-white">4D</button>
                <button type="button" data-replay-days="7" class="px-2 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:text-indigo-700">7D</button>
                <button type="button" data-replay-days="14" class="px-2 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:text-indigo-700">14D</button>
                <button type="button" data-replay-days="30" class="px-2 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:text-indigo-700">30D</button>
                <button type="button" data-replay-days="90" class="px-2 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:text-indigo-700">3M</button>
                <button type="button" data-replay-days="180" class="px-2 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:text-indigo-700">6M</button>
                <button type="button" data-replay-days="365" class="px-2 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:text-indigo-700">1Y</button>
              </div>
              <div class="inline-flex items-center gap-1 bg-white border border-indigo-200 rounded-lg p-1">
                <button type="button" data-replay-mode="scalp" class="px-2.5 py-1 rounded-md text-[11px] font-bold bg-indigo-600 text-white">Scalp (M5 / M1)</button>
                <button type="button" data-replay-mode="intraday" class="px-2.5 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:text-indigo-700">Intraday (M15 / M3)</button>
                <button type="button" data-replay-mode="swing" class="px-2.5 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:text-indigo-700">Swing (H1 / M15)</button>
              </div>
            </div>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div class="rm-field">
              <label>Replay Date From (UTC)</label>
              <input type="date" id="ac-replay-date-from" value="<?= gmdate('Y-m-d', strtotime('-4 days')) ?>" />
            </div>
            <div class="rm-field">
              <label>Replay Date To (UTC)</label>
              <input type="date" id="ac-replay-date-to" value="<?= gmdate('Y-m-d') ?>" />
            </div>
            <div class="rm-field">
              <label>Replay Step Timeframe (Sub-Bar)</label>
              <select id="ac-replay-step-tf" class="bt-select">
                <option value="M1" selected>M1 (Live M5/H1 candle forming)</option>
                <option value="M3">M3 (Intraday MSS step)</option>
                <option value="M5">M5 (Main TF step)</option>
                <option value="M15">M15 (Swing MSS step)</option>
                <option value="H1">H1 (Hourly step)</option>
              </select>
            </div>
          </div>
        </div>
      </div>

      <!-- STEP 2 -->
      <div class="ac-step-pane hidden space-y-4" data-ac-pane="2">
        <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
          <div class="rm-field w-full sm:max-w-xs">
            <label>Risk Model Blueprint</label>
            <select id="ac-risk-model-select" class="bt-select"></select>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <span id="ac-alloc-pct-badge" class="pill pill-indigo">Allocation: —</span>
            <button type="button" id="btn-ac-autoscale" class="px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700">Auto-Scale to Capital</button>
          </div>
        </div>

        <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <div class="rm-field">
            <label>Allocated Capital ($)</label>
            <input type="number" id="ac-rm-capital" step="any" min="1" value="200" />
          </div>
          <div class="rm-field">
            <label>Profit Target ($)</label>
            <input type="number" id="ac-rm-target" step="any" min="1" value="400" />
          </div>
          <div class="rm-field">
            <label>Terminal Floor ($)</label>
            <input type="number" id="ac-rm-floor" step="any" min="0" value="0" />
          </div>
          <div class="rm-field">
            <label>Max Open Trades</label>
            <input type="number" id="ac-rm-max-open" step="1" min="1" value="1" />
          </div>
          <div class="rm-field">
            <label>Sizer Tolerance ($)</label>
            <input type="number" id="ac-ps-tolerance" step="any" min="0" value="2" />
          </div>
          <div class="rm-field">
            <label>On Profit Target</label>
            <select id="ac-rm-halt-on-target">
              <option value="true" selected>Halt on Target</option>
              <option value="false">No Halt (Full Backtest)</option>
            </select>
          </div>
        </div>

        <div class="grid grid-cols-1 xl:grid-cols-2 gap-4">
          <div class="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5">
            <div class="flex items-center gap-2 text-xs font-bold text-slate-800 mb-2.5">
              <span class="w-2 h-2 rounded-full bg-emerald-500"></span>4-Step Profit Scaling
            </div>
            <div class="overflow-x-auto">
              <table class="rm-ladder-table w-full">
                <thead><tr><th>Step</th><th>Min ($)</th><th>Max ($)</th><th>Cushion ($)</th><th>Risk ($)</th></tr></thead>
                <tbody id="ac-profit-tiers-tbody"></tbody>
              </table>
            </div>
          </div>
          <div class="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5">
            <div class="flex items-center gap-2 text-xs font-bold text-slate-800 mb-2.5">
              <span class="w-2 h-2 rounded-full bg-amber-500"></span>4-Step Drawdown Defense
            </div>
            <div class="overflow-x-auto">
              <table class="rm-ladder-table w-full">
                <thead><tr><th>Step</th><th>Max ($)</th><th>Min ($)</th><th>Cushion ($)</th><th>Risk ($)</th></tr></thead>
                <tbody id="ac-dd-tiers-tbody"></tbody>
              </table>
            </div>
          </div>
        </div>
      </div>

      <!-- STEP 3 -->
      <div class="ac-step-pane hidden space-y-4" data-ac-pane="3">
        <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
          <div class="rm-field w-full sm:max-w-xs">
            <label>Daily Drawdown Blueprint</label>
            <select id="ac-dd-model-select" class="bt-select"></select>
          </div>
          <span id="ac-dd-reset-badge" class="pill pill-amber self-start sm:self-end">Auto Reset: 03:00 AM BDT</span>
        </div>
        <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          <div class="rm-field"><label>Reset Hour (BDT 0-23)</label><input type="number" id="ac-dd-reset-hour" step="1" min="0" max="23" value="3" /></div>
          <div class="rm-field"><label>Max Trades Daily</label><input type="number" id="ac-dd-max-trades" step="1" min="1" value="6" /></div>
          <div class="rm-field"><label>Max Daily Losses</label><input type="number" id="ac-dd-max-losses" step="1" min="1" value="4" /></div>
          <div class="rm-field"><label>Min Trades for WR</label><input type="number" id="ac-dd-min-trades-wr" step="1" min="1" value="5" /></div>
          <div class="rm-field"><label>Min Win Rate (%)</label><input type="number" id="ac-dd-min-wr" step="any" min="0" max="100" value="40" /></div>
        </div>
        <div class="pt-3 border-t border-slate-200 flex flex-col sm:flex-row sm:items-end justify-between gap-3">
          <div class="rm-field w-full sm:max-w-xs">
            <label>Universal D1 Daily Bias (All Instruments)</label>
            <select id="ac-bias-mode" class="bt-select">
              <option value="enforce" selected>ICT D1 Daily Bias (Filter Counter-Bias)</option>
              <option value="monitor">ICT D1 Daily Bias (Monitor Only)</option>
              <option value="none">Off</option>
            </select>
          </div>
          <span class="pill pill-indigo self-start sm:self-end">PDH/PDL · D1 BSL/SSL · Zero Lookahead</span>
        </div>
      </div>

      <!-- STEP 4 -->
      <div class="ac-step-pane hidden space-y-4" data-ac-pane="4">
        <div class="grid grid-cols-1 md:grid-cols-2 gap-3.5 items-end">
          <div class="rm-field">
            <label>Strategy Blueprint</label>
            <select id="ac-strategy-select" class="bt-select"></select>
          </div>
          <div class="rm-field">
            <label>Live Tracking Market Analysis Template</label>
            <select id="ac-market-analysis-select" class="bt-select"></select>
          </div>
        </div>
        <div id="ac-strategy-fields" class="grid grid-cols-2 md:grid-cols-3 gap-3"></div>
        <div id="ac-review-strip" class="rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2.5 text-xs text-slate-700 font-medium"></div>
      </div>

      <div id="ac-submit-loader" class="bt-running-banner hidden">
        <span class="bt-spinner"></span>
        <span>Starting Live Algo Client on Laptop VPS MetaTrader 5...</span>
      </div>

      <div class="flex items-center justify-between gap-3 pt-4 border-t border-slate-100">
        <button type="button" id="btn-ac-prev" class="hidden px-4 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700">&larr; Back</button>
        <div class="flex items-center gap-2 ml-auto">
          <button type="button" id="btn-ac-next" class="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-xs font-semibold text-white shadow-sm">Next Step &rarr;</button>
          <button type="submit" id="btn-ac-submit" class="hidden px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-xs font-semibold text-white shadow-sm">Create &amp; Start Algo Client</button>
        </div>
      </div>
    </form>
  </section>

  <!-- VIEW 3: LIVE SUPERVISION DASHBOARD (TABBED INSTITUTIONAL VIEW, 3s POLL) -->
  <section id="ac-detail-view" class="space-y-4 hidden">

    <!-- Pinned Supervision Header & Action Controls -->
    <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5 space-y-3.5">
      <div class="flex flex-col xl:flex-row xl:items-start xl:justify-between gap-3.5">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <h3 id="ac-sup-title" class="text-base sm:text-lg font-extrabold tracking-tight text-slate-900">—</h3>
            <span id="ac-sup-status-pill" class="pill pill-emerald">—</span>
            <span id="ac-sup-mode-pill" class="pill pill-neutral">—</span>
            <span id="ac-sup-magic-pill" class="inline-flex items-center px-2 py-0.5 rounded-md bg-slate-100 border border-slate-200 text-[11px] font-mono font-semibold text-slate-700">Magic #—</span>
          </div>
          <p id="ac-sup-meta" class="text-xs text-slate-500 font-mono mt-1.5 leading-relaxed">—</p>
        </div>

        <div class="flex flex-wrap items-center gap-1.5 sm:gap-2 shrink-0" id="ac-sup-controls">
          <button type="button" id="btn-ac-pause" class="px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-amber-50 hover:border-amber-300 hover:text-amber-800 text-xs font-semibold text-slate-700 transition-colors">Pause</button>
          <button type="button" id="btn-ac-resume" class="hidden px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-xs font-semibold text-white shadow-sm transition-colors">Resume</button>
          <button type="button" id="btn-ac-stop" class="px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-rose-50 hover:border-rose-300 hover:text-rose-700 text-xs font-semibold text-slate-700 transition-colors">Stop</button>
          <button type="button" id="btn-ac-force-close" class="hidden px-3 py-1.5 rounded-lg bg-rose-50 border border-rose-200 hover:bg-rose-100 text-xs font-bold text-rose-700 transition-colors">Force Close Open Trades</button>
          <button type="button" id="btn-ac-rollover" class="hidden px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-xs font-semibold text-white shadow-sm transition-colors">Manual Rollover</button>
          <button type="button" id="btn-ac-edit-cfg" class="px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition-colors">Edit Config</button>
          <button type="button" id="btn-ac-excel" class="px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition-colors">Export Excel</button>
          <button type="button" id="btn-ac-export-json" class="px-3 py-1.5 rounded-lg border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-xs font-bold text-indigo-700 transition-colors" title="Export full backtest summary & day-by-day history for Strategy Info upload">⬇ Export JSON</button>
          <button type="button" id="btn-ac-delete" class="hidden px-3 py-1.5 rounded-lg bg-rose-50 border border-rose-200 hover:bg-rose-100 text-xs font-semibold text-rose-700 transition-colors">Delete</button>
          <button type="button" id="btn-ac-delete-restart" class="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-xs font-bold text-white shadow-sm transition-colors" title="Delete this client immediately and open the New Client form">Delete this &amp; start from new</button>
        </div>
      </div>

      <div class="rounded-xl bg-slate-50 border border-slate-200/80 px-3.5 py-2.5 text-[11px] sm:text-xs text-slate-600 leading-relaxed">
        <strong class="text-indigo-700">Historical Replay Lab:</strong> Runs the exact VPS Algo Engine (Strategy + 4-Step Risk + Daily Safeguard + Position Sizer + Live Tracking) on historical MT5 data with zero real orders.
      </div>

      <!-- Historical Replay Control Bar (Live across all 10 tabs) -->
      <div id="ac-replay-bar-home">
      <div id="ac-replay-bar" class="rounded-xl bg-slate-900 text-white px-3.5 py-3 space-y-2.5 shadow-sm">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-1.5">
            <button type="button" id="btn-ac-replay-back5" class="px-2 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-mono font-bold text-slate-200" title="Step back 5 bars">-5</button>
            <button type="button" id="btn-ac-replay-back1" class="px-2 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-mono font-bold text-slate-200" title="Step back 1 bar">-1</button>
            <button type="button" id="btn-ac-replay-play" class="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-600 text-slate-950 text-xs font-extrabold transition-colors">▶ Play</button>
            <button type="button" id="btn-ac-replay-step1" class="px-2 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-mono font-bold text-slate-100" title="Step forward 1 bar">+1</button>
            <button type="button" id="btn-ac-replay-step5" class="px-2 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-mono font-bold text-slate-100" title="Step forward 5 bars">+5</button>
            <button type="button" id="btn-ac-replay-next-event" class="px-2.5 py-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 text-xs font-bold text-white shadow-sm" title="Fast-forward to next POI Touch, MSS Break, Entry, Close, or Missed Trade">⚡ Next Event</button>
            <button type="button" id="btn-ac-replay-run-all" class="px-2.5 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-extrabold shadow-sm transition-colors" title="Run full historical backtest from start to end in one click to see complete results immediately">🚀 Full Backtest</button>
            <select id="ac-replay-speed" class="px-2 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-xs font-mono font-bold text-amber-300">
              <option value="1">1x</option>
              <option value="2" selected>2x</option>
              <option value="5">5x</option>
              <option value="10">10x</option>
              <option value="25">25x</option>
            </select>
            <button type="button" id="btn-ac-replay-reset" class="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-rose-900/60 border border-slate-700 text-xs font-semibold text-slate-300">↺ Reset</button>
          </div>
          <div class="flex flex-wrap items-center gap-2 text-[11px] font-mono">
            <span id="ac-replay-em-pill" class="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 font-bold">EntryMod: IDLE</span>
            <span id="ac-replay-clock" class="px-2 py-0.5 rounded bg-indigo-950 border border-indigo-700 text-indigo-200 font-bold">—</span>
            <span id="ac-replay-progress" class="text-slate-400">Bar 0 / 0 (0%)</span>
          </div>
        </div>
        <div class="flex items-center gap-2.5">
          <span id="ac-replay-range-lbl" class="text-[10px] font-mono text-slate-400 shrink-0">—</span>
          <input type="range" id="ac-replay-scrubber" min="0" max="100" value="0" class="flex-1 accent-indigo-500 cursor-pointer h-1.5" />
          <span id="ac-replay-status-lbl" class="text-[10px] font-mono font-bold uppercase tracking-wider text-amber-300 shrink-0">PAUSED</span>
        </div>
      </div>
      </div>

      <!-- Position Sizing Live Alert Banner -->
      <div id="ac-sizer-alert-banner" class="hidden rounded-xl bg-rose-50 border border-rose-200 px-3.5 py-3 text-rose-900">
        <div class="text-xs sm:text-sm font-bold text-rose-800">⚠️ Universal Position Sizer Alert — RISK_RANGE_NOT_MATCHED</div>
        <div id="ac-sizer-alert-detail" class="text-xs text-rose-700 mt-0.5 leading-relaxed">—</div>
      </div>
    </div>

    <!-- Central Asset Switcher Bar (Multi-Asset Clients Only — v10.1) -->
    <div id="ac-asset-switcher-bar" class="hidden bg-white rounded-2xl border border-indigo-200/90 shadow-sm px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2.5">
      <div class="flex items-center gap-2 shrink-0">
        <span class="inline-flex items-center px-2 py-0.5 rounded-md bg-indigo-600 text-white text-[10px] font-bold uppercase tracking-wider">Multi-Asset</span>
        <span class="text-xs font-bold text-slate-700">Asset View:</span>
      </div>
      <div id="ac-asset-switcher-pills" class="flex flex-wrap items-center gap-1.5 flex-1"></div>
    </div>

    <!-- Supervision 9-Tab Bar (Desktop Clean Strip + Mobile Smooth Horizontal Scroll) -->
    <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-1.5">
      <div id="ac-sup-tabs" class="no-scrollbar flex items-center gap-1 overflow-x-auto" role="tablist" aria-label="Supervision Sections">
        <button type="button" class="ac-sup-tab active" data-ac-sup-tab="overview" role="tab">
          <span>Overview</span>
        </button>
        <button type="button" class="ac-sup-tab" data-ac-sup-tab="chart" role="tab">
          <span>Live Chart</span>
        </button>
        <button type="button" class="ac-sup-tab" data-ac-sup-tab="tracking" role="tab">
          <span class="inline-flex items-center gap-1.5"><span class="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>Live Tracking</span>
        </button>
        <button type="button" class="ac-sup-tab" data-ac-sup-tab="strategy" role="tab">
          <span>Strategy</span>
        </button>
        <button type="button" class="ac-sup-tab" data-ac-sup-tab="positions" role="tab">
          <span>Positions</span>
          <span id="ac-tab-badge-positions" class="ac-tab-badge hidden">0</span>
        </button>
        <button type="button" class="ac-sup-tab" data-ac-sup-tab="risk" role="tab">
          <span>Risk Management</span>
        </button>
        <button type="button" class="ac-sup-tab" data-ac-sup-tab="performance" role="tab">
          <span>Performance</span>
        </button>
        <button type="button" class="ac-sup-tab" data-ac-sup-tab="history" role="tab">
          <span>History</span>
          <span id="ac-tab-badge-history" class="ac-tab-badge hidden">0</span>
        </button>
        <button type="button" class="ac-sup-tab" data-ac-sup-tab="alerts" role="tab">
          <span>Alerts</span>
          <span id="ac-tab-badge-alerts" class="ac-tab-badge hidden">0</span>
        </button>
        <button type="button" class="ac-sup-tab" data-ac-sup-tab="missed" role="tab">
          <span>Missed Trades</span>
          <span id="ac-tab-badge-missed" class="ac-tab-badge ac-tab-badge-amber hidden">0</span>
        </button>
      </div>
    </div>

    <!-- TAB 1: OVERVIEW (KPI Cards: Valuation Balance, Net PnL, Risk Stage, Next Risk, Allocation, Daily Safeguard, Closed Perf, Missed Trades) -->
    <div data-ac-sup-pane="overview" class="space-y-4">
      <div id="ac-sup-kpis" class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3.5"></div>
      <!-- Multi-Asset Per-Asset Performance Breakdown Table (Shown in ALL Central Mode) -->
      <div id="ac-multi-per-asset-card" class="hidden bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
        <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 mb-3.5">
          <div>
            <h4 class="text-sm sm:text-[15px] font-bold text-slate-900 tracking-tight">Per-Asset Performance Breakdown</h4>
            <p class="text-xs text-slate-500 mt-0.5">Click any asset row to inspect its isolated Live Chart, MTF Tracking, Equity Curve &amp; Trades</p>
          </div>
          <span id="ac-multi-pool-badge" class="pill pill-indigo font-mono">Shared Pool</span>
        </div>
        <div class="overflow-x-auto rounded-xl border border-slate-200/80">
          <table class="noc-table w-full">
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Trades</th>
                <th>W / L</th>
                <th>Win Rate</th>
                <th>Realized PnL</th>
                <th>Floating PnL</th>
                <th>Profit Factor</th>
                <th>Open Pos</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody id="ac-multi-per-asset-tbody"></tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- TAB 2: LIVE CHART (Dedicated Clean Live MT5 Price & Indicator Chart with Entry/SL/TP Lines) -->
    <div data-ac-sup-pane="chart" class="hidden">
      <div id="ac-price-chart-card" class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
        <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mb-4">
          <div>
            <h4 class="text-sm sm:text-[15px] font-bold text-slate-900 tracking-tight">Live MT5 Price &amp; Strategy Indicators</h4>
            <p id="ac-price-chart-sub" class="text-xs text-slate-500 mt-0.5">Real MetaTrader 5 closed bars + live tick + Entry / SL / TP overlays (hover for crosshair)</p>
          </div>
          <div class="flex flex-wrap items-center gap-2.5">
            <span id="ac-live-price-pill" class="pill pill-indigo font-mono">Bid — / Ask —</span>
            <div id="ac-price-legend" class="bt-chart-legend"></div>
          </div>
        </div>
        <div id="ac-price-chart-wrap" class="relative w-full rounded-xl bg-slate-50/70 border border-slate-200/80 p-2 sm:p-3 overflow-x-auto">
          <svg id="ac-price-svg" class="w-full min-w-[540px] h-[290px] sm:h-[360px] block" viewBox="0 0 860 300" preserveAspectRatio="none"></svg>
          <div id="ac-price-tooltip" class="bt-chart-tooltip hidden"></div>
        </div>
      </div>
    </div>

    <!-- TAB 2B: LIVE TRACKING (Visual-Tester Style Candlestick + Market Structure + Liquidity + Strategy Overlay) -->
    <div data-ac-sup-pane="tracking" class="hidden space-y-3">
      <div id="ac-tracking-card" class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-3.5 sm:p-4 space-y-3">
        <!-- Replay bar mounts here automatically while Full Screen is ON -->
        <div id="ac-lt-fs-replay-slot" class="hidden"></div>
        <!-- Top Status + Pills -->
        <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-2.5 pb-2.5 border-b border-slate-100">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-[10px] font-bold uppercase tracking-widest text-indigo-600">Live Market Structure &amp; Strategy Tracking</span>
              <span id="ac-lt-bias-pill" class="pill pill-neutral text-[10px]">D1 Bias: —</span>
              <span id="ac-lt-price-pill" class="pill pill-indigo font-mono text-[10px]">Bid — / Ask —</span>
            </div>
            <div id="ac-lt-headline" class="text-xs sm:text-sm font-bold text-slate-900 mt-1 truncate">Waiting for live MTF market tracking telemetry...</div>
          </div>
          <div class="flex flex-wrap items-center gap-2 text-[11px] shrink-0">
            <label class="inline-flex items-center gap-1 cursor-pointer select-none px-2 py-1 rounded-lg bg-slate-50 border border-slate-200">
              <input type="checkbox" id="ac-lt-f-strat" checked class="accent-indigo-600" />
              <span class="font-semibold text-slate-700">Strategy Overlays</span>
            </label>
            <label class="inline-flex items-center gap-1 cursor-pointer select-none px-2 py-1 rounded-lg bg-slate-50 border border-slate-200">
              <input type="checkbox" id="ac-lt-f-trades" checked class="accent-indigo-600" />
              <span class="font-semibold text-slate-700">Trades</span>
            </label>
            <label class="inline-flex items-center gap-1 cursor-pointer select-none px-2 py-1 rounded-lg bg-slate-50 border border-slate-200" title="Show Trading Sessions (Asian, London, NY)">
              <input type="checkbox" id="ac-lt-f-kz" class="accent-indigo-600" />
              <span class="font-semibold text-slate-700">Sessions</span>
            </label>
            <button type="button" id="btn-ac-lt-split" class="px-2.5 py-1 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 font-semibold text-slate-600 transition-colors" title="Toggle Multi-Timeframe Split Rail">Split Mode: OFF</button>
            <button type="button" id="btn-ac-lt-fullscreen" class="px-2.5 py-1 rounded-lg border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 font-bold text-indigo-700 transition-colors" title="Toggle Full Screen (Esc to exit)">⛶ Full Screen</button>
            <button type="button" id="btn-ac-lt-reset" class="px-2.5 py-1 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 font-semibold text-slate-600">Reset Zoom</button>
          </div>
        </div>

        <!-- Visual-Tester Style Live Checks & Indicators HUD -->
        <div id="ac-lt-hud" class="flex flex-wrap items-center gap-1.5 text-[11px] bg-slate-50/90 border border-slate-200/80 rounded-xl px-2.5 py-2"></div>

        <!-- Interactive Multi-Timeframe Lightweight Charts Live Tracking (Main TF + optional Split MTF Side Rail) -->
        <div id="ac-lt-charts-row" class="flex flex-col lg:flex-row gap-3 items-stretch">
          <div id="ac-lt-main-wrap" class="relative flex-1 min-w-0 rounded-xl border border-slate-200 bg-white overflow-hidden flex flex-col">
            <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 bg-slate-50/90 border-b border-slate-100 text-[11px] font-mono shrink-0">
              <div class="flex flex-wrap items-center gap-2 min-w-0">
                <span id="ac-lt-main-tf-label" class="font-bold text-slate-700">PRIMARY CHART</span>
                <div id="ac-lt-tf-switcher" class="inline-flex items-center gap-1 bg-white border border-slate-200 rounded-lg p-0.5"></div>
              </div>
              <span id="ac-lt-main-close-label" class="text-slate-500">—</span>
            </div>
            <div id="ac-tracking-chart" class="w-full h-[540px]"></div>
          </div>
          <div id="ac-tracking-mtf-rail" class="hidden w-full lg:w-[36%] xl:w-[38%] shrink-0 flex flex-col gap-2 min-h-0">
            <div class="rounded-xl border border-dashed border-slate-200 bg-slate-50/60 p-4 text-center text-[11px] text-slate-400">
              Multi-Timeframe (M1 / H1 / D1) live panes load automatically with MTF telemetry...
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- TAB 3: STRATEGY (Live Strategy Status + Real-Time Gate Checklist + Market Brain) -->
    <div data-ac-sup-pane="strategy" class="hidden space-y-4">
      <div id="ac-live-strategy-card" class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5 space-y-4">
        <div class="flex flex-col md:flex-row md:items-start md:justify-between gap-3 pb-3.5 border-b border-slate-100">
          <div class="min-w-0">
            <div class="text-[10px] font-bold uppercase tracking-widest text-indigo-600">Live Strategy Status &amp; Real-Time Gate Checklist</div>
            <div id="ac-strat-headline" class="text-sm sm:text-base font-extrabold text-slate-900 mt-1">Connecting to live strategy telemetry...</div>
            <div id="ac-strat-waiting" class="text-xs text-slate-500 mt-0.5">Waiting for next 3s sync heartbeat</div>
          </div>
          <div class="flex flex-wrap items-center gap-2 shrink-0">
            <span id="ac-can-trade-pill" class="pill pill-neutral">Can Trade: —</span>
            <span id="ac-next-candle-pill" class="pill pill-indigo font-mono">Next Candle: —</span>
          </div>
        </div>

        <div id="ac-sizing-band-bar" class="ac-sizing-band-bar">
          <span id="ac-sizing-band-pill" class="pill pill-neutral">Lot Sizing in Band: —</span>
          <span id="ac-sizing-band-detail" class="ac-sizing-band-detail">Evaluating live ATR stop-loss against Universal Position Sizer...</span>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3" id="ac-gates-grid"></div>
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3" id="ac-strat-checks-strip"></div>
      </div>

      <!-- Live Strategy & Market Brain -->
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
        <div class="flex items-center justify-between gap-3 mb-3.5">
          <div>
            <h4 class="text-sm sm:text-[15px] font-bold text-slate-900 tracking-tight">Live Strategy &amp; Market Brain</h4>
            <p class="text-xs text-slate-500 mt-0.5">Latest closed candle indicators, live spread guard &amp; last engine decision</p>
          </div>
          <span id="ac-brain-trend-pill" class="pill pill-neutral shrink-0">—</span>
        </div>
        <div id="ac-brain-grid" class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3"></div>
      </div>
    </div>

    <!-- TAB 4: POSITIONS (Live Open MT5 Positions) -->
    <div data-ac-sup-pane="positions" class="hidden">
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
        <div class="mb-3.5">
          <h4 class="text-sm sm:text-[15px] font-bold text-slate-900 tracking-tight">Live Open MT5 Positions (Isolated by Magic Number)</h4>
          <p id="ac-open-sub" class="text-xs text-slate-500 font-mono mt-0.5">Real-time floating PnL &amp; committed open risk</p>
        </div>
        <div class="overflow-x-auto rounded-xl border border-slate-200/80">
          <table class="noc-table w-full">
            <thead>
              <tr>
                <th>Ticket</th>
                <th>Direction</th>
                <th>Lot</th>
                <th>Entry</th>
                <th>Live Price</th>
                <th>SL</th>
                <th>TP</th>
                <th>Committed Risk</th>
                <th>Floating PnL</th>
                <th>Snap</th>
              </tr>
            </thead>
            <tbody id="ac-open-tbody">
              <tr><td colspan="10" class="empty-cell">No open positions</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- TAB 5: RISK MANAGEMENT (Complete Broad 4-Step Dynamic Panel + Ladders) -->
    <div data-ac-sup-pane="risk" class="hidden">
      <div id="ac-risk-panel-card" class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5 space-y-4">
        <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div>
            <h4 class="text-sm sm:text-[15px] font-bold text-slate-900 tracking-tight">Live Risk Management — 4-Step Dynamic Overview</h4>
            <p class="text-xs text-slate-500 mt-0.5">Real-time balance isolation, effective risk after open trades, Floor-to-Target progress &amp; active ladder step</p>
          </div>
          <div class="flex flex-wrap items-center gap-2 shrink-0">
            <span id="ac-risk-active-badge" class="pill pill-indigo">Stage: —</span>
            <span id="ac-risk-cycle-pill" class="pill pill-neutral font-mono">Cycle #1</span>
          </div>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-3 gap-3.5" id="ac-risk-metrics-grid"></div>

        <!-- Visual Floor-to-Target Progress Bar -->
        <div class="rounded-xl bg-slate-50/90 border border-slate-200/80 p-3.5 sm:p-4">
          <div class="ac-ft-labels text-xs font-mono">
            <span id="ac-ft-floor-lbl">Floor: —</span>
            <span id="ac-ft-base-lbl">Base: —</span>
            <span id="ac-ft-target-lbl">Target: —</span>
          </div>
          <div class="ac-ft-track my-2.5">
            <div class="ac-ft-mid-mark"></div>
            <div id="ac-ft-fill" class="ac-ft-fill" style="left:50%;width:0%;"></div>
            <div id="ac-ft-dot" class="ac-ft-dot" style="left:50%;"></div>
          </div>
          <div class="ac-ft-sub text-xs font-mono">
            <span id="ac-ft-cushion-floor">Above Floor: —</span>
            <span id="ac-ft-rem-target">To Target: —</span>
          </div>
        </div>

        <!-- Side-by-Side 4-Step Profit Scaling & Drawdown Defense Ladders -->
        <div class="grid grid-cols-1 xl:grid-cols-2 gap-4">
          <div class="rounded-xl border border-slate-200/90 bg-white overflow-hidden">
            <div class="flex items-center justify-between gap-2 px-3.5 py-2.5 bg-emerald-50/60 border-b border-slate-200/80">
              <div class="flex items-center gap-2 text-xs font-bold text-slate-800">
                <span class="w-2 h-2 rounded-full bg-emerald-500"></span>Profit Scaling Ladder (Steps 1–4)
              </div>
              <span class="pill pill-emerald">min &le; bal &lt; max</span>
            </div>
            <div class="overflow-x-auto">
              <table class="noc-table w-full">
                <thead><tr><th>Step</th><th>Balance Range</th><th>Cushion</th><th>Risk</th><th>Reward</th><th>Status</th></tr></thead>
                <tbody id="ac-live-profit-ladder"></tbody>
              </table>
            </div>
          </div>
          <div class="rounded-xl border border-slate-200/90 bg-white overflow-hidden">
            <div class="flex items-center justify-between gap-2 px-3.5 py-2.5 bg-amber-50/60 border-b border-slate-200/80">
              <div class="flex items-center gap-2 text-xs font-bold text-slate-800">
                <span class="w-2 h-2 rounded-full bg-amber-500"></span>Drawdown Defense Ladder (Steps 1–4)
              </div>
              <span class="pill pill-amber">min &lt; bal &le; max</span>
            </div>
            <div class="overflow-x-auto">
              <table class="noc-table w-full">
                <thead><tr><th>Step</th><th>Balance Range</th><th>Cushion</th><th>Risk</th><th>Reward</th><th>Status</th></tr></thead>
                <tbody id="ac-live-dd-ladder"></tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- TAB 6: STRATEGY PERFORMANCE (Live Equity Curve SVG) -->
    <div data-ac-sup-pane="performance" class="hidden">
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
        <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 mb-4">
          <div>
            <h4 class="text-sm sm:text-[15px] font-bold text-slate-900 tracking-tight">Strategy Performance — Live Equity Curve</h4>
            <p class="text-xs text-slate-500 mt-0.5">Reconciled trade-by-trade MT5 deals (hover dots for trade PnL &amp; stage)</p>
          </div>
          <div class="bt-chart-legend">
            <span><i class="dot dot-emerald"></i>Win</span>
            <span><i class="dot dot-rose"></i>Loss</span>
            <span><i class="dot dot-indigo"></i>Equity</span>
          </div>
        </div>
        <div id="ac-equity-chart-wrap" class="relative w-full rounded-xl bg-slate-50/70 border border-slate-200/80 p-2 sm:p-3 overflow-x-auto">
          <svg id="ac-equity-svg" class="w-full min-w-[520px] h-[270px] sm:h-[320px] block" viewBox="0 0 820 280" preserveAspectRatio="none"></svg>
          <div id="ac-chart-tooltip" class="bt-chart-tooltip hidden"></div>
        </div>
      </div>
    </div>

    <!-- TAB 7: HISTORY (Reconciled Live Trade History) -->
    <div data-ac-sup-pane="history" class="hidden">
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
        <div class="mb-3.5">
          <h4 class="text-sm sm:text-[15px] font-bold text-slate-900 tracking-tight">Reconciled Live Trade History</h4>
          <p class="text-xs text-slate-500 mt-0.5">Idempotent closed MT5 deals isolated by this client's Magic Number</p>
        </div>
        <div class="overflow-x-auto rounded-xl border border-slate-200/80 max-h-[540px] overflow-y-auto">
          <table class="noc-table w-full">
            <thead>
              <tr>
                <th>Deal #</th>
                <th>Closed (BDT)</th>
                <th>Side</th>
                <th>Lot</th>
                <th>Entry / Exit</th>
                <th>Stage</th>
                <th>PnL</th>
                <th>Bal After</th>
                <th>Snap</th>
              </tr>
            </thead>
            <tbody id="ac-trades-tbody">
              <tr><td colspan="9" class="empty-cell">No closed trades yet</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- TAB 8: ALERTS (Live Decision & Alert Log) -->
    <div data-ac-sup-pane="alerts" class="hidden">
      <div class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
        <div class="mb-3.5">
          <h4 class="text-sm sm:text-[15px] font-bold text-slate-900 tracking-tight">Live Decision &amp; Alert Log</h4>
          <p class="text-xs text-slate-500 mt-0.5">Real-time execution decisions, risk alerts, safeguard pauses &amp; engine events</p>
        </div>
        <div id="ac-events-list" class="space-y-2 max-h-[540px] overflow-y-auto pr-1"></div>
      </div>
    </div>

    <!-- TAB 9: MISSED TRADES (Missed Trades & Causes Audit) -->
    <div data-ac-sup-pane="missed" class="hidden">
      <div id="ac-missed-trades-card" class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5 space-y-3.5">
        <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5">
          <div>
            <h4 class="text-sm sm:text-[15px] font-bold text-slate-900 tracking-tight">Missed Trades &amp; Causes Audit</h4>
            <p id="ac-missed-sub" class="text-xs text-slate-500 mt-0.5">Read-only audit of BUY/SELL setups skipped due to VPS offline/sleep, risk band, safeguard, spread, or open cap</p>
          </div>
          <span id="ac-missed-count-pill" class="pill pill-neutral shrink-0 self-start sm:self-center">0 Missed</span>
        </div>
        <div id="ac-missed-breakdown" class="flex flex-wrap items-center gap-2"></div>
        <div class="overflow-x-auto rounded-xl border border-slate-200/80 max-h-[520px] overflow-y-auto">
          <table class="noc-table w-full">
            <thead>
              <tr>
                <th>Candle Time (BDT)</th>
                <th>Direction</th>
                <th>Signal / SL / TP</th>
                <th>Cause</th>
                <th>Reason Detail</th>
              </tr>
            </thead>
            <tbody id="ac-missed-tbody">
              <tr><td colspan="5" class="empty-cell">No missed trades recorded</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

  </section>
</div>
