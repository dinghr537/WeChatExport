'use strict';
// node src/test_jump.cjs [path/to/index.html]
// 只加载时间定位函数，所有消息分块都在内存中生成。
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const file = process.argv[2] || path.join(__dirname, 'index.html');
const html = fs.readFileSync(file === '-' ? 0 : file, 'utf8');
const region = html.match(/\/\/\s*TIME-LOOKUP-BEGIN\b([\s\S]*?)\/\/\s*TIME-LOOKUP-END\b/);
assert.ok(region, '缺少 // TIME-LOOKUP-BEGIN 和 // TIME-LOOKUP-END 标记');
const makeLookup = new Function('chunk', 'number', 'titleTime',
  '"use strict";\n' + region[1] + '\nreturn locateTime;');
const number = v => Math.max(0, Number(v) || 0);
const titleTime = v => {const d = new Date(Number(v) * 1000); return v > 0 && !isNaN(+d) ? d : null};
const base = 1700000000, width = 600;
let checks = 0, worst = 0;
async function check(label, c, block, target, expected, maxReads = Math.max(8, c.chunks * 3)) {
  let reads = 0;
  const chunk = async (chat, i) => {
    assert.equal(chat.id, c.id, label + ' 会话不符');
    assert.ok(Number.isSafeInteger(i) && i >= 0 && i < c.chunks, label + ' 分块越界 ' + i);
    assert.ok(++reads <= maxReads, label + ' 读取分块超过 ' + maxReads + ' 次');
    await Promise.resolve();
    return block(i);
  };
  const locate = makeLookup(chunk, number, titleTime);
  const actual = await locate(c, target);
  assert.deepStrictEqual(actual, expected, label + '，目标秒数 ' + target +
    '，期望 ' + JSON.stringify(expected) + '，实际 ' + JSON.stringify(actual));
  checks++;
  if (c.chunks >= 1000) worst = Math.max(worst, reads);
}
async function samples(label, chunks, probes) {
  const data = chunks.map(values => values.map(t => ({t})));
  const dated = [];
  for (const [c, rows] of data.entries()) for (const [i, {t}] of rows.entries()) {
    if (titleTime(t)) dated.push({c, i, t});
  }
  const chat = {id:'mock-' + label, count:data.reduce((n, r) => n + r.length, 0),
    chunks:data.length, latest:dated.at(-1)?.t || 0};
  for (const target of probes) {
    const expected = dated.find(m => m.t >= target) || dated.at(-1) || null;
    await check(label, chat, i => data[i], target, expected);
  }
}
async function main() {
  const probes = [0, 1, 9, 10, 11, 19, 20, 21, 30, 31, 39, 40, 41, base];
  await samples('空会话', [], [0, base]);
  await samples('没有可用时间', [[0, 0], [0], [0, 0]], [0, 1, base]);
  await samples('单条', [[10]], probes);
  await samples('同一块内的无效时间和重复时间', [[0, 10, 0, 20, 20, 0, 40, 0]], probes);
  await samples('无时间分块夹在有效分块之间', [[0], [0, 10], [0], [20, 0, 30], [40], [0]], probes);
  await samples('超过日期范围的时间不可定位', [[10, 2 ** 53], [2 ** 53], [30, 40, 2 ** 53]], probes);
  await samples('跨块相同时间', [[10, 20, 20], [20, 20], [20, 30, 40], [40, 40]], probes);
  await samples('首尾同秒', [[10], [10], [10, 10]], probes);
  let loading = true, loaded = 0;
  const stop = makeLookup(async () => {
    loaded++;
    loading = false;
    return [{t:0}];
  }, number, titleTime);
  assert.equal(await stop({id:'cancel', chunks:512}, 10, () => loading), null);
  assert.equal(loaded, 1, '日历关闭后不再读取其他无日期文件');
  checks++;
  const a = Array.from({length:width}, (_, i) => base + i * 2);
  const b = Array.from({length:width}, (_, i) => a.at(-1) + i * 3);
  await samples('600 条整块和短尾块', [a, b, [b.at(-1), b.at(-1) + 20]],
    [0, base - 1, base, base + 1, a.at(-1) - 1, a.at(-1), a.at(-1) + 1,
     b.at(-1) - 2, b.at(-1), b.at(-1) + 1, b.at(-1) + 20, b.at(-1) + 21]);
  // 每 7 条有相同的时间，这样重复时间会越过 600 条边界。
  // 测试不构造全量数据库，oracle 也由位置公式直接计算。
  for (const size of [1025, 4096]) {
    const count = size * width - 37;
    const clock = p => base + 3 * Math.floor(p / 7);
    const chat = {id:'mock-' + size, chunks:size, count, latest:clock(count - 1)};
    const block = i => Array.from({length:Math.min(width, count - i * width)},
      (_, j) => ({t:clock(i * width + j)}));
    const budget = 2 * Math.ceil(Math.log2(size + 1)) + 6;
    const targets = [base - 1, base, base + 1, chat.latest - 1, chat.latest, chat.latest + 1];
    for (const idx of [1, 7, 123, Math.floor(size / 2), size - 1]) {
      const t = clock(idx * width);
      targets.push(t - 1, t, t + 1);
    }
    for (const target of targets) {
      const p = Math.min(count - 1, Math.max(0, Math.ceil((target - base) / 3) * 7));
      const expected = {c:Math.floor(p / width), i:p % width, t:clock(p)};
      await check(size + ' 块二分查找', chat, block, target, expected, budget);
    }
    // 全部同一秒也应直接找到第一个位置，不应线性向前回扫重复值。
    const equal = {...chat, latest:base};
    await check(size + ' 块全同秒', equal,
      i => Array.from({length:Math.min(width, count - i * width)}, () => ({t:base})),
      base, {c:0, i:0, t:base}, budget);
  }
  console.log('PASS 时间跳转 ' + checks + ' 例，最大 4096 块。大样本单次最多读取 ' + worst + ' 块。');
}
main().catch(error => {console.error(error.stack);process.exitCode=1});
