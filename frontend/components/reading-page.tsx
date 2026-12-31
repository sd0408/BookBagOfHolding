"use client";

import { useMutation } from "@tanstack/react-query";
import { useRefreshBooks } from "@/components/book-actions";
import { missing, States, useBookList, useBookRows } from "@/components/book-list";
import { Cover } from "@/components/cover";
import { Empty, LoadingRows, More, Tabs } from "@/components/list";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, LinkButton, Problem } from "@/components/ui";
import { change, type Book } from "@/lib/api";
import { bookLink, rights } from "@/lib/books";
import { useAddress } from "@/lib/hooks";
import { useSession } from "@/lib/session";

type Reading = "toread" | "read";
const TABS: Record<Reading, string> = { toread: "To read", read: "Read" };
const query = (reading: Reading) => `view=all&reading=${reading}&sort=author&direction=asc`;

/** The books that someone wants to read, or has read */
export function ReadingPage() {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const toast = useToast();
  const refresh = useRefreshBooks();
  const may = rights(session);
  const rows = useBookRows(may);
  const now: Reading = address?.show === "read" ? "read" : "toread";
  const lists = { toread: useBookList(query("toread"), !!address), read: useBookList(query("read"), !!address) };
  const { list, books, total } = lists[now];
  const save = useMutation({
    mutationFn: ({ book, state }: { book: Book; state: Reading | "" }) => change("dataSetReading", { BookIDs: book.id, state }),
    onSuccess: (_, { book, state }) => {
      toast({ text: state === "read" ? `You read ${book.title}.` : state ? `${book.title} is on your reading list.` : `Removed ${book.title} from the list.` });
      refresh();
    },
    onError: (error) => toast({ text: error.message, bad: true }),
  });
  return (
    <Shell current="Reading list" title="Reading list">
      <Tabs label="Which books" tabs={(Object.keys(TABS) as Reading[]).map((name) => ({
        name: TABS[name], count: lists[name].list.data && lists[name].total, on: now === name, open: () => setAddress({ show: name === "read" ? name : "" }),
      }))} />
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {list.data && total === 0 && (
        <Empty text={now === "read" ? "You have not marked a book as read yet." : "Your reading list is empty. Every book has a button that puts it here."}>
          <LinkButton href="books">See the books</LinkButton>
        </Empty>
      )}
      {total > 0 && (
        <>
          <ul className="-mx-4 border-y border-line bg-surface sm:mx-0 sm:rounded-xl sm:border">
            {books.map((book) => (
              <li key={book.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line px-4 py-3 first:border-0">
                <a href={bookLink(book.id)} className="flex min-w-0 flex-[1_1_14rem] items-center gap-3">
                  <span className="w-11 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></span>
                  <span className="min-w-0">
                    <span className="line-clamp-2 font-semibold">{book.title}</span>
                    <span className="block truncate text-sm text-muted">{book.author}</span>
                    <States book={book} />
                  </span>
                </a>
                <div className="flex flex-wrap gap-2">
                  {may.get && missing(book).length > 0 && (
                    <Button icon="plus" aria-label={`${may.verb} ${book.title}`} onClick={() => rows.row.get(book, missing(book))}>{may.verb}</Button>
                  )}
                  <Button icon={now === "read" ? "star" : "check"} disabled={save.isPending} aria-label={`${now === "read" ? "Read again" : "Mark as read"}: ${book.title}`}
                    onClick={() => save.mutate({ book, state: now === "read" ? "toread" : "read" })}>{now === "read" ? "Read again" : "Mark as read"}</Button>
                  <Button kind="quiet" disabled={save.isPending} aria-label={`Remove ${book.title} from the list`} onClick={() => save.mutate({ book, state: "" })}>Remove</Button>
                </div>
              </li>
            ))}
          </ul>
          <More shown={books.length} total={total} busy={list.isFetching} more={() => list.fetchNextPage()} what="books" />
        </>
      )}
      {rows.dialog}
    </Shell>
  );
}
