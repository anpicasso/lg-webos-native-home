'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const text = name => readFileSync(resolve(__dirname, '..', name), 'utf8');

test('short Home label and full project name', () => {
  const app = JSON.parse(text('app/appinfo.json'));
  assert.equal(app.title, 'Gamepad Mapper');
  assert.equal(app.id, 'org.homebrew.gamepadmapper');
  const html = text('app/index.html');
  assert.match(html, /<title>Gamepad Mapper for webOS/);
  assert.doesNotMatch(html, /padremote/i);
  assert.match(text('README.md'), /^# Gamepad Mapper for webOS\r?\n/);
});
