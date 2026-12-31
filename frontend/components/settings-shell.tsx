"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { Icon } from "@/components/icon";
import { FilterBox } from "@/components/list";
import { Shell } from "@/components/shell";
import { LinkButton, Loading, Problem } from "@/components/ui";
import { read } from "@/lib/api";
import { useWide } from "@/lib/hooks";
import { can } from "@/lib/menu";
import { useSession } from "@/lib/session";
import { findSettings, settingsMenu, type Settings } from "@/lib/settings";

export const useSettings = (enabled = true) =>
  useQuery({ queryKey: ["settings"], queryFn: () => read<Settings>("dataSettings"), enabled, staleTime: Infinity });

/** Maintenance and the logs are in the settings, but not everyone who may use them can open those */
export function useMenuName(alone: string) {
  const { data: session } = useSession();
  return !session || can(session, "config") ? "Settings" : alone;
}

/** Wide enough for the list of sections next to the section */
export const useRoomy = () => useWide(1024);

function Results({ text }: { text: string }) {
  const { data, error, refetch } = useSettings();
  if (!data) return error ? <Problem error={error} retry={refetch} /> : <Loading className="h-40" />;
  const found = findSettings(data.sections, text);
  return (
    <section aria-label="Settings that match" className="flex flex-col gap-2">
      <p role="status" className="text-muted">{found.length ? `${found.length} ${found.length === 1 ? "setting" : "settings"} found` : "No setting has these words."}</p>
      <ul className="overflow-hidden rounded-xl border border-line bg-surface empty:hidden">
        {found.slice(0, 40).map((row) => (
          <li key={row.key} className="border-t border-line first:border-0">
            <a href={row.href} className="block min-h-14 px-4 py-2.5 hover:bg-sunk">
              <span className="block font-semibold">{row.label}</span>
              <span className="block text-sm text-muted">{row.section}, {row.group}</span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Sections({ current, large }: { current: string; large?: boolean }) {
  const { data: session } = useSession();
  if (!session) return <Loading className="h-96" />;
  const menu = settingsMenu(session);
  if (large)
    return (
      <nav aria-label="Settings sections">
        <ul className="-mx-4 border-y border-line bg-surface sm:mx-0 sm:rounded-xl sm:border">
          {menu.map((item) => (
            <li key={item.name} className="border-t border-line first:border-0">
              <a href={item.href} className="flex min-h-13 items-center justify-between px-4 font-semibold hover:bg-sunk">{item.name}<Icon name="right" size={16} /></a>
            </li>
          ))}
        </ul>
      </nav>
    );
  return (
    <nav aria-label="Settings sections" className="flex w-48 flex-none flex-col gap-0.5">
      {menu.map((item) => (
        <a key={item.name} href={item.href} aria-current={item.name === current ? "page" : undefined}
          className={`flex min-h-10 items-center rounded-lg px-3 text-sm font-semibold ${item.name === current ? "bg-soft text-soft-ink" : "hover:bg-sunk"}`}>
          {item.name}
        </a>
      ))}
    </nav>
  );
}

/** The list of sections and the search around every page of the settings. On a phone the list is a page of its own */
export function SettingsShell({ section, text, page, actions, children }: {
  /** Its name in the list, or empty for the list itself */
  section: string;
  text?: ReactNode;
  page?: string;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  const { data: session } = useSession();
  const roomy = useRoomy();
  const [search, setSearch] = useState("");
  useEffect(() => {
    // someone chose a setting on this page
    const close = () => setSearch("");
    window.addEventListener("hashchange", close);
    return () => window.removeEventListener("hashchange", close);
  }, []);
  const current = useMenuName(section);
  const inside = current === "Settings";
  const together = inside && (roomy || !section);
  const mayChange = !!session && can(session, "config");
  const restart = useSettings(mayChange).data?.restart ?? [];
  const content = (
    <>
      {restart.length > 0 && (
        <div role="status" className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-warn p-4 text-warn-ink">
          <span>Restart Bookbag to use what you changed: {restart.join(", ")}.</span>
          <LinkButton href="maintenance?ask=restart">Restart</LinkButton>
        </div>
      )}
      {together && section && (
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><h2 className="font-display text-[21px] leading-snug font-bold">{section}</h2>{text && <p className="mt-0.5 text-muted">{text}</p>}</div>
          <div className="flex flex-wrap gap-2">{actions}</div>
        </div>
      )}
      {!together && text && <p className="-mt-2 text-muted">{text}</p>}
      {children}
    </>
  );
  return (
    <Shell current={current} title={together ? "Settings" : section} page={page}
      back={!together && inside ? { href: "config", label: "Settings" } : undefined}
      actions={together ? mayChange && <FilterBox label="Find a setting" text={search} onChange={setSearch} /> : actions && <div className="flex flex-wrap gap-2">{actions}</div>}>
      {together && search.trim() ? <Results text={search} />
        : !section ? <>{restart.length > 0 && content}<Sections current="" large /></>
          : together ? (
            <div className="flex items-start gap-7">
              <Sections current={section} />
              <div className="flex min-w-0 max-w-4xl flex-1 flex-col gap-4">{content}</div>
            </div>
          ) : <div className="flex max-w-4xl flex-col gap-4">{content}</div>}
    </Shell>
  );
}
