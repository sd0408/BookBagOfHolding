"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { Icon, type IconName } from "@/components/icon";
import { Button, Loading } from "@/components/ui";
import { number } from "@/lib/books";
import { useNear, useSlowly } from "@/lib/hooks";

const TABS = "-mx-4 flex gap-2 overflow-x-auto px-4 sm:mx-0 sm:gap-1 sm:border-b sm:border-line sm:px-0";
const tabLook = (on: boolean) =>
  `flex flex-none items-center rounded-full border font-semibold sm:-mb-px sm:rounded-none sm:border-0 sm:border-b-[3px] ${
    on
      ? "border-primary bg-primary text-on-primary sm:bg-transparent sm:text-ink"
      : "border-line bg-surface text-muted hover:text-ink sm:border-transparent sm:bg-transparent"
  }`;

/** Tabs that are pages of their own */
export function PageTabs({ label, tabs, current }: { label: string; tabs: { name: string; href: string; count?: number }[]; current: string }) {
  const box = useRef<HTMLElement>(null);
  useEffect(() => {
    // on a phone the tabs are wider than the screen
    const tab = box.current?.querySelector<HTMLElement>("[aria-current]");
    if (box.current && tab) box.current.scrollLeft = tab.offsetLeft - (box.current.clientWidth - tab.offsetWidth) / 2;
  }, [current]);
  return (
    <nav ref={box} aria-label={label} className={`relative ${TABS}`}>
      {tabs.map((tab) => (
        <a key={tab.name} href={tab.href} aria-current={tab.name === current ? "page" : undefined}
          className={`${tabLook(tab.name === current)} min-h-11 px-4 whitespace-nowrap`}>
          {tab.name}
          {!!tab.count && <span className="ml-1.5 font-normal opacity-80">{number(tab.count)}</span>}
        </a>
      ))}
    </nav>
  );
}

/** Tabs that change what a list shows */
export function Tabs({ label, tabs }: {
  label: string;
  tabs: { name: string; count?: number; on: boolean; open: () => void; remove?: () => void }[];
}) {
  return (
    <div role="group" aria-label={label} className={TABS}>
      {tabs.map((tab) => (
        <span key={tab.name} className={tabLook(tab.on)}>
          <button type="button" aria-pressed={tab.on} onClick={tab.open} className="min-h-11 px-4 whitespace-nowrap">
            {tab.name}
            {tab.count !== undefined && <span className="ml-1.5 font-normal opacity-80">{number(tab.count)}</span>}
          </button>
          {tab.on && tab.remove && (
            <button type="button" aria-label={`Delete the view ${tab.name}`} onClick={tab.remove} className="-ml-2 flex size-9 items-center justify-center">
              <Icon name="close" size={14} />
            </button>
          )}
        </span>
      ))}
    </div>
  );
}

export function FilterBox({ label, text, onChange }: { label: string; text: string; onChange: (text: string) => void }) {
  const [value, type] = useSlowly(text, onChange);
  return (
    <label className="flex min-h-11 min-w-0 flex-[1_1_180px] items-center gap-2 rounded-lg border border-line bg-surface px-3 text-muted focus-within:border-primary sm:min-h-10 sm:max-w-72">
      <Icon name="search" size={16} />
      <input
        type="search"
        aria-label={label}
        placeholder={label}
        value={value}
        onChange={(event) => type(event.target.value)}
        className="min-w-0 flex-1 bg-transparent text-ink outline-none placeholder:text-muted"
      />
    </label>
  );
}

/** A filter that is on, with a button to remove it */
export function Chip({ children, onRemove }: { children: string; onRemove: () => void }) {
  return (
    <button
      type="button"
      onClick={onRemove}
      aria-label={`Remove the filter ${children}`}
      className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-primary bg-soft px-2.5 text-sm font-semibold text-soft-ink"
    >
      {children}
      <Icon name="close" size={14} />
    </button>
  );
}

export type Sorting = { sort: string; direction: string; onSort: (sort: string, direction: string) => void };

/** The head of a column. A column without a sort name can't be sorted */
export function Head({ children, name, sorting, className = "" }: {
  children: ReactNode;
  name?: string;
  /** Without it, nobody can sort this list */
  sorting?: Sorting;
  className?: string;
}) {
  const on = !!name && sorting?.sort === name;
  const up = sorting?.direction === "asc";
  // names start at A, and dates and ratings with the newest and the best
  const first = name === "name" || name === "title" || name === "author" || name === "series" || name === "genre" ? "asc" : "desc";
  return (
    <th scope="col" aria-sort={on ? (up ? "ascending" : "descending") : undefined} className={`h-11 px-3 text-left text-[13px] font-semibold text-muted ${className}`}>
      {name && sorting ? (
        <button type="button" onClick={() => sorting.onSort(name, on ? (up ? "desc" : "asc") : first)} className={`flex min-h-11 items-center gap-1 whitespace-nowrap hover:text-ink ${on ? "text-ink" : ""}`}>
          {children}
          <span aria-hidden="true" className={on ? "" : "invisible"}>
            {up ? "↑" : "↓"}
          </span>
        </button>
      ) : (
        children
      )}
    </th>
  );
}

type Column<T> = {
  title: string;
  /** What to sort by after a click on the title */
  sort?: string;
  cell: (row: T) => ReactNode;
  className?: string;
};

/** The rows that someone ticked, to do something with all of them */
export type Selection<T> = { what: string; name: (row: T) => string; chosen: Map<number | string, T>; select: (rows: T[], on: boolean) => void };

/** A table on a wide screen, and on a small one a card for each row. The first column says what the row is about */
export function Grid<T extends { id: number | string }>({ rows, columns, actions, sorting, selection, wide }: {
  rows: T[];
  columns: Column<T>[];
  actions?: (row: T) => ReactNode;
  sorting?: Sorting;
  selection?: Selection<T>;
  wide: boolean;
}) {
  const every = !!selection && rows.every((row) => selection.chosen.has(row.id));
  const tick = (row: T, size: string) => selection && (
    <input type="checkbox" className={`block flex-none ${size}`} aria-label={`Select ${selection.name(row)}`} checked={selection.chosen.has(row.id)}
      onChange={(e) => selection.select([row], e.target.checked)} />
  );
  const [first, ...others] = columns;
  if (!wide)
    return (
      <ul className="-mx-4 border-y border-line bg-surface sm:mx-0 sm:rounded-xl sm:border">
        {rows.map((row) => (
          <li key={row.id} className="flex flex-col gap-2.5 border-t border-line px-4 py-3.5 first:border-0">
            {selection ? <div className="flex items-center gap-3">{tick(row, "size-6")}{first.cell(row)}</div> : first.cell(row)}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
              {others.map((column) => <div key={column.title} className="empty:hidden">{column.cell(row)}</div>)}
            </div>
            <div className="flex flex-wrap gap-2 empty:hidden">{actions?.(row)}</div>
          </li>
        ))}
      </ul>
    );
  return (
    <div className="overflow-x-auto rounded-xl border border-line bg-surface">
      <table className="w-full border-collapse">
        <thead>
          <tr className="border-b border-line">
            {selection && (
              <th scope="col" className="w-10 pl-3">
                <input type="checkbox" className="block size-4.5" aria-label={`Select every ${selection.what} that is shown`} checked={every} onChange={() => selection.select(rows, !every)} />
              </th>
            )}
            {columns.map((column) => <Head key={column.title} name={column.sort} sorting={sorting}>{column.title}</Head>)}
            {actions && <th scope="col"><span className="sr-only">Actions</span></th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className={`border-t border-line ${selection?.chosen.has(row.id) ? "bg-soft/30" : "hover:bg-sunk/50"}`}>
              {selection && <td className="pl-3">{tick(row, "size-4.5")}</td>}
              {columns.map((column) => <td key={column.title} className={`px-3 py-2.5 ${column.className ?? ""}`}>{column.cell(row)}</td>)}
              {actions && <td className="px-3"><div className="flex justify-end gap-1.5">{actions(row)}</div></td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Loads the next rows before someone reaches the end */
export function More({ shown, total, busy, more, what }: { shown: number; total: number; busy: boolean; more: () => void; what: string }) {
  const rest = shown < total;
  const end = useNear(more, rest && !busy);
  return (
    <div ref={end} className="flex min-h-14 items-center justify-center gap-4 text-sm text-muted">
      {total > 0 && (
        <span role="status">
          {number(shown)} of {number(total)} {what}
        </span>
      )}
      {rest && (
        <Button onClick={more} disabled={busy}>
          {busy ? "Loading" : "Show more"}
        </Button>
      )}
    </div>
  );
}

export function LoadingRows() {
  return (
    <div role="status" aria-label="Loading" className="flex flex-col gap-2">
      {Array.from({ length: 8 }, (_, i) => (
        <Loading key={i} className="h-14" />
      ))}
    </div>
  );
}

export function Empty({ text, children }: { text: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-line bg-surface px-4 py-12 text-center">
      <p className="text-muted">{text}</p>
      {children}
    </div>
  );
}

/** Two ways to show the same list */
export function LookSwitch<T extends string>({ looks, now, choose }: {
  looks: { name: T; label: string; icon: IconName }[];
  now: T;
  choose: (name: T) => void;
}) {
  return (
    <div role="group" aria-label="Show as" className="flex rounded-lg border border-line bg-surface p-0.5">
      {looks.map(({ name, label, icon }) => (
        <button key={name} type="button" aria-label={label} aria-pressed={now === name} onClick={() => choose(name)}
          className={`flex size-10 items-center justify-center rounded-md sm:size-9 ${now === name ? "bg-soft text-soft-ink" : "text-muted"}`}>
          <Icon name={icon} />
        </button>
      ))}
    </div>
  );
}

/** What to do with the rows that someone selected */
export function SelectionBar({ what = "books", count, onClear, children }: { what?: string; count: number; onClear: () => void; children: ReactNode }) {
  return (
    <div role="toolbar" aria-label={`Selected ${what}`} className="sticky top-3 z-10 flex flex-wrap items-center gap-2 rounded-xl bg-rail px-4 py-2 text-white shadow-lg">
      <span role="status" className="mr-2 font-semibold">
        {number(count)} selected
      </span>
      {children}
      <button type="button" aria-label="Clear the selection" onClick={onClear} className="ml-auto flex size-11 items-center justify-center">
        <Icon name="close" />
      </button>
    </div>
  );
}
