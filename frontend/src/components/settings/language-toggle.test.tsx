// Value: protects=the toggle switches between English and Traditional Chinese and always names the other language, in both the icon and the menu-row variants; fails_when=the click sets the same locale, the NEXT map is inverted, or the row shows the current language instead of the target; why_new=no test rendered LanguageToggle; seam=none; no_claim=placement in top-nav, mobile menu or landing page
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test } from "vitest";
import { useLocaleStore } from "@/lib/i18n";
import { LanguageToggle } from "./language-toggle";

beforeEach(() => {
  localStorage.clear();
  useLocaleStore.setState({ locale: "en" });
});

test("icon toggle switches to Chinese and back", () => {
  render(<LanguageToggle />);
  fireEvent.click(screen.getByRole("button", { name: "Switch to Traditional Chinese (繁體中文)" }));
  expect(useLocaleStore.getState().locale).toBe("zh-TW");
  expect(localStorage.getItem("locale")).toBe("zh-TW");
  fireEvent.click(screen.getByRole("button", { name: "切換為英文 (English)" }));
  expect(useLocaleStore.getState().locale).toBe("en");
});

test("row toggle shows the language it switches to", () => {
  render(<LanguageToggle variant="row" />);
  expect(screen.getByText("繁體中文")).toHaveAttribute("lang", "zh-Hant-TW");
  fireEvent.click(screen.getByRole("button"));
  expect(useLocaleStore.getState().locale).toBe("zh-TW");
  expect(screen.getByText("English")).toHaveAttribute("lang", "en");
});
