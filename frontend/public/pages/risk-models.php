<?php declare(strict_types=1); ?>
<div id="tab-risk-models" class="space-y-5<?= ($activeTab === 'risk-models' ? '' : ' hidden') ?>">
  <section class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
    <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
      <div>
        <h2 class="text-base sm:text-lg font-extrabold tracking-tight text-slate-900">Risk Management Models</h2>
        <p class="text-xs sm:text-[13px] text-slate-500 mt-0.5">
          Production risk models synced automatically from Laptop VPS (<code class="px-1.5 py-0.5 rounded bg-slate-100 text-indigo-700 font-mono text-[11px]">quant/risk_management_model/</code>)
        </p>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <span id="rm-count-pill" class="pill pill-indigo">Syncing...</span>
        <button type="button" id="btn-refresh-risk-models" class="px-3 py-1.5 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition-colors">Refresh</button>
      </div>
    </div>
  </section>

  <!-- Shimmer Loading State for Risk Models -->
  <section id="risk-models-loading" class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-5 hidden">
    <div class="skeleton skel-headline"></div>
    <div class="skeleton skel-sub mb-4"></div>
    <div class="grid grid-cols-2 sm:grid-cols-5 gap-3 mb-4">
      <div class="skeleton skel-input"></div>
      <div class="skeleton skel-input"></div>
      <div class="skeleton skel-input"></div>
      <div class="skeleton skel-input"></div>
      <div class="skeleton skel-input"></div>
    </div>
    <div class="skeleton skel-row"></div>
    <div class="skeleton skel-row"></div>
    <div class="skeleton skel-row"></div>
  </section>

  <!-- Discovered Risk Model Cards -->
  <div id="risk-models-list" class="space-y-4"></div>

  <!-- Standalone Universal Position Sizer Section -->
  <section class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
    <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
      <div>
        <h2 class="text-base sm:text-lg font-extrabold tracking-tight text-slate-900">Universal Position Sizer</h2>
        <p class="text-xs sm:text-[13px] text-slate-500 mt-0.5">
          Standalone MT5 lot-sizing engine synced from <code class="px-1.5 py-0.5 rounded bg-slate-100 text-indigo-700 font-mono text-[11px]">quant/position_sizing/</code> (applies across all Risk Models &amp; MT5 assets)
        </p>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <span id="ps-count-pill" class="pill pill-indigo">Syncing...</span>
        <button type="button" id="btn-refresh-position-sizers" class="px-3 py-1.5 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition-colors">Refresh</button>
      </div>
    </div>
  </section>

  <section id="position-sizers-loading" class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-5 hidden">
    <div class="skeleton skel-headline"></div>
    <div class="skeleton skel-sub mb-3"></div>
    <div class="skeleton skel-row"></div>
  </section>

  <div id="position-sizers-list" class="space-y-4"></div>
</div>
