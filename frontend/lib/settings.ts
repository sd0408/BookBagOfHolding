import type { Session, KindName } from "@/lib/api";
import { can } from "@/lib/menu";

export type SettingKind = "switch" | "number" | "text" | "select" | "secret" | "key" | "folder" | "folders" | "list" | "sources";
export type Setting = {
  key: string;
  label: string;
  hint: string;
  kind: SettingKind;
  unit: string;
  /** Belongs under Advanced */
  more: boolean;
  /** Always empty for a password or a key */
  value: string;
  /** Whether there is a password or a key */
  saved?: boolean;
  options?: { value: string; label: string }[];
};
export type SettingGroup = {
  title: string;
  text: string;
  advanced: boolean;
  /** A download app or a book source */
  app: string;
  /** They say whether an app is in use */
  switches: { key: string; value: string }[];
  fields: Setting[];
};
export type SettingSection = { name: string; title: string; text: string; groups: SettingGroup[] };
export type SourceState = { name: string; label: string; state: "ready" | "paused" | "unset" | "wrong"; message: string };
export type Settings = {
  sections: SettingSection[];
  sources: SourceState[];
  /** What only works after a restart */
  restart: string[];
};

/** What someone changed and didn't save yet. null removes a password */
export type Draft = Record<string, string | null>;

export type Task = { id: string; title: string; running: boolean; last: number; next: number; idle: string };

export type ProviderType = "newznab" | "torznab" | "rss" | "torrent" | "direct";
export type Provider = {
  id: string;
  type: ProviderType;
  name: string;
  host: string;
  enabled: boolean;
  kinds: KindName[];
  order: number;
  pause: { until: number; reason: string } | null;
  saved: boolean;
  limit: number;
  used: number;
  path: string;
  manual: boolean;
  advanced: Record<string, string>;
};
export type Providers = { providers: Provider[]; sites: Provider[] };

export type Role = "admin" | "manager" | "friend" | "guest" | "readonly";
export type Person = {
  id: string;
  username: string;
  name: string;
  email: string;
  role: Role;
  lastLogin: string;
  /** Someone gave this person other permissions on the old page */
  custom: boolean;
  you: boolean;
};

export type LogMessage = { id: number; time: string; level: string; place: string; thread: string; where: string; message: string };
export type LogList = {
  total: number;
  kept: number;
  most: number;
  details: boolean;
  folder: string;
  places: string[];
  messages: LogMessage[];
};

export type Status = {
  version: string;
  python: string;
  sqlite: string;
  system: string;
  docker: boolean;
  started: number;
  database: { size: number; version: number };
  disks: { names: string[]; free: number; total: number }[];
  providers: { id: string; name: string; books: number; failed: number }[];
  google: { used: number; limit: number };
  hardcoverLeft: number | null;
};

const SECTIONS: { name: string; href?: string; permission?: string }[] = [
  { name: "General" }, { name: "Library folders" }, { name: "Book sources" }, { name: "Search providers" }, { name: "Download apps" },
  { name: "Filters and quality" }, { name: "New books and authors" }, { name: "Schedules" }, { name: "File names" }, { name: "Calibre" },
  { name: "Sign-in and access", permission: "admin" },
  { name: "Users", href: "userAdmin", permission: "admin" },
  { name: "Logs", href: "logs", permission: "logs" },
  { name: "System status" },
  { name: "Maintenance", href: "maintenance", permission: "force" },
  { name: "New pages", href: "pageVersions", permission: "admin" },
];
/** The names that web/settings.py has for the sections, in the same order */
const NAMES: Record<string, string> = {
  General: "general", "Library folders": "folders", "Book sources": "sources", "Search providers": "providers", "Download apps": "apps",
  "Filters and quality": "filters", "New books and authors": "new", Schedules: "schedules", "File names": "names", Calibre: "calibre",
  "Sign-in and access": "access", "System status": "status",
};

export const settingLink = (section: string, key = "") => `config?section=${section}${key && `#${key}`}`;

/** The list at the left of the settings. Without the settings themselves, the other pages are in the main menu */
export function settingsMenu(session: Session): { name: string; href: string }[] {
  if (!can(session, "config")) return [];
  return SECTIONS.filter(({ permission }) => !permission || (permission === "admin" ? session.admin : can(session, permission)))
    .map(({ name, href }) => ({ name, href: href ?? settingLink(NAMES[name]) }));
}

export type FoundSetting = { key: string; label: string; section: string; group: string; href: string };

/** Settings with all of these words in their name, hint, group or section. Those with a word in their name come first */
export function findSettings(sections: SettingSection[], text: string): FoundSetting[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const found = sections.flatMap((section) =>
    section.groups.flatMap((group) =>
      group.fields.map((field) => ({
        rank: words.some((word) => field.label.toLowerCase().includes(word)) ? 0 : 1,
        text: `${field.label} ${field.hint} ${group.title} ${section.title}`.toLowerCase(),
        found: { key: field.key, label: field.label, section: section.title, group: group.title, href: settingLink(section.name, field.key) },
      })),
    ),
  );
  return found
    .filter((row) => words.every((word) => row.text.includes(word)))
    .sort((a, b) => a.rank - b.rank)
    .map((row) => row.found);
}

/** Without what is the same as before again */
export function edit(draft: Draft, before: { key: string; value: string }, value: string | null): Draft {
  const { [before.key]: _, ...others } = draft;
  return value === before.value ? others : { ...others, [before.key]: value };
}

/** Like "1 change not saved: SABnzbd category" */
export function unsaved(section: SettingSection, draft: Draft) {
  const names = section.groups.flatMap((group) => [
    ...(group.switches.some(({ key }) => key in draft) ? [group.title] : []),
    ...group.fields.filter(({ key }) => key in draft).map(({ label }) =>
      group.app && group.switches.length ? `${group.title} ${/^[A-Z]{2}/.test(label) ? label : label.toLowerCase()}` : label),
  ]);
  return `${names.length === 1 ? "1 change" : `${names.length} changes`} not saved: ${names.slice(0, 3).join(", ")}${names.length > 3 ? " and more" : ""}`;
}

export const inUse = (group: SettingGroup, draft: Draft) => group.switches.some(({ key, value }) => (draft[key] ?? value) === "1");
