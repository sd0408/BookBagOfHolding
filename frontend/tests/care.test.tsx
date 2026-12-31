import { expect, test } from "vitest";
import { chosenCount } from "@/components/library-cleanup-page";
import { lastScan, updateText } from "@/components/maintenance-page";
import { following } from "@/components/review-page";
import type { Scan } from "@/lib/api";

test("the next question", () => {
  const rows = [{ id: 1 }, { id: 2 }, { id: 3 }];
  expect(following(rows, 1, [])).toBe(2);
  expect(following(rows, 3, [])).toBe(1);
  expect(following(rows, 1, [2])).toBe(3);
  expect(following(rows, 3, [1, 2, 3])).toBe(1); // everything is for later, so start again
  expect(following([{ id: 1 }], 1, [])).toBeNull();
});

test("what the last scan did", () => {
  const scan: Scan = { kind: "ebook", folder: "/books", running: false, stopping: false, problem: "", done: 3, total: 3, new: 1, finished: 1000, result: "finished" };
  expect(lastScan(scan, 1000 + 7200)).toBe("Finished 2 hours ago. It found 1 new file.");
  expect(lastScan({ ...scan, result: "failed" }, 1000)).toContain("log");
  expect(lastScan({ ...scan, finished: 0 })).toBe("");
});

test("how far the library update is", () => {
  expect(updateText({ step: "", paused: false, done: 0, total: 0 })).toBe("");
  expect(updateText({ step: "check", paused: true, done: 680, total: 1094 })).toBe("The check is paused, and 680 of 1,094 authors are done.");
  expect(updateText({ step: "checked", paused: false, done: 1, total: 1 })).toContain("report");
});

test("how many books a cleanup deletes", () => {
  const groups = { missing: 10, author: 5, chosen: 0, similar: 2, file: 100 };
  const kept = { missing: 3, author: 0, chosen: 0, similar: 0, file: 0 };
  expect(chosenCount({ groups, kept }, ["missing", "author"])).toBe(12);
  expect(chosenCount({ groups, kept }, [])).toBe(0);
});
