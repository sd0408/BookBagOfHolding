"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type MouseEvent } from "react";
import { BookDetails } from "@/components/book-details";
import { Cards, COLUMNS, Covers, Table, useBookList, useBookRows, type Column } from "@/components/book-list";
import { Dialog } from "@/components/dialog";
import { Icon } from "@/components/icon";
import { Chip, Empty, FilterBox, LoadingRows, LookSwitch, More, Tabs } from "@/components/list";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, FIELD, Field, Problem } from "@/components/ui";
import { change, read, type Book, type BookChoices, type Session } from "@/lib/api";
import { bookLink, KIND_NAMES, KINDS, language, number, rights, STATES } from "@/lib/books";
import { toQuery, useAddress, useWide, type Query } from "@/lib/hooks";
import { useSession } from "@/lib/session";

const ALL = Object.keys(COLUMNS) as Column[];
const DEFAULT = ALL.filter((name) => COLUMNS[name][1]).join(".");
const SORTS = { added: "Recently added", title: "Title", author: "Author", released: "Released", rating: "Rating" };
const READING: Query = { toread: "On my reading list", read: "Read", unread: "Not read yet" };
/** What the server filters by. The rest of the address is about how the list looks */
const FILTERS = ["view", "q", "audiobook", "ebook", "reading", "lang", "genre", "rating", "since", "until", "series", "author"];
const LOOKS = ["sort", "direction", "cols", "show"];
const TABS = { library: "In library", wanted: "Wanted", all: "Everything" } as const;

const pick = (query: Query, names: string[]) =>
  Object.fromEntries(names.filter((name) => query[name]).map((name) => [name, query[name]]));

export function visibleColumns(query: Query, session?: Session): Column[] {
  const names = (query.cols || DEFAULT).split(".");
  return ALL.filter((name) => names.includes(name) && (name !== "audiobook" || !session || session.audio));
}

/** The filters that are on, in words */
export function chips(query: Query, author = ""): [name: string, text: string][] {
  const words: Record<string, (value: string) => string> = {
    audiobook: (v) => `Audiobook: ${STATES[v as keyof typeof STATES] ?? v}`,
    ebook: (v) => `eBook: ${STATES[v as keyof typeof STATES] ?? v}`,
    reading: (v) => READING[v] ?? v,
    lang: (v) => language(v),
    genre: (v) => v,
    rating: (v) => `Rated ${v} or better`,
    since: (v) => `From ${v}`,
    until: (v) => `Until ${v}`,
    series: () => "In a series",
    author: () => (author ? `By ${author}` : "One author"),
  };
  return Object.keys(words).filter((name) => query[name]).map((name) => [name, words[name](query[name])]);
}

type SheetProps = { query: Query; onChange: (values: Query) => void; onClose: () => void };

function Filters({ query, onChange, onClose, choices, session, total }: SheetProps & {
  choices?: BookChoices;
  session: Session;
  total?: number;
}) {
  const pickOne = (name: string, label: string, options: [string, string][]) => (
    <Field label={label}>
      <select className={FIELD} value={query[name] ?? ""} onChange={(e) => onChange({ [name]: e.target.value })}>
        <option value="">Any</option>
        {options.map(([value, text]) => (
          <option key={value} value={value}>{text}</option>
        ))}
      </select>
    </Field>
  );
  const year = (name: string, label: string) => (
    <Field label={label}>
      <input
        className={FIELD}
        inputMode="numeric"
        placeholder="Year"
        maxLength={4}
        defaultValue={query[name] ?? ""}
        onChange={(e) => /^(\d{4})?$/.test(e.target.value) && onChange({ [name]: e.target.value })}
      />
    </Field>
  );
  const states = Object.entries(STATES);
  return (
    <Dialog
      title="Filters"
      place="side"
      onClose={onClose}
      buttons={
        <>
          <Button onClick={() => { onChange(Object.fromEntries(FILTERS.slice(2).map((name) => [name, ""]))); onClose(); }}>Reset</Button>
          <Button kind="primary" onClick={onClose}>{total === undefined ? "Show books" : `Show ${number(total)} books`}</Button>
        </>
      }
    >
      {KIND_NAMES.map((kind) => (kind !== "audiobook" || session.audio) && <div key={kind}>{pickOne(kind, KINDS[kind].label, states)}</div>)}
      {session.accounts && pickOne("reading", "My reading", Object.entries(READING))}
      {pickOne("lang", "Language", (choices?.languages ?? []).map((code) => [code, language(code)]))}
      {pickOne("genre", "Genre", (choices?.genres ?? []).map((name) => [name, name]))}
      {pickOne("rating", "Rating", ["3", "4", "5"].map((n) => [n, n === "5" ? "5 stars" : `${n} stars or better`]))}
      <div className="grid grid-cols-2 gap-3">
        {year("since", "Released from")}
        {year("until", "To")}
      </div>
      <label className="flex min-h-11 items-center gap-2.5 font-semibold">
        <input type="checkbox" className="size-4.5" checked={!!query.series} onChange={(e) => onChange({ series: e.target.checked ? "1" : "" })} />
        Only books in a series
      </label>
    </Dialog>
  );
}

const KEY = "bookbag-columns";

function savedColumns() {
  try {
    return localStorage.getItem(KEY) ?? "";
  } catch {
    return "";
  }
}

function View({ query, onChange, onClose, session }: SheetProps & { session: Session }) {
  const [name, setName] = useState("");
  const client = useQueryClient();
  const columns = visibleColumns(query, session);
  const setColumns = (cols: string) => {
    try {
      localStorage.setItem(KEY, cols);
    } catch {
      // they stay until the page is closed
    }
    onChange({ cols: cols === DEFAULT ? "" : cols });
  };
  const save = useMutation({
    mutationFn: () => change("dataSaveView", { name, query: toQuery({ view: "library", ...pick(query, [...FILTERS, ...LOOKS]) }) }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["bookChoices"] });
      onClose();
    },
  });
  return (
    <Dialog title="Columns and view" place="side" onClose={onClose} buttons={
      <>
        <Button onClick={() => setColumns(DEFAULT)}>Reset columns</Button>
        <Button kind="primary" onClick={onClose}>Done</Button>
      </>
    }>
      <Field label="Sort by">
        <select className={FIELD} value={query.sort || "added"} onChange={(e) => onChange({ sort: e.target.value, direction: ["title", "author"].includes(e.target.value) ? "asc" : "desc" })}>
          {Object.entries(SORTS).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
          {query.sort && !(query.sort in SORTS) && <option value={query.sort}>{COLUMNS[query.sort as Column]?.[0] ?? query.sort}</option>}
        </select>
      </Field>
      <fieldset className="hidden md:block">
        <legend className="pb-1 text-sm font-semibold">Columns of the list</legend>
        {ALL.filter((column) => column !== "audiobook" || session.audio).map((column) => (
          <label key={column} className="flex min-h-10 items-center gap-2.5 border-t border-line">
            <input
              type="checkbox"
              className="size-4.5"
              checked={columns.includes(column)}
              onChange={() => setColumns(ALL.filter((c) => (c === column) !== columns.includes(c)).join("."))}
            />
            {COLUMNS[column][0]}
          </label>
        ))}
      </fieldset>
      <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <Field label="Save this view as" hint="It then appears as a tab above the list, with its filters and columns.">
          <input className={FIELD} value={name} maxLength={60} required onChange={(e) => setName(e.target.value)} placeholder="Unread fantasy" />
        </Field>
        {save.error && <p role="alert" className="text-sm text-bad-ink">{save.error.message}</p>}
        <Button type="submit" disabled={!name.trim() || save.isPending}>Save view</Button>
      </form>
    </Dialog>
  );
}

function Panel({ books, current, setBook }: { books: Book[]; current: string; setBook: (id: string) => void }) {
  const index = books.findIndex((book) => book.id === current);
  const step = (label: string, icon: "left" | "right", to?: Book) => (
    <button type="button" aria-label={label} disabled={!to} onClick={() => to && setBook(to.id)} className="flex size-10 items-center justify-center rounded-lg hover:bg-sunk disabled:opacity-30">
      <Icon name={icon} />
    </button>
  );
  return (
    <aside aria-label="Selected book" className="sticky top-5 max-h-[calc(100dvh-2.5rem)] w-[26rem] flex-none self-start overflow-y-auto rounded-xl border border-line bg-surface p-5 shadow-lg">
      <div className="mb-3 flex items-center">
        {step("Previous book", "left", books[index - 1])}
        {step("Next book", "right", index < 0 ? undefined : books[index + 1])}
        <a href={bookLink(current)} className="ml-auto px-2 text-sm font-semibold text-soft-ink">Open page</a>
        <button type="button" aria-label="Close" onClick={() => setBook("")} className="flex size-10 items-center justify-center rounded-lg hover:bg-sunk">
          <Icon name="close" />
        </button>
      </div>
      <BookDetails key={current} id={current} panel />
    </aside>
  );
}

export function BooksPage() {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const wide = useWide(768);
  const roomy = useWide(1280);
  const client = useQueryClient();
  const toast = useToast();
  const [sheet, setSheet] = useState<"filters" | "view" | null>(null);
  const may = rights(session);
  const rows = useBookRows(may);

  const query: Query = { cols: address ? savedColumns() : "", ...address };
  // a bookmark from before the rewrite has this name for the language
  if (query.BookLang) query.lang ||= query.BookLang;
  const filters = { view: "library", ...pick(query, FILTERS) };
  const order = { sort: query.sort || "added", direction: query.direction || "desc" };
  const text = toQuery({ ...filters, ...order });

  const choices = useQuery({ queryKey: ["bookChoices"], queryFn: () => read<BookChoices>("dataBookChoices") });
  const { list, books, total } = useBookList(text, !!address);
  const removeView = useMutation({
    mutationFn: (name: string) => change("dataSaveView", { name }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["bookChoices"] }),
    onError: (error) => toast({ text: error.message, bad: true }),
  });

  const update = (values: Query) => {
    rows.clear();
    setAddress(values);
  };
  /** Opens a tab with nothing left from the last one */
  const openView = (values: Query) => update({ ...Object.fromEntries([...FILTERS, ...LOOKS, "book", "BookLang"].map((n) => [n, ""])), ...values });

  const open = (event: MouseEvent, book: Book) => {
    if (!roomy || event.metaKey || event.ctrlKey || event.shiftKey || event.button) return;
    event.preventDefault();
    setAddress({ book: book.id });
  };
  const look = toQuery({ view: "library", ...pick(address ?? {}, [...FILTERS, ...LOOKS]) });
  const same = (saved: string) => toQuery(sorted(saved)) === toQuery(sorted(look));
  const views = choices.data?.views ?? [];
  const saved = views.find((view) => same(view.query));
  const active = chips(query, books.find((book) => book.authorId === query.author)?.author);
  const covers = query.show === "covers";
  const { row } = rows;

  return (
    <Shell current="Books" title="Books">
      <Tabs
        label="Which books"
        tabs={[
          ...(Object.keys(TABS) as (keyof typeof TABS)[]).filter((view) => view !== "wanted" || may.keep || filters.view === "wanted").map((view) => ({
            name: TABS[view],
            count: choices.data?.counts[view],
            on: !saved && filters.view === view,
            open: () => openView({ view: view === "library" ? "" : view, show: query.show ?? "", cols: address?.cols ?? "" }),
          })),
          ...views.map((view) => ({
            name: view.name,
            on: view === saved,
            open: () => openView(Object.fromEntries(new URLSearchParams(view.query))),
            remove: () => removeView.mutate(view.name),
          })),
        ]}
      />
      <div className="flex flex-wrap items-center gap-2">
        <FilterBox label="Filter this list" text={query.q ?? ""} onChange={(q) => update({ q })} />
        <Button icon="filter" onClick={() => setSheet("filters")}>Filters</Button>
        <div className="flex gap-2 sm:ml-auto">
          <Button icon="columns" onClick={() => setSheet("view")}>{wide ? "Columns" : "Sort"}</Button>
          <LookSwitch
            looks={[{ name: "list", label: "List", icon: "rows" }, { name: "covers", label: "Covers", icon: "grid" }]}
            now={covers ? "covers" : "list"}
            choose={(show) => setAddress({ show: show === "covers" ? show : "" })}
          />
        </div>
      </div>
      {active.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {active.map(([name, words]) => <Chip key={name} onRemove={() => update({ [name]: "", ...(name === "lang" && { BookLang: "" }) })}>{words}</Chip>)}
        </div>
      )}
      {rows.bar}
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {list.data && total === 0 && (
        <Empty text={active.length || query.q ? "No books match these filters." : "There are no books here yet."}>
          {(active.length > 0 || query.q) && <Button onClick={() => openView({ view: filters.view })}>Remove the filters</Button>}
        </Empty>
      )}
      {total > 0 && (
        <div className={`flex gap-5 transition-opacity ${list.isPlaceholderData ? "opacity-60" : ""}`}>
          <div className="min-w-0 flex-1">
            {covers ? <Covers books={books} open={open} /> : wide ? (
              <Table
                {...row}
                open={open}
                books={books}
                columns={visibleColumns(query, session).filter((name) => !(roomy && query.book) || ["cover", "author", "audiobook", "ebook"].includes(name))}
                sorting={{ ...order, onSort: (sort, direction) => update({ sort, direction }) }}
                current={query.book ?? ""}
              />
            ) : <Cards books={books} {...row} />}
            <More shown={books.length} total={total} busy={list.isFetching} more={() => list.fetchNextPage()} what="books" />
          </div>
          {roomy && query.book && <Panel books={books} current={query.book} setBook={(book) => setAddress({ book })} />}
        </div>
      )}
      {sheet === "filters" && session && (
        <Filters query={query} onChange={update} onClose={() => setSheet(null)} choices={choices.data} session={session} total={list.isFetching ? undefined : total} />
      )}
      {sheet === "view" && session && <View query={query} onChange={update} onClose={() => setSheet(null)} session={session} />}
      {rows.dialog}
    </Shell>
  );
}

const sorted = (query: string): Query => Object.fromEntries([...new URLSearchParams(query)].sort(([a], [b]) => a.localeCompare(b)));
