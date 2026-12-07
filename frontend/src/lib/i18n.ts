"use client";

import { useCallback } from "react";
import { create } from "zustand";
import { zhTW } from "@/lib/locales/zh-TW";

export type Locale = "en" | "zh-TW";
export type Vars = Record<string, string | number>;

const LOCALE_KEY = "locale";

// English text is the key: a string with no zh-TW entry shows in English.
const dictionaries: Record<Locale, Record<string, string> | null> = { en: null, "zh-TW": zhTW };

// "Calendar|view": text after "|" tells apart one English word with two meanings; English shows only "Calendar".
export function translate(locale: Locale, en: string, vars?: Vars): string {
  const s = dictionaries[locale]?.[en] ?? en.split("|")[0];
  return vars ? s.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m)) : s;
}

/** Marks a constant as UI text so the dictionary test finds it; translate it with t(value) at render. */
export const msg = (en: string) => en;

function readLocale(): Locale {
  try {
    return localStorage.getItem(LOCALE_KEY) === "zh-TW" ? "zh-TW" : "en";
  } catch {
    return "en"; // storage blocked: English, never a crash
  }
}

interface LocaleState {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  /** Reads the saved choice. Called once after mount so the server render (always English) hydrates cleanly. */
  loadLocale: () => void;
}

function applyLang(locale: Locale) {
  if (typeof document !== "undefined") document.documentElement.lang = locale === "zh-TW" ? "zh-Hant-TW" : "en";
}

export const useLocaleStore = create<LocaleState>((set) => ({
  locale: "en",
  setLocale: (locale) => {
    try {
      localStorage.setItem(LOCALE_KEY, locale);
    } catch {
      // the choice just doesn't survive a reload
    }
    applyLang(locale);
    set({ locale });
  },
  loadLocale: () => {
    const locale = readLocale();
    applyLang(locale);
    set({ locale });
  },
}));

/** t("English text", { name }) in components; re-renders when the language changes. */
export function useT() {
  const locale = useLocaleStore((s) => s.locale);
  return useCallback((en: string, vars?: Vars) => translate(locale, en, vars), [locale]);
}

/** For code outside React (store actions, helpers): the language at call time. */
export function tNow(en: string, vars?: Vars): string {
  return translate(useLocaleStore.getState().locale, en, vars);
}

export function currentDateLocale(): string {
  return useLocaleStore.getState().locale === "zh-TW" ? "zh-TW" : "en-US";
}
