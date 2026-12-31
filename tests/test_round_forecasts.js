const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const page = fs.readFileSync('website/pl_mobile_template.html', 'utf8');
const ctx = vm.createContext({
  D: {league: 'pl', plSeason: '2026-27', llSeason: '2026-27', sel: 2},
  activeSeasonKey: lg => lg === 'pl' ? ctx.D.plSeason : ctx.D.llSeason,
  FORECASTS: {}, SHORTLIST_MIN: 55, gG: () => ({}), T: id => ({s: 'T' + id, b: ''}),
  scoreGuess: () => ({points: 0}), gFix: () => games,
});
const games = [1, 2, 3].map(id => ({id, e: 2, h: id, a: id + 3, fin: false}));
for (const m of games) {
  ctx.FORECASTS['pl:2026-27:' + m.id] = {
    h: m.h, a: m.a, gw: 2, rec: 'home', rh: 1, ra: 0, hp: 60, dp: 25, ap: 15,
    phg: 1.4, pag: 1.1, rank: m.id === 2 ? 1 : 0, slate: true,
  };
}
vm.runInContext(fs.readFileSync('website/learning_runtime.js', 'utf8'), ctx);
for (const [start, end] of [['function pred(', 'function rGW('],
  ['function isPlaceholderTeam', 'function wcPhase('], ['function rVsAI()', 'function exportGuesses']]) {
  vm.runInContext(page.slice(page.indexOf(start), page.indexOf(end)), ctx);
}
assert.equal(ctx.pred(1,4,2,games[0]).rh,1);
assert.equal(ctx.aiReadyMatch({...games[0], a: 7}), false);
assert.equal(ctx.aiReadyMatch({...games[0], source_fixture_id: 56}), false);
assert.match(ctx.rVsAI(), /T2 v T5/);
assert.doesNotMatch(ctx.rVsAI(), /Out of 5|Best Bet|NaN|undefined/);
games[1].fin = true;
games[1].hs = 1;
assert.doesNotMatch(ctx.rVsAI(), /1\/1|1-undefined/);
games[1].as = 0;
games.reverse();
assert.match(ctx.rVsAI(), /1\/1/);
ctx.FORECASTS['pl:2026-27:2'].rank = 0;
assert.match(ctx.rVsAI(), /No qualifying/);
ctx.D.plSeason = '2025-26';
assert.equal(ctx.aiReadyMatch(games[0]), false);
ctx.D.league = 'laliga';
assert.equal(ctx.aiReadyMatch(games[0]), false);
assert.equal(ctx.guessReadyMatch(games[0]), true);
ctx.D.league = 'wc';
ctx.D.tm = {};
assert.equal(ctx.aiReadyMatch(games[0]), true);
ctx.D.league = 'pl';
ctx.D.plSeason = '2026-27';
const key = 'pl:2026-27:1';
const locked = ctx.FORECASTS[key];
const preview = {...locked, preview:true, rank:1, at:'2026-12-30T08:00:00Z', lockAt:'2026-12-31T08:00:00Z'};
const m = games.find(g=>g.id===1);
ctx.FORECASTS = {[key]:preview};
vm.runInContext("Date.now=()=>Date.parse('2026-12-30T22:00:00Z')", ctx);
assert.equal(ctx.lockedForecast(m), null);
assert.equal(ctx.pred(m.h,m.a,m.e,m).preview,true);
assert.match(ctx.rVsAI(), /Early forecast/);
assert.match(ctx.rVsAI(), /31 Dec.*10:00.*Israel/);
assert.doesNotMatch(ctx.rVsAI(), /Locked shortlist|Awaiting round lock/);
assert.equal(ctx.aiReadyMatch({...m,fin:true}), false);
assert.equal(ctx.aiReadyMatch({...m,st:true}), false);
ctx.D.arch = true;
assert.equal(ctx.aiReadyMatch(m), false);
ctx.D.arch = false;
ctx.mergeForecasts({[key]:{...preview,rh:3,at:'2026-12-30T21:00:00Z'}});
ctx.mergeForecasts({[key]:preview});
assert.equal(ctx.pred(m.h,m.a,m.e,m).rh,3);
vm.runInContext("Date.now=()=>Date.parse('2026-12-31T08:00:00Z')", ctx);
assert.equal(ctx.lockedForecast(m).rh,3);
assert.doesNotMatch(ctx.rVsAI(), /Early forecast/);
ctx.mergeForecasts({[key]:{...preview,rh:5,at:'2026-12-31T08:10:00Z'}});
assert.equal(ctx.lockedForecast(m).rh,3);
ctx.mergeForecasts({[key]:locked});
ctx.mergeForecasts({[key]:{...preview,at:'2026-12-31T10:00:00Z'}});
assert.equal(ctx.lockedForecast(m).rh,1);

// The visible ranking must not change the measured shortlist.
for (const league of ['pl', 'laliga']) {
  ctx.D.league = league;
  games.length = 0;
  ctx.FORECASTS = {};
  [31, 60.5, 55, 51.4, 46.3, 52.5, 80].forEach((pct, i) => {
    const id = i + 1;
    games.push({id, e:2, h:id, a:id+10, fin:true, hs:1, as:0});
    const away = id === 4;
    ctx.FORECASTS[league+':2026-27:'+id] = {...locked, h:id, a:id+10,
      hp:away ? 28 : pct, ap:away ? pct : 10, dp:20, rec:away ? 'away':'home',
      rank:id===2 ? 1 : id===3 ? 2 : 0, slate:id!==7};
  });
  const report = ctx.roundForecasts(games.reverse(),2);
  assert.deepEqual(Array.from(report.leaders,x=>x.m.id),[2,3,6,4,5]);
  assert.deepEqual(Array.from(report.shortlist,x=>x.m.id),[2,3]);
  assert.equal(report.rank[6],undefined);
  const html = ctx.rVsAI();
  assert.equal(html.match(/<details class="rank-game/g).length,5);
  assert.match(html, /2 of 5 at 55%\+/);
  assert.match(html, /2\/2/);
  assert.doesNotMatch(html, /NaN|undefined/);
}
console.log('Round forecasts OK');
