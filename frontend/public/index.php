<?php
declare(strict_types=1);

$validTabs = [
    'algo-clients'    => 'Algo Clients (Replay)',
    'algo-analytics'  => 'Algo Analytics',
    'strategies'      => 'Strategies (Blueprints)',
    'market-analysis' => 'Market Analysis (Indicators)',
    'risk-models'     => 'Risk Models (Blueprints)',
    'daily-drawdown'  => 'Daily Drawdown (Blueprints)',
    'entry-module'    => 'Entry Module Rules',
];

$rawPage = strtolower(trim((string)($_GET['page'] ?? ''), '/ '));
$activeTab = isset($validTabs[$rawPage]) ? $rawPage : 'algo-clients';
$activeTitle = $validTabs[$activeTab];
$navCls = static fn(string $tab): string => $activeTab === $tab ? ' active' : '';
?><!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title><?= htmlspecialchars($activeTitle, ENT_QUOTES, 'UTF-8') ?> — Algo Replay Lab</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&display=swap" rel="stylesheet" />
  <script src="https://cdn.tailwindcss.com"></script>
  <script>
    tailwind.config = {
      theme: {
        extend: {
          fontFamily: {
            sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
            mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
          },
        },
      },
    };
  </script>
  <link rel="stylesheet" href="./assets/style.css?v=2" />
</head>
<body class="bg-slate-50 text-slate-900 antialiased selection:bg-indigo-100 selection:text-indigo-900" data-initial-tab="<?= htmlspecialchars($activeTab, ENT_QUOTES, 'UTF-8') ?>">

  <!-- Desktop Sidebar -->
  <aside class="desktop-sidebar fixed inset-y-0 left-0 w-64 flex-col bg-white border-r border-slate-200/90 z-30 shadow-[1px_0_0_rgba(15,23,42,0.03)]">
    <div class="px-5 py-4 border-b border-slate-200/80">
      <div class="flex items-center gap-3">
        <div class="w-9 h-9 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-sm shrink-0">
          <svg class="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
            <path stroke-linecap="round" stroke-linejoin="round" d="M5.25 5.653c0-.856.917-1.398 1.667-.986l11.54 6.348a1.125 1.125 0 010 1.971l-11.54 6.347a1.125 1.125 0 01-1.667-.985V5.653z" />
          </svg>
        </div>
        <div class="min-w-0">
          <div class="flex items-center gap-1.5">
            <span class="text-[14px] font-extrabold tracking-tight text-slate-900 truncate">ALGO REPLAY LAB</span>
            <span class="px-1.5 py-0.5 rounded bg-emerald-50 border border-emerald-200 font-mono text-[9px] font-bold text-emerald-700">SIM</span>
          </div>
          <div class="text-[11px] font-mono font-medium text-slate-500 truncate">VPS Algo Engine · Local Replay</div>
        </div>
      </div>
    </div>

    <nav class="flex-1 overflow-y-auto px-3 py-4 space-y-5">
      <div>
        <div class="px-3 mb-1.5 text-[10px] font-bold uppercase tracking-widest text-slate-400">Algo Engine Replay</div>
        <div class="space-y-1">
          <button type="button" class="tw-nav-item<?= $navCls('algo-clients') ?> w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900 border border-transparent text-left" data-tab="algo-clients">
            <svg class="w-4 h-4 text-slate-400 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M5.25 5.653c0-.856.917-1.398 1.667-.986l11.54 6.348a1.125 1.125 0 010 1.971l-11.54 6.347a1.125 1.125 0 01-1.667-.985V5.653z" /></svg>
            <span>Algo Clients (Replay)</span>
          </button>
          <button type="button" class="tw-nav-item<?= $navCls('algo-analytics') ?> w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900 border border-transparent text-left" data-tab="algo-analytics">
            <svg class="w-4 h-4 text-slate-400 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M3 13.125C3 12.504 3.504 12 4.125 12h2.25c.621 0 1.125.504 1.125 1.125v6.75C7.5 20.496 6.996 21 6.375 21h-2.25A1.125 1.125 0 013 19.875v-6.75zM9.75 8.625c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125v11.25c0 .621-.504 1.125-1.125 1.125h-2.25a1.125 1.125 0 01-1.125-1.125V8.625zM16.5 4.125c0-.621.504-1.125 1.125-1.125h2.25C20.496 3 21 3.504 21 4.125v15.75c0 .621-.504 1.125-1.125 1.125h-2.25a1.125 1.125 0 01-1.125-1.125V4.125z" /></svg>
            <span>Algo Analytics</span>
          </button>
        </div>
      </div>

      <div>
        <div class="px-3 mb-1.5 text-[10px] font-bold uppercase tracking-widest text-slate-400">Blueprints &amp; Modules</div>
        <div class="space-y-1">
          <button type="button" class="tw-nav-item<?= $navCls('strategies') ?> w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900 border border-transparent text-left" data-tab="strategies">
            <svg class="w-4 h-4 text-slate-400 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M3.75 13.5l10.5-11.25L12 10.5h8.25L9.75 21.75 12 13.5H3.75z" /></svg>
            <span>Strategies</span>
          </button>
          <button type="button" class="tw-nav-item<?= $navCls('entry-module') ?> w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900 border border-transparent text-left" data-tab="entry-module">
            <svg class="w-4 h-4 text-slate-400 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" /></svg>
            <span>Entry Module Rules</span>
          </button>
          <button type="button" class="tw-nav-item<?= $navCls('market-analysis') ?> w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900 border border-transparent text-left" data-tab="market-analysis">
            <svg class="w-4 h-4 text-slate-400 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M2.25 18L9 11.25l4.306 4.307a11.95 11.95 0 015.814-5.519l2.74-1.22" /></svg>
            <span>Market Analysis</span>
          </button>
          <button type="button" class="tw-nav-item<?= $navCls('risk-models') ?> w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900 border border-transparent text-left" data-tab="risk-models">
            <svg class="w-4 h-4 text-slate-400 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M9 12.75L11.25 15 15 9.75m-3-7.036A11.959 11.959 0 013.598 6 11.99 11.99 0 003 9.749c0 5.592 3.824 10.29 9 11.623 5.176-1.332 9-6.03 9-11.622 0-1.31-.21-2.571-.598-3.751h-.152c-3.196 0-6.1-1.248-8.25-3.285z" /></svg>
            <span>Risk Models</span>
          </button>
          <button type="button" class="tw-nav-item<?= $navCls('daily-drawdown') ?> w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900 border border-transparent text-left" data-tab="daily-drawdown">
            <svg class="w-4 h-4 text-slate-400 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z" /></svg>
            <span>Daily Drawdown</span>
          </button>
          <a href="./ai-prompt.html" target="_blank" class="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-semibold text-indigo-700 bg-indigo-50/70 hover:bg-indigo-100 border border-indigo-200/70 text-left mt-2">
            <svg class="w-4 h-4 text-indigo-600 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M8.625 9.75a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0H8.25m4.125 0a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0H12m4.125 0a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0h-.375m-13.5 3.01c0 1.6 1.123 2.994 2.707 3.227 1.087.16 2.185.283 3.293.369V21l4.184-4.183a1.14 1.14 0 01.778-.332 48.294 48.294 0 005.83-.498c1.585-.233 2.708-1.626 2.708-3.228V6.741c0-1.602-1.123-2.995-2.707-3.228A48.394 48.394 0 0012 3c-2.392 0-4.744.175-7.043.513C3.373 3.746 2.25 5.14 2.25 6.741v6.018z" /></svg>
            <span>AI Prompt (ChatGPT / Gemini)</span>
          </a>
        </div>
      </div>
    </nav>

    <div class="p-4 border-t border-slate-200/80 bg-slate-50/70">
      <div class="flex items-center justify-between text-[11px] font-mono">
        <span class="text-slate-500">Engine</span>
        <span id="lab-engine-pill" class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 font-bold">● Checking...</span>
      </div>
      <div class="text-[10px] font-mono text-slate-400 mt-1">127.0.0.1:8001 · MT5 Read-Only</div>
    </div>
  </aside>

  <!-- Main Workspace -->
  <div class="app-main-shell lg:pl-64 min-h-screen flex flex-col">
    <header class="sticky top-0 z-20 bg-white/95 backdrop-blur border-b border-slate-200/90 px-4 sm:px-6 h-14 flex items-center justify-between gap-3">
      <div class="flex items-center gap-3 min-w-0">
        <h1 id="topbar-page-title" class="text-sm sm:text-base font-extrabold text-slate-900 tracking-tight truncate"><?= htmlspecialchars($activeTitle, ENT_QUOTES, 'UTF-8') ?></h1>
        <span class="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-indigo-50 border border-indigo-200 text-[10px] font-mono font-bold text-indigo-700">HISTORICAL REPLAY · ZERO LIVE ORDERS</span>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <span id="vps-status-badge" class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-[11px] font-mono font-bold text-emerald-700">● Replay Lab Online</span>
      </div>
    </header>

    <main class="flex-1 p-4 sm:p-6 max-w-[1680px] w-full mx-auto">
      <?php require __DIR__ . '/pages/algo-clients.php'; ?>
      <?php require __DIR__ . '/pages/algo-analytics.php'; ?>
      <?php require __DIR__ . '/pages/strategies.php'; ?>
      <?php require __DIR__ . '/pages/market-analysis.php'; ?>
      <?php require __DIR__ . '/pages/risk-models.php'; ?>
      <?php require __DIR__ . '/pages/daily-drawdown.php'; ?>
      <?php require __DIR__ . '/pages/entry-module.php'; ?>
    </main>
  </div>

  <!-- Toast -->
  <div id="toast" class="toast hidden"></div>

  <!-- EDIT ALGO CLIENT CONFIG MODAL -->
  <div id="modal-edit-algo" class="modal-backdrop hidden">
    <div class="w-full max-w-xl bg-white rounded-2xl border border-slate-200/90 shadow-xl p-5 sm:p-6">
      <div class="flex items-center justify-between gap-2 pb-3.5 border-b border-slate-100">
        <h3 class="text-base font-extrabold text-slate-900">Edit Per-Client Configuration</h3>
        <button type="button" class="w-8 h-8 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-50 hover:text-slate-800 flex items-center justify-center text-sm" data-close-modal="modal-edit-algo">✕</button>
      </div>
      <form id="form-edit-algo" class="space-y-4 mt-4" novalidate>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <label class="field"><span>Allocated Capital ($)</span><input type="number" step="any" id="edit-ac-capital" /></label>
          <label class="field"><span>Profit Target ($)</span><input type="number" step="any" id="edit-ac-target" /></label>
          <label class="field"><span>Terminal Floor ($)</span><input type="number" step="any" id="edit-ac-floor" /></label>
          <label class="field"><span>Max Open Trades</span><input type="number" step="1" id="edit-ac-max-open" /></label>
          <label class="field"><span>Sizer Tolerance ($)</span><input type="number" step="any" id="edit-ac-tol" /></label>
          <label class="field"><span>Strategy R:R (1:X)</span><input type="number" step="any" id="edit-ac-rr" /></label>
          <label class="field"><span>Max Trades Daily</span><input type="number" step="1" id="edit-ac-max-trades" /></label>
          <label class="field"><span>Max Daily Losses</span><input type="number" step="1" id="edit-ac-max-losses" /></label>
          <label class="field sm:col-span-2"><span>On Profit Target</span>
            <select id="edit-ac-halt-on-target">
              <option value="true">Halt on Target (Stop &amp; Lock Profit)</option>
              <option value="false">No Halt (Continue Full Period Backtest)</option>
            </select>
          </label>
        </div>
        <div class="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
          <button type="button" class="px-3.5 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700" data-close-modal="modal-edit-algo">Cancel</button>
          <button type="submit" class="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-xs font-semibold text-white shadow-sm">Save &amp; Reset Replay</button>
        </div>
      </form>
    </div>
  </div>

  <script src="https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
  <script src="./assets/app.js?v=20"></script>
  <script src="./assets/live_tracking_chart.js?v=20"></script>
  <script src="./assets/algo_clients.js?v=24"></script>
  <script src="./assets/algo_analytics.js?v=2"></script>
</body>
</html>
