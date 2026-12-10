// src/icons.ts against luch-parity's spec/icons.json (icons_cases.json): node --experimental-strip-types --test
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {kind, rowIcon, WORDS} from '../src/icons.ts';
import {ICON_PATHS} from '../src/iconPaths.ts';

const spec = JSON.parse(readFileSync(new URL('./icons_cases.json', import.meta.url)));

test("a device's kind", () => {
    for (const c of spec.kind)
        assert.equal(kind(c.row, c.role), c.want, c.id);
});

test("a row's icon", () => {
    for (const c of spec.row)
        assert.equal(rowIcon(c.row), c.want, c.id);
});

test('the words are the spec\'s', () => assert.deepEqual(WORDS, spec.words));

test('every icon the plugin can draw is there', () => {
    for (const id of ['tray-idle', 'state-showing', ...spec.ids.kind])
        assert.ok(ICON_PATHS[id]?.length > 0, id);
    for (const c of spec.kind)
        assert.ok(ICON_PATHS[rowIcon({name: c.row.name, model: c.row.model, screen: c.row.screen, group: c.row.group})], c.id);
});
