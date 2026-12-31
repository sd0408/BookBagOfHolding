import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { missing } from "@/components/book-list";
import { chips, visibleColumns } from "@/components/books-page";
import { Providers } from "@/components/providers";
import { ReleasesPage } from "@/components/releases-page";
import { otherList } from "@/components/wanted-page";
import type { Book, Session } from "@/lib/api";
import { ago, ahead, day, language, lastResult, rights, size } from "@/lib/books";

const admin = {
  name: "Jane", role: "admin", admin: true, permissions: [], audio: true, accounts: true, signOut: true,
  scanning: false, review: 0, waiting: {}, downloads: 0,
} as unknown as Session;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

test("columns keep their order and leave out audiobooks when they are off", () => {
  expect(visibleColumns({ cols: "ebook.author.audiobook.nonsense" }, admin)).toEqual(["author", "audiobook", "ebook"]);
  expect(visibleColumns({ cols: "ebook.audiobook" }, { ...admin, audio: false })).toEqual(["ebook"]);
  expect(visibleColumns({}, admin)).not.toContain("rating");
});

test("filters in words", () => {
  expect(chips({ view: "all", q: "king", ebook: "have", rating: "4", author: "a1" }, "Stephen King")).toEqual([
    ["ebook", "eBook: In library"], ["rating", "Rated 4 or better"], ["author", "By Stephen King"],
  ]);
});

test("what someone can still get", () => {
  expect(missing({ states: { ebook: "have", audiobook: "ignored" } } as Book)).toEqual(["audiobook"]);
  expect(missing({ states: { ebook: "wanted" } } as Book)).toEqual([]);
});

test("friends request, and only people with the permission may do more", () => {
  expect(rights(admin)).toMatchObject({ get: true, keep: true, verb: "Get" });
  const friend = { ...admin, admin: false, permissions: ["ebook", "search", "status"] } as unknown as Session;
  expect(rights(friend)).toMatchObject({ get: true, keep: false, edit: false, verb: "Request" });
  expect(rights(undefined).get).toBe(false);
});

test("states that moved from the Wanted page to the Books page", () => {
  expect(otherList("Skipped", "AudioBook")).toBe("books?view=all&audiobook=skipped");
  expect(otherList("ToRead")).toBe("books?view=all&reading=toread");
  expect(otherList("Wanted")).toBe("");
});

test("dates, sizes and languages", () => {
  expect(ago(1000, 1010)).toBe("just now");
  expect(ago(0, 3 * 86_400)).toBe("3 days ago");
  expect(ahead(5 * 3600 + 5)).toBe("in 5 hours");
  expect([day("2008-10-14"), day("2009"), day("0000"), day("")]).toEqual(["Oct 14, 2008", "2009", "", ""]);
  expect([size(0), size(6_500_000), size(2 * 1024 ** 3)]).toEqual(["", "6.2 MB", "2.0 GB"]);
  expect([language("fr"), language("not a code"), language("")]).toEqual(["French", "not a code", ""]);
  expect(lastResult({ time: 0, result: "rejected", found: 1 })).toBe("1 release found, none good enough");
});

test("choose a release", async () => {
  window.history.replaceState(null, "", "/interactiveSearch?bookid=b1&library=eBook");
  const release = { provider: "Indexer", mode: "nzb", size: 5_000_000, date: "", blocked: false };
  const answers: Record<string, unknown> = {
    dataSession: admin,
    dataBook: { id: "b1", title: "Suttree", author: "Cormac McCarthy", cover: "", formats: [] },
    dataReleases: { releases: [
      { ...release, title: "Suttree epub", url: "http://x/1", score: 100, problem: "" },
      { ...release, title: "Other", url: "http://x/2", score: 20, problem: "Below your match score of 80" },
    ] },
    dataDownloadRelease: {},
  };
  const ask = vi.fn(async (name: string, init?: RequestInit) => {
    void init;
    return new Response(JSON.stringify(answers[name.split("?")[0]] ?? { message: "It broke." }));
  });
  vi.stubGlobal("fetch", ask);
  render(<Providers><ReleasesPage /></Providers>);
  expect(await screen.findByText("1 release passes your filters")).toBeTruthy();
  expect(screen.getByText("Below your match score of 80")).toBeTruthy();
  fireEvent.click(screen.getAllByRole("button", { name: /^Download/ })[0]);
  await waitFor(() => expect(ask.mock.calls.some(([name]) => name === "dataDownloadRelease")).toBe(true));
  expect(await screen.findByText("The release was sent to the download app.")).toBeTruthy();
});
