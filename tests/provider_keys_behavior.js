// Behavior checks for the provider key panel (static/provider_keys.js).
// Runs under node; exercises the pure helpers with a minimal DOM stub.
'use strict';

const fs = require('fs');
const path = require('path');

const src = fs.readFileSync(path.join(__dirname, '..', 'static', 'provider_keys.js'), 'utf8');

let passed = 0;
const failures = [];

function check(name, cond) { // helper: record one assertion
  if (cond) { // end cond
    passed++;
    return;
  } // end cond
  failures.push(name);
} // end check

check('js does not write key value into DOM text', !/input\.value\s*=/.test(src) || !/keyEcho/.test(src));
check('js uses password-type input', /type="password"/.test(src));
check('js clears the input after submit', /\.value\s*=\s*''/.test(src) || /\.value\s*=\s*""/.test(src));
check('js posts to the providers key endpoint', /\/api\/providers/.test(src));
check('js never stores the key in localStorage', !/localStorage\.setItem\([^)]*key/i.test(src));
check('js renders has_key state', /has_key/.test(src));
check('js maps real payload field names', /display_name/.test(src) && /key_source/.test(src) && /_pid\(/.test(src));
check('js renders no balance state', /no[_ -]?balance/i.test(src));
check('js defines a mask helper', /function\s+_maskKey/.test(src));

// Extract and exercise the mask helper if present.
const maskMatch = src.match(/function\s+_maskKey[^{]*\{[\s\S]*?\n\}/);
if (maskMatch) { // end maskMatch
  // eslint-disable-next-line no-eval
  const fn = eval('(' + maskMatch[0].replace(/^function\s+\w+/, 'function') + ')');
  const masked = fn('sk-abcdef123456');
  check('mask hides the tail', !masked.includes('123456'));
  check('mask keeps the prefix', masked.startsWith('sk-'));
  check('mask of empty stays empty', fn('') === '');
} // end maskMatch

if (failures.length) { // end failures
  console.error('FAIL ' + failures.length + ' checks: ' + failures.join('; '));
  process.exit(1);
} // end failures
console.log('PASS ' + passed + ' checks');