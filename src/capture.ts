// A game's launch options with and without Luch's Vulkan layer (luch-linux's luch-vkcap): the word in front that turns
// the layer on, everything the person wrote there kept as it was.
export const WORD = "LUCH_VKCAPTURE=1";

const parts = (options: string) => options.trim().split(/\s+/).filter(Boolean);

export const captures = (options: string): boolean => parts(options).includes(WORD);

export function withCapture(options: string, on: boolean): string {
  const now = options.trim();
  if (on === captures(now)) return now;
  if (on) {
    // Without %command% Steam hands the options to the game as its arguments: they go after it then.
    return now.includes("%command%") ? `${WORD} ${now}` : `${WORD} %command%${now ? " " + now : ""}`;
  }
  const rest = now.replace(new RegExp(`(^|\\s)${WORD}(?=\\s|$)\\s*`, "g"), "$1").trim();
  return rest === "%command%" ? "" : rest;
}
