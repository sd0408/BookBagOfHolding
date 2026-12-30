import type { Session } from "@/lib/api";
import type { IconName } from "@/components/icon";

export type MenuItem = { name: string; href: string; icon: IconName; count?: number };

const can = (session: Session, ...permissions: string[]) =>
  session.admin || permissions.some((p) => session.permissions.includes(p));

/** The entries of the new menu. Each href is a handler that has an old version, a new version or both. */
export function mainMenu(session: Session): MenuItem[] {
  const menu: (MenuItem | false)[] = [
    { name: "Home", href: "home", icon: "home" },
    can(session, "ebook", "audio") && { name: "Books", href: "books", icon: "book" },
    can(session, "ebook", "audio") && { name: "Authors", href: "authors", icon: "user" },
    can(session, "manage_books") && { name: "Wanted", href: "manage", icon: "star" },
    can(session, "history")
      ? { name: "Activity", href: "activeDownloads", icon: "activity", count: session.downloads }
      : { name: "Activity", href: "metadataQueue", icon: "activity" },
    can(session, "manage_books") && {
      name: "Review",
      href: session.admin ? "bookMatches" : "unmatchedFiles",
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
    session.audio && can(session, "audio") && { name: "Audiobooks", href: "audio", icon: "audio" },
    can(session, "manage_books") && session.admin && { name: "Unmatched files", href: "unmatchedFiles", icon: "folder" },
    can(session, "history") && { name: "Lookups", href: "metadataQueue", icon: "rows" },
    can(session, "history") && { name: "History", href: "history", icon: "rows" },
    can(session, "history") && { name: "Blocked releases", href: "blocklist", icon: "warn" },
    can(session, "logs") && { name: "Logs", href: "logs", icon: "log" },
    session.admin && { name: "Library update", href: "libraryUpdate", icon: "refresh" },
    session.admin && session.accounts && { name: "Users", href: "userAdmin", icon: "users" },
    session.admin && { name: "New pages", href: "pageVersions", icon: "grid" },
  ];
  return menu.filter((item) => item !== false);
}
