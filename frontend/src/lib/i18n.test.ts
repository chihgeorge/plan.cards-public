// Value: protects=every UI string passed to t()/tNow()/msg() has a zh-TW entry with the same {placeholders}, and a key shared by two area files has one translation; fails_when=a new English string ships untranslated, a translation drops or renames a {placeholder}, or two area files disagree; why_new=the dictionary is keyed by English text, so a missing entry silently shows English; seam=none; no_claim=translation quality
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { act, renderHook } from "@testing-library/react";
import { describe, expect, test, beforeEach, vi } from "vitest";
import { parts, zhTW } from "@/lib/locales/zh-TW";
import { translate, tNow, useLocaleStore, useT } from "@/lib/i18n";
import { formatDate } from "@/lib/utils";

const SRC = join(__dirname, "..");
const CALL = /\b(?:t|tNow|msg)\(\s*("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')/g;

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return name === "locales" ? [] : sourceFiles(p);
    if (p.endsWith(join("lib", "i18n.ts"))) return []; // its doc comments show t() examples
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [p] : [];
  });
}

function keysInSource(): Map<string, string> {
  const found = new Map<string, string>();
  for (const file of sourceFiles(SRC)) {
    for (const m of readFileSync(file, "utf8").matchAll(CALL)) {
      const lit = m[1];
      const key = lit.startsWith('"') ? JSON.parse(lit) : lit.slice(1, -1).replace(/\\'/g, "'");
      found.set(key, file.slice(SRC.length + 1));
    }
  }
  return found;
}

const placeholders = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

describe("zh-TW dictionary", () => {
  test("every string in the source has a translation", () => {
    const missing = [...keysInSource()].filter(([k]) => !(k in zhTW)).map(([k, f]) => `${f}: ${k}`);
    expect(missing).toEqual([]);
  });

  test("translations keep the same placeholders", () => {
    const bad = Object.entries(zhTW).filter(([en, zh]) => placeholders(en).join() !== placeholders(zh).join());
    expect(bad).toEqual([]);
  });

  test("a key in two area files has one translation", () => {
    const seen = new Map<string, string>();
    const clash: string[] = [];
    for (const dict of Object.values(parts)) {
      for (const [en, zh] of Object.entries(dict)) {
        if (seen.has(en) && seen.get(en) !== zh) clash.push(en);
        seen.set(en, zh);
      }
    }
    expect(clash).toEqual([]);
  });
});

describe("translate", () => {
  beforeEach(() => useLocaleStore.setState({ locale: "en" }));

  test("English returns the key with placeholders filled", () => {
    expect(translate("en", "Hello {name}", { name: "Lynn" })).toBe("Hello Lynn");
  });

  test("a context marker is hidden in English and picks its own translation", () => {
    expect(translate("en", "Calendar|view")).toBe("Calendar");
    expect(translate("zh-TW", "Calendar|view")).toBe(zhTW["Calendar|view"]);
    expect(zhTW["Calendar|view"]).not.toBe(zhTW["Calendar"]);
  });

  test("an unknown string falls back to English", () => {
    expect(translate("zh-TW", "No such string anywhere", undefined)).toBe("No such string anywhere");
  });

  test("tNow follows the saved choice", () => {
    useLocaleStore.getState().setLocale("zh-TW");
    expect(localStorage.getItem("locale")).toBe("zh-TW");
    expect(document.documentElement.lang).toBe("zh-Hant-TW");
    const key = Object.keys(zhTW)[0];
    if (key) expect(tNow(key)).toBe(zhTW[key]);
    useLocaleStore.getState().setLocale("en");
  });
});

describe("locale loading and use", () => {
  beforeEach(() => {
    localStorage.clear();
    useLocaleStore.setState({ locale: "en" });
    document.documentElement.lang = "en";
  });

  // Value: protects=loadLocale accepts only a saved "zh-TW" and falls back to English on junk or blocked storage; fails_when=readLocale trusts any stored string, or a storage exception escapes and crashes boot; why_new=no test called loadLocale; seam=none; no_claim=hydration timing in app-shell
  test("loadLocale reads the saved choice and falls back to English", () => {
    localStorage.setItem("locale", "zh-TW");
    useLocaleStore.getState().loadLocale();
    expect(useLocaleStore.getState().locale).toBe("zh-TW");
    expect(document.documentElement.lang).toBe("zh-Hant-TW");

    localStorage.setItem("locale", "fr");
    useLocaleStore.getState().loadLocale();
    expect(useLocaleStore.getState().locale).toBe("en");
    expect(document.documentElement.lang).toBe("en");

    useLocaleStore.setState({ locale: "zh-TW" });
    const spy = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    try {
      expect(() => useLocaleStore.getState().loadLocale()).not.toThrow();
      expect(useLocaleStore.getState().locale).toBe("en");
    } finally {
      spy.mockRestore();
    }
  });

  // Value: protects=switching language still works when localStorage.setItem throws (Safari private mode, blocked storage); fails_when=the try/catch around setItem is removed or applyLang/set move inside it; why_new=no test made setItem throw; seam=none; no_claim=the choice surviving a reload
  test("setLocale switches even when storage is blocked", () => {
    const spy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    try {
      expect(() => useLocaleStore.getState().setLocale("zh-TW")).not.toThrow();
      expect(useLocaleStore.getState().locale).toBe("zh-TW");
      expect(document.documentElement.lang).toBe("zh-Hant-TW");
    } finally {
      spy.mockRestore();
    }
  });

  // Value: protects=components using useT re-render with the new language after a switch; fails_when=useT's memo drops locale from its deps or reads the store without subscribing; why_new=tests only called translate/tNow directly; seam=none; no_claim=every component calls useT
  test("useT follows a language switch", () => {
    const key = Object.keys(zhTW)[0];
    const { result } = renderHook(() => useT());
    expect(result.current(key)).toBe(key.split("|")[0]);
    act(() => useLocaleStore.getState().setLocale("zh-TW"));
    expect(result.current(key)).toBe(zhTW[key]);
  });

  // Value: protects=formatDate formats in the chosen language while English output stays "Jan 5, 2025"; fails_when=formatDate goes back to a hard-coded "en-US", or currentDateLocale returns the wrong tag; why_new=utils.test.ts does not cover formatDate; seam=none; no_claim=dates rendered with other helpers
  test("formatDate follows the language", () => {
    expect(formatDate("2025-01-05")).toBe("Jan 5, 2025");
    useLocaleStore.setState({ locale: "zh-TW" });
    expect(formatDate("2025-01-05")).toBe("2025年1月5日");
    expect(formatDate(null)).toBe("—");
  });
});
