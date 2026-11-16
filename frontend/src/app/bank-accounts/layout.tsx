import type { Metadata } from "next";

export const metadata: Metadata = { title: "Bank accounts" };

export default function BankAccountsLayout({ children }: { children: React.ReactNode }) {
  return children;
}
