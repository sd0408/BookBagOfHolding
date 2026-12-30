"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "@/components/icon";
import { LinkButton, Problem } from "@/components/ui";
import type { Session } from "@/lib/api";
import { mainMenu, otherPages, type MenuItem } from "@/lib/menu";
import { useSession } from "@/lib/session";
import { savedTheme, setTheme, THEMES, type Theme } from "@/lib/theme";

const count = (n: number) => (n > 999 ? "999+" : String(n));

function RailLink({ item, current }: { item: MenuItem; current: boolean }) {
  return (
    <a
      href={item.href}
      aria-current={current ? "page" : undefined}
      className={`flex min-h-11 items-center gap-3 rounded-lg px-3 font-semibold hover:bg-rail-on hover:text-white ${
        current ? "bg-rail-on text-white" : "text-rail-ink"
      }`}
    >
      <Icon name={item.icon} size={20} />
      <span className="whitespace-nowrap">{item.name}</span>
      {!!item.count && (
        <span className="ml-auto min-w-5 rounded-full bg-[#f2c46b] px-1.5 py-0.5 text-center text-xs font-bold text-[#3a2500]">
          {count(item.count)}
        </span>
      )}
    </a>
  );
}

function Rail({ session, current }: { session?: Session; current: string }) {
  return (
    <nav
      aria-label="Main"
      className="sticky top-0 hidden h-dvh w-52 flex-none flex-col gap-1 overflow-y-auto bg-rail px-3 py-5 lg:flex"
    >
      <a href="home" className="flex items-center gap-2.5 px-2 pb-4 font-display text-[17px] leading-tight font-bold text-white">
        <img src="images/ll128.png" alt="" width={36} height={36} />
        Bookbag of Holding
      </a>
      {session && mainMenu(session).map((item) => <RailLink key={item.name} item={item} current={item.name === current} />)}
      {session && otherPages(session).length > 0 && (
        <details className="mt-3 border-t border-rail-on pt-3" open={current === "New pages"}>
          <summary className="min-h-11 content-center px-3 text-sm font-semibold text-rail-ink">More pages</summary>
          {otherPages(session).map((item) => (
            <RailLink key={item.name} item={item} current={item.name === current} />
          ))}
        </details>
      )}
    </nav>
  );
}

const sheetLink = "flex min-h-12 items-center gap-3 rounded-lg px-3 font-semibold hover:bg-sunk";

function PhoneBar({ session, current }: { session?: Session; current: string }) {
  const sheet = useRef<HTMLDialogElement>(null);
  const menu = session ? mainMenu(session) : [];
  const first = menu.slice(0, 4);
  const rest = session ? [...menu.slice(4), ...otherPages(session)] : [];
  const tab = "relative flex min-h-12 flex-1 flex-col items-center justify-center gap-0.5 text-xs font-semibold";
  return (
    <>
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-10 flex border-t border-line bg-surface px-1 pt-1.5 pb-[max(0.5rem,env(safe-area-inset-bottom))] lg:hidden"
      >
        {first.map((item) => (
          <a
            key={item.name}
            href={item.href}
            aria-current={item.name === current ? "page" : undefined}
            className={`${tab} ${item.name === current ? "text-soft-ink" : "text-muted"}`}
          >
            <Icon name={item.icon} size={22} />
            {item.name}
          </a>
        ))}
        <button type="button" className={`${tab} text-muted`} onClick={() => sheet.current?.showModal()}>
          <Icon name="more" size={22} />
          More
        </button>
      </nav>
      <dialog
        ref={sheet}
        aria-label="More pages"
        onClick={(e) => e.target === sheet.current && sheet.current.close()}
        className="mt-auto mb-0 w-full max-w-none rounded-t-2xl bg-surface p-0 text-ink backdrop:bg-black/60"
      >
        <div className="flex flex-col p-3 pb-[max(1rem,env(safe-area-inset-bottom))]">
          {rest.map((item) => (
            <a key={item.name} href={item.href} className={sheetLink}>
              <Icon name={item.icon} size={20} />
              {item.name}
              {!!item.count && <span className="ml-auto text-muted">{count(item.count)}</span>}
            </a>
          ))}
          <button type="button" className={`${sheetLink} justify-center`} onClick={() => sheet.current?.close()}>
            Close
          </button>
        </div>
      </dialog>
    </>
  );
}

function Account({ session }: { session: Session }) {
  const box = useRef<HTMLDetailsElement>(null);
  const [theme, choose] = useState<Theme>("system");
  useEffect(() => {
    choose(savedTheme());
    const close = (event: Event) => {
      const outside = event instanceof KeyboardEvent ? event.key === "Escape" : !box.current?.contains(event.target as Node);
      if (outside && box.current) box.current.open = false;
    };
    document.addEventListener("click", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("click", close);
      document.removeEventListener("keydown", close);
    };
  }, []);
  return (
    <details ref={box} className="relative">
      <summary
        aria-label={`Account of ${session.name}`}
        className="flex size-11 list-none items-center justify-center rounded-full bg-soft font-bold text-soft-ink sm:size-10 [&::-webkit-details-marker]:hidden"
      >
        {session.name.slice(0, 1).toUpperCase()}
      </summary>
      <div className="absolute right-0 z-20 mt-2 w-60 rounded-xl border border-line bg-surface p-2 shadow-lg">
        <p className="px-3 py-2">
          <span className="block truncate font-semibold">{session.name}</span>
          <span className="text-sm text-muted capitalize">{session.role}</span>
        </p>
        <label className="flex items-center justify-between gap-2 px-3 py-2">
          Look
          <select
            value={theme}
            onChange={(e) => {
              const wanted = e.target.value as Theme;
              choose(wanted);
              setTheme(wanted);
            }}
            className="min-h-10 rounded-lg border border-line bg-surface px-2 capitalize"
          >
            {THEMES.map((name) => (
              <option key={name} value={name}>
                {name === "system" ? "Like my device" : name}
              </option>
            ))}
          </select>
        </label>
        {session.accounts && (
          <a href="profile" className={sheetLink}>
            Profile
          </a>
        )}
        {session.signOut && (
          <a href="logout" className={sheetLink}>
            Sign out
          </a>
        )}
      </div>
    </details>
  );
}

/** The old page keeps its address, so this only has to tell the server what this person wants */
function OldVersion({ page }: { page: string }) {
  const [query, setQuery] = useState("");
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    params.set("page", page);
    params.set("version", "old");
    setQuery(params.toString());
  }, [page]);
  return (
    <a href={`switchPage?${query || `page=${page}&version=old`}`} className="text-muted underline underline-offset-2">
      Use the old version of this page
    </a>
  );
}

type Props = {
  /** The name of the entry in the menu */
  current: string;
  title: string;
  /** The page has its own heading, so this title is only for screen readers */
  hideTitle?: boolean;
  /** The page above this one */
  back?: { href: string; label: string };
  /** The name of the handler, if this page also has an old version */
  page?: string;
  /** Buttons next to the title */
  actions?: ReactNode;
  children: ReactNode;
};

/** The menu, the search box and the title around every page */
export function Shell({ current, title, hideTitle, back, page, actions, children }: Props) {
  const { data: session, error, refetch } = useSession();
  const canSearch = session && (session.admin || session.permissions.includes("search"));
  return (
    <div className="flex min-h-dvh">
      <Rail session={session} current={current} />
      <div className="flex min-w-0 flex-1 flex-col gap-5 px-4 pt-4 pb-24 sm:px-8 sm:pt-5 lg:pb-8">
        <header className="flex min-h-11 items-center gap-3">
          {canSearch ? (
            <form action="search" className="flex min-w-0 flex-1">
              <label className="flex min-h-11 min-w-0 flex-1 items-center gap-2.5 rounded-lg border border-line bg-surface px-3 text-muted focus-within:border-primary sm:min-h-10">
                <Icon name="search" />
                <input
                  type="search"
                  name="name"
                  required
                  aria-label="Find a new book or author"
                  placeholder="Find a new book or author"
                  className="min-w-0 flex-1 bg-transparent text-ink outline-none placeholder:text-muted"
                />
              </label>
            </form>
          ) : (
            <div className="flex-1" />
          )}
          {session?.scanning && (
            <span role="status" className="hidden items-center gap-2 text-sm text-muted sm:inline-flex">
              <Icon name="refresh" size={16} />
              Scanning the library
            </span>
          )}
          {canSearch && (
            <LinkButton href="searchForAuthor" kind="primary" icon="plus" label="Add">
              <span className="hidden sm:inline">Add</span>
            </LinkButton>
          )}
          {session && <Account session={session} />}
        </header>
        {error && !session && <Problem error={error} retry={refetch} />}
        <main className="flex flex-col gap-5">
          {back && (
            <a href={back.href} className="-mb-2 inline-flex min-h-9 items-center gap-1 self-start font-semibold text-soft-ink">
              <Icon name="left" />
              {back.label}
            </a>
          )}
          <div className={hideTitle ? "sr-only" : "flex flex-wrap items-center justify-between gap-3"}>
            <h1 className="font-display text-[28px] leading-tight font-bold tracking-tight">{title}</h1>
            {actions}
          </div>
          {children}
        </main>
        {page && (
          <footer className="mt-auto pt-4 text-sm">
            <OldVersion page={page} />
          </footer>
        )}
      </div>
      <PhoneBar session={session} current={current} />
    </div>
  );
}
