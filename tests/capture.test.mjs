// src/capture.ts: node --experimental-strip-types --test
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {captures, withCapture} from '../src/capture.ts';

test('turned on in front of what the person wrote', () => {
    assert.equal(withCapture('', true), 'LUCH_VKCAPTURE=1 %command%');
    assert.equal(withCapture('  ', true), 'LUCH_VKCAPTURE=1 %command%');
    assert.equal(withCapture('-novid -w 1280', true), 'LUCH_VKCAPTURE=1 %command% -novid -w 1280');
    assert.equal(withCapture('PROTON_LOG=1 gamemoderun %command% -dx11', true), 'LUCH_VKCAPTURE=1 PROTON_LOG=1 gamemoderun %command% -dx11');
    assert.equal(withCapture('LUCH_VKCAPTURE=1 %command%', true), 'LUCH_VKCAPTURE=1 %command%');
});

test('turned off, the rest stays', () => {
    assert.equal(withCapture('LUCH_VKCAPTURE=1 %command%', false), '');
    assert.equal(withCapture('LUCH_VKCAPTURE=1 PROTON_LOG=1 %command% -a "b  c"', false), 'PROTON_LOG=1 %command% -a "b  c"');
    assert.equal(withCapture('PROTON_LOG=1 LUCH_VKCAPTURE=1 %command%', false), 'PROTON_LOG=1 %command%');
    assert.equal(withCapture('-novid', false), '-novid');
});

test('only the whole word counts', () => {
    assert.ok(captures('A=1 LUCH_VKCAPTURE=1 %command%'));
    assert.ok(!captures('DISABLE_LUCH_VKCAPTURE=1 %command%'));
    assert.ok(!captures('LUCH_VKCAPTURE=10 %command%'));
});
