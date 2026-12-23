<?php declare(strict_types=1); ?>
<section id="tab-entry-module" class="tab-panel space-y-5<?= ($activeTab === 'entry-module' ? '' : ' hidden') ?>">

  <!-- Hero Banner -->
  <div class="bg-gradient-to-r from-slate-900 via-slate-800 to-indigo-950 text-white rounded-2xl p-6 shadow-sm border border-slate-800">
    <div class="flex flex-wrap items-center gap-2 mb-2">
      <span class="px-2.5 py-0.5 rounded-full bg-indigo-500/20 border border-indigo-400/30 text-[11px] font-mono font-bold text-indigo-200">entry_module</span>
      <span class="px-2.5 py-0.5 rounded-full bg-emerald-500/20 border border-emerald-400/30 text-[11px] font-mono font-bold text-emerald-200">Zero Lookahead &middot; Causal</span>
      <span class="px-2.5 py-0.5 rounded-full bg-amber-500/20 border border-amber-400/30 text-[11px] font-mono font-bold text-amber-200">3 Timeframe Modes</span>
    </div>
    <h1 class="text-xl sm:text-2xl font-extrabold tracking-tight">Universal Entry Module Rules (<code class="font-mono text-indigo-300">entry_module</code>)</h1>
    <p class="text-xs sm:text-sm text-slate-300 mt-1.5 max-w-3xl leading-relaxed">
      যেকোনো নতুন Algo স্ট্র্যাটেজির জন্য আমাদের স্ট্যান্ডার্ড এন্ট্রি লজিক: <strong>POI Touch &rarr; Causal <code>mss_tf</code> MSS Confirmation &rarr; Order Block / FVG <code>k-2</code> SL &rarr; Dynamic 50% Fibo Retrace Entry</strong>।
      স্ট্র্যাটেজি সবসময় <code>mode</code> অনুযায়ী ৪টি রোল (<code>bias_tf</code>, <code>htf_tf</code>, <code>main_tf</code>, <code>mss_tf</code>) অনুসরণ করবে।
    </p>
  </div>

  <!-- 3 Mode Mapping Table -->
  <div class="bg-white rounded-2xl border border-slate-200 p-5 shadow-2xs">
    <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
      <div>
        <h2 class="text-sm font-extrabold text-slate-900">1. Supported 3 Timeframe Modes (Always Parameterized)</h2>
        <p class="text-xs text-slate-500">কখনো টাইমফ্রেম হার্ডকোড করা হবে না — প্রতিটি স্ট্র্যাটেজি এই ৩টি মোডেই চলবে।</p>
      </div>
      <span class="px-2.5 py-1 rounded-lg bg-slate-100 text-[11px] font-mono font-bold text-slate-700">bias_tf &rarr; htf_tf &rarr; main_tf &rarr; mss_tf</span>
    </div>
    <div class="overflow-x-auto border border-slate-200 rounded-xl">
      <table class="w-full text-left text-xs">
        <thead class="bg-slate-50 text-slate-600 font-bold uppercase text-[11px] border-b border-slate-200">
          <tr>
            <th class="px-4 py-2.5">Mode</th>
            <th class="px-4 py-2.5 font-mono">bias_tf</th>
            <th class="px-4 py-2.5 font-mono">htf_tf</th>
            <th class="px-4 py-2.5 font-mono">main_tf</th>
            <th class="px-4 py-2.5 font-mono">mss_tf (Entry Engine)</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100">
          <tr>
            <td class="px-4 py-2.5 font-bold text-indigo-700">swing</td>
            <td class="px-4 py-2.5 font-mono">MN1</td>
            <td class="px-4 py-2.5 font-mono">D1</td>
            <td class="px-4 py-2.5 font-mono">H1</td>
            <td class="px-4 py-2.5 font-mono font-bold text-emerald-700">M15</td>
          </tr>
          <tr>
            <td class="px-4 py-2.5 font-bold text-indigo-700">intraday</td>
            <td class="px-4 py-2.5 font-mono">W1</td>
            <td class="px-4 py-2.5 font-mono">H4</td>
            <td class="px-4 py-2.5 font-mono">M15</td>
            <td class="px-4 py-2.5 font-mono font-bold text-emerald-700">M3</td>
          </tr>
          <tr>
            <td class="px-4 py-2.5 font-bold text-indigo-700">scalp</td>
            <td class="px-4 py-2.5 font-mono">D1</td>
            <td class="px-4 py-2.5 font-mono">H1</td>
            <td class="px-4 py-2.5 font-mono">M5</td>
            <td class="px-4 py-2.5 font-mono font-bold text-emerald-700">M1</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>

  <!-- Visual Step Flow Diagram -->
  <div class="bg-white rounded-2xl border border-slate-200 p-5 shadow-2xs space-y-4">
    <div>
      <h2 class="text-sm font-extrabold text-slate-900">2. Exact Entry Lifecycle (POI &rarr; MSS &rarr; Dynamic 50% Fibo)</h2>
      <p class="text-xs text-slate-500">ভিজ্যুয়াল রিপ্লে ও ব্যাকটেস্টে প্রতিটি স্টেট ঠিক এই অর্ডারে কাজ করবে:</p>
    </div>

    <div class="grid grid-cols-1 md:grid-cols-5 gap-3">
      <div class="p-3.5 rounded-xl bg-slate-50 border border-slate-200">
        <div class="text-[10px] font-mono font-bold uppercase text-indigo-600 mb-1">Stage 1 &middot; ARMED</div>
        <div class="text-xs font-extrabold text-slate-900">POI Armed</div>
        <p class="text-[11px] text-slate-600 mt-1">স্ট্র্যাটেজি <code>htf_tf</code> বা <code>main_tf</code> থেকে বৈধ <strong>POI</strong> (LQ / FVG / OB / Key Level) সেট করে ওয়াচ শুরু করে।</p>
      </div>

      <div class="p-3.5 rounded-xl bg-amber-50/70 border border-amber-200">
        <div class="text-[10px] font-mono font-bold uppercase text-amber-700 mb-1">Stage 2 &middot; TOUCHED</div>
        <div class="text-xs font-extrabold text-slate-900">POI Hit &amp; Cleanup</div>
        <p class="text-[11px] text-slate-700 mt-1">প্রাইস POI স্পর্শ করলে <code>TOUCHED</code> হয়। একই অ্যাসেটে আগের পুরনো <code>TOUCHED / WAIT_FIBO</code> অটো-ক্লিনআপ হয়।</p>
      </div>

      <div class="p-3.5 rounded-xl bg-blue-50/70 border border-blue-200">
        <div class="text-[10px] font-mono font-bold uppercase text-blue-700 mb-1">Stage 3 &middot; MSS</div>
        <div class="text-xs font-extrabold text-slate-900">Causal <code>mss_tf</code> MSS</div>
        <p class="text-[11px] text-slate-700 mt-1"><code>touched_bar</code>-এর পর <code>mss_tf</code>-এ 5-bar/3-bar আনব্রোকেন সুইং বডি-ক্লোজ (<code>close &gt; SH</code> বা <code>close &lt; SL</code>) করলে <strong>MSS</strong> কনফার্ম হয়।</p>
      </div>

      <div class="p-3.5 rounded-xl bg-violet-50/70 border border-violet-200">
        <div class="text-[10px] font-mono font-bold uppercase text-violet-700 mb-1">Stage 4 &middot; WAIT_FIBO</div>
        <div class="text-xs font-extrabold text-slate-900">OB/FVG SL + 50% Fibo</div>
        <p class="text-[11px] text-slate-700 mt-1">SL নেয় <strong>Origin OB &rarr; Displacement FVG (k-2) &rarr; Leg Extreme</strong> (+ স্প্রেড বাফার) থেকে। <code>SL &harr; Post-MSS HH/LL</code>-এর মাঝে ডায়নামিক <strong>50% Fibo</strong> আঁকে।</p>
      </div>

      <div class="p-3.5 rounded-xl bg-emerald-50/80 border border-emerald-200">
        <div class="text-[10px] font-mono font-bold uppercase text-emerald-700 mb-1">Stage 5 &middot; FILLED</div>
        <div class="text-xs font-extrabold text-slate-900">50% Retrace Entry</div>
        <p class="text-[11px] text-slate-700 mt-1">দাম <code>50% Fibo</code>-তে ফিরলে (<code>BUY: ask &le; fibo_50</code>, <code>SELL: bid &ge; fibo_50</code>) ট্রেড নেয়; তার আগে SL হিট করলে <code>INVALIDATED</code>।</p>
      </div>
    </div>
  </div>

  <!-- Detailed Rules Breakdown -->
  <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
    <div class="bg-white rounded-2xl border border-slate-200 p-5 shadow-2xs space-y-2.5">
      <h3 class="text-sm font-extrabold text-slate-900">3. Causal MSS &amp; Stop-Loss Priority Rules</h3>
      <ul class="text-xs text-slate-700 space-y-2 list-disc pl-4">
        <li><strong>Zero Lookahead Swing:</strong> শুধুমাত্র ক্লোজড ক্যান্ডেলে 5-bar ফ্র্যাক্টাল সুইং (সর্বশেষ ৩৫ বারের মধ্যে; না থাকলে 3-bar fallback, 1-bar নয়েজ বাদ)।</li>
        <li><strong>Body-Close MSS Confirmation:</strong> উইক ব্রেক নয় — ক্যান্ডেলের <code>close</code> অবশ্যই সুইং হাই/লো-এর বাইরে ক্লোজ হতে হবে (POI টাচের পর)।</li>
        <li><strong>SL Placement Hierarchy:</strong>
          <ol class="list-decimal pl-4 mt-1 space-y-1 text-slate-600">
            <li><strong>Origin Order Block:</strong> MSS ডিসপ্লেসমেন্ট লেগ শুরু করা শেষ বিপরীতমুখী ক্যান্ডেল।</li>
            <li><strong>Fallback 1 (FVG k-2):</strong> ডিসপ্লেসমেন্ট লেগের FVG-এর আগের ক্যান্ডেল (<code>lo[k-2]</code> / <code>hi[k-2]</code>)।</li>
            <li><strong>Fallback 2 (Swing Extreme):</strong> পুরো MSS লেগের সর্বোচ্চ/সর্বনিম্ন প্রাইস + স্প্রেড ও min-stop বাফার।</li>
          </ol>
        </li>
      </ul>
    </div>

    <div class="bg-white rounded-2xl border border-slate-200 p-5 shadow-2xs space-y-2.5">
      <h3 class="text-sm font-extrabold text-slate-900">4. Dynamic 50% Fibo, Invalidation &amp; Visuals</h3>
      <ul class="text-xs text-slate-700 space-y-2 list-disc pl-4">
        <li><strong>Dynamic Fibo Shift:</strong> <code>WAIT_FIBO</code> অবস্থায় প্রাইস নতুন <code>HH</code> (BUY) বা <code>LL</code> (SELL) বানালে এবং নতুন FVG তৈরি করলে <code>50% Fibo</code> ও <code>SL</code> অটো আপডেট হয়।</li>
        <li><strong>Invalidation &amp; Dead Zone:</strong> <code>50% Fibo</code>-তে রিট্রেস করার আগেই যদি <code>SL</code> (বা Dead Zone) হিট হয়, সেটআপ সাথে সাথে <code>INVALIDATED</code> হয় (নো চিজিং)।</li>
        <li><strong>Single-Position-Per-Direction Guard:</strong> একই সিম্বল ও ডিরেকশনে ডুপ্লিকেট ট্রেড নেওয়া ব্লক থাকে।</li>
        <li><strong>Visual Tester Primitives:</strong> ব্যাকটেস্টারে চার্টের ওপর POI লাইন, <code>mss_bull / mss_bear</code> লাইন, FVG/OB বক্স এবং 50% Fibo এন্ট্রি জোন ড্র হবে।</li>
      </ul>
    </div>
  </div>

</section>
