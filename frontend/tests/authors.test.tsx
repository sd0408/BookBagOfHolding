import { expect, test } from "vitest";
import { fate, firstColumn, lines, names } from "@/components/add-page";
import { amount, firstKinds } from "@/components/author-actions";
import { newBooks } from "@/components/author-page";
import { owned, together } from "@/components/authors-page";
import { seriesCounts } from "@/components/series-page";
import type { AuthorDetail, AuthorRow, Book, CsvRow, ListStatus } from "@/lib/api";

const kind = (have: number, wanted: number, missing: number) => ({ have, wanted, missing });

test("start with the kind that there is most of", () => {
  expect(firstKinds({ ebook: kind(16, 0, 10), audiobook: kind(20, 22, 106) })).toEqual(["audiobook"]);
  expect(firstKinds({ ebook: kind(16, 0, 10), audiobook: kind(20, 0, 0) })).toEqual(["ebook"]);
  expect(firstKinds({ ebook: kind(3, 0, 0) })).toEqual([]);
});

test("numbers in words", () => {
  expect(amount({ ebook: kind(0, 0, 1), audiobook: kind(0, 0, 1200) }, ["audiobook", "ebook"])).toBe("1,200 audiobooks and 1 eBook");
  expect(owned({ ebook: kind(1, 0, 0), audiobook: kind(0, 4, 4) })).toBe("1 eBook");
  const row = (n: number) => ({ kinds: { ebook: kind(n, n, n) } }) as unknown as AuthorRow;
  expect(together([row(1), row(2)])).toEqual({ ebook: kind(3, 3, 3) });
});

test("what happens with new books", () => {
  const author = (state: string, wanted: boolean) =>
    ({ state, kinds: { ebook: { ...kind(0, 0, 0), new: { wanted, own: true } } } }) as unknown as AuthorDetail;
  expect(newBooks(author("following", true))).toBe("Bookbag gets new eBooks.");
  expect(newBooks(author("following", false))).toContain("does not get them");
  expect(newBooks(author("paused", true))).toContain("Paused");
});

test("the books of a series that are missing", () => {
  const books = ["have", "wanted", "downloading", "skipped", "ignored"].map((state) => ({ states: { ebook: state } }) as Book);
  expect(seriesCounts(books)).toEqual({ ebook: kind(1, 2, 2) });
});

test("a pasted list", () => {
  expect(names('Gene  Wolfe\r\n# a comment\n"Le Guin, Ursula"; gene wolfe\n\n')).toEqual(["Gene Wolfe", "Le Guin, Ursula"]);
  expect(names(firstColumn('"Le Guin, Ursula",12\r\nGene Wolfe,3\n'))).toEqual(["Le Guin, Ursula", "Gene Wolfe"]);
  const status = { not_found: ["X"], waiting: [], stopped: ["Y"], added: [{ name: "Z", authorid: "1" }], existing: [] } as unknown as ListStatus;
  expect(lines(status).map((line) => [line.name, line.result])).toEqual([["X", "Not found"], ["Y", "Left out"], ["Z", "Added"]]);
});

test("what an import does with each row", () => {
  const row = (state?: string) => ({ title: "T", author: "A", match: state ? { states: { ebook: state } } : null }) as unknown as CsvRow;
  expect(fate(row(), ["ebook"])).toBe("lookup");
  expect(fate(row("skipped"), ["ebook"])).toBe("ready");
  expect(fate(row("skipped"), ["audiobook"])).toBe("nothing");
  expect(fate(row("have"), ["ebook"])).toBe("nothing");
  expect(fate({ ...row(), author: "" }, ["ebook"])).toBe("skip");
});
