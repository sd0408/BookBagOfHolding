"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { KindBoxes, useRefreshAuthors } from "@/components/author-actions";
import { ASKED, useRefreshBooks } from "@/components/book-actions";
import { Cover } from "@/components/cover";
import { Dialog } from "@/components/dialog";
import { useToast } from "@/components/toast";
import { Button, Choice, FIELD, LinkButton, LoadingBar } from "@/components/ui";
import { change, read, type FoundBook, type KindName, type Sources } from "@/lib/api";
import { bookLink, KIND_NAMES, releasesLink } from "@/lib/books";

export const useSources = () =>
  useQuery({ queryKey: ["sources"], queryFn: () => read<Sources>("dataSources"), staleTime: Infinity });

/** Which source to ask. It only shows up when there is more than one */
export function SourceChoice({ value, onChange }: { value: string; onChange: (source: string) => void }) {
  const { data } = useSources();
  if (!data || data.sources.length < 2) return null;
  return (
    <fieldset className="flex flex-wrap items-center gap-x-4">
      <legend className="float-left mr-4 text-sm text-muted">Look in</legend>
      {data.sources.map((source) => (
        <label key={source.name} className="flex min-h-11 items-center gap-2 text-sm font-semibold sm:min-h-9">
          <input type="radio" name="source" className="size-4.5" checked={(value || data.first) === source.name} onChange={() => onChange(source.name)} />
          {source.label}
        </label>
      ))}
    </fieldset>
  );
}

/** Gets a book that is not in the library yet */
export function GetNewBook({ book, kinds: offered, verb, onBack, onClose }: {
  book: FoundBook;
  kinds: KindName[];
  verb: string;
  onBack?: () => void;
  onClose: () => void;
}) {
  const toast = useToast();
  const refreshAuthors = useRefreshAuthors();
  const refreshBooks = useRefreshBooks();
  const friend = verb === "Request";
  const [kinds, setKinds] = useState<KindName[]>(KIND_NAMES.filter((kind) => offered.includes(kind)).slice(0, 1));
  const [how, setHow] = useState<"now" | "choose" | "wanted">("now");
  const [follow, setFollow] = useState(false);
  const add = useMutation({
    mutationFn: () => change<{ id: string; message: string }>("dataAddBook", {
      BookID: book.id, title: book.title, kinds: kinds.join(","), search: how === "now" ? "1" : "", follow: follow ? book.author : "",
    }),
    onSuccess: ({ id, message }) => {
      if (id && how === "choose") return window.location.assign(releasesLink(id, kinds[0]));
      refreshAuthors();
      refreshBooks();
      onClose();
      const requests = { href: "bookRequests", label: "My requests" };
      if (id) toast({ text: friend ? `You asked for ${book.title}.` : `Added ${book.title}.`, link: friend ? requests : { href: bookLink(id), label: "Open" } });
      else toast({ text: `${book.title} is not there yet. ${message}`, link: friend ? requests : undefined });
    },
  });
  return (
    <Dialog title={`${verb} ${book.title}`} onClose={onClose} buttons={
      <>
        <Button onClick={onBack ?? onClose}>{onBack ? "Back" : "Cancel"}</Button>
        <Button kind="primary" disabled={!kinds.length || add.isPending} onClick={() => add.mutate()}>{add.isPending ? "Adding" : verb}</Button>
      </>
    }>
      <p className="-mt-2 text-muted">by {book.author}</p>
      <KindBoxes offered={KIND_NAMES.filter((kind) => offered.includes(kind))} kinds={kinds} onChange={(next) => { setKinds(next); if (next.length > 1 && how === "choose") setHow("now"); }} />
      {friend ? <p className="text-muted">{ASKED}</p> : (
        <div className="flex flex-col gap-2">
          <Choice name="how" title="Search and download now" text="Bookbag takes the best release that passes the filters." checked={how === "now"} onChange={() => setHow("now")} />
          {kinds.length === 1 && <Choice name="how" title="Let me choose the release" text="See every release that the providers have." checked={how === "choose"} onChange={() => setHow("choose")} />}
          <Choice name="how" title="Add to Wanted" text="The next scheduled search looks for it." checked={how === "wanted"} onChange={() => setHow("wanted")} />
        </div>
      )}
      {!book.authorId && (
        <label className="flex gap-2.5 border-t border-line pt-4">
          <input type="checkbox" className="mt-0.5 size-4.5 flex-none" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
          <span>
            <span className="block font-semibold">Also follow {book.author}</span>
            <span className="text-sm text-muted">Bookbag then gets their new books of the same kind. Without this, it only adds this book.</span>
          </span>
        </label>
      )}
      {add.error && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{add.error.message}</p>}
    </Dialog>
  );
}

/** Finds a book by an author that is not in their list yet */
export function FindBook({ author, kinds: offered, verb, onClose }: { author: string; kinds: KindName[]; verb: string; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [source, setSource] = useState("");
  const [asked, setAsked] = useState<{ title: string; source: string } | null>(null);
  const [chosen, choose] = useState<FoundBook | null>(null);
  const found = useQuery({
    queryKey: ["findBooks", author, asked],
    queryFn: () => read<{ books: FoundBook[] }>(`dataFindBooks?${new URLSearchParams({ q: asked!.title, author, source: asked!.source })}`),
    enabled: !!asked,
    staleTime: 300_000,
    refetchOnWindowFocus: false,
    retry: false,
  });
  if (chosen) return <GetNewBook book={chosen} kinds={offered} verb={verb} onBack={() => choose(null)} onClose={onClose} />;
  return (
    <Dialog title={`Find another book by ${author}`} onClose={onClose}>
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setAsked({ title, source }); }}>
        <input type="search" required minLength={2} autoFocus aria-label="Title or ISBN" placeholder="Title or ISBN" className={FIELD} value={title} onChange={(e) => setTitle(e.target.value)} />
        <Button type="submit" kind="primary" icon="search" disabled={found.isFetching}>Search</Button>
      </form>
      <SourceChoice value={source} onChange={setSource} />
      {found.isFetching && <LoadingBar text="Asking the book sources." />}
      {found.error && !found.isFetching && <p role="alert" className="rounded-lg bg-bad px-3 py-2 text-bad-ink">{found.error.message}</p>}
      {found.data?.books.length === 0 && <p className="text-muted">No book was found. Try fewer words, or another source.</p>}
      <ul>
        {found.data?.books.map((book) => (
          <li key={book.id} className="flex items-center gap-3 border-t border-line py-2.5 first:border-0">
            <span className="w-10 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></span>
            <span className="min-w-0 flex-1">
              <span className="line-clamp-2 font-semibold">{book.title}</span>
              <span className="block truncate text-sm text-muted">{[book.author, book.released].filter(Boolean).join(", ")}</span>
            </span>
            {book.known ? <LinkButton href={bookLink(book.id)}>Open</LinkButton> : <Button icon="plus" aria-label={`${verb} ${book.title}`} onClick={() => choose(book)}>{verb}</Button>}
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
