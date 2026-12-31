import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { HomePage, needs } from "@/components/home-page";
import { Providers } from "@/components/providers";
import type { Home } from "@/lib/api";

const home: Home = {
  waiting: { duplicates: 39, files: 1 },
  notices: [],
  justAdded: [{ id: "b1", title: "Suttree", author: "Cormac McCarthy", authorId: "a 1", cover: "", added: "", kinds: ["ebook"] }],
  formats: { audiobooks: { have: 1792, wanted: 20443 } },
  authors: { total: 1094, paused: 4 },
  lookups: 0,
  hardcoverLeft: null,
};
const session = {
  name: "Jane", role: "admin", admin: true, permissions: [], audio: true, accounts: true, signOut: true,
  scanning: false, review: 40, downloads: 0, waiting: {},
};

const answer = (answers: Record<string, unknown>) =>
  vi.stubGlobal("fetch", vi.fn(async (name: string) => {
    const body = answers[name];
    return new Response(JSON.stringify(body ?? { message: "It broke." }), { status: body ? 200 : 400 });
  }));
const show = () => render(<Providers><HomePage /></Providers>);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("problems come before questions", () => {
  const notice = { title: "Hardcover has no token", text: "", link: "config", action: "Open settings" };
  expect(needs({ ...home, notices: [notice] }).map((need) => need.title)).toEqual([
    "Hardcover has no token", "Possible duplicates", "File without a book",
  ]);
  expect(needs({ ...home, waiting: {} })).toEqual([]);
});

test("home for an admin", async () => {
  answer({ dataSession: session, dataHome: home, dataDownloads: { downloads: [], total: 0 } });
  show();
  expect(await screen.findByText("20,443 more wanted")).toBeTruthy();
  expect(await screen.findByText("Nothing is downloading.")).toBeTruthy();
  const book = screen.getAllByText("Suttree")[0].closest("a");
  expect(book?.getAttribute("href")).toBe("book?BookID=b1");
});

test("home for a friend has no maintenance", async () => {
  answer({ dataSession: { ...session, admin: false, role: "friend", permissions: ["ebook"] }, dataHome: home });
  show();
  expect(await screen.findByText("New in the library")).toBeTruthy();
  expect(screen.queryByText("Waiting for you")).toBeNull();
  expect(vi.mocked(fetch).mock.calls.map(([name]) => name)).not.toContain("dataDownloads");
});

test("a problem is shown, with a way to try again", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true, advanceTimeDelta: 200 });
  answer({ dataSession: session });
  show();
  expect(await screen.findByText("It broke.", {}, { timeout: 5000 })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  vi.useRealTimers();
});
