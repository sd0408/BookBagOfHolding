"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AddOne, AddTabs, kindsFor } from "@/components/add-page";
import { Portrait } from "@/components/author-actions";
import { ActionDialog, type Subject } from "@/components/book-actions";
import { missing, States } from "@/components/book-list";
import { Cover } from "@/components/cover";
import { GetNewBook, SourceChoice, useSources } from "@/components/find-book";
import { Matches, useLibrarySearch } from "@/components/search-box";
import { Shell } from "@/components/shell";
import { Button, Card, FIELD, Heading, LinkButton, Loading, LoadingBar, Problem } from "@/components/ui";
import { read, type FoundAuthor, type FoundBook, type Session } from "@/lib/api";
import { authorLink, bookLink, rights } from "@/lib/books";
import { useAddress } from "@/lib/hooks";
import { useSession } from "@/lib/session";

const AUTHORS = 4;

/** The authors of the books that a source found, with the most books first */
export function authorsOf(books: FoundBook[]): FoundAuthor[] {
  const found = new Map<string, FoundAuthor>();
  for (const book of books) {
    const author = found.get(book.author) ?? { name: book.author, id: book.authorId, knownFor: [] };
    author.knownFor.push(book.title);
    found.set(book.author, author);
  }
  return [...found.values()].sort((a, b) => b.knownFor.length - a.knownFor.length).slice(0, AUTHORS);
}

function InLibrary({ q, session }: { q: string; session: Session }) {
  const { data: found, error, refetch } = useLibrarySearch(q);
  if (error && !found) return <Problem error={error} retry={refetch} />;
  if (!found) return <Loading className="h-40" />;
  return (
    <Card>
      <Heading>In your library</Heading>
      <div className="-mx-2 mt-2">
        {found.books.length + found.authors.length > 0 ? <Matches found={found} session={session} q={q} /> : <p className="px-2 text-muted">Nothing in the library matches.</p>}
      </div>
    </Card>
  );
}

function AtSources({ q, source, session, ask }: { q: string; source: string; session: Session; ask: (source: string) => void }) {
  const [adding, setAdding] = useState<FoundBook | null>(null);
  const [getting, setGetting] = useState<Subject | null>(null);
  const [following, setFollowing] = useState<FoundAuthor | null>(null);
  const { data: sources } = useSources();
  const may = rights(session);
  const found = useQuery({
    queryKey: ["findBooks", q, source],
    queryFn: () => read<{ books: FoundBook[] }>(`dataFindBooks?${new URLSearchParams({ q, source })}`),
    staleTime: 300_000,
    refetchOnWindowFocus: false,
    retry: false,
  });
  if (found.isLoading) return <LoadingBar text="Asking the book sources." />;
  if (found.error || !found.data) return <Problem error={found.error!} retry={found.refetch} />;
  const { books } = found.data;
  if (!books.length)
    return (
      <Card className="flex flex-col gap-3">
        <Heading>No book source knows “{q}”</Heading>
        <p className="text-muted">Check the spelling, or look at another source. An ISBN gives the most exact result.</p>
        <div className="flex flex-wrap gap-2">
          {sources?.sources.filter(({ name }) => name !== (source || sources.first)).map(({ name, label }) => (
            <Button key={name} icon="search" onClick={() => ask(name)}>Search {label}</Button>
          ))}
        </div>
      </Card>
    );
  const kinds = kindsFor(session);
  return (
    <>
      <Card>
        <Heading>Books at the sources</Heading>
        <ul className="mt-2">
          {books.map((book) => {
            const gaps = book.known ? missing(book) : kinds;
            return (
              <li key={book.id} className="flex items-center gap-3 border-t border-line py-2.5 first:border-0">
                <span className="w-11 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></span>
                <span className="min-w-0 flex-1">
                  {book.known ? <a href={bookLink(book.id)} className="line-clamp-2 font-semibold hover:underline">{book.title}</a> : <span className="line-clamp-2 font-semibold">{book.title}</span>}
                  <span className="block truncate text-sm text-muted">{[book.author, book.released].filter(Boolean).join(", ")}</span>
                  {book.known && <States book={book} />}
                </span>
                {may.get && gaps.length > 0 ? (
                  <Button icon="plus" aria-label={`${may.verb} ${book.title}`}
                    onClick={() => (book.known ? setGetting({ id: book.id, title: book.title, kinds: gaps }) : setAdding(book))}>{may.verb}</Button>
                ) : book.known && <LinkButton href={bookLink(book.id)} label={`Open ${book.title}`}>Open</LinkButton>}
              </li>
            );
          })}
        </ul>
      </Card>
      <Card>
        <Heading>Authors of these books</Heading>
        <p className="mt-1 text-sm text-muted">Follow an author to load all of their books and to hear about new ones.</p>
        <ul className="mt-2">
          {authorsOf(books).map((author) => (
            <li key={author.name} className="flex items-center gap-3 border-t border-line py-2.5 first:border-0">
              <Portrait name={author.name} src="" />
              <span className="min-w-0 flex-1">
                <span className="block font-semibold">{author.name}</span>
                <span className="line-clamp-1 text-sm text-muted">{author.knownFor.slice(0, 3).join(", ")}</span>
              </span>
              {author.id ? <LinkButton href={authorLink(author.id)} label={`Open ${author.name}`}>Open</LinkButton>
                : <Button icon="plus" aria-label={`Follow ${author.name}`} onClick={() => setFollowing(author)}>Follow</Button>}
            </li>
          ))}
        </ul>
      </Card>
      {adding && <GetNewBook book={adding} kinds={kinds} verb={may.verb} onClose={() => setAdding(null)} />}
      {getting && <ActionDialog action="get" books={[getting]} verb={may.verb} onClose={() => setGetting(null)} />}
      {following && <AddOne author={following} session={session} onClose={() => setFollowing(null)} />}
    </>
  );
}

function Form({ q, source, ask }: { q: string; source: string; ask: (q: string, source: string) => void }) {
  const [text, setText] = useState(q);
  const [where, setWhere] = useState(source);
  return (
    <div className="flex flex-col gap-2">
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(text.trim(), where); }}>
        <input type="search" required minLength={2} aria-label="Title, author or ISBN" placeholder="Title, author or ISBN" className={`${FIELD} max-w-xl`} value={text} onChange={(e) => setText(e.target.value)} />
        <Button type="submit" kind="primary" icon="search">Search</Button>
      </form>
      <SourceChoice value={where} onChange={(next) => { setWhere(next); if (q) ask(q, next); }} />
    </div>
  );
}

/** Finds a book in the library and at the book sources. It is the Search page, and the first tab of the Add page */
export function SearchPage({ page }: { page: "search" | "searchForAuthor" }) {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const q = (address?.name ?? "").trim();
  const source = address?.source ?? "";
  const ask = (name: string, from: string) => setAddress({ name, source: from }, "push");
  return (
    <Shell current="Books" title={rights(session).friend ? "Request a book" : page === "search" ? "Search" : "Add books and authors"} page={page}>
      <AddTabs now="book" session={session} open={(tab) => window.location.assign(tab === "author" ? "bulkAddAuthors" : `bulkAddAuthors?tab=${tab}`)} />
      {(!session || !address) && <Loading className="h-72" />}
      {session && address && (
        <>
          <Form key={`${q} ${source}`} q={q} source={source} ask={ask} />
          {q.length > 1 && (
            <div className="grid items-start gap-5 xl:grid-cols-2">
              <InLibrary q={q} session={session} />
              <div className="flex flex-col gap-5"><AtSources q={q} source={source} session={session} ask={(next) => ask(q, next)} /></div>
            </div>
          )}
        </>
      )}
    </Shell>
  );
}
