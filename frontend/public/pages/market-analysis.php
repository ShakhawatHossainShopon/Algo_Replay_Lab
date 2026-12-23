<?php declare(strict_types=1); ?>
<div id="tab-market-analysis" class="space-y-4<?= ($activeTab === 'market-analysis' ? '' : ' hidden') ?>">
  <section class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
    <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
      <div>
        <h2 class="text-base sm:text-lg font-extrabold tracking-tight text-slate-900">Market Analysis &amp; Indicators</h2>
        <p class="text-xs sm:text-[13px] text-slate-500 mt-0.5">
          Drawing &amp; Structure Templates synced from Laptop VPS (<code class="px-1.5 py-0.5 rounded bg-slate-100 text-indigo-700 font-mono text-[11px]">quant/indicators/</code>) — overlaid live inside Algo Client <strong>Live Tracking</strong>
        </p>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <span id="ma-count-pill" class="pill pill-indigo">Syncing...</span>
        <button type="button" id="btn-refresh-market-analysis" class="px-3 py-1.5 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition-colors">Refresh</button>
      </div>
    </div>
  </section>

  <section id="market-analysis-loading" class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-5 hidden">
    <div class="skeleton skel-headline"></div>
    <div class="skeleton skel-sub mb-4"></div>
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
      <div class="skeleton skel-input"></div>
      <div class="skeleton skel-input"></div>
    </div>
  </section>

  <!-- Asset Type Filter & Live Asset Condition Scanner -->
  <section class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5 space-y-3.5">
    <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5">
      <div>
        <h3 class="text-sm sm:text-base font-extrabold text-slate-900">Asset Scanner &amp; Type Filter</h3>
        <p class="text-[11px] text-slate-500 mt-0.5">Filter MT5 assets by category and click any asset to inspect its live condition</p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <input id="ma-asset-search" type="text" placeholder="Search symbol (e.g. XAU, BTC, EUR)..." class="w-48 sm:w-56 px-3 py-1.5 rounded-xl border border-slate-200 bg-slate-50 text-xs font-mono text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500" />
        <span id="ma-asset-count-pill" class="px-2.5 py-1 rounded-full bg-slate-100 border border-slate-200 font-mono text-[10px] font-bold text-slate-600">0 Assets</span>
      </div>
    </div>

    <div id="ma-asset-type-tabs" class="flex flex-wrap items-center gap-1.5">
      <button type="button" data-ma-asset-type="ALL" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-slate-900 text-white transition">All</button>
      <button type="button" data-ma-asset-type="FOREX" class="px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 text-slate-700 hover:bg-slate-200 transition">Forex</button>
      <button type="button" data-ma-asset-type="METALS" class="px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 text-slate-700 hover:bg-slate-200 transition">Metals</button>
      <button type="button" data-ma-asset-type="CRYPTO" class="px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 text-slate-700 hover:bg-slate-200 transition">Crypto</button>
      <button type="button" data-ma-asset-type="INDICES" class="px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 text-slate-700 hover:bg-slate-200 transition">Indices</button>
      <button type="button" data-ma-asset-type="OTHER" class="px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 text-slate-700 hover:bg-slate-200 transition">Commodities / Other</button>
    </div>

    <div id="ma-asset-list" class="flex flex-wrap gap-1.5 max-h-56 overflow-y-auto p-1">
      <div class="text-xs font-mono text-slate-400 py-2">Loading MT5 assets...</div>
    </div>

    <div id="ma-asset-detail" class="hidden rounded-xl border border-indigo-200/80 bg-indigo-50/40 p-3.5"></div>
  </section>

  <div id="market-analysis-list"></div>
</div>
