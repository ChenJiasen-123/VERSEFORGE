'use strict';

const $ = id => document.getElementById(id);
const state = {
  csrf: null,
  busy: false,
  configured: false,
  mockMode: false,
  job: null,
  jobData: null,
  selectedCandidateId: null,
  poem: null,
  wfId: null,
  wfPoll: null,
  jobPoll: null,
  lastErrorReport: null,
  programs: [],
};

const samples = {
  object: '题画绝句：为一件日常器物题诗\n要求：五绝或七绝一首，须在诗题中标注所题器物；诗中不得出现该器物的名称，只能写其形、声、用、痕。',
  future: '写给十年后的自己，但那时AI已替你回信\n要求：写一首诗，不超过30行；诗中包含你写给十年后自己的一句话和一个自动回复/系统提示的片段（可以是短信、邮件退信、AI助手提醒），两者不得互相解释。',
  gushi: '冬日雪后独自穿过老街\n要求：五言古风，8句，适合机器人深情朗诵。',
};

const phases = {
  queued: '已排队，正在等候创作',
  planning: '正在解析要求并构建遗传演化初始构思',
  evolving: '正在运行多代遗传算法候选矩阵（交叉 / 变异）',
  writing: '正在写作',
  checking: '正在核对题目要求',
  revising: '正在调整与要求冲突的部分',
};

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(state.csrf ? { 'X-CSRF-Token': state.csrf } : {}),
      ...(options.headers || {}),
    },
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || '本地服务暂时没有回应。');
  return data;
}

function count() {
  $('input-count').textContent = `${$('prompt').value.length} 字`;
}

function setError(message) {
  $('error').textContent = message || '';
  $('error').hidden = !message;
}

function setBusy(busy, phase = '', percent = null) {
  state.busy = busy;
  $('generate').disabled = busy || !state.configured;
  $('again').disabled = busy || !state.poem || !state.configured;
  $('progress').hidden = !busy;
  $('progress-text').textContent = phases[phase] || phase || '正在创作';
  if (percent !== null) {
    $('progress-bar').style.width = `${Math.max(2, Math.min(100, percent))}%`;
  } else if (!busy) {
    $('progress-bar').style.width = '0%';
  }
  $('generate').textContent = busy ? '多代演化中，请稍候…' : ($('ga-matrix-toggle').checked ? '生成多代候选诗歌矩阵' : '生成一版作品');
}

function list(id, rows) {
  $(id).replaceChildren(
    ...(rows.length ? rows : ['无特别指定。']).map(text => {
      const node = document.createElement('li');
      node.textContent = text;
      return node;
    })
  );
}

function syncExpansionField() {
  $('expansion-model-field').hidden = $('expansion-mode').value === 'none';
}

function syncGaFields() {
  $('ga-params-row').hidden = !$('ga-matrix-toggle').checked;
  if (!state.busy) {
    $('generate').textContent = $('ga-matrix-toggle').checked ? '生成多代候选诗歌矩阵' : '生成一版作品';
  }
}

function syncRobotFields() {
  $('live-robot-fields').hidden = $('robot-mode').value !== 'live';
}

function showErrorExitModal(report) {
  if (!report) return;
  state.lastErrorReport = report;
  $('error-modal-meta').textContent = `阶段：${report.stage || 'workflow'} · 退出码：${report.exit_code ?? 2} · 时间：${report.timestamp_local || ''}`;
  $('error-modal-summary').textContent = `[${report.error_type || 'Error'}] ${report.summary || '工作流异常退出'}`;
  $('error-modal-suggestions').replaceChildren(
    ...(report.suggestions || ['请查看日志后重试。']).map(tip => {
      const li = document.createElement('li');
      li.textContent = tip;
      return li;
    })
  );
  const logLines = [...(report.logs || []), report.traceback ? '\n--- 异常堆栈 ---\n' + report.traceback : ''].filter(Boolean);
  $('error-modal-trace').textContent = logLines.join('\n') || report.summary || '';
  $('error-modal').hidden = false;
}

function renderSelectedPoem(poem, label = '') {
  if (!poem || !poem.lines) return;
  state.poem = poem;
  $('empty').hidden = true;
  $('poem').hidden = false;
  $('dispatch-panel').hidden = false;
  $('poem-title').textContent = poem.title || '无题';
  $('poem-lines').replaceChildren(
    ...poem.lines.map(text => {
      if (!text) {
        const gap = document.createElement('div');
        gap.className = 'stanza-gap';
        gap.setAttribute('aria-hidden', 'true');
        return gap;
      }
      const p = document.createElement('p');
      p.textContent = text;
      return p;
    })
  );
  if (label) {
    $('selected-banner').hidden = false;
    $('selected-banner').textContent = label;
  } else {
    $('selected-banner').hidden = true;
  }
  $('dispatch-selected-tag').textContent = state.selectedCandidateId ? `已选定 ${state.selectedCandidateId}` : `已选定《${poem.title}》`;
  $('copy').disabled = false;
  $('download').disabled = false;
  $('again').disabled = state.busy || !state.configured;
}

function renderGaMatrix(matrix, { partial = false } = {}) {
  const rows = matrix?.rows || [];
  if (!rows.length) {
    $('ga-matrix-section').hidden = true;
    return;
  }
  $('ga-matrix-section').hidden = false;
  const total = matrix.total_candidates || rows.reduce((acc, r) => acc + (r.candidates?.length || 0), 0);
  const recId = matrix.recommended_id || '';
  $('ga-matrix-meta').textContent = partial
    ? `实时演化中 · 已生成 ${total} 首`
    : `共 ${rows.length} 代 · ${total} 首候选（点击任意卡片选择）`;

  const grid = $('ga-matrix-grid');
  grid.replaceChildren();

  for (const row of rows) {
    const rowBox = document.createElement('div');
    rowBox.className = 'ga-gen-row';
    const rowTitle = document.createElement('div');
    rowTitle.className = 'ga-gen-title';
    rowTitle.textContent = `第 ${row.generation} 代（${(row.candidates || []).length} 首候选）`;
    rowBox.append(rowTitle);

    const cards = document.createElement('div');
    cards.className = 'ga-cards';
    for (const cand of row.candidates || []) {
      const card = document.createElement('div');
      card.className = 'ga-card' + (state.selectedCandidateId === cand.id ? ' selected' : '');
      card.tabIndex = 0;
      card.setAttribute('role', 'button');

      const top = document.createElement('div');
      top.className = 'ga-card-top';
      const cid = document.createElement('span');
      cid.className = 'ga-cid';
      cid.textContent = cand.id;

      const badges = document.createElement('div');
      badges.className = 'ga-badges';
      if (cand.id === recId) {
        const b = document.createElement('span');
        b.className = 'ga-badge rec';
        b.textContent = '推荐';
        badges.append(b);
      }
      const fit = document.createElement('span');
      fit.className = 'ga-badge';
      fit.textContent = `分 ${cand.fitness ?? '-'}`;
      badges.append(fit);

      const chk = document.createElement('span');
      chk.className = 'ga-badge ' + (cand.constraints_passed ? 'pass' : 'warn');
      chk.textContent = cand.constraints_passed ? '通过' : `待核(${(cand.hard_issues || []).length})`;
      badges.append(chk);

      top.append(cid, badges);

      const meta = document.createElement('div');
      meta.className = 'ga-card-meta';
      const parents = (cand.parents || []).length ? `亲代: ${cand.parents.join(' × ')}` : '初代生成';
      const delta = typeof cand.delta_fitness === 'number' ? ` (${cand.delta_fitness >= 0 ? '+' : ''}${cand.delta_fitness.toFixed(1)})` : '';
      meta.textContent = `${cand.operator_label || cand.operator} · ${parents}${delta}`;

      const title = document.createElement('div');
      title.className = 'ga-card-title';
      title.textContent = cand.poem?.title || '无题';

      const lines = document.createElement('div');
      lines.className = 'ga-card-lines';
      lines.textContent = (cand.poem?.lines || []).join('\n');

      card.append(top, meta, title, lines);
      const selectThis = () => {
        state.selectedCandidateId = cand.id;
        renderGaMatrix(matrix, { partial });
        renderSelectedPoem(cand.poem, `当前选定：${cand.id} · ${cand.operator_label || ''} · 适应度 ${cand.fitness}`);
      };
      card.addEventListener('click', selectThis);
      card.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          selectThis();
        }
      });
      cards.append(card);
    }
    rowBox.append(cards);
    grid.append(rowBox);
  }
}

function render(job) {
  state.jobData = job;
  const result = job.result;
  if (!result || result.status === 'unsupported') {
    state.poem = null;
    $('poem').hidden = true;
    $('ga-matrix-section').hidden = true;
    $('dispatch-panel').hidden = true;
    $('expansion-card').hidden = true;
    $('empty').hidden = false;
    $('understanding').hidden = true;
    $('style-review').hidden = true;
    $('meter-review').hidden = true;
    $('copy').disabled = $('download').disabled = $('again').disabled = true;
    setError(result?.message || job.error || '没有得到作品。');
    if (result?.error_report) showErrorExitModal(result.error_report);
    return;
  }

  state.job = job.id;
  if (result.rows && result.candidates_by_id) {
    if (!state.selectedCandidateId || !result.candidates_by_id[state.selectedCandidateId]) {
      state.selectedCandidateId = result.recommended_id || Object.keys(result.candidates_by_id)[0];
    }
    renderGaMatrix(result);
    const chosen = result.candidates_by_id[state.selectedCandidateId] || { poem: result.recommended_poem, id: state.selectedCandidateId };
    renderSelectedPoem(chosen.poem, `当前选定：${chosen.id || ''} · ${chosen.operator_label || '推荐定稿'} · 适应度 ${chosen.fitness ?? '-'}`);
  } else if (result.poem) {
    state.selectedCandidateId = null;
    $('ga-matrix-section').hidden = true;
    renderSelectedPoem(result.poem);
  }

  $('saved').textContent = job.status === 'awaiting_selection' ? '矩阵已保存，请挑选一首下发展示台与实机' : '已保存至本机';

  const brief = result.brief;
  if (brief) {
    $('understanding').hidden = false;
    list('requirements', brief.requirements || []);
    list('optional-examples', brief.examples || []);
    const dirs = (brief.directions || []).map((d, i) => (i === brief.selected_direction ? '【主选方向 ' + (i + 1) + '】' : '【候选方向 ' + (i + 1) + '】') + d);
    list('all-directions', dirs);
    $('direction').textContent = '首候选出发方向：' + (brief.directions?.[brief.selected_direction] || '');
  }
}

async function refreshProgramsList() {
  try {
    const data = await api('/api/programs');
    state.programs = data.programs || [];
    const sel = $('existing-program-select');
    sel.replaceChildren();
    if (!state.programs.length) {
      const opt = document.createElement('option');
      opt.value = '';
      opt.textContent = '暂无已校验节目包';
      sel.append(opt);
      $('dispatch-existing-btn').disabled = true;
      return;
    }
    for (const p of state.programs) {
      const opt = document.createElement('option');
      opt.value = p.id;
      opt.textContent = `${p.title} · ${Number(p.duration_s).toFixed(1)}s · [${p.directory_name}]`;
      sel.append(opt);
    }
    $('dispatch-existing-btn').disabled = false;
  } catch (_) {}
}

async function history() {
  const rows = await api('/api/jobs');
  for (const target of ['history', 'mobile-history']) {
    $(target).replaceChildren();
    if (!rows.length) {
      const p = document.createElement('p');
      p.className = 'muted small';
      p.textContent = '第一首诗，正等着一个题目。';
      $(target).append(p);
    }
    for (const row of rows) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'history-item';
      const title = document.createElement('strong');
      title.textContent = row.title || row.prompt.split('\n')[0].slice(0, 42);
      const meta = document.createElement('span');
      const statusLabel = row.status === 'completed' ? '已完成' : row.status === 'awaiting_selection' ? '待选定下发' : row.status === 'failed' ? '异常' : '创作中';
      meta.textContent = new Date(row.created * 1000).toLocaleString('zh-CN', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) + ' · ' + statusLabel;
      button.append(title, meta);
      button.addEventListener('click', async () => {
        if (state.busy) return;
        setError('');
        try {
          const job = await api('/api/jobs/' + row.id);
          $('prompt').value = job.prompt;
          $('genre').value = job.request?.genre || 'modern';
          $('expansion-mode').value = job.request?.expansion_mode || 'expand_v1';
          $('expansion-model').value = job.request?.expansion_model || 'deepseek-reasoner';
          syncExpansionField();
          $('style-mode').value = job.request?.style_mode || 'rpe_v6';
          $('auto-polish').value = job.request?.auto_polish === 'on' ? 'on' : 'off';
          $('preference').value = job.request?.preference || '';
          count();
          if (job.status === 'completed' || job.status === 'awaiting_selection') {
            state.selectedCandidateId = null;
            render(job);
          } else if (job.status === 'failed') {
            setError(job.error);
            if (job.result?.error_report) showErrorExitModal(job.result.error_report);
          } else {
            state.job = job.id;
            setBusy(true, job.status);
            pollJob(job.id);
          }
        } catch (e) {
          setError(e.message);
        }
      });
      $(target).append(button);
    }
  }
}

async function pollJob(id) {
  try {
    const job = await api('/api/jobs/' + id);
    if (job.live_progress) {
      const lp = job.live_progress;
      setBusy(true, lp.stage || job.status, lp.percent ?? null);
      if (lp.rows && lp.rows.length) {
        renderGaMatrix({ rows: lp.rows, total_candidates: lp.completed_candidates }, { partial: true });
      }
    }
    if (job.status === 'completed' || job.status === 'awaiting_selection' || job.status === 'failed') {
      setBusy(false);
      if (job.status === 'failed') {
        setError(job.error);
        if (job.result?.error_report) showErrorExitModal(job.result.error_report);
      } else {
        state.selectedCandidateId = null;
        render(job);
      }
      await history();
      return;
    }
    state.jobPoll = setTimeout(() => pollJob(id), 900);
  } catch (e) {
    setBusy(false);
    setError(e.message);
  }
}

async function generate(previous = null) {
  if (state.busy) return;
  if (!$('compose-form').reportValidity()) return;
  setError('');
  setBusy(true, 'queued', 3);
  $('saved').textContent = '';
  try {
    const job = await api('/api/jobs', {
      method: 'POST',
      body: JSON.stringify({
        prompt: $('prompt').value,
        genre: $('genre').value,
        expansion_mode: $('expansion-mode').value,
        expansion_model: $('expansion-model').value,
        style_mode: $('style-mode').value,
        auto_polish: $('auto-polish').value,
        preference: $('preference').value,
        previous,
        ga_matrix: $('ga-matrix-toggle').checked,
        ga_generations: Number($('ga-generations').value),
        ga_population: Number($('ga-population').value),
      }),
    });
    state.job = job.id;
    await history();
    await pollJob(job.id);
  } catch (e) {
    setBusy(false);
    setError(e.message);
  }
}

function collectRobotOptions() {
  return {
    robot_mode: $('robot-mode').value,
    voice_engine: $('voice-engine').value,
    transport: $('transport-mode').value,
    overwrite: $('overwrite-build').checked,
    host: $('robot-host').value.trim(),
    user: $('robot-user').value.trim() || 'robot',
    port: Number($('robot-port').value || 22),
    dds_profile: $('dds-profile').value.trim(),
    password_env: $('password-env').value.trim(),
    password: $('robot-password').value,
  };
}

function renderWorkflowState(wf) {
  $('wf-progress-box').hidden = false;
  $('wf-stage-label').textContent = wf.status === 'completed'
    ? (wf.reused_program ? '已完成（已复用现有节目包，跳过重新编译）' : '节目制作与信号下发完成')
    : wf.status === 'failed'
      ? '工作流异常退出'
      : `执行中：${wf.stage || 'processing'}`;
  $('wf-percent-label').textContent = `${wf.percent || 0}%`;
  $('wf-progress-bar').style.width = `${Math.max(2, Math.min(100, wf.percent || 0))}%`;
  $('wf-logs').textContent = (wf.logs || []).join('\n');
  $('wf-logs').scrollTop = $('wf-logs').scrollHeight;

  if (wf.preview_url || wf.signal_verification) {
    $('wf-signal-card').hidden = false;
    const sv = wf.signal_verification || {};
    const counts = sv.counts || {};
    const reuseNote = wf.reused_program ? '✅ 已复用已有节目包（零重建）<br>' : '';
    const linkHtml = wf.preview_url ? `3D 展示台：<a href="${wf.preview_url}" target="_blank" rel="noopener">${wf.preview_url}</a><br>` : '';
    const verifyHtml = wf.signal_verification
      ? `信号下发确认：<strong>${sv.dispatched_verified ? '已实测/遥测确认发出' : '已记录'}</strong>（mode=${sv.mode || '-'}, transport=${sv.transport || '-'}, 音频块=${counts.audio_chunks || 0}, 面部帧=${counts.face || 0}, 上肢=${counts.body || 0}, HAL回执=${sv.hal_feedback_count || 0}）`
      : '3D 展示台已同步打开，正在下发同步控制信号…';
    $('wf-signal-card').innerHTML = reuseNote + linkHtml + verifyHtml;
  }
}

async function pollWorkflow(wfId) {
  try {
    const wf = await api('/api/workflows/' + wfId);
    renderWorkflowState(wf);
    if (wf.status === 'completed' || wf.status === 'failed') {
      $('produce-btn').disabled = false;
      $('dispatch-existing-btn').disabled = false;
      $('robot-password').value = '';
      if (wf.status === 'completed') {
        await refreshProgramsList();
      } else if (wf.error_report) {
        showErrorExitModal(wf.error_report);
      }
      return;
    }
    state.wfPoll = setTimeout(() => pollWorkflow(wfId), 800);
  } catch (e) {
    $('produce-btn').disabled = false;
    $('dispatch-existing-btn').disabled = false;
    setError(e.message);
  }
}

async function startProduceSelected() {
  if (!state.job || !state.poem) return;
  clearTimeout(state.wfPoll);
  $('produce-btn').disabled = true;
  $('wf-signal-card').hidden = true;
  try {
    const payload = {
      ...collectRobotOptions(),
      candidate_id: state.selectedCandidateId,
      poem: state.poem,
      genre: state.jobData?.result?.genre || $('genre').value,
    };
    const resp = await api(`/api/jobs/${state.job}/produce`, { method: 'POST', body: JSON.stringify(payload) });
    state.wfId = resp.workflow_id;
    await pollWorkflow(resp.workflow_id);
  } catch (e) {
    $('produce-btn').disabled = false;
    setError(e.message);
  }
}

async function dispatchExistingProgram() {
  const pid = $('existing-program-select').value;
  if (!pid) return;
  clearTimeout(state.wfPoll);
  $('dispatch-existing-btn').disabled = true;
  $('dispatch-panel').hidden = false;
  $('wf-signal-card').hidden = true;
  try {
    const payload = { ...collectRobotOptions(), program_id: pid };
    const resp = await api('/api/programs/dispatch', { method: 'POST', body: JSON.stringify(payload) });
    state.wfId = resp.workflow_id;
    await pollWorkflow(resp.workflow_id);
  } catch (e) {
    $('dispatch-existing-btn').disabled = false;
    setError(e.message);
  }
}

async function checkRobotConnection() {
  $('check-robot-btn').disabled = true;
  $('robot-check-status').textContent = '正在检查机器人 SSH 与 ROS2 状态…';
  try {
    const res = await api('/api/robot/check', { method: 'POST', body: JSON.stringify(collectRobotOptions()) });
    if (res.status === 'ready') {
      $('robot-check-status').textContent = `实机连通就绪 (${res.host})`;
    } else {
      $('robot-check-status').textContent = `未就绪：${res.error || '检查失败'}`;
    }
  } catch (e) {
    $('robot-check-status').textContent = `检查出错：${e.message}`;
  } finally {
    $('check-robot-btn').disabled = false;
  }
}

function plainText() {
  return state.poem ? state.poem.title + '\n\n' + state.poem.lines.join('\n') : '';
}

$('expansion-mode').addEventListener('change', syncExpansionField);
$('ga-matrix-toggle').addEventListener('change', syncGaFields);
$('robot-mode').addEventListener('change', syncRobotFields);
syncExpansionField();
syncGaFields();
syncRobotFields();

$('compose-form').addEventListener('submit', e => { e.preventDefault(); generate(); });
$('again').addEventListener('click', () => generate(state.poem));
$('prompt').addEventListener('input', count);
$('produce-btn').addEventListener('click', startProduceSelected);
$('dispatch-existing-btn').addEventListener('click', dispatchExistingProgram);
$('refresh-programs-btn').addEventListener('click', refreshProgramsList);
$('check-robot-btn').addEventListener('click', checkRobotConnection);
$('select-recommended-btn').addEventListener('click', () => {
  const res = state.jobData?.result;
  if (res?.recommended_id && res?.candidates_by_id?.[res.recommended_id]) {
    const cand = res.candidates_by_id[res.recommended_id];
    state.selectedCandidateId = cand.id;
    renderGaMatrix(res);
    renderSelectedPoem(cand.poem, `当前选定：${cand.id} · ${cand.operator_label || ''} · 适应度 ${cand.fitness}`);
  }
});

$('open-stage-top').addEventListener('click', async () => {
  try {
    await api('/api/preview/open', {
      method: 'POST',
      body: JSON.stringify({ mode: $('robot-mode').value === 'build-only' ? 'local' : 'robot' }),
    });
  } catch (e) {
    setError(e.message);
  }
});

document.querySelectorAll('[data-example]').forEach(button =>
  button.addEventListener('click', () => {
    if (state.busy) return;
    $('prompt').value = samples[button.dataset.example];
    if (button.dataset.example === 'gushi') $('genre').value = 'gushi';
    count();
    $('prompt').focus();
  })
);

$('copy').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(plainText());
    $('saved').textContent = '已复制作品';
  } catch {
    setError('浏览器暂未允许复制，可选中文字复制，或下载文字。');
  }
});

$('download').addEventListener('click', () => {
  const url = URL.createObjectURL(new Blob([plainText()], { type: 'text/plain;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = (state.poem.title || 'poem').replace(/[<>:"/\\|?*]/g, '_') + '.txt';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

$('new').addEventListener('click', () => {
  if (state.busy) return;
  state.poem = null;
  state.selectedCandidateId = null;
  $('prompt').value = '';
  $('preference').value = '';
  count();
  $('poem').hidden = true;
  $('ga-matrix-section').hidden = true;
  $('dispatch-panel').hidden = true;
  $('expansion-card').hidden = true;
  $('empty').hidden = false;
  $('understanding').hidden = true;
  $('style-review').hidden = true;
  $('meter-review').hidden = true;
  $('result-note').hidden = true;
  $('saved').textContent = '';
  $('copy').disabled = $('download').disabled = $('again').disabled = true;
  setError('');
  $('prompt').focus();
});

$('error-modal-close').addEventListener('click', () => { $('error-modal').hidden = true; });
$('error-modal-copy').addEventListener('click', async () => {
  if (!state.lastErrorReport) return;
  try {
    await navigator.clipboard.writeText(JSON.stringify(state.lastErrorReport, null, 2));
    $('error-modal-meta').textContent += ' · 已复制到剪贴板';
  } catch (_) {}
});
$('error-modal-retry').addEventListener('click', () => {
  $('error-modal').hidden = true;
  if (state.job && state.poem) startProduceSelected();
  else generate();
});
$('error-modal-exit').addEventListener('click', async () => {
  try {
    await api('/api/shutdown', { method: 'POST', body: '{}' });
  } catch (_) {}
  window.close();
});

(async () => {
  try {
    const session = await api('/api/session');
    state.csrf = session.csrf;
    state.configured = session.configured;
    state.mockMode = Boolean(session.mock_mode);
    $('connection').textContent = session.mock_mode
      ? '本地工作台已就绪（离线 Mock 模式）'
      : session.configured
        ? '本地工作台已就绪'
        : 'DeepSeek API 未配置（请检查 .env）';
    $('connection').classList.toggle('ready', session.configured);

    try {
      const cfgResp = await api('/api/config');
      const c = cfgResp.config || {};
      if (c.genre) $('genre').value = c.genre;
      if (c.style_mode) $('style-mode').value = c.style_mode;
      if (c.expansion_mode) $('expansion-mode').value = c.expansion_mode;
      if (c.expansion_model) $('expansion-model').value = c.expansion_model;
      if (c.auto_polish !== undefined) $('auto-polish').value = c.auto_polish ? 'on' : 'off';
      if (c.ga_generations) $('ga-generations').value = String(c.ga_generations);
      if (c.ga_population) $('ga-population').value = String(c.ga_population);
      if (c.robot_mode) $('robot-mode').value = c.robot_mode;
      if (c.voice_engine) $('voice-engine').value = c.voice_engine;
      if (c.transport) $('transport-mode').value = c.transport;
      if (c.host) $('robot-host').value = c.host;
      if (c.user) $('robot-user').value = c.user;
      if (c.port) $('robot-port').value = String(c.port);
      if (c.dds_profile) $('dds-profile').value = c.dds_profile;
      if (c.password_env) $('password-env').value = c.password_env;
      syncExpansionField();
      syncGaFields();
      syncRobotFields();
    } catch (_) {}

    setBusy(false);
    await Promise.all([history(), refreshProgramsList()]);
  } catch (e) {
    state.configured = false;
    setBusy(false);
    $('connection').textContent = '本地服务未连接';
    setError(e.message);
  }
})();
