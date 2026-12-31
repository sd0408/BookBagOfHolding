import { expect, test } from "vitest";
import type { Session } from "@/lib/api";
import { activityTabs, mainMenu } from "@/lib/menu";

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
  waiting: {},
  downloads: 0,
  requests: 0,
  lookups: 0,
  ...extra,
});
const names = (items: { name: string }[]) => items.map((item) => item.name);

test("an admin sees every entry", () => {
  const admin = session({ admin: true, review: 5 });
  expect(names(mainMenu(admin))).toEqual(["Home", "Books", "Authors", "Wanted", "Activity", "Metadata queue", "Review", "Settings"]);
  expect(mainMenu(admin).find((item) => item.name === "Review")?.count).toBe(5);
});

test("a friend only sees pages that open for them", () => {
  const friend = session({ permissions: ["audio", "ebook", "search", "status"] });
  expect(names(mainMenu(friend))).toEqual(["Home", "Books", "Authors", "My requests", "Reading list", "Metadata queue"]);
  expect(names(mainMenu(session({ permissions: ["ebook"] })))).toEqual(["Home", "Books", "Authors", "Reading list", "Metadata queue"]);
});

test("the review opens where there is something to do", () => {
  const manager = session({ permissions: ["ebook", "manage_books", "history"] });
  const review = (waiting: Session["waiting"]) => mainMenu({ ...manager, waiting }).find((item) => item.name === "Review")?.href;
  expect(review({ duplicates: 0, files: 3 })).toBe("unmatchedFiles");
  expect(review({ duplicates: 2, files: 3 })).toBe("bookMatches");
  expect(review({ duplicates: 0, files: 0 })).toBe("bookMatches");
  expect(names(mainMenu(manager))).not.toContain("Settings");
  expect(names(mainMenu(session({ permissions: ["force", "logs"] })))).toEqual(["Home", "Reading list", "Metadata queue", "Maintenance", "Logs"]);
});

test("the parts of Activity", () => {
  const admin = session({ admin: true, lookups: 7 });
  expect(names(activityTabs(admin))).toEqual(["Downloading", "Requests", "Searches", "History", "Blocked"]);
  expect(mainMenu(admin).find((item) => item.name === "Metadata queue")?.count).toBe(7);
  expect(names(activityTabs(session({ admin: true, accounts: false })))).not.toContain("Requests");
  expect(activityTabs(session({ permissions: ["ebook", "status"] }))).toEqual([]);
  // without the downloads, a manager still needs a way to the requests
  expect(names(mainMenu(session({ permissions: ["manage_books", "status"] })))).toContain("Requests");
});
