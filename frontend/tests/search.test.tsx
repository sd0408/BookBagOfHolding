import { expect, test } from "vitest";
import { requestNote } from "@/components/requests-page";
import { authorsOf } from "@/components/search-page";
import type { BookRequest, FoundBook } from "@/lib/api";

test("the authors of what a source found", () => {
  const book = (title: string, author: string, authorId = "") => ({ title, author, authorId }) as FoundBook;
  const found = authorsOf([book("Dune", "Frank Herbert", "a1"), book("Sabriel", "Garth Nix"), book("Lirael", "Garth Nix")]);
  expect(found).toEqual([
    { name: "Garth Nix", id: "", knownFor: ["Sabriel", "Lirael"] },
    { name: "Frank Herbert", id: "a1", knownFor: ["Dune"] },
  ]);
  expect(authorsOf(["a", "b", "c", "d", "e"].map((name) => book("x", name)))).toHaveLength(4);
});

test("what happened with a request", () => {
  const request = (state: string, lastSearch: object | null = null) => ({ state, lastSearch }) as BookRequest;
  expect(requestNote(request("ready"), true)).toBe("");
  expect(requestNote(request("wanted"), true)).toBe("Waits for the next search");
  expect(requestNote(request("wanted"), false)).toContain("No search provider");
  expect(requestNote(request("wanted", { time: Date.now() / 1000 - 7200, result: "nothing", found: 0 }), true)).toBe("No release found, 2 hours ago");
});
