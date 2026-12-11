// The code typed when a receiver asks for pairing, decided without the panel: what main.py's code_rule says the
// field takes (from luchd's pairing state) and what goes to luchd. As GNOME's code.js and luch-parity's
// spec/pair_codes.json. Never sent by itself at some length: on Pair only (a TV locks out after wrong tries).
// SPDX-License-Identifier: GPL-3.0-or-later

/** A Luch receiver's six digits, an AirPlay device's 4 to 8 (an LG shows 4) or its password. */
export type Rule = { min: number; max: number; hint: number | null; password: boolean };

export const SIX: Rule = { min: 6, max: 6, hint: 6, password: false };

/** The digits of a typed code (spaces and dashes between them dropped), the password as typed, or null. */
export function cleanCode(text: string, rule: Rule): string | null {
  if (rule.password) return text.length > 0 ? text : null;
  const digits = text.replace(/[ \t\r\n-]/g, "");
  return /^[0-9]+$/.test(digits) && digits.length >= rule.min && digits.length <= rule.max ? digits : null;
}
