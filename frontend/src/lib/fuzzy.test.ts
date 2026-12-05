import { describe, expect, it } from "vitest";
import type { CardTemplate } from "@/types";
import { fuzzyScore, rankTemplates } from "./fuzzy";

const t = (id: string, issuer: string, name: string) => ({ id, issuer, name }) as CardTemplate;
const all = [
  t("chase/csp", "Chase", "Chase Sapphire Preferred"),
  t("chase/csr", "Chase", "Chase Sapphire Reserve"),
  t("chase/ink", "Chase", "Ink Business Preferred"),
  t("amex/gold", "Amex", "American Express Gold Card"),
];

describe("fuzzy template search", () => {
  it("matches abbreviations in any order", () => {
    expect(rankTemplates(all, "sapp pref")[0].id).toBe("chase/csp");
    expect(rankTemplates(all, "pref sapphire")[0].id).toBe("chase/csp");
  });
  it("forgives a typo", () => {
    expect(rankTemplates(all, "saphire reserv")[0].id).toBe("chase/csr");
  });
  it("drops cards where a typed word matches nothing", () => {
    expect(rankTemplates(all, "gold").map((x) => x.id)).toEqual(["amex/gold"]);
    expect(fuzzyScore("platinum", "Chase Sapphire Preferred")).toBe(0);
  });
  it("ranks a bank account name against templates", () => {
    expect(rankTemplates(all, "CHASE SAPPHIRE PREF")[0].id).toBe("chase/csp");
  });
  it("still searches when every typed word is generic", () => {
    const fe = t("citi/fe", "Citi", "AAdvantage World Elite Mastercard");
    expect(rankTemplates([...all, fe], "world elite").map((x) => x.id)).toEqual(["citi/fe"]);
  });
});
