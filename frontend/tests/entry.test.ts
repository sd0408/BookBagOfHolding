import { expect, test } from "vitest";
import { browserName, foundText, passwordProblem } from "@/lib/entry";

test("the name of a browser", () => {
  expect(browserName("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36 Edg/140.0")).toBe("Edge on Windows");
  expect(browserName("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")).toBe("Safari on an iPhone");
  expect(browserName("Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0")).toBe("Firefox on Linux");
  expect(browserName("")).toBe("Another browser");
});

test("a new password", () => {
  expect(passwordProblem("short", "short")).toContain("at least 8");
  expect(passwordProblem("with a space", "with a space")).toContain("without spaces");
  expect(passwordProblem("long-enough", "long-enouhg")).toContain("different");
  expect(passwordProblem("long-enough", "long-enough")).toBe("");
});

test("what is in a folder", () => {
  expect(foundText("audiobook", { found: 1792, more: false })).toBe("Found, 1,792 audiobooks.");
  expect(foundText("ebook", { found: 1, more: false })).toBe("Found, 1 eBook file.");
  expect(foundText("ebook", { found: 900, more: true })).toBe("Found, more than 900 eBook files.");
  expect(foundText("ebook", { found: 0, more: false })).toContain("no books");
});
