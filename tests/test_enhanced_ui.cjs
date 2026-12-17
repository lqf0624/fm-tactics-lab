const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ui = path.join(__dirname, '../src/tactics_ui');

function loadContext() {
 const listeners = {};
 const storage = new Map();
 const headerBar = {
  children: [],
  firstChild: null,
  insertBefore(el) { this.children.unshift(el); this.firstChild = this.children[0]; },
 };
 const elementsById = new Map();
 const ctx = {
  window: {
   addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
  },
  localStorage: {
   getItem: k => (storage.has(k) ? storage.get(k) : null),
   setItem: (k, v) => storage.set(k, String(v)),
  },
  document: {
   querySelector: sel => (sel === '.header-actions' ? headerBar : null),
   getElementById: id => elementsById.get(id) || null,
   createElement: tag => {
    const el = {
     tagName: tag.toUpperCase(),
     className: '',
     dataset: {},
     set id(v) { this._id = v; elementsById.set(v, this); },
     get id() { return this._id; },
     setAttribute() {},
     querySelectorAll: () => [],
    };
    return el;
   },
  },
  $: () => null,
  $$: () => [],
  esc: s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
  clone: o => structuredClone(o),
  toast: () => {},
  api: async url => {
   if (url === '/api/season/latest') {
    return { job: null };
   }
   if (url === '/api/season/rules') {
    return { rules: [{ id: 'auto', label: '自动匹配当前联赛规则' }] };
   }
   if (url.endsWith('/analytics')) {
    return {
     job_id: 'j1',
     total_verified_runs: 4,
     opponent_tiers_meta: { top: ['Club Alpha'], mid: ['Club Beta'], low: ['Club Gamma'] },
     significance: { level: 'significant', message: '统计显著差异（B 相对 A +12.0 分/38轮，z=2.30）' },
     variants: {
      A: {
       overall: { n: 2, points_per_38: 57.0, points_38_sd: 5.0, win_rate: 0.5, draw_rate: 0.0, loss_rate: 0.5, gf: 1.5, ga: 1.5, gd: 0.0, xg: 1.4, xga: 1.3, net_xg: 0.1, g_minus_xg: 0.1, shots: 12, sot: 5, shot_acc: 0.417, conversion_rate: 0.125, op_shots: 10, op_sot: 4, clean_sheet_rate: 0.0, possession: 0.52, pass_acc: 0.85, yellow_per_match: 2.0, red_per_38: 0.0, op_yellow_per_match: 1.5, time_bands: [{ band: '0-15', gf: 1, ga: 0, gf_per_38: 19.0, ga_per_38: 0.0, net_per_38: 19.0 }] },
       home_away: { home: { n: 1, points_per_38: 114.0, win_rate: 1, draw_rate: 0, loss_rate: 0, gf: 2, ga: 1, gd: 1, xg: 1.8, xga: 1.0, net_xg: 0.8, yellow_per_match: 1.0 }, away: { n: 1, points_per_38: 0, win_rate: 0, draw_rate: 0, loss_rate: 1, gf: 1, ga: 2, gd: -1, xg: 1.0, xga: 1.6, net_xg: -0.6, yellow_per_match: 3.0 } },
       opponent_tiers: { top: { n: 1, points_per_38: 0, win_rate: 0, draw_rate: 0, loss_rate: 1, gf: 1, ga: 2, gd: -1, net_xg: -0.6, yellow_per_match: 3.0 }, mid: { n: 0 }, low: { n: 1, points_per_38: 114, win_rate: 1, draw_rate: 0, loss_rate: 0, gf: 2, ga: 1, gd: 1, net_xg: 0.8, yellow_per_match: 1.0 } },
       players: [{ name: 'Player One', position: 'ST', position_group: 'FWD', appearances: 2, goals: 2, assists: 1, ga: 3, goals_per_38: 38.0, assists_per_38: 19.0, ga_per_38: 57.0, yellow: 0, yellow_per_38: 0.0, red: 0, red_per_38: 0.0, avg_end_condition: 79.4 }],
      },
      B: {
       overall: { n: 2, points_per_38: 76.0, points_38_sd: 4.0, win_rate: 0.5, draw_rate: 0.5, loss_rate: 0.0, gf: 2.0, ga: 1.0, gd: 1.0, xg: 1.8, xga: 0.9, net_xg: 0.9, g_minus_xg: 0.2, shots: 15, sot: 7, shot_acc: 0.467, conversion_rate: 0.133, op_shots: 8, op_sot: 3, clean_sheet_rate: 0.5, possession: 0.55, pass_acc: 0.87, yellow_per_match: 1.0, red_per_38: 0.0, op_yellow_per_match: 2.0, time_bands: [{ band: '0-15', gf: 2, ga: 0, gf_per_38: 38.0, ga_per_38: 0.0, net_per_38: 38.0 }] },
       home_away: { home: { n: 1, points_per_38: 114.0, win_rate: 1, draw_rate: 0, loss_rate: 0, gf: 3, ga: 1, gd: 2, net_xg: 1.2, yellow_per_match: 1.0 }, away: { n: 1, points_per_38: 38.0, win_rate: 0, draw_rate: 1, loss_rate: 0, gf: 1, ga: 1, gd: 0, net_xg: 0.6, yellow_per_match: 1.0 } },
       opponent_tiers: { top: { n: 1, points_per_38: 38, win_rate: 0, draw_rate: 1, loss_rate: 0, gf: 1, ga: 1, gd: 0, net_xg: 0.6, yellow_per_match: 1.0 }, mid: { n: 0 }, low: { n: 1, points_per_38: 114, win_rate: 1, draw_rate: 0, loss_rate: 0, gf: 3, ga: 1, gd: 2, net_xg: 1.2, yellow_per_match: 1.0 } },
       players: [{ name: 'Player Two', position: 'AMC', position_group: 'AM', appearances: 2, goals: 1, assists: 2, ga: 3, goals_per_38: 19.0, assists_per_38: 38.0, ga_per_38: 57.0, yellow: 1, yellow_per_38: 19.0, red: 0, red_per_38: 0.0, avg_end_condition: 82.1 }],
      },
     },
    };
   }
   return {};
  },
  desktopPositionNames: { ST: '中锋', AMC: '前腰', GK: '门将' },
  view: 'results',
  selectedJob: null,
  renderCalls: 0,
  render() { ctx.renderCalls += 1; },
  resultsView: () => '<div class="base-results">BASE</div>',
  bind: () => {},
 };
 vm.createContext(ctx);
 for (const f of ['tactical-analysis.js', 'enhanced-analytics.js', 'season-panel.js']) {
  vm.runInContext(fs.readFileSync(path.join(ui, f), 'utf8'), ctx, { filename: f });
 }
 return { ctx, headerBar, listeners };
}

(async () => {
 const { ctx, headerBar, listeners } = loadContext();

 // 1. Season button injection on DOMContentLoaded / bind
 (listeners.DOMContentLoaded || []).forEach(fn => fn());
 assert.equal(headerBar.children.length, 1);
 assert.equal(headerBar.children[0].id, 'open-season-suite');

 // 2. Running job skips heavy analytics fetch & shows placeholder
 ctx.selectedJob = { id: 'j_run', status: 'running', completed: 3, total: 10 };
 const runningHtml = ctx.resultsView();
 assert.match(runningHtml, /等待比赛结束后自动计算多维分层与球员统计/);

 // 3. Completed job triggers analytics fetch and renders full multi-dim tables, time bands & generic player table
 ctx.selectedJob = { id: 'j1', status: 'complete', completed: 4, total: 4 };
 const loadingHtml = ctx.resultsView();
 assert.match(loadingHtml, /正在计算多维分层与球员统计/);
 await new Promise(r => setTimeout(r, 20));
 assert.ok(ctx.renderCalls >= 1, 'Expected render() callback after analytics fetch');
 const loadedHtml = ctx.resultsView();
 assert.match(loadedHtml, /统计显著差异/);
 assert.match(loadedHtml, /主客场分层/);
 assert.match(loadedHtml, /对手强弱分层/);
 assert.match(loadedHtml, /Player Two/);
 assert.match(loadedHtml, /0-15'/);

 // 3b. Save-mode job folds duplicate home/away table into <details> and resolves zh-CN player names
 ctx.window.FM27I18n = { language: 'zh-CN' };
 ctx.resultNameCache = new Map([['j1', { rows: { B_0_H: { 0: { 1001: ['Player Two', '测试二号球员'] } } } }]]);
 ctx.selectedJob = { id: 'j1', status: 'complete', completed: 4, total: 4, experiment_type: 'save_opponents' };
 const saveHtml = ctx.resultsView();
 assert.match(saveHtml, /展开主客场扩展指标分层/);
 assert.match(saveHtml, /测试二号球员/);

 // 4. Tactical lab report sorts passing constraint rows above failing rows & renders badges
 const tacJob = {
  id: 't1', status: 'complete', completed: 12, total: 12,
  tactical_screen: { kind: 'role', exploration_seeds: [1, 2, 3, 4], validation_seeds: [5, 6] },
  tactical_report: [
   {
    phase: 0, slot: 10, position: 'ST', player: 'Forward X', group: '角色实验室', option: '抢点前锋', baseline_option: '中锋', adjustments: [],
    exploration: { pairs: 4, seeds: 4, win_rate: 0.75, baseline_win_rate: 0.5, win_delta: 0.25, win_error: 0.1, points: 2.25, xg_delta: 0.3, goals_against: 2.1, draw_rate: 0.0, yellow_cards: 3.0, yellow_delta: 1.5 },
    validation: { pairs: 0, seeds: 0 },
    constraint_status: { passed: false, violations: ['场均黄牌 3.00 > 1.50'], composite_score: 1.1 },
   },
   {
    phase: 0, slot: 10, position: 'ST', player: 'Forward X', group: '角色实验室', option: '拖后前锋', baseline_option: '中锋', adjustments: [],
    exploration: { pairs: 4, seeds: 4, win_rate: 0.5, baseline_win_rate: 0.5, win_delta: 0.0, win_error: 0.1, points: 1.75, xg_delta: 0.2, goals_against: 1.0, draw_rate: 0.25, yellow_cards: 1.0, yellow_delta: -0.5 },
    validation: { pairs: 2, seeds: 2, win_rate: 0.5, baseline_win_rate: 0.5, win_delta: 0.0, win_error: 0.1, points: 2.0, xg_delta: 0.25, goals_against: 1.0, draw_rate: 0.5, yellow_cards: 1.0, yellow_delta: -0.5 },
    constraint_status: { passed: true, violations: [], composite_score: 1.95 },
   },
  ],
 };
 ctx.selectedJob = tacJob;
 const tacHtml = ctx.resultsView();
 assert.match(tacHtml, /满足约束 · 1\.95/);
 assert.match(tacHtml, /超出约束：场均黄牌 3\.00 &gt; 1\.50/);
 assert.ok(tacHtml.indexOf('拖后前锋') < tacHtml.indexOf('抢点前锋'), 'Passing constraint candidate must sort before violating candidate');

 console.log('Enhanced UI tests passed: season button, running throttle, multi-dim analytics, time-bands, player table, and constraint sorting verified');
})().catch(err => { console.error(err); process.exitCode = 1; });
