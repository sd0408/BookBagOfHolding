import { expect, test } from "vitest";
import type { Session } from "@/lib/api";
import { mainMenu, otherPages } from "@/lib/menu";

const session = (extra: Partial<Session>): Session => ({
  name: "Jane",
  role: "friend",
  admin: false,
  permissions: [],
  audio: true,
  accounts: true,
  signOut: true,
  scanning: false,
  review: 0,
  downloads: 0,
  ...extra,
});
const names = (items: { name: string }[]) => items.map((item) => item.name);

test("an admin sees every entry", () => {
  const admin = session({ admin: true, review: 5 });
  expect(names(mainMenu(admin))).toEqual(["Home", "Books", "Authors", "Wanted", "Activity", "Review", "Settings"]);
  expect(mainMenu(admin).find((item) => item.name === "Review")?.count).toBe(5);
  expect(names(otherPages(admin))).toContain("New pages");
});

test("a friend only sees pages that open for them", () => {
  const friend = session({ permissions: ["audio", "ebook", "search", "status"] });
  expect(names(mainMenu(friend))).toEqual(["Home", "Books", "Authors", "Activity"]);
  expect(mainMenu(friend).find((item) => item.name === "Activity")?.href).toBe("metadataQueue");
  expect(names(otherPages(friend))).toEqual(["Audiobooks"]);
});

test("a manager gets the review page that managers may open", () => {
  const manager = session({ permissions: ["ebook", "manage_books", "history"] });
  expect(mainMenu(manager).find((item) => item.name === "Review")?.href).toBe("unmatchedFiles");
  expect(names(mainMenu(manager))).not.toContain("Settings");
});
