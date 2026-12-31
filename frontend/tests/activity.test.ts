import { expect, test } from "vitest";
import { progressText } from "@/components/downloading-page";
import { nextTry } from "@/components/lookups-page";
import { appName, moment } from "@/lib/books";

test("how far a download is", () => {
  expect(progressText(undefined, "SABNZBD")).toBe("");
  expect(progressText(null, "SABNZBD")).toBe("Progress unknown");
  expect(progressText(0, "SABNZBD")).toBe("Waiting to start");
  expect(progressText(72, "SABNZBD")).toBe("72%");
  expect(progressText(100, "SABNZBD")).toContain("Finished");
  expect(progressText(null, "BLACKHOLE")).toContain("folder");
});

test("dates and names of apps", () => {
  const now = new Date("2026-12-31T12:00:00");
  expect(moment("2026-12-28 21:14:00", now).replace(/\s/g, " ")).toBe("Dec 28, 9:14 PM");
  expect(moment("2025-12-28 21:14:00", now)).toContain("2025");
  expect(moment("yesterday", now)).toBe("yesterday");
  expect(appName("QBITTORRENT")).toBe("qBittorrent");
  expect(appName("Something")).toBe("Something");
});

test("when a lookup is tried again", () => {
  expect(nextTry({ front: false, next: 0 })).toBe("");
  expect(nextTry({ front: true, next: 0 })).toBe("When its turn comes");
  expect(nextTry({ front: true, next: 7300 }, 0)).toBe("Next try in 2 hours");
});
