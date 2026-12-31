import { expect, test } from "vitest";
import type { Session } from "@/lib/api";
import { edit, findSettings, inUse, settingsMenu, unsaved, type Setting, type SettingGroup, type SettingSection } from "@/lib/settings";

const field = (key: string, label: string, hint = ""): Setting => ({ key, label, hint, kind: "text", unit: "", more: false, value: "" });
const group = (title: string, fields: Setting[], switches: SettingGroup["switches"] = []): SettingGroup =>
  ({ title, text: "", advanced: false, app: switches.length ? title : "", switches, fields });
const apps: SettingSection = {
  name: "apps", title: "Download apps", text: "",
  groups: [group("SABnzbd", [field("SAB_CAT", "Category"), field("SAB_API", "API key")], [{ key: "NZB_DOWNLOADER_SABNZBD", value: "1" }])],
};
const access: SettingSection = { name: "access", title: "Sign-in and access", text: "", groups: [group("Other programs", [field("API_KEY", "Key", "For the API")])] };

test("a change that is undone by hand is not a change", () => {
  const before = { key: "A", value: "1" };
  expect(edit({}, before, "2")).toEqual({ A: "2" });
  expect(edit({ A: "2", B: "" }, before, "1")).toEqual({ B: "" });
  expect(edit({}, { key: "A", value: "" }, null)).toEqual({ A: null });
});

test("the bar says what is not saved", () => {
  expect(unsaved(apps, { SAB_CAT: "books" })).toBe("1 change not saved: SABnzbd category");
  expect(unsaved(apps, { SAB_API: "x", NZB_DOWNLOADER_SABNZBD: "" })).toBe("2 changes not saved: SABnzbd, SABnzbd API key");
  expect(inUse(apps.groups[0], {})).toBe(true);
  expect(inUse(apps.groups[0], { NZB_DOWNLOADER_SABNZBD: "" })).toBe(false);
});

test("find a setting by its name, hint or section", () => {
  expect(findSettings([access, apps], "api").map((row) => row.key)).toEqual(["SAB_API", "API_KEY"]);
  expect(findSettings([access, apps], "sabnzbd CAT")[0].href).toBe("config?section=apps#SAB_CAT");
  expect(findSettings([access, apps], " ")).toEqual([]);
});

test("the list of sections only has what opens for someone", () => {
  const session = (admin: boolean, ...permissions: string[]) => settingsMenu({ admin, permissions } as Session).map((item) => item.name);
  expect(session(true)).toHaveLength(16);
  expect(session(false, "config")).not.toContain("Users");
  expect(session(false, "config", "logs")).toContain("Logs");
  expect(session(false, "logs")).toEqual([]);
});
