<?php declare(strict_types=1); ?>
<div id="tab-algo-analytics" class="space-y-4 max-w-full overflow-x-hidden<?= ($activeTab === 'algo-analytics' ? '' : ' hidden') ?>">

  <!-- Header & Controls -->
  <section class="bg-white rounded-xl border border-slate-200/90 shadow-xs p-4 sm:p-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-sm sm:text-base font-extrabold tracking-tight text-slate-900">Algo Analytics &amp; Performance</h2>
          <span id="aa-active-badge" class="px-2 py-0.5 rounded bg-indigo-50 border border-indigo-200 font-mono text-[10px] font-bold text-indigo-700">0 Running</span>
          <span id="aa-last-updated" class="text-[11px] font-mono text-slate-500">Syncing…</span>
        </div>
        <p class="text-xs text-slate-500 mt-0.5">Per-Algo Leaderboard, Strategy &amp; Symbol Breakdown, Win Rate, Profit Factor &amp; Cumulative PnL Curve</p>
      </div>
      <div class="flex flex-wrap items-center gap-2 shrink-0">
        <select id="aa-filter-status" class="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-semibold text-slate-700">
          <option value="ALL">All Algos</option>
          <option value="RUNNING">Running Only</option>
          <option value="PAUSED">Paused Only</option>
          <option value="STOPPED">Stopped Only</option>
        </select>
        <select id="aa-sort-by" class="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-semibold text-slate-700">
          <option value="net_pnl">Sort: Net PnL</option>
          <option value="roi_pct">Sort: ROI %</option>
          <option value="win_rate_pct">Sort: Win Rate</option>
          <option value="profit_factor">Sort: Profit Factor</option>
          <option value="total_trades">Sort: Trades</option>
        </select>
        <button type="button" id="btn-aa-refresh" class="px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700">Refresh</button>
      </div>
    </div>
  </section>

  <!-- 4 Summary KPI Cards -->
  <div id="aa-kpi-cards" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
    <div class="bg-white rounded-xl border border-slate-200/90 p-4 font-mono text-slate-400">Loading Algo analytics…</div>
  </div>

  <!-- Charts Row: Capital Donut + Per-Algo PnL Bars | Cumulative Equity Curve -->
  <div class="grid grid-cols-1 lg:grid-cols-12 gap-4">
    <section class="lg:col-span-5 bg-white rounded-xl border border-slate-200/90 shadow-xs overflow-hidden">
      <div class="px-4 py-3 border-b border-slate-100 bg-slate-50/70">
        <h3 class="text-xs sm:text-sm font-extrabold text-slate-900">Algo Capital Split &amp; Net PnL Comparison</h3>
      </div>
      <div class="p-4 grid grid-cols-1 sm:grid-cols-12 gap-3 items-center">
        <div class="sm:col-span-5 flex justify-center">
          <div id="aa-capital-donut" class="w-36 h-36"></div>
        </div>
        <div id="aa-pnl-bars" class="sm:col-span-7 space-y-2.5 text-xs font-mono">Loading…</div>
      </div>
    </section>

    <section class="lg:col-span-7 bg-white rounded-xl border border-slate-200/90 shadow-xs overflow-hidden">
      <div class="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-slate-100 bg-slate-50/70">
        <h3 id="aa-curve-title" class="text-xs sm:text-sm font-extrabold text-slate-900">Combined Algo Cumulative PnL Curve</h3>
        <button type="button" id="btn-aa-curve-all" class="px-2 py-0.5 rounded bg-indigo-50 border border-indigo-200 text-[10px] font-bold text-indigo-700 hover:bg-indigo-100">Combined All</button>
      </div>
      <div id="aa-curve-chart" class="p-3 w-full h-[230px]"></div>
    </section>
  </div>

  <!-- Breakdown by Strategy & Breakdown by Market/Symbol -->
  <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
    <section class="bg-white rounded-xl border border-slate-200/90 shadow-xs overflow-hidden">
      <div class="px-4 py-3 border-b border-slate-100 bg-slate-50/70">
        <h3 class="text-xs sm:text-sm font-extrabold text-slate-900">Performance by Strategy</h3>
      </div>
      <div id="aa-by-strategy" class="p-4 space-y-2.5 text-xs font-mono text-slate-400">Loading…</div>
    </section>

    <section class="bg-white rounded-xl border border-slate-200/90 shadow-xs overflow-hidden">
      <div class="px-4 py-3 border-b border-slate-100 bg-slate-50/70">
        <h3 class="text-xs sm:text-sm font-extrabold text-slate-900">Performance by Symbol / Market</h3>
      </div>
      <div id="aa-by-symbol" class="p-4 space-y-2.5 text-xs font-mono text-slate-400">Loading…</div>
    </section>
  </div>

  <!-- Per-Algo Performance Leaderboard -->
  <section class="bg-white rounded-xl border border-slate-200/90 shadow-xs overflow-hidden">
    <div class="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-slate-100 bg-slate-50/70">
      <div>
        <h3 class="text-xs sm:text-sm font-extrabold text-slate-900">Per-Algo Performance Leaderboard</h3>
        <p class="text-[11px] text-slate-500 mt-0.5">Click "Curve" on any Algo to inspect its individual equity curve above</p>
      </div>
      <span id="aa-table-count" class="px-2 py-0.5 rounded bg-slate-100 font-mono text-[10px] font-bold text-slate-700">0 Algos</span>
    </div>
    <div id="aa-leaderboard" class="p-4 overflow-x-auto text-xs font-mono text-slate-400">
      Loading Algo leaderboard…
    </div>
  </section>

  <!-- Recent Closed Trades Across All Algos -->
  <section class="bg-white rounded-xl border border-slate-200/90 shadow-xs overflow-hidden">
    <div class="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-slate-100 bg-slate-50/70">
      <h3 class="text-xs sm:text-sm font-extrabold text-slate-900">Recent Closed Algo Trades (All Clients)</h3>
      <span id="aa-trades-count" class="px-2 py-0.5 rounded bg-slate-100 font-mono text-[10px] font-bold text-slate-700">0 Trades</span>
    </div>
    <div id="aa-recent-trades" class="p-4 overflow-x-auto text-xs font-mono text-slate-400">
      No closed algo trades recorded yet.
    </div>
  </section>

</div>
