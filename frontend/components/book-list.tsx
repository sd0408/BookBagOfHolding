"use client";

import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { useState, type MouseEvent, type ReactNode } from "react";
import { ActionDialog, ReadingDialog, StateBadge, useGetBooks, type Action, type Subject } from "@/components/book-actions";
import { Cover } from "@/components/cover";
import { Icon } from "@/components/icon";
import { Head, SelectionBar, type Sorting } from "@/components/list";
import { Button } from "@/components/ui";
import { read, type Book, type BookList, type KindName } from "@/lib/api";
import { authorLink, bookLink, day, KIND_NAMES, KINDS, language, number, releasesLink, rights, STATES } from "@/lib/books";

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
/** The kinds of a book that someone could still get */
export const missing = (book: Pick<Book, "states">) =>
  KIND_NAMES.filter((kind) => book.states[kind] === "skipped" || book.states[kind] === "ignored");
export const subject = (book: Book): Subject => ({ id: book.id, title: book.title, kinds: KIND_NAMES.filter((k) => book.states[k]) });

export type RowProps = {
  book: Book;
  verb: string;
  canGet: boolean;
  /** Shows a book next to the list instead of on its own page */
  open?: (event: MouseEvent, book: Book) => void;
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

export function Table({ books, columns, sorting, selected, select, current, ...row }: Omit<RowProps, "book"> & {
  books: Book[];
  columns: Column[];
  sorting?: Sorting;
  selected?: Map<string, Subject>;
  select: (books: Book[], on: boolean) => void;
  current?: string;
}) {
  const numbered = books.some((book) => book.number);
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
                <input type="checkbox" className="block size-4.5" aria-label="Select every book that is shown" checked={every} onChange={() => select(books, !every)} />
              </th>
            )}
            {numbered && <Head className="w-20">Number</Head>}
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
                  <input type="checkbox" className="block size-4.5" aria-label={`Select ${book.title}`} checked={selected.has(book.id)} onChange={(e) => select([book], e.target.checked)} />
                </td>
              )}
              {numbered && <td className={cell}>{book.number}</td>}
              <td className={`${cell} min-w-56`}>
                <a href={bookLink(book.id)} onClick={(e) => row.open?.(e, book)} className="flex items-center gap-3 font-semibold hover:underline">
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
export function States({ book }: { book: Pick<Book, "states"> }) {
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

export function Cards({ books, ticking, selected, select, ...row }: Omit<RowProps, "book"> & {
  books: Book[];
  /** Someone wants to select books, which only a table can do at other times */
  ticking?: boolean;
  selected?: Map<string, Subject>;
  select: (books: Book[], on: boolean) => void;
}) {
  return (
    <ul className="-mx-4 border-y border-line bg-surface">
      {books.map((book) => (
        <li key={book.id} className="flex items-center gap-3 border-t border-line px-4 py-2.5 first:border-0">
          {ticking && selected && (
            <input type="checkbox" className="size-6 flex-none" aria-label={`Select ${book.title}`} checked={selected.has(book.id)} onChange={(e) => select([book], e.target.checked)} />
          )}
          <a href={bookLink(book.id)} className="flex min-w-0 flex-1 items-center gap-3">
            <span className="w-11 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></span>
            <span className="min-w-0">
              <span className="block truncate font-semibold">{book.number && `${book.number}. `}{book.title}</span>
              <span className="block truncate text-sm text-muted">{book.author}</span>
              <States book={book} />
            </span>
          </a>
          {row.canGet && !ticking && missing(book).length > 0 && (
            <Button icon="plus" aria-label={`${row.verb} ${book.title}`} onClick={() => row.get(book, missing(book))}>{row.verb}</Button>
          )}
        </li>
      ))}
    </ul>
  );
}

export function Covers({ books, open }: { books: Book[]; open: RowProps["open"] }) {
  return (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(7.5rem,1fr))] gap-x-4 gap-y-6 sm:grid-cols-[repeat(auto-fill,minmax(9.5rem,1fr))]">
      {books.map((book) => (
        <li key={book.id}>
          <a href={bookLink(book.id)} onClick={(e) => open?.(e, book)} className="block">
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

/** Books from the server, one part at a time. text is the query for dataBooks */
export function useBookList(text: string, enabled: boolean) {
  const list = useInfiniteQuery({
    queryKey: ["books", text],
    queryFn: ({ pageParam }) => read<BookList>(`dataBooks?${text}&offset=${pageParam}`),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const shown = pages.reduce((n, page) => n + page.books.length, 0);
      return last.books.length && shown < last.total ? shown : undefined;
    },
    enabled,
    placeholderData: keepPreviousData,
  });
  // a book can move to another page of the list while someone scrolls
  const books = [...new Map(list.data?.pages.flatMap((page) => page.books).map((book) => [book.id, book])).values()];
  return { list, books, total: list.data?.pages[0].total ?? 0 };
}

/** What someone can do with the books in a list: get one, or select a few of them */
export function useBookRows(may: ReturnType<typeof rights>) {
  const getBooks = useGetBooks();
  const [selected, setSelected] = useState(new Map<string, Subject>());
  const [reading, setReading] = useState(false);
  const [dialog, setDialog] = useState<{ action: Action; books: Subject[] } | null>(null);
  const clear = () => setSelected(new Map());
  const get = (book: Book, kinds: KindName[]) =>
    kinds.length === 1
      ? getBooks.mutate({ books: [subject(book)], kinds, search: true })
      : setDialog({ action: "get", books: [{ ...subject(book), kinds }] });
  const select = (some: Book[], on: boolean) => {
    const next = new Map(selected);
    for (const book of some) if (on) next.set(book.id, subject(book)); else next.delete(book.id);
    setSelected(next);
  };
  const bulk = (label: string, action: Action, icon: "plus" | "close" | "check" | "block") => (
    <Button icon={icon} onClick={() => setDialog({ action, books: [...selected.values()] })}>{label}</Button>
  );
  const bar: ReactNode = selected.size > 0 && (
    <SelectionBar count={selected.size} onClear={clear}>
      {may.get && bulk(may.verb, "get", "plus")}
      {may.read && <Button icon="book" onClick={() => setReading(true)}>My reading</Button>}
      {may.keep && bulk("Stop looking", "skip", "close")}
      {may.keep && bulk("Mark as in the library", "own", "check")}
      {may.edit && bulk("Remove", "remove", "block")}
    </SelectionBar>
  );
  return {
    clear,
    bar,
    dialog: dialog ? <ActionDialog {...dialog} verb={may.verb} onClose={() => setDialog(null)} onDone={clear} />
      : reading && <ReadingDialog books={[...selected.values()]} onClose={() => setReading(false)} onDone={clear} />,
    row: { verb: may.verb, canGet: may.get, get, selected: may.get || may.read ? selected : undefined, select },
  };
}
