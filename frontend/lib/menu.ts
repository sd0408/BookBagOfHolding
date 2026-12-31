import type { Session } from "@/lib/api";
import type { IconName } from "@/components/icon";

export type MenuItem = { name: string; href: string; icon: IconName; count?: number };

export const can = (session: Session, ...permissions: string[]) =>
  session.admin || permissions.some((p) => session.permissions.includes(p));

/** Friends and guests read, and the others look after the library */
export const isFriend = (session: Session) => !can(session, "manage_books");

/** The entries of the new menu. Each href is a handler that has an old version, a new version or both. */
export function mainMenu(session: Session): MenuItem[] {
  const menu: (MenuItem | false)[] = [
    { name: "Home", href: "home", icon: "home" },
    can(session, "ebook", "audio") && { name: "Books", href: "books", icon: "book" },
    can(session, "ebook", "audio") && { name: "Authors", href: "authors", icon: "user" },
    can(session, "manage_books") && { name: "Wanted", href: "manage", icon: "star" },
    can(session, "history") && { name: "Activity", href: "activeDownloads", icon: "activity", count: session.downloads },
    // for the others this is a part of Activity
    session.accounts && can(session, "status") && (isFriend(session) || !can(session, "history")) && {
      name: isFriend(session) ? "My requests" : "Requests", href: "bookRequests", icon: "users", count: session.requests },
    session.accounts && isFriend(session) && { name: "Reading list", href: "readingList", icon: "check" },
    // what waits for the book sources, which everyone may see
    { name: "Metadata queue", href: "metadataQueue", icon: "rows", count: session.lookups },
    can(session, "manage_books") && {
      name: "Review",
      // the questions are quicker to answer, so they come first
      href: session.waiting.duplicates || !session.waiting.files ? "bookMatches" : "unmatchedFiles",
      icon: "review",
      count: session.review,
    },
    can(session, "config") && { name: "Settings", href: "config", icon: "gear" },
  ];
  return menu.filter((item) => item !== false);
}

/** Old pages that the new menu has no entry for yet. This becomes empty when the last page is rebuilt. */
export function otherPages(session: Session): MenuItem[] {
  const menu: (MenuItem | false)[] = [
    can(session, "logs") && { name: "Logs", href: "logs", icon: "log" },
    can(session, "force") && { name: "Maintenance", href: "maintenance", icon: "refresh" },
    session.admin && session.accounts && { name: "Users", href: "userAdmin", icon: "users" },
    session.admin && { name: "New pages", href: "pageVersions", icon: "grid" },
  ];
  return menu.filter((item) => item !== false);
}

/** The pages of Activity, which are tabs. Someone who only sees one of them gets no tabs */
export function activityTabs(session: Session): { name: string; href: string; count?: number }[] {
  if (!can(session, "history")) return [];
  return [
    { name: "Downloading", href: "activeDownloads", count: session.downloads },
    ...(session.accounts && can(session, "status") && !isFriend(session) ? [{ name: "Requests", href: "bookRequests", count: session.requests }] : []),
    { name: "Searches", href: "bookSearches" },
    { name: "History", href: "history" },
    { name: "Blocked", href: "blocklist" },
  ];
}

/** The two kinds of questions that Bookbag has for the people who look after the library */
export const reviewTabs = (session: Session) => [
  { name: "Possible duplicates", href: "bookMatches", count: session.waiting.duplicates },
  { name: "Files without a book", href: "unmatchedFiles", count: session.waiting.files },
];
