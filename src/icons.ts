// Which of Luch's icons a thing is (luch-parity spec/icons.json, as every platform; tests/icons.test.mjs). Their
// drawings are src/iconPaths.ts, made from the copies in assets/icons.
// SPDX-License-Identifier: GPL-3.0-or-later

/** The words a device's name or model is told by; short ones as whole words. The spec's `words`. */
export const WORDS: Record<string, string[]> = {
  console: ["steam deck", "steamdeck", "deck"],
  projector: ["projector", "проектор", "проєктор", "xgimi", "mogo"],
  computer: ["laptop", "macbook", "imac", "mac mini", "macmini", "mac studio", "macstudio", "chromebook", "pixelbook", "galaxy book", "desktop", "linux", "windows", "thinkpad", "ноутбук", "компьютер", "комп’ютер", "комп'ютер", "pc", "mac"],
  phone: ["phone", "smartphone", "телефон", "pixel", "iphone", "ipad", "galaxy", "tablet", "планшет"],
  whole_words: ["pc", "mac", "deck", "phone"],
  order: ["console", "projector", "computer", "phone"],
};

type Row = { name?: string; model?: string; screen?: boolean; group?: boolean; way?: string; showing?: boolean; paused?: boolean; asleep?: boolean };

function has(text: string, words: string[]): boolean {
  const t = text.toLowerCase();
  const tokens = new Set(t.split(/[^0-9a-zа-яёіїєґ_]+/));
  return words.some((w) => (WORDS.whole_words.includes(w) ? tokens.has(w) : t.includes(w)));
}

/** A device's kind: a speaker without a screen, a group, then by its name or model; else a TV or a computer. */
export function kind(row: Row, role: string = "receiver"): string {
  if (row.screen === false) return "kind-speaker";
  if (row.group) return "kind-group";
  const text = `${row.name ?? ""} ${row.model ?? ""}`;
  for (const k of WORDS.order) if (has(text, WORDS[k])) return `kind-${k}`;
  return role === "receiver" ? "kind-tv" : "kind-computer";
}

/** The icon at a row's start: showing (paused), off on the network, a group, the way it would use, else its kind. */
export function rowIcon(row: Row): string {
  if (row.showing) return row.paused ? "state-paused" : "state-showing";
  if (row.asleep) return "state-asleep";
  if (row.group) return "kind-group";
  return row.way ? `way-${row.way}` : kind(row, "receiver");
}
