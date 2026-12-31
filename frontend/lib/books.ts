import type { AllStarted, KindName, LastSearch, Session, State } from "@/lib/api";
import type { IconName } from "@/components/icon";
import { can, isFriend } from "@/lib/menu";

export const number = (n: number) => n.toLocaleString("en-US");
export const plural = (n: number, one: string, many = `${one}s`) => `${number(n)} ${n === 1 ? one : many}`;

export const KINDS: Record<KindName, { label: string; library: string; icon: IconName }> = {
  audiobook: { label: "Audiobook", library: "AudioBook", icon: "audio" },
  ebook: { label: "eBook", library: "eBook", icon: "book" },
};
/** The order in which the pages show them */
export const KIND_NAMES: KindName[] = ["audiobook", "ebook"];

export const STATES: Record<State, string> = {
  have: "In library",
  wanted: "Wanted",
  downloading: "Downloading",
  skipped: "Skipped",
  ignored: "Ignored",
};

export const bookLink = (id: string) => `book?BookID=${encodeURIComponent(id)}`;
export const authorLink = (id: string) => `authorPage?AuthorID=${encodeURIComponent(id)}`;
export const editAuthorLink = (id: string) => `editAuthor?authorid=${encodeURIComponent(id)}`;
export const seriesLink = (id: number) => `seriesMembers?seriesid=${id}`;
export const releasesLink = (id: string, kind: KindName) =>
  `interactiveSearch?bookid=${encodeURIComponent(id)}&library=${KINDS[kind].library}`;
export const fileLink = (id: string, kind: KindName, file: string) =>
  `downloadBook?BookID=${encodeURIComponent(id)}&kind=${kind}&file=${encodeURIComponent(file)}`;

/** What someone may do with books. web/access.py decides, and this only hides what would be refused */
export function rights(session?: Session) {
  const may = (permission: string) => !!session && can(session, permission);
  return {
    get: may("status") && may("search"),
    /** Everyone with an account has a reading list */
    read: !!session?.accounts,
    keep: may("manage_books") && may("status"),
    edit: may("edit"),
    download: may("download"),
    search: may("search"),
    /** Start work in the background, and decide which authors we follow */
    run: may("force"),
    /** Friends ask for a book, and the people who look after the library get one */
    friend: !!session && isFriend(session),
    verb: !session || isFriend(session) ? "Request" : "Get",
  };
}

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["year", 31_536_000], ["month", 2_592_000], ["day", 86_400], ["hour", 3600], ["minute", 60],
];

/** Like "3 days ago" */
export function ago(seconds: number, now = Date.now() / 1000) {
  const words = new Intl.RelativeTimeFormat("en-US", { numeric: "auto" });
  const past = Math.max(0, now - seconds);
  for (const [unit, length] of UNITS) if (past >= length) return words.format(-Math.floor(past / length), unit);
  return "just now";
}

/** Like "in 5 hours" */
export function ahead(seconds: number) {
  const words = new Intl.RelativeTimeFormat("en-US");
  for (const [unit, length] of UNITS) if (seconds >= length) return words.format(Math.floor(seconds / length), unit);
  return "in a moment";
}

export function lastResult(last: LastSearch | null) {
  if (!last) return "Not searched yet";
  switch (last.result) {
    case "downloaded": return "A download started";
    case "failed": return "The download did not start";
    case "rejected": return `${plural(last.found, "release")} found, none good enough`;
    default: return "No release found";
  }
}

/** What a search for all wanted books does */
export function allStarted({ started, waiting }: AllStarted) {
  const others = waiting ? ` ${plural(waiting, "book")} had a search not long ago, and ${waiting === 1 ? "waits" : "wait"} for the next date.` : "";
  return started ? `Searching for ${plural(started, "wanted book")}, a few at a time.${others}` : `There is no book to search for now.${others}`;
}

/** A date from the database, which can also be a year or a month */
export function day(date: string) {
  if (!/^\d{4}/.test(date) || date.startsWith("0000")) return "";
  if (!/^\d{4}-\d\d-\d\d/.test(date)) return date.slice(0, 4);
  return new Date(`${date.slice(0, 10)}T12:00:00`).toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
}

/** Like "Dec 28, 9:14 PM". The times are those of the computer that Bookbag runs on */
export function moment(date: string, now = new Date()) {
  const time = new Date(date.replace(" ", "T"));
  if (Number.isNaN(time.getTime())) return date;
  return time.toLocaleString("en-US", {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
    year: time.getFullYear() === now.getFullYear() ? undefined : "numeric",
  });
}

const APPS: Record<string, string> = {
  SABNZBD: "SABnzbd", NZBGET: "NZBGet", QBITTORRENT: "qBittorrent", UTORRENT: "uTorrent", RTORRENT: "rTorrent",
  TRANSMISSION: "Transmission", DELUGEWEBUI: "Deluge", DELUGERPC: "Deluge", SYNOLOGY_TOR: "Synology", SYNOLOGY_NZB: "Synology",
  BLACKHOLE: "Blackhole folder", DIRECT: "Bookbag",
};
export const appName = (source: string) => APPS[source] ?? source;

const LANGUAGES = new Intl.DisplayNames("en-US", { type: "language", fallback: "code" });

export function language(code: string) {
  try {
    return code ? (LANGUAGES.of(code) ?? code) : "";
  } catch {
    return code; // some sources have words here
  }
}

export function size(bytes: number) {
  if (!bytes) return "";
  const mb = bytes / 1_048_576;
  return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${mb >= 10 ? Math.round(mb) : mb.toFixed(1)} MB`;
}
