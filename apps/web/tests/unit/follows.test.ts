import { describe, expect, it } from "vitest";
import { arrange, cleanQuery, type Block } from "@/lib/follows";

const block = (label: string, ids: number[]): Block => ({
  key: label,
  label,
  href: "/x",
  stories: ids.map((id) => ({ id, headline: `H${id}`, outlets: 2, updated: "" })),
});

describe("follows", () => {
  it("keeps words tidy and refuses what can't be searched", () => {
    expect(cleanQuery("  Elon   Musk ")).toBe("Elon Musk");
    expect(cleanQuery("Κύπρος")).toBe("Κύπρος");
    expect(cleanQuery("a")).toBeNull();
    expect(cleanQuery("!!!")).toBeNull();
    expect(cleanQuery("x".repeat(61))).toBeNull();
    expect(cleanQuery(5)).toBeNull();
  });

  it("shows each story once, and names what has nothing new", () => {
    const r = arrange([block("A", [1, 2, 3, 4]), block("B", [2, 5]), block("C", [])], new Set([1]));
    expect(r.blocks.map((b) => [b.label, b.stories.map((s) => s.id)])).toEqual([
      ["A", [2, 3, 4]],
      ["B", [5]],
    ]);
    expect(r.quiet).toEqual(["C"]);
    // All of its stories are already on the page: not "nothing new".
    expect(arrange([block("D", [1])], new Set([1])).quiet).toEqual([]);
  });
});
