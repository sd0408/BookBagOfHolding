"use client";

import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type MouseEvent } from "react";
import { ActionDialog, StateBadge, useGetBooks, type Action, type Subject } from "@/components/book-actions";
import { BookDetails } from "@/components/book-details";
import { Cover } from "@/components/cover";
import { Dialog } from "@/components/dialog";
import { Icon } from "@/components/icon";
import { Chip, FilterBox, Head, LoadingRows, More, SelectionBar, Tabs, type Sorting } from "@/components/list";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, FIELD, Field, Problem } from "@/components/ui";
import { change, read, type Book, type BookChoices, type BookList, type KindName, type Session } from "@/lib/api";
import { authorLink, bookLink, day, KIND_NAMES, KINDS, language, number, releasesLink, rights, STATES } from "@/lib/books";
import { toQuery, useAddress, useWide, type Query } from "@/lib/hooks";
import { useSession } from "@/lib/session";

/** Which columns there are, and whether they are on from the start */
export const COLUMNS = {
  cover: ["Cover", true],
  author: ["Author", true],
  series: ["Series", false],
  released: ["Released", true],
  rating: ["Rating", false],
  pages: ["Pages", false],
  language: ["Language", false],
  genre: ["Genre", false],
  audiobook: ["Audiobook", true],
  ebook: ["eBook", true],
  added: ["Added", true],
} as const;
export type Column = keyof typeof COLUMNS;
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

/** The kinds of a book that someone could still get */
export const missing = (book: Book) =>
  KIND_NAMES.filter((kind) => book.states[kind] === "skipped" || book.states[kind] === "ignored");
const subject = (book: Book): Subject => ({ id: book.id, title: book.title, kinds: KIND_NAMES.filter((k) => book.states[k]) });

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

type RowProps = {
  book: Book;
  verb: string;
  canGet: boolean;
  open: (event: MouseEvent, book: Book) => void;
  get: (book: Book, kinds: KindName[]) => void;
};

function KindCell({ book, kind, canGet, verb, get }: RowProps & { kind: KindName }) {
  const state = book.states[kind];
  const name = KINDS[kind].label.toLowerCase();
  if (!state) return null;
  if (canGet && (state === "skipped" || state === "ignored"))
    return (
      <button
        type="button"
        aria-label={`${verb} the ${name} of ${book.title}`}
        onClick={() => get(book, [kind])}
        className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-primary px-2.5 text-sm font-semibold text-soft-ink hover:bg-soft"
      >
        <Icon name="plus" size={14} />
        {verb}
      </button>
    );
  return (
    <span className="flex items-center gap-1">
      <StateBadge state={state} />
      {canGet && state === "wanted" && (
        <a href={releasesLink(book.id, kind)} aria-label={`Choose a release for the ${name} of ${book.title}`} title="Choose a release"
          className="flex size-9 items-center justify-center rounded-lg text-soft-ink hover:bg-sunk">
          <Icon name="search" size={16} />
        </a>
      )}
    </span>
  );
}

function Table({ books, columns, sorting, selected, select, current, ...row }: Omit<RowProps, "book"> & {
  books: Book[];
  columns: Column[];
  sorting: Sorting;
  selected?: Map<string, Subject>;
  select: (books: Book[], on: boolean) => void;
  current: string;
}) {
  const has = (name: Column) => columns.includes(name);
  const every = books.length > 0 && books.every((book) => selected?.has(book.id));
  const cell = "px-3 py-2";
  return (
    <div className="overflow-x-auto rounded-xl border border-line bg-surface">
      <table className="w-full border-collapse">
        <thead>
          <tr className="border-b border-line">
            {selected && (
              <th scope="col" className="w-10 pl-3 text-left">
                <input type="checkbox" className="size-4.5" aria-label="Select every book that is shown" checked={every} onChange={() => select(books, !every)} />
              </th>
            )}
            <Head name="title" sorting={sorting}>Title</Head>
            {has("author") && <Head name="author" sorting={sorting}>Author</Head>}
            {has("series") && <Head name="series" sorting={sorting}>Series</Head>}
            {has("released") && <Head name="released" sorting={sorting}>Released</Head>}
            {has("rating") && <Head name="rating" sorting={sorting}>Rating</Head>}
            {has("pages") && <Head name="pages" sorting={sorting}>Pages</Head>}
            {has("language") && <Head sorting={sorting}>Language</Head>}
            {has("genre") && <Head name="genre" sorting={sorting}>Genre</Head>}
            {KIND_NAMES.filter(has).map((kind) => <Head key={kind} sorting={sorting}>{KINDS[kind].label}</Head>)}
            {has("added") && <Head name="added" sorting={sorting}>Added</Head>}
          </tr>
        </thead>
        <tbody>
          {books.map((book) => (
            <tr key={book.id} className={`border-t border-line first:border-0 ${book.id === current ? "bg-soft/50" : selected?.has(book.id) ? "bg-soft/30" : "hover:bg-sunk/50"}`}>
              {selected && (
                <td className="pl-3">
                  <input type="checkbox" className="size-4.5" aria-label={`Select ${book.title}`} checked={selected.has(book.id)} onChange={(e) => select([book], e.target.checked)} />
                </td>
              )}
              <td className={`${cell} min-w-56`}>
                <a href={bookLink(book.id)} onClick={(e) => row.open(e, book)} className="flex items-center gap-3 font-semibold hover:underline">
                  {has("cover") && <span className="w-8 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></span>}
                  <span className="line-clamp-2">{book.title}</span>
                </a>
              </td>
              {has("author") && <td className={`${cell} min-w-36`}><a href={authorLink(book.authorId)} className="hover:underline">{book.author}</a></td>}
              {has("series") && <td className={cell}>{book.series}</td>}
              {has("released") && <td className={cell}>{book.released}</td>}
              {has("rating") && <td className={cell}>{book.rating || ""}</td>}
              {has("pages") && <td className={cell}>{book.pages ? number(book.pages) : ""}</td>}
              {has("language") && <td className={cell}>{language(book.language)}</td>}
              {has("genre") && <td className={cell}>{book.genre}</td>}
              {KIND_NAMES.filter(has).map((kind) => <td key={kind} className={cell}><KindCell {...row} book={book} kind={kind} /></td>)}
              {has("added") && <td className={`${cell} text-sm whitespace-nowrap text-muted`}>{day(book.added)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The state of each kind in small letters, for a phone and for covers */
function States({ book }: { book: Book }) {
  return (
    <span className="flex flex-wrap gap-x-3 text-[13px]">
      {KIND_NAMES.map((kind) => {
        const state = book.states[kind];
        return state && (
          <span key={kind} className={`inline-flex items-center gap-1 ${state === "have" ? "font-semibold text-soft-ink" : "text-muted"}`}>
            <Icon name={KINDS[kind].icon} size={13} />
            <span className="sr-only">{KINDS[kind].label}: </span>
            {STATES[state]}
          </span>
        );
      })}
    </span>
  );
}

function Cards({ books, ...row }: Omit<RowProps, "book"> & { books: Book[] }) {
  return (
    <ul className="-mx-4 border-y border-line bg-surface">
      {books.map((book) => (
        <li key={book.id} className="flex items-center gap-3 border-t border-line px-4 py-2.5 first:border-0">
          <a href={bookLink(book.id)} className="flex min-w-0 flex-1 items-center gap-3">
            <span className="w-11 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></span>
            <span className="min-w-0">
              <span className="block truncate font-semibold">{book.title}</span>
              <span className="block truncate text-sm text-muted">{book.author}</span>
              <States book={book} />
            </span>
          </a>
          {row.canGet && missing(book).length > 0 && (
            <Button icon="plus" aria-label={`${row.verb} ${book.title}`} onClick={() => row.get(book, missing(book))}>{row.verb}</Button>
          )}
        </li>
      ))}
    </ul>
  );
}

function Covers({ books, open }: { books: Book[]; open: RowProps["open"] }) {
  return (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(7.5rem,1fr))] gap-x-4 gap-y-6 sm:grid-cols-[repeat(auto-fill,minmax(9.5rem,1fr))]">
      {books.map((book) => (
        <li key={book.id}>
          <a href={bookLink(book.id)} onClick={(e) => open(e, book)} className="block">
            <Cover title={book.title} author={book.author} src={book.cover} />
            <span className="mt-2 line-clamp-2 text-sm font-semibold">{book.title}</span>
            <span className="block truncate text-[13px] text-muted">{book.author}</span>
            <States book={book} />
          </a>
        </li>
      ))}
    </ul>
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
  const getBooks = useGetBooks();
  const [sheet, setSheet] = useState<"filters" | "view" | null>(null);
  const [selected, setSelected] = useState(new Map<string, Subject>());
  const [dialog, setDialog] = useState<{ action: Action; books: Subject[] } | null>(null);
  const may = rights(session);

  const query: Query = { cols: address ? savedColumns() : "", ...address };
  // the old page had this name for the language
  if (query.BookLang) query.lang ||= query.BookLang;
  const filters = { view: "library", ...pick(query, FILTERS) };
  const order = { sort: query.sort || "added", direction: query.direction || "desc" };
  const text = toQuery({ ...filters, ...order });

  const choices = useQuery({ queryKey: ["bookChoices"], queryFn: () => read<BookChoices>("dataBookChoices") });
  const list = useInfiniteQuery({
    queryKey: ["books", text],
    queryFn: ({ pageParam }) => read<BookList>(`dataBooks?${text}&offset=${pageParam}`),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const shown = pages.reduce((n, page) => n + page.books.length, 0);
      return last.books.length && shown < last.total ? shown : undefined;
    },
    enabled: !!address,
    placeholderData: keepPreviousData,
  });
  const removeView = useMutation({
    mutationFn: (name: string) => change("dataSaveView", { name }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["bookChoices"] }),
    onError: (error) => toast({ text: error.message, bad: true }),
  });

  // a book can move to another page of the list while someone scrolls
  const books = [...new Map(list.data?.pages.flatMap((page) => page.books).map((book) => [book.id, book])).values()];
  const total = list.data?.pages[0].total ?? 0;
  const update = (values: Query) => {
    setSelected(new Map());
    setAddress(values);
  };
  /** Opens a tab with nothing left from the last one */
  const openView = (values: Query) => update({ ...Object.fromEntries([...FILTERS, ...LOOKS, "book", "BookLang"].map((n) => [n, ""])), ...values });

  const open = (event: MouseEvent, book: Book) => {
    if (!roomy || event.metaKey || event.ctrlKey || event.shiftKey || event.button) return;
    event.preventDefault();
    setAddress({ book: book.id });
  };
  const get = (book: Book, kinds: KindName[]) =>
    kinds.length === 1
      ? getBooks.mutate({ books: [subject(book)], kinds, search: true })
      : setDialog({ action: "get", books: [{ ...subject(book), kinds }] });
  const select = (some: Book[], on: boolean) => {
    const next = new Map(selected);
    for (const book of some) if (on) next.set(book.id, subject(book)); else next.delete(book.id);
    setSelected(next);
  };

  const look = toQuery({ view: "library", ...pick(address ?? {}, [...FILTERS, ...LOOKS]) });
  const same = (saved: string) => toQuery(sorted(saved)) === toQuery(sorted(look));
  const views = choices.data?.views ?? [];
  const saved = views.find((view) => same(view.query));
  const active = chips(query, books.find((book) => book.authorId === query.author)?.author);
  const covers = query.show === "covers";
  const rowProps = { verb: may.verb, canGet: may.get, open, get };
  const bulk = (label: string, action: Action, icon: "plus" | "close" | "check" | "block") => (
    <Button icon={icon} onClick={() => setDialog({ action, books: [...selected.values()] })}>{label}</Button>
  );

  return (
    <Shell current="Books" title="Books" page="books">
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
          <div role="group" aria-label="Show as" className="flex rounded-lg border border-line bg-surface p-0.5">
            {([["list", "rows", "List"], ["covers", "grid", "Covers"]] as const).map(([show, icon, label]) => (
              <button key={show} type="button" aria-label={label} aria-pressed={covers === (show === "covers")} onClick={() => setAddress({ show: show === "covers" ? show : "" })}
                className={`flex size-10 items-center justify-center rounded-md sm:size-9 ${covers === (show === "covers") ? "bg-soft text-soft-ink" : "text-muted"}`}>
                <Icon name={icon} />
              </button>
            ))}
          </div>
        </div>
      </div>
      {active.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {active.map(([name, words]) => <Chip key={name} onRemove={() => update({ [name]: "", ...(name === "lang" && { BookLang: "" }) })}>{words}</Chip>)}
        </div>
      )}
      {selected.size > 0 && (
        <SelectionBar count={selected.size} onClear={() => setSelected(new Map())}>
          {bulk(may.verb, "get", "plus")}
          {may.keep && bulk("Stop looking", "skip", "close")}
          {may.keep && bulk("Mark as in the library", "own", "check")}
          {may.edit && bulk("Remove", "remove", "block")}
        </SelectionBar>
      )}
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {list.data && total === 0 && (
        <div className="flex flex-col items-center gap-3 rounded-xl border border-line bg-surface px-4 py-12 text-center">
          <p className="text-muted">{active.length || query.q ? "No books match these filters." : "There are no books here yet."}</p>
          {(active.length > 0 || query.q) && <Button onClick={() => openView({ view: filters.view })}>Remove the filters</Button>}
        </div>
      )}
      {total > 0 && (
        <div className={`flex gap-5 transition-opacity ${list.isPlaceholderData ? "opacity-60" : ""}`}>
          <div className="min-w-0 flex-1">
            {covers ? <Covers books={books} open={open} /> : wide ? (
              <Table
                {...rowProps}
                books={books}
                columns={visibleColumns(query, session).filter((name) => !(roomy && query.book) || ["cover", "author", "audiobook", "ebook"].includes(name))}
                sorting={{ ...order, onSort: (sort, direction) => update({ sort, direction }) }}
                selected={may.get ? selected : undefined}
                select={select}
                current={query.book ?? ""}
              />
            ) : <Cards books={books} {...rowProps} />}
            <More shown={books.length} total={total} busy={list.isFetching} more={() => list.fetchNextPage()} what="books" />
          </div>
          {roomy && query.book && <Panel books={books} current={query.book} setBook={(book) => setAddress({ book })} />}
        </div>
      )}
      {sheet === "filters" && session && (
        <Filters query={query} onChange={update} onClose={() => setSheet(null)} choices={choices.data} session={session} total={list.isFetching ? undefined : total} />
      )}
      {sheet === "view" && session && <View query={query} onChange={update} onClose={() => setSheet(null)} session={session} />}
      {dialog && <ActionDialog {...dialog} verb={may.verb} onClose={() => setDialog(null)} onDone={() => setSelected(new Map())} />}
    </Shell>
  );
}

const sorted = (query: string): Query => Object.fromEntries([...new URLSearchParams(query)].sort(([a], [b]) => a.localeCompare(b)));
