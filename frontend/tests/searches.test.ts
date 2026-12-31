import { expect, test } from "vitest";
import { duration, reason, when } from "@/components/searches-page";
import { allStarted } from "@/lib/books";

test("why no search runs", () => {
  expect(reason({ why: "", until: 0 })).toBe("");
  expect(reason({ why: "paused", until: 0 })).toContain("paused");
  expect(reason({ why: "limits", until: 7300 }, 0)).toContain("continues in 2 hours");
});

test("how long the books in line take", () => {
  expect(duration(0, 40)).toBe("");
  expect(duration(39, 40)).toBe("less than a day");
  expect(duration(40_000, 2000)).toBe("about 20 days");
});

test("when a book has its next search", () => {
  const row = { searching: false, asked: false, held: false, due: 86_400 * 12 + 5 };
  expect(when(row, "later", 0)).toBe("Next search in 12 days");
  expect(when(row, "next", 0)).toBe("When its turn comes");
  expect(when({ ...row, asked: true }, "next", 0)).toBe("Someone asked for it");
  expect(when({ ...row, held: true }, "later", 0)).toBe("Waits for a decision");
  expect(when({ ...row, searching: true }, "later", 0)).toBe("Searching now");
});

test("what a search for all does", () => {
  expect(allStarted({ started: 1, waiting: 0 })).toBe("Searching for 1 wanted book, a few at a time.");
  expect(allStarted({ started: 0, waiting: 2000 })).toContain("2,000 books had a search not long ago");
});
