"""Build self-contained HTML blind evaluation UI (`blind_ui.html`).

Follows modern web form & tab accessibility guidelines:
- Semantic <form>, <fieldset>, <legend>, visible <input type="radio"> & checkbox targets (>=48px)
- Single-row accessible tabs with aria-selected + border indicator + keyboard navigation
- IME-safe input handling (KeyboardEvent.isComposing), localStorage autosave
- Supports both `POST /api/submit` (via serve_blind_ui.py) and offline JSON download/copy
- Post-hoc reveal payload stored base64-encoded and hidden until explicit reveal action.

Usage:
    python experiments/vfse_v2_ga/panel_lab/build_blind_ui.py
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PANEL_DIR = PROJECT_ROOT / "experiments" / "vfse_v2_ga" / "panel_lab"

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>VFSE-V2 诗风盲测与人类校准界面</title>
  <style>
    :root {
      --bg: #f6f3ec;
      --surface: #fffdf9;
      --surface-alt: #f0ebe0;
      --ink: #1f2421;
      --muted: #5a625c;
      --border: #cfc7b8;
      --accent: #1d5c4b;
      --accent-soft: #e4f0ec;
      --warn: #8f3b1b;
      --radius: 12px;
      --focus: #0b57d0;
    }
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: "PingFang SC", "Microsoft YaHei", system-ui, -apple-system, sans-serif;
      line-height: 1.65;
    }
    .wrap {
      max-width: 960px;
      margin: 0 auto;
      padding: 1.5rem 1rem 4rem;
    }
    header.hero {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1.25rem 1.5rem;
      margin-block-end: 1.25rem;
    }
    h1 {
      margin: 0 0 0.4rem;
      font-size: 1.5rem;
      font-family: "Songti SC", "STSong", "Noto Serif SC", Georgia, serif;
      letter-spacing: 0.02em;
    }
    .subtitle {
      margin: 0;
      color: var(--muted);
      font-size: 0.95rem;
    }
    .progress-bar-wrap {
      display: flex;
      flex-wrap: wrap;
      gap: 1rem;
      align-items: center;
      margin-block-start: 0.9rem;
      padding-block-start: 0.85rem;
      border-block-start: 1px solid var(--border);
      font-size: 0.92rem;
    }
    .badge {
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 0.2rem 0.75rem;
      font-weight: 600;
    }
    [role="tablist"] {
      display: flex;
      overflow-x: auto;
      gap: 0.25rem;
      border-block-end: 2px solid var(--border);
      margin-block-end: 1.25rem;
    }
    [role="tab"] {
      flex: none;
      position: relative;
      appearance: none;
      background: transparent;
      border: 0;
      padding: 0.85rem 1.1rem;
      min-height: 48px;
      font: inherit;
      font-size: 1rem;
      font-weight: 600;
      color: var(--muted);
      cursor: pointer;
    }
    [role="tab"][aria-selected="true"] {
      color: var(--accent);
    }
    [role="tab"][aria-selected="true"]::after {
      content: "";
      position: absolute;
      inset: auto 0 -2px 0;
      border-block-end: 3px solid var(--accent);
    }
    button:focus-visible, input:focus-visible, textarea:focus-visible, select:focus-visible {
      outline: 3px solid var(--focus);
      outline-offset: 2px;
    }
    .panel-inner {
      display: flex;
      flex-direction: column;
      gap: 1.25rem;
    }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1.25rem 1.35rem;
    }
    .card-head {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 0.5rem;
      margin-block-end: 0.9rem;
      padding-block-end: 0.6rem;
      border-block-end: 1px dashed var(--border);
    }
    .card-id {
      font-weight: 700;
      color: var(--accent);
      font-size: 0.95rem;
    }
    .topic-pill {
      background: var(--accent-soft);
      color: var(--accent);
      border-radius: 6px;
      padding: 0.15rem 0.6rem;
      font-size: 0.88rem;
      font-weight: 600;
    }
    .pair-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 1rem;
      margin-block-end: 1rem;
    }
    .poem-box {
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 1rem 1.1rem;
    }
    .poem-side-tag {
      font-size: 0.82rem;
      font-weight: 700;
      color: var(--muted);
      margin-block-end: 0.35rem;
      letter-spacing: 0.04em;
    }
    .poem-title {
      font-family: "Songti SC", "STSong", "Noto Serif SC", Georgia, serif;
      font-size: 1.1rem;
      font-weight: 700;
      margin: 0 0 0.5rem;
    }
    .poem-text {
      font-family: "Songti SC", "STSong", "Noto Serif SC", Georgia, serif;
      font-size: 1.04rem;
      line-height: 1.85;
      white-space: pre-wrap;
      margin: 0;
    }
    fieldset {
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 0.75rem 0.95rem;
      margin: 0 0 0.9rem;
    }
    legend {
      padding: 0 0.4rem;
      font-weight: 600;
      font-size: 0.93rem;
      color: var(--ink);
    }
    .radio-row {
      display: flex;
      flex-wrap: wrap;
      gap: 0.6rem;
    }
    .choice-pill {
      display: inline-flex;
      align-items: center;
      gap: 0.45rem;
      min-height: 48px;
      padding: 0.45rem 0.85rem;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--surface);
      cursor: pointer;
      user-select: none;
      font-size: 0.95rem;
    }
    .choice-pill:has(input:checked) {
      border-color: var(--accent);
      background: var(--accent-soft);
      font-weight: 600;
    }
    .choice-pill input {
      width: 18px;
      height: 18px;
      accent-color: var(--accent);
      margin: 0;
    }
    .field-note {
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
    }
    .field-note label {
      font-size: 0.9rem;
      font-weight: 600;
      color: var(--muted);
    }
    textarea, input[type="text"] {
      font: inherit;
      font-size: max(1rem, 1em);
      padding: 0.65rem 0.8rem;
      min-height: 48px;
      border: 1px solid #767676;
      border-radius: 8px;
      background: var(--surface);
      color: var(--ink);
      width: 100%;
    }
    .toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem;
      align-items: center;
      justify-content: space-between;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 0.85rem 1.1rem;
    }
    .btn {
      appearance: none;
      font: inherit;
      font-size: max(1rem, 1em);
      font-weight: 600;
      min-height: 48px;
      padding: 0.6rem 1.2rem;
      border-radius: 8px;
      border: 1px solid var(--accent);
      background: var(--surface);
      color: var(--accent);
      cursor: pointer;
    }
    .btn-primary {
      background: var(--accent);
      color: #ffffff;
    }
    .btn-warn {
      border-color: var(--warn);
      color: var(--warn);
    }
    .btn:disabled {
      opacity: 0.55;
      cursor: not-allowed;
    }
    .status-banner {
      margin-block-start: 0.85rem;
      padding: 0.85rem 1rem;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--surface-alt);
      font-size: 0.95rem;
    }
    .status-banner[data-kind="ok"] {
      border-color: var(--accent);
      background: var(--accent-soft);
    }
    .status-banner[data-kind="err"] {
      border-color: var(--warn);
      background: #fbeee9;
    }
    .reveal-table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.9rem;
      margin-block-start: 0.75rem;
    }
    .reveal-table th, .reveal-table td {
      border: 1px solid var(--border);
      padding: 0.45rem 0.55rem;
      text-align: left;
      vertical-align: top;
    }
    .reveal-table th {
      background: var(--surface-alt);
    }
    .filter-group {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
      align-items: center;
    }
    [hidden] { display: none !important; }
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <h1>VFSE-V2 诗风盲测与人类校准台</h1>
      <p class="subtitle">全程匿名隐藏诗人名、模型与 Prompt 来源。支持先做“两两盲选（约 2 分钟）”，再按需补充“单首盲评”；所有输入自动保存在本地浏览器。</p>
      <div class="progress-bar-wrap" aria-live="polite">
        <span class="badge" id="progress-pairs">两两盲选：0 / 10</span>
        <span class="badge" id="progress-poems">单首盲评：0 / 24</span>
        <span id="autosave-hint" class="subtitle">本地自动保存已开启</span>
      </div>
    </header>

    <div role="tablist" aria-label="盲测任务切换">
      <button type="button" role="tab" id="tab-pairs" aria-selected="true" tabindex="0">1. 两两盲选（10 组）</button>
      <button type="button" role="tab" id="tab-poems" aria-selected="false" tabindex="-1">2. 单首盲评（24 首）</button>
      <button type="button" role="tab" id="tab-submit" aria-selected="false" tabindex="-1">3. 提交数据 &amp; 揭晓对比</button>
    </div>

    <form id="blind-eval-form" novalidate>
      <section role="tabpanel" id="panel-pairs" aria-labelledby="tab-pairs" tabindex="0">
        <div class="panel-inner">
          <div class="toolbar">
            <span>每组同题并列两首诗，选出更接近目标轻灵诗风的一首；直觉标签可选填。</span>
            <button type="button" class="btn" id="jump-to-submit-1">去提交 / 查看进度</button>
          </div>
          <div id="pairs-container" class="panel-inner"></div>
        </div>
      </section>

      <section role="tabpanel" id="panel-poems" aria-labelledby="tab-poems" hidden>
        <div class="panel-inner">
          <div class="toolbar">
            <div class="field-note" style="min-width: 240px;">
              <label for="poem-filter">筛选显示列表</label>
              <select id="poem-filter" name="poem_filter" style="min-height: 48px; padding: 0.4rem 0.6rem; font: inherit; border-radius: 8px; border: 1px solid #767676;">
                <option value="all">显示全部 24 首</option>
                <option value="unrated">仅看尚未评分</option>
              </select>
            </div>
            <button type="button" class="btn" id="jump-to-submit-2">去提交 / 查看进度</button>
          </div>
          <div id="poems-container" class="panel-inner"></div>
        </div>
      </section>

      <section role="tabpanel" id="panel-submit" aria-labelledby="tab-submit" hidden>
        <div class="panel-inner">
          <div class="card">
            <div class="card-head">
              <span class="card-id">提交盲测数据</span>
              <span class="topic-pill">支持部分提交</span>
            </div>
            <div class="field-note" style="margin-block-end: 1rem;">
              <label for="evaluator-name">评测人标识（可选，例如 Linza）</label>
              <input type="text" id="evaluator-name" name="evaluator_name" placeholder="默认 human_reviewer" autocomplete="off" autocorrect="off" autocapitalize="none" spellcheck="false">
            </div>
            <div class="radio-row">
              <button type="submit" class="btn btn-primary" id="btn-submit-server">保存到本地 (`human_labels.json`)</button>
              <button type="button" class="btn" id="btn-download-json">下载 JSON 文件</button>
              <button type="button" class="btn" id="btn-copy-json">复制 JSON</button>
              <button type="button" class="btn btn-warn" id="btn-reset-all">清空当前记录</button>
            </div>
            <div id="submit-status" class="status-banner" role="status" aria-live="polite">
              尚未提交。若通过 `serve_blind_ui.py` 打开，点击“保存到本地”将直接写入项目并生成对齐统计；若以本地文件打开，可使用“下载 JSON 文件”。
            </div>
            <div id="calibration-summary" hidden style="margin-block-start: 1rem;"></div>
          </div>

          <div class="card">
            <div class="card-head">
              <span class="card-id">盲测揭晓对照（建议评分提交后再打开）</span>
              <span class="topic-pill">盲测隔离保护</span>
            </div>
            <p class="subtitle" style="margin-block-end: 0.75rem;">为防提前剧透影响判断，所有真实来源与 AI 分数仅在你手动确认后解码展示。</p>
            <div class="radio-row" style="align-items: center;">
              <label class="choice-pill">
                <input type="checkbox" id="confirm-reveal">
                <span>我已完成想评的题目，确认揭晓来源与各评委对比</span>
              </label>
              <button type="button" class="btn" id="btn-reveal" disabled>揭晓来源对照</button>
            </div>
            <div id="reveal-output" hidden></div>
          </div>
        </div>
      </section>
    </form>
  </div>

  <script id="blind-pack-data" type="application/json">__BLIND_PACK_JSON__</script>
  <script id="reveal-data-b64" type="text/plain">__REVEAL_B64__</script>
  <script>
    (() => {
      "use strict";
      const STORAGE_KEY = "vfse_v2_blind_labels_v1";
      const pack = JSON.parse(document.getElementById("blind-pack-data").textContent);
      const PAIR_TAGS = ["更有灵气", "推进更自然", "收尾惊艳", "更像真人诗", "像AI套路", "太散文化"];
      const POEM_TAGS = ["有顿悟反常识", "画面轻盈鲜活", "真人手感", "AI熟词套路", "说理/散文化", "缺收尾余韵"];

      const state = {
        evaluator: "",
        pair_votes: {},
        poem_ratings: {},
      };

      function loadSaved() {
        try {
          const raw = localStorage.getItem(STORAGE_KEY);
          if (raw) {
            const parsed = JSON.parse(raw);
            if (parsed && typeof parsed === "object") {
              state.evaluator = parsed.evaluator || "";
              state.pair_votes = parsed.pair_votes || {};
              state.poem_ratings = parsed.poem_ratings || {};
            }
          }
        } catch (_) {}
      }

      function saveLocal() {
        try {
          localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
          const hint = document.getElementById("autosave-hint");
          hint.textContent = "已自动保存 (" + new Date().toLocaleTimeString() + ")";
        } catch (_) {}
        updateProgress();
      }

      function updateProgress() {
        const pairDone = Object.values(state.pair_votes).filter((v) => v && v.winner).length;
        const poemDone = Object.values(state.poem_ratings).filter((v) => v && v.overall_score != null).length;
        document.getElementById("progress-pairs").textContent = `两两盲选：${pairDone} / ${pack.pairs.length}`;
        document.getElementById("progress-poems").textContent = `单首盲评：${poemDone} / ${pack.poems.length}`;
      }

      function renderPairs() {
        const host = document.getElementById("pairs-container");
        host.textContent = "";
        for (const pair of pack.pairs) {
          const saved = state.pair_votes[pair.pair_id] || {};
          const card = document.createElement("article");
          card.className = "card";
          card.innerHTML = `
            <div class="card-head">
              <span class="card-id">${pair.pair_id}</span>
              <span class="topic-pill">题目：${escapeHtml(pair.topic)}</span>
            </div>
            <div class="pair-grid">
              <div class="poem-box">
                <div class="poem-side-tag">作品 A（${pair.left.blind_id}）</div>
                <div class="poem-title">《${escapeHtml(pair.left.title)}》</div>
                <pre class="poem-text">${escapeHtml(pair.left.text)}</pre>
              </div>
              <div class="poem-box">
                <div class="poem-side-tag">作品 B（${pair.right.blind_id}）</div>
                <div class="poem-title">《${escapeHtml(pair.right.title)}》</div>
                <pre class="poem-text">${escapeHtml(pair.right.text)}</pre>
              </div>
            </div>
          `;

          const fsWinner = document.createElement("fieldset");
          const legWinner = document.createElement("legend");
          legWinner.textContent = `裁决 ${pair.pair_id}：哪一首更打动你 / 更具目标轻灵诗味？`;
          fsWinner.appendChild(legWinner);
          const rowWinner = document.createElement("div");
          rowWinner.className = "radio-row";
          for (const [val, label] of [["left", "作品 A 更好"], ["tie", "难分高下 / 平手"], ["right", "作品 B 更好"]]) {
            const lbl = document.createElement("label");
            lbl.className = "choice-pill";
            const inp = document.createElement("input");
            inp.type = "radio";
            inp.name = `pair_winner_${pair.pair_id}`;
            inp.value = val;
            inp.checked = saved.winner === val;
            inp.addEventListener("change", () => {
              state.pair_votes[pair.pair_id] = state.pair_votes[pair.pair_id] || {};
              state.pair_votes[pair.pair_id].winner = val;
              saveLocal();
            });
            const span = document.createElement("span");
            span.textContent = label;
            lbl.append(inp, span);
            rowWinner.appendChild(lbl);
          }
          fsWinner.appendChild(rowWinner);
          card.appendChild(fsWinner);

          const fsTags = document.createElement("fieldset");
          const legTags = document.createElement("legend");
          legTags.textContent = "关键直觉标签（可多选，选填）";
          fsTags.appendChild(legTags);
          const rowTags = document.createElement("div");
          rowTags.className = "radio-row";
          const curTags = new Set(saved.tags || []);
          for (const tag of PAIR_TAGS) {
            const lbl = document.createElement("label");
            lbl.className = "choice-pill";
            const inp = document.createElement("input");
            inp.type = "checkbox";
            inp.name = `pair_tag_${pair.pair_id}`;
            inp.value = tag;
            inp.checked = curTags.has(tag);
            inp.addEventListener("change", () => {
              state.pair_votes[pair.pair_id] = state.pair_votes[pair.pair_id] || {};
              const set = new Set(state.pair_votes[pair.pair_id].tags || []);
              if (inp.checked) set.add(tag); else set.delete(tag);
              state.pair_votes[pair.pair_id].tags = Array.from(set);
              saveLocal();
            });
            const span = document.createElement("span");
            span.textContent = tag;
            lbl.append(inp, span);
            rowTags.appendChild(lbl);
          }
          fsTags.appendChild(rowTags);
          card.appendChild(fsTags);

          const noteWrap = document.createElement("div");
          noteWrap.className = "field-note";
          const noteLbl = document.createElement("label");
          noteLbl.htmlFor = `pair_note_${pair.pair_id}`;
          noteLbl.textContent = "一句话直觉备注（选填）";
          const ta = document.createElement("textarea");
          ta.id = `pair_note_${pair.pair_id}`;
          ta.name = `pair_note_${pair.pair_id}`;
          ta.rows = 1;
          ta.value = saved.note || "";
          ta.addEventListener("input", () => {
            state.pair_votes[pair.pair_id] = state.pair_votes[pair.pair_id] || {};
            state.pair_votes[pair.pair_id].note = ta.value;
            saveLocal();
          });
          noteWrap.append(noteLbl, ta);
          card.appendChild(noteWrap);
          host.appendChild(card);
        }
      }

      function renderPoems() {
        const filterVal = document.getElementById("poem-filter").value;
        const host = document.getElementById("poems-container");
        host.textContent = "";
        for (const poem of pack.poems) {
          const saved = state.poem_ratings[poem.blind_id] || {};
          if (filterVal === "unrated" && saved.overall_score != null) continue;
          const card = document.createElement("article");
          card.className = "card";
          card.innerHTML = `
            <div class="card-head">
              <span class="card-id">${poem.blind_id}</span>
              <span class="topic-pill">题目：${escapeHtml(poem.topic)}</span>
            </div>
            <div class="poem-box" style="margin-block-end: 1rem;">
              <div class="poem-title">《${escapeHtml(poem.title)}》</div>
              <pre class="poem-text">${escapeHtml(poem.text)}</pre>
            </div>
          `;

          const fsScore = document.createElement("fieldset");
          const legScore = document.createElement("legend");
          legScore.textContent = `综合直觉打分（${poem.blind_id}：1 = 明显套路/差，5 = 极有灵气/惊艳）`;
          fsScore.appendChild(legScore);
          const rowScore = document.createElement("div");
          rowScore.className = "radio-row";
          for (const [val, txt] of [[1, "1 很差"], [2, "2 偏平"], [3, "3 及格"], [4, "4 出彩"], [5, "5 惊艳"]]) {
            const lbl = document.createElement("label");
            lbl.className = "choice-pill";
            const inp = document.createElement("input");
            inp.type = "radio";
            inp.name = `poem_score_${poem.blind_id}`;
            inp.value = String(val);
            inp.checked = Number(saved.overall_score) === val;
            inp.addEventListener("change", () => {
              state.poem_ratings[poem.blind_id] = state.poem_ratings[poem.blind_id] || {};
              state.poem_ratings[poem.blind_id].overall_score = val;
              saveLocal();
            });
            const span = document.createElement("span");
            span.textContent = txt;
            lbl.append(inp, span);
            rowScore.appendChild(lbl);
          }
          fsScore.appendChild(rowScore);
          card.appendChild(fsScore);

          const fsSrc = document.createElement("fieldset");
          const legSrc = document.createElement("legend");
          legSrc.textContent = "直觉来源判断（图灵直觉，可选）";
          fsSrc.appendChild(legSrc);
          const rowSrc = document.createElement("div");
          rowSrc.className = "radio-row";
          for (const [val, txt] of [["human", "像真人诗人"], ["unsure", "拿不准"], ["ai", "像 AI 生成"]]) {
            const lbl = document.createElement("label");
            lbl.className = "choice-pill";
            const inp = document.createElement("input");
            inp.type = "radio";
            inp.name = `poem_src_${poem.blind_id}`;
            inp.value = val;
            inp.checked = saved.source_intuition === val;
            inp.addEventListener("change", () => {
              state.poem_ratings[poem.blind_id] = state.poem_ratings[poem.blind_id] || {};
              state.poem_ratings[poem.blind_id].source_intuition = val;
              saveLocal();
            });
            const span = document.createElement("span");
            span.textContent = txt;
            lbl.append(inp, span);
            rowSrc.appendChild(lbl);
          }
          fsSrc.appendChild(rowSrc);
          card.appendChild(fsSrc);

          const fsTags = document.createElement("fieldset");
          const legTags = document.createElement("legend");
          legTags.textContent = "加分 / 扣分线索（可多选，选填）";
          fsTags.appendChild(legTags);
          const rowTags = document.createElement("div");
          rowTags.className = "radio-row";
          const curTags = new Set(saved.tags || []);
          for (const tag of POEM_TAGS) {
            const lbl = document.createElement("label");
            lbl.className = "choice-pill";
            const inp = document.createElement("input");
            inp.type = "checkbox";
            inp.name = `poem_tag_${poem.blind_id}`;
            inp.value = tag;
            inp.checked = curTags.has(tag);
            inp.addEventListener("change", () => {
              state.poem_ratings[poem.blind_id] = state.poem_ratings[poem.blind_id] || {};
              const set = new Set(state.poem_ratings[poem.blind_id].tags || []);
              if (inp.checked) set.add(tag); else set.delete(tag);
              state.poem_ratings[poem.blind_id].tags = Array.from(set);
              saveLocal();
            });
            const span = document.createElement("span");
            span.textContent = tag;
            lbl.append(inp, span);
            rowTags.appendChild(lbl);
          }
          fsTags.appendChild(rowTags);
          card.appendChild(fsTags);

          const noteWrap = document.createElement("div");
          noteWrap.className = "field-note";
          const noteLbl = document.createElement("label");
          noteLbl.htmlFor = `poem_note_${poem.blind_id}`;
          noteLbl.textContent = "短评（选填，例如哪一句最出彩或哪里像 AI）";
          const ta = document.createElement("textarea");
          ta.id = `poem_note_${poem.blind_id}`;
          ta.name = `poem_note_${poem.blind_id}`;
          ta.rows = 1;
          ta.value = saved.note || "";
          ta.addEventListener("input", () => {
            state.poem_ratings[poem.blind_id] = state.poem_ratings[poem.blind_id] || {};
            state.poem_ratings[poem.blind_id].note = ta.value;
            saveLocal();
          });
          noteWrap.append(noteLbl, ta);
          card.appendChild(noteWrap);

          host.appendChild(card);
        }
      }

      function buildExportPayload() {
        return {
          schema_version: "vfse-v2-human-labels-v1",
          submitted_at: new Date().toISOString(),
          evaluator: (document.getElementById("evaluator-name").value || "").trim() || "human_reviewer",
          pair_votes: state.pair_votes,
          poem_ratings: state.poem_ratings,
        };
      }

      function showStatus(msg, kind) {
        const el = document.getElementById("submit-status");
        el.textContent = msg;
        if (kind) el.dataset.kind = kind; else delete el.dataset.kind;
      }

      function renderCalibration(calib) {
        const box = document.getElementById("calibration-summary");
        if (!calib || calib.warning) {
          box.hidden = true;
          return;
        }
        box.hidden = false;
        const gm = calib.group_human_means || {};
        const corrs = calib.human_vs_metrics_spearman || {};
        let html = "<h3>自动校准即时结果</h3>";
        html += `<p>已评单首：${calib.rated_poem_count} 首 | 已评盲对：${calib.pair_vote_count} 组 | 人类 vs Codex 成对一致率：${calib.pairwise_agreement?.human_vs_codex_decisive || "—"} | 人类 vs 旧体系成对一致率：${calib.pairwise_agreement?.human_vs_old_style_decisive || "—"}</p>`;
        if (Object.keys(gm).length) {
          html += "<table class='reveal-table'><thead><tr><th>来源分组</th><th>已评篇数</th><th>人类均分</th></tr></thead><tbody>";
          for (const [k, v] of Object.entries(gm)) {
            html += `<tr><td>${escapeHtml(k)}</td><td>${v.n}</td><td>${v.mean_human_score}</td></tr>`;
          }
          html += "</tbody></table>";
        }
        if (Object.keys(corrs).length) {
          html += "<table class='reveal-table'><thead><tr><th>自动评审指标</th><th>有效样本</th><th>与人类 Spearman ρ</th></tr></thead><tbody>";
          for (const [k, v] of Object.entries(corrs)) {
            html += `<tr><td><code>${escapeHtml(k)}</code></td><td>${v.n}</td><td>${v.spearman}</td></tr>`;
          }
          html += "</tbody></table>";
        }
        box.innerHTML = html;
      }

      function decodeReveal() {
        const b64 = document.getElementById("reveal-data-b64").textContent.trim();
        const bin = atob(b64);
        const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        return JSON.parse(new TextDecoder("utf-8").decode(bytes));
      }

      function renderReveal() {
        const reveal = decodeReveal();
        const host = document.getElementById("reveal-output");
        host.hidden = false;
        let html = "<h4>10 组盲对来源与 Codex / 人类对照</h4><table class='reveal-table'><thead><tr><th>Pair</th><th>题目</th><th>作品 A</th><th>作品 B</th><th>你的选择</th><th>Codex 裁决</th></tr></thead><tbody>";
        for (const pair of pack.pairs) {
          const gp = reveal.pairs[pair.pair_id];
          const hv = (state.pair_votes[pair.pair_id] || {}).winner || "未选";
          const cw = reveal.codex_pairs[pair.pair_id]?.winner || "—";
          html += `<tr><td>${pair.pair_id}</td><td>${escapeHtml(pair.topic)}</td><td>${escapeHtml(gp.left_source)} (${escapeHtml(gp.left_original_id)})</td><td>${escapeHtml(gp.right_source)} (${escapeHtml(gp.right_original_id)})</td><td>${escapeHtml(hv)}</td><td>${escapeHtml(cw)}</td></tr>`;
        }
        html += "</tbody></table>";
        html += "<h4>24 首单首来源与多维分数对照</h4><table class='reveal-table'><thead><tr><th>ID</th><th>标题</th><th>真实来源</th><th>人类分</th><th>旧综合分</th><th>新压缩确定性</th><th>Codex 专家团分</th></tr></thead><tbody>";
        for (const poem of pack.poems) {
          const gp = reveal.poems[poem.blind_id];
          const hr = (state.poem_ratings[poem.blind_id] || {}).overall_score ?? "—";
          const cp = reveal.codex_poems[poem.blind_id] || {};
          html += `<tr><td>${poem.blind_id}</td><td>${escapeHtml(poem.title)}</td><td>${escapeHtml(gp.source_group)}</td><td>${escapeHtml(String(hr))}</td><td>${gp.old_style_score ?? "—"}</td><td>${cp.compressed_det_9core ?? "—"}</td><td>${cp.codex_panel_score ?? "—"}</td></tr>`;
        }
        html += "</tbody></table>";
        host.innerHTML = html;
      }

      function escapeHtml(s) {
        return String(s ?? "")
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");
      }

      // Tabs logic
      const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
      const panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));
      function selectTab(tab) {
        tabs.forEach((t, idx) => {
          const active = t === tab;
          t.setAttribute("aria-selected", active ? "true" : "false");
          t.tabIndex = active ? 0 : -1;
          panels[idx].hidden = !active;
        });
      }
      tabs.forEach((t, idx) => {
        t.addEventListener("click", () => selectTab(t));
        t.addEventListener("keydown", (e) => {
          if (e.isComposing) return;
          if (e.key === "ArrowRight") {
            const next = tabs[(idx + 1) % tabs.length];
            selectTab(next);
            next.focus();
          } else if (e.key === "ArrowLeft") {
            const prev = tabs[(idx - 1 + tabs.length) % tabs.length];
            selectTab(prev);
            prev.focus();
          }
        });
      });

      document.getElementById("jump-to-submit-1").addEventListener("click", () => selectTab(document.getElementById("tab-submit")));
      document.getElementById("jump-to-submit-2").addEventListener("click", () => selectTab(document.getElementById("tab-submit")));
      document.getElementById("poem-filter").addEventListener("change", renderPoems);
      document.getElementById("evaluator-name").addEventListener("input", (e) => {
        state.evaluator = e.target.value;
        saveLocal();
      });

      document.getElementById("blind-eval-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const btn = document.getElementById("btn-submit-server");
        const payload = buildExportPayload();
        btn.disabled = true;
        try {
          const resp = await fetch("/api/submit", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          if (!resp.ok) throw new Error("HTTP " + resp.status);
          const data = await resp.json();
          showStatus("已成功保存至 " + data.saved_to + " 并完成人类校准统计。", "ok");
          if (data.calibration) renderCalibration(data.calibration);
        } catch (err) {
          showStatus("当前未连接到本地 Python 服务（file:// 模式下无法直接写盘），请点击右侧“下载 JSON 文件”保存到 experiments/vfse_v2_ga/panel_lab/human_labels.json。", "err");
        } finally {
          btn.disabled = false;
        }
      });

      document.getElementById("btn-download-json").addEventListener("click", () => {
        const blob = new Blob([JSON.stringify(buildExportPayload(), null, 2)], { type: "application/json;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "human_labels.json";
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        showStatus("已触发下载 human_labels.json；放入 experiments/vfse_v2_ga/panel_lab/ 后运行 calibrate_with_human.py 即可自动对齐。", "ok");
      });

      document.getElementById("btn-copy-json").addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(JSON.stringify(buildExportPayload(), null, 2));
          showStatus("已复制完整盲测 JSON 到剪贴板。", "ok");
        } catch (_) {
          showStatus("剪贴板权限受限，请改用“下载 JSON 文件”。", "err");
        }
      });

      document.getElementById("btn-reset-all").addEventListener("click", () => {
        state.pair_votes = {};
        state.poem_ratings = {};
        state.evaluator = "";
        document.getElementById("evaluator-name").value = "";
        saveLocal();
        renderPairs();
        renderPoems();
        showStatus("已清空当前浏览器保存的盲测进度。", "");
      });

      document.getElementById("confirm-reveal").addEventListener("change", (e) => {
        document.getElementById("btn-reveal").disabled = !e.target.checked;
      });
      document.getElementById("btn-reveal").addEventListener("click", renderReveal);

      loadSaved();
      document.getElementById("evaluator-name").value = state.evaluator || "";
      renderPairs();
      renderPoems();
      updateProgress();

      // Try syncing from local server if running under serve_blind_ui.py
      if (window.location.protocol.startsWith("http")) {
        fetch("/api/labels").then((r) => r.ok ? r.json() : null).then((res) => {
          if (res && res.ok && res.labels && (Object.keys(res.labels.pair_votes || {}).length || Object.keys(res.labels.poem_ratings || {}).length)) {
            if (!Object.keys(state.pair_votes).length && !Object.keys(state.poem_ratings).length) {
              state.pair_votes = res.labels.pair_votes || {};
              state.poem_ratings = res.labels.poem_ratings || {};
              state.evaluator = res.labels.evaluator || "";
              document.getElementById("evaluator-name").value = state.evaluator;
              renderPairs();
              renderPoems();
              updateProgress();
            }
          }
        }).catch(() => {});
      }
    })();
  </script>
</body>
</html>
"""


def build_ui() -> Path:
    blind_pack = json.loads((PANEL_DIR / "blind_pack.json").read_text(encoding="utf-8"))
    gt = json.loads((PANEL_DIR / "ground_truth_key.json").read_text(encoding="utf-8"))

    pilot_comp_path = PANEL_DIR / "pilot_comparison.json"
    codex_pw_path = PANEL_DIR / "codex_pairwise_verdicts.json"
    codex_poems = {}
    if pilot_comp_path.exists():
        for row in json.loads(pilot_comp_path.read_text(encoding="utf-8")).get("poems", []):
            codex_poems[row["blind_id"]] = {
                "compressed_det_9core": row.get("compressed_det_9core"),
                "codex_panel_score": row.get("codex_panel_score"),
            }
    codex_pairs = {}
    if codex_pw_path.exists():
        for row in json.loads(codex_pw_path.read_text(encoding="utf-8")).get("verdicts", []):
            codex_pairs[row["pair_id"]] = {"winner": row.get("winner")}

    reveal_obj = {
        "poems": {
            bid: {
                "source_group": p["source_group"],
                "original_id": p["original_id"],
                "old_style_score": p.get("old_style_score"),
            }
            for bid, p in gt["poems"].items()
        },
        "pairs": gt["pairs"],
        "codex_poems": codex_poems,
        "codex_pairs": codex_pairs,
    }
    reveal_b64 = base64.b64encode(json.dumps(reveal_obj, ensure_ascii=False).encode("utf-8")).decode("ascii")
    blind_json = json.dumps(blind_pack, ensure_ascii=False).replace("</", "<\\/")

    html = HTML_TEMPLATE.replace("__BLIND_PACK_JSON__", blind_json).replace("__REVEAL_B64__", reveal_b64)
    out = PANEL_DIR / "blind_ui.html"
    out.write_text(html, encoding="utf-8")
    print(f"Built {out} ({len(html)} chars)")
    return out


if __name__ == "__main__":
    build_ui()
