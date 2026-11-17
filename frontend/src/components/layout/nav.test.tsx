// Value: protects=the Bank accounts link exists in both navs with one label and one href;
//   fails_when=an entry is dropped from top-nav or bottom-tabs, or the labels drift apart;
//   why_new=the frontend had no tests; seam=none; no_claim=layout at narrow widths
import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { BottomTabs } from "./bottom-tabs";

vi.mock("next/navigation", () => ({ usePathname: () => "/bank-accounts" }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>{children}</a>
  ),
}));

test("bottom tabs link to Bank accounts and mark it current", () => {
  render(<BottomTabs />);
  const link = screen.getByRole("link", { name: "Bank accounts" });
  expect(link).toHaveAttribute("href", "/bank-accounts");
  expect(link).toHaveAttribute("aria-current", "page");
});

vi.mock("@/hooks/use-app-store", () => {
  const state = {
    profiles: [], cards: [], selectedProfileId: "all", setSelectedProfileId: () => {}, darkMode: false,
    toggleDarkMode: () => {}, logout: () => {}, refresh: async () => {}, currentUser: null, authMode: "open",
    timezone: "", setTimezone: () => {},
  };
  return {
    useAppStore: Object.assign(
      (selector?: (s: typeof state) => unknown) => (selector ? selector(state) : state),
      { getState: () => state }
    ),
  };
});

test("top nav links to Bank accounts with the same label", async () => {
  const { TopNav } = await import("./top-nav");
  render(<TopNav />);
  const link = screen.getByRole("link", { name: "Bank accounts" });
  expect(link).toHaveAttribute("href", "/bank-accounts");
  expect(link).toHaveAttribute("aria-current", "page");
});

test("Card details link disappears when the server turns card details off", async () => {
  const { useAppStore } = await import("@/hooks/use-app-store");
  const state = useAppStore.getState() as unknown as { cardVaultEnabled?: boolean };
  state.cardVaultEnabled = false;
  try {
    render(<BottomTabs />);
    expect(screen.queryByRole("link", { name: "Card details" })).toBeNull();
    expect(screen.getByRole("link", { name: "Bank accounts" })).toBeInTheDocument();
  } finally {
    delete state.cardVaultEnabled;
  }
});

// Value: protects=the desktop nav drops Card details when the server turns the vault off, as the
//   bottom tabs do; fails_when=the filter is removed from top-nav's navLinks, leaving a link to a
//   page that is switched off; why_new=the test above renders BottomTabs only; seam=none;
//   no_claim=that the store value comes from the server (the store is mocked here)
test("top nav drops Card details when the server turns card details off", async () => {
  const { useAppStore } = await import("@/hooks/use-app-store");
  const { TopNav } = await import("./top-nav");
  const state = useAppStore.getState() as unknown as { cardVaultEnabled?: boolean };
  state.cardVaultEnabled = false;
  try {
    render(<TopNav />);
    expect(screen.queryByRole("link", { name: "Card details" })).toBeNull();
    expect(screen.getByRole("link", { name: "Bank accounts" })).toBeInTheDocument();
  } finally {
    delete state.cardVaultEnabled;
  }
});

test("top nav keeps Card details when the vault is on", async () => {
  const { TopNav } = await import("./top-nav");
  render(<TopNav />);
  expect(screen.getByRole("link", { name: "Card details" })).toHaveAttribute("href", "/card-details");
});
