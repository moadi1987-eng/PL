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
console.log('Round forecasts OK');
