import type { CardTemplate } from "@/types";

// Words that say nothing about which card it is (same list as the backend's suggestion).
const GENERIC = new Set(["card", "credit", "the", "visa", "mastercard", "signature", "infinite", "world", "elite", "by", "from", "of"]);

const allWords = (text: string) => text.toLowerCase().replace(/[^a-z0-9 ]+/g, " ").split(/\s+/).filter(Boolean);
const words = (text: string) => allWords(text).filter((w) => !GENERIC.has(w));

/** Edit distance, capped: we only care whether it is 0, 1 or 2. */
function distance(a: string, b: string): number {
  if (Math.abs(a.length - b.length) > 2) return 3;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return prev[b.length];
}

/** How well one typed word matches one card word: 1 exact, then prefix, then a typo. */
function wordScore(q: string, w: string): number {
  if (q === w) return 1;
  if (w.startsWith(q)) return 0.9;
  if (q.length >= 3 && w.includes(q)) return 0.7;
  const allowed = q.length >= 7 ? 2 : q.length >= 4 ? 1 : 0;
  const d = Math.min(distance(q, w), distance(q, w.slice(0, q.length)));
  return d <= allowed ? 0.6 : 0;
}

/**
 * 0..1: how well `query` matches `text`, forgiving abbreviations ("sapp pref"),
 * word order and small typos ("saphire"). 0 means some query word matched nothing.
 */
export function fuzzyScore(query: string, text: string): number {
  // A query of only generic words ("world elite") is still a search: match them too.
  const generic = !words(query).length;
  const q = generic ? allWords(query) : words(query);
  const t = generic ? allWords(text) : words(text);
  if (!q.length || !t.length) return 0;
  let total = 0;
  for (const qw of q) {
    const best = Math.max(...t.map((w) => wordScore(qw, w)));
    if (best === 0) return 0;
    total += best;
  }
  return total / q.length;
}

/** Templates best matching `query` first; ones that do not match are dropped. */
export function rankTemplates(templates: CardTemplate[], query: string): CardTemplate[] {
  return templates
    .map((t) => ({ t, s: fuzzyScore(query, `${t.issuer} ${t.name}`) }))
    .filter((x) => x.s > 0)
    .sort((a, b) => b.s - a.s)
    .map((x) => x.t);
}
