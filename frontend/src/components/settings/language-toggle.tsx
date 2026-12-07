"use client";

import { Languages } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useLocaleStore } from "@/lib/i18n";
import { cn } from "@/lib/utils";

// Each language names itself, so the control reads right whichever one is showing.
const NEXT = { en: { locale: "zh-TW", label: "繁體中文" }, "zh-TW": { locale: "en", label: "English" } } as const;

export function LanguageToggle({ variant = "icon", className }: { variant?: "icon" | "row"; className?: string }) {
  const locale = useLocaleStore((s) => s.locale);
  const setLocale = useLocaleStore((s) => s.setLocale);
  const next = NEXT[locale];
  const label = locale === "en" ? "Switch to Traditional Chinese (繁體中文)" : "切換為英文 (English)";

  if (variant === "row") {
    return (
      <button
        onClick={() => setLocale(next.locale)}
        className="flex items-center gap-3 w-full px-3 py-3 rounded-lg hover:bg-muted transition-colors"
        aria-label={label}
      >
        <Languages className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span className="text-sm" lang={next.locale === "zh-TW" ? "zh-Hant-TW" : "en"}>{next.label}</span>
      </button>
    );
  }
  return (
    <Button size="icon" variant="ghost" className={cn("h-9 w-9 shrink-0", className)} onClick={() => setLocale(next.locale)} title={label} aria-label={label}>
      <Languages className="h-4 w-4" aria-hidden="true" />
    </Button>
  );
}
