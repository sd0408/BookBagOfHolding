"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useRef, useState, type KeyboardEvent } from "react";
import { Portrait } from "@/components/author-actions";
import { ActionDialog, type Subject } from "@/components/book-actions";
import { missing, States } from "@/components/book-list";
import { Cover } from "@/components/cover";
import { Icon } from "@/components/icon";
import { Button, TextLink } from "@/components/ui";
import { read, type LibraryMatches, type Session } from "@/lib/api";
import { authorLink, bookLink, number, plural, rights } from "@/lib/books";
import { useSlowly } from "@/lib/hooks";

export const useLibrarySearch = (q: string) =>
  useQuery({
    queryKey: ["search", q],
    queryFn: () => read<LibraryMatches>(`dataSearch?q=${encodeURIComponent(q)}`),
    enabled: q.length > 1,
    placeholderData: keepPreviousData,
  });

/** The books and authors in the library that match, with a button to get what is missing */
export function Matches({ found, session, q }: { found: LibraryMatches; session: Session; q: string }) {
  const [getting, setGetting] = useState<Subject | null>(null);
  const may = rights(session);
  const row = "flex min-h-14 items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-sunk";
  return (
    <>
      <ul>
        {found.authors.map((author) => (
          <li key={author.id}>
            <a href={authorLink(author.id)} className={row}>
              <Portrait name={author.name} src={author.image} />
              <span className="min-w-0">
                <span className="block truncate font-semibold">{author.name}</span>
                <span className="block text-[13px] text-muted">Author, {plural(author.books, "book")}</span>
              </span>
            </a>
          </li>
        ))}
        {found.books.map((book) => (
          <li key={book.id} className="flex items-center gap-2">
            <a href={bookLink(book.id)} className={`${row} min-w-0 flex-1`}>
              <span className="w-9 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></span>
              <span className="min-w-0">
                <span className="block truncate font-semibold">{book.title}</span>
                <span className="block truncate text-[13px] text-muted">{book.author}</span>
                <States book={book} />
              </span>
            </a>
            {may.get && missing(book).length > 0 && (
              <Button icon="plus" aria-label={`${may.verb} ${book.title}`} onClick={() => setGetting({ id: book.id, title: book.title, kinds: missing(book) })}>{may.verb}</Button>
            )}
          </li>
        ))}
      </ul>
      {found.total > found.books.length && (
        <p className="px-2 py-1.5 text-sm"><TextLink href={`books?view=all&q=${encodeURIComponent(q)}`}>See all {number(found.total)} books in the library</TextLink></p>
      )}
      {getting && <ActionDialog action="get" books={[getting]} verb={may.verb} onClose={() => setGetting(null)} />}
    </>
  );
}

/** One box for the library and the book sources. It shows what is in the library while someone types */
export function SearchBox({ session }: { session: Session }) {
  const box = useRef<HTMLDivElement>(null);
  const [q, setQ] = useState("");
  const [text, type] = useSlowly("", (next) => setQ(next.trim()));
  const [open, setOpen] = useState(false);
  const { data: found, isPlaceholderData } = useLibrarySearch(q);
  const may = rights(session);
  const label = may.search ? "Find a book or an author" : "Find a book in the library";
  const keys = (event: KeyboardEvent) => {
    if (event.key === "Escape" && !document.querySelector("dialog[open]")) setOpen(false);
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const stops = [...box.current!.querySelectorAll<HTMLElement>("input[type=search], [data-found] a")];
    const next = stops.indexOf(document.activeElement as HTMLElement) + (event.key === "ArrowDown" ? 1 : -1);
    if (!stops[next]) return;
    event.preventDefault();
    stops[next].focus();
  };
  return (
    <div ref={box} className="min-w-0 flex-1 sm:relative" onKeyDown={keys} onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }}>
      {/* Enter also looks at the book sources, which takes longer */}
      <form action={may.search ? "search" : "books"} role="search">
        {!may.search && <input type="hidden" name="view" value="all" />}
        <label className="flex min-h-11 items-center gap-2.5 rounded-lg border border-line bg-surface px-3 text-muted focus-within:border-primary sm:min-h-10">
          <Icon name="search" />
          <input
            type="search"
            name={may.search ? "name" : "q"}
            required
            autoComplete="off"
            aria-label={label}
            placeholder={label}
            value={text}
            onChange={(e) => { type(e.target.value); setOpen(true); }}
            onFocus={() => setOpen(true)}
            className="min-w-0 flex-1 bg-transparent text-ink outline-none placeholder:text-muted"
          />
        </label>
      </form>
      {open && q.length > 1 && found && (
        // the tabIndex keeps it open when someone clicks between the links
        <div data-found tabIndex={-1} role="region" aria-label="Found" className={`absolute inset-x-0 top-full z-20 mt-1.5 flex max-h-[75dvh] flex-col rounded-xl border border-line bg-surface p-2 shadow-lg outline-none ${isPlaceholderData ? "opacity-60" : ""}`}>
          <div className="min-h-0 overflow-y-auto">
            {found.books.length + found.authors.length > 0
            ? <><p className="px-2 pt-1 pb-1.5 text-[13px] font-semibold text-muted">In your library</p><Matches found={found} session={session} q={q} /></>
            : <p className="px-2 py-3 text-muted">Nothing in the library matches.</p>}
          </div>
          {may.search && (
            <a href={`search?name=${encodeURIComponent(q)}`} className="mt-1 flex min-h-12 flex-none items-center gap-3 border-t border-line px-2 pt-1 font-semibold text-soft-ink">
              <Icon name="search" />
              Look for “{q}” at the book sources
            </a>
          )}
        </div>
      )}
    </div>
  );
}
