<?php declare(strict_types=1); ?>
<div id="tab-daily-drawdown" class="space-y-5<?= ($activeTab === 'daily-drawdown' ? '' : ' hidden') ?>">
  <section class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-4 sm:p-5">
    <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
      <div>
        <h2 class="text-base sm:text-lg font-extrabold tracking-tight text-slate-900">Daily Drawdown Guards</h2>
        <p class="text-xs sm:text-[13px] text-slate-500 mt-0.5">
          Production daily circuit breakers synced automatically from Laptop VPS (<code class="px-1.5 py-0.5 rounded bg-slate-100 text-indigo-700 font-mono text-[11px]">quant/daily_drawdown/</code>)
        </p>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <span id="dd-count-pill" class="pill pill-indigo">Syncing...</span>
        <button type="button" id="btn-refresh-daily-drawdown" class="px-3 py-1.5 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition-colors">Refresh</button>
      </div>
    </div>
  </section>

  <section id="daily-drawdown-loading" class="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-5 hidden">
    <div class="skeleton skel-headline"></div>
    <div class="skeleton skel-sub mb-4"></div>
    <div class="grid grid-cols-2 sm:grid-cols-5 gap-3">
      <div class="skeleton skel-input"></div>
      <div class="skeleton skel-input"></div>
      <div class="skeleton skel-input"></div>
      <div class="skeleton skel-input"></div>
      <div class="skeleton skel-input"></div>
    </div>
  </section>

  <div id="daily-drawdown-list" class="space-y-4"></div>
</div>
