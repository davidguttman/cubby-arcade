const test = require('node:test'), assert = require('node:assert/strict');
const words = require('../rocknix/adult/diagnostic-words.js');

function draw(...numbers) {
  return size => {
    assert.equal(size, 2);
    assert.ok(numbers.length);
    const n = numbers.shift();
    return Uint8Array.of(n >> 8, n & 255);
  };
}

test('each of 1024 first draws names a different short word; no repeats in a phrase', () => {
  const vocabulary = new Set();
  for (let i = 0; i < 1024; ++i) {
    const phrase = words(draw(i, 0, 0));
    assert.match(phrase, /^[a-z]{3,7} [a-z]{3,7} [a-z]{3,7}$/);
    const parts = phrase.split(' ');
    assert.equal(new Set(parts).size, 3);
    vocabulary.add(parts[0]);
  }
  assert.equal(vocabulary.size, 1024);
  for (const word of ['apple', 'river', 'moon']) assert.ok(vocabulary.has(word));
  for (const command of ['comma', 'dot', 'space', 'dash', 'period']) assert.ok(!vocabulary.has(command));
});

test('rejects incomplete ranges after each pick rather than biasing the first words', () => {
  assert.equal(words(draw(65535, 65535, 7, 65535, 9)), words(draw(1023, 7, 9)));
});

test('a stuck source cannot hang the diagnostics page', () => {
  assert.throws(() => words(draw(...Array(16).fill(65535))), /Could not draw/);
});

test('the adult page can load the same generator without CommonJS', () => {
  const page = {};
  const file = require.resolve('../rocknix/adult/diagnostic-words.js');
  require('node:vm').runInNewContext(require('node:fs').readFileSync(file, 'utf8'), page);
  assert.equal(page.diagnosticWords(draw(1, 2, 3)), words(draw(1, 2, 3)));
});
