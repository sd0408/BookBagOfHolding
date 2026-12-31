"use client";

import { keepPreviousData, useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { StateBadge, useGetBooks, useRefreshBooks } from "@/components/book-actions";
import { Cover } from "@/components/cover";
import { Icon } from "@/components/icon";
import { Chip, FilterBox, Head, LoadingRows, More, SelectionBar, Tabs } from "@/components/list";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, LinkButton, Problem, TextLink } from "@/components/ui";
import { change, read, type AllStarted, type KindName, type WantedBook, type WantedList } from "@/lib/api";
import { ago, allStarted, bookLink, KIND_NAMES, KINDS, lastResult, plural, releasesLink, rights } from "@/lib/books";
import { toQuery, useAddress, useWide } from "@/lib/hooks";
import { can } from "@/lib/menu";
import { useSession } from "@/lib/session";

const key = (book: WantedBook) => `${book.kind} ${book.id}`;

/** Before the rewrite, this page also showed the other states. Those are filters of the Books page now */
export function otherList(status = "", library = "") {
  const kind = library === "AudioBook" ? "audiobook" : "ebook";
  const state = { Skipped: "skipped", Ignored: "ignored", Have: "have", Open: "have", Snatched: "downloading" }[status];
  if (state) return `books?view=all&${kind}=${state}`;
  if (status === "Read" || status === "ToRead") return `books?view=all&reading=${status.toLowerCase()}`;
  return "";
}

function Result({ book }: { book: WantedBook }) {
  if (book.state === "downloading") return <StateBadge state="downloading" />;
  return <span className="text-muted">{book.searching ? "Searching now" : book.stopped ? "Not being searched for" : lastResult(book.lastSearch)}</span>;
}

export function WantedPage() {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const wide = useWide(768);
  const client = useQueryClient();
  const toast = useToast();
  const refresh = useRefreshBooks();
  const getBooks = useGetBooks();
  const [selected, setSelected] = useState(new Map<string, WantedBook>());
  const may = rights(session);
  const other = otherList(address?.whichStatus, address?.library);
  useEffect(() => {
    if (other) window.location.replace(other);
  }, [other]);

  const kind = address?.kind ?? (address?.library === "AudioBook" ? "audiobook" : address?.library === "eBook" ? "ebook" : "");
  const order = { sort: address?.sort || "added", direction: address?.direction || "desc" };
  const text = toQuery({ kind: kind === "both" ? "" : kind, q: address?.q ?? "", author: address?.author ?? "", ...order });
  const list = useInfiniteQuery({
    queryKey: ["wanted", text],
    queryFn: ({ pageParam }) => read<WantedList>(`dataWanted?${text}&offset=${pageParam}`),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const shown = pages.reduce((n, page) => n + page.books.length, 0);
      return last.books.length && shown < last.total ? shown : undefined;
    },
    enabled: !!address && !other,
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.pages.some((page) => page.books.some((book) => book.searching)) ? 5000 : false),
  });
  const searchAll = useMutation({
    mutationFn: () => change<AllStarted>("dataSearchWanted", {}),
    onSuccess: (all) => {
      toast({ text: allStarted(all), link: { href: "bookSearches", label: "See the searches" } });
      client.invalidateQueries({ queryKey: ["wanted"] });
    },
    onError: (error) => toast({ text: error.message, bad: true }),
  });
  const stop = useMutation({
    // each kind has its own request, because someone can want only one of them
    mutationFn: async (books: WantedBook[]) => {
      for (const name of KIND_NAMES) {
        const ids = books.filter((book) => book.kind === name).map((book) => book.id);
        if (ids.length) await change("dataSetBooks", { BookIDs: ids.join(","), kinds: name, state: "skipped" });
      }
    },
    onSuccess: (_, books) => {
      toast({ text: `Stopped looking for ${books.length === 1 ? books[0].title : plural(books.length, "book")}.` });
      setSelected(new Map());
    },
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: refresh,
  });
  const search = (books: WantedBook[]) => {
    for (const name of KIND_NAMES) {
      const some = books.filter((book) => book.kind === name);
      if (some.length) getBooks.mutate({ books: some.map((b) => ({ id: b.id, title: b.title, kinds: [name] })), kinds: [name], search: true });
    }
    setSelected(new Map());
  };

  const first = list.data?.pages[0];
  const books = [...new Map(list.data?.pages.flatMap((page) => page.books).map((book) => [key(book), book])).values()];
  const update = (values: Record<string, string>) => {
    setSelected(new Map());
    setAddress({ whichStatus: "", ...values });
  };
  const counts = first?.counts ?? {};
  const tabs = [...KIND_NAMES.filter((name) => name in counts)] as (KindName | "both")[];
  if (tabs.length > 1) tabs.push("both");
  const now = kind || "both";
  const select = (some: WantedBook[], on: boolean) => {
    const next = new Map(selected);
    for (const book of some) if (on) next.set(key(book), book); else next.delete(key(book));
    setSelected(next);
  };
  const every = books.length > 0 && books.every((book) => selected.has(key(book)));
  const sorting = { ...order, onSort: (sort: string, direction: string) => update({ sort, direction }) };
  const actions = (book: WantedBook) => (
    <div className="flex justify-end gap-1">
      {may.get && book.state !== "downloading" && (
        <>
          <button type="button" aria-label={`Search for ${book.title} now`} title="Search now" disabled={book.searching} onClick={() => search([book])}
            className="flex size-11 items-center justify-center rounded-lg border border-line bg-surface hover:bg-sunk disabled:opacity-50 sm:size-10">
            <Icon name="search" size={16} />
          </button>
          {wide && <LinkButton href={releasesLink(book.id, book.kind)}>Choose release</LinkButton>}
        </>
      )}
      {may.keep && (
        <button type="button" aria-label={`Stop looking for ${book.title}`} title="Stop looking" onClick={() => stop.mutate([book])}
          className="flex size-11 items-center justify-center rounded-lg text-muted hover:bg-sunk sm:size-10">
          <Icon name="close" size={16} />
        </button>
      )}
    </div>
  );
  const canForce = session && (session.admin || session.permissions.includes("force"));
  return (
    <Shell current="Wanted" title="Wanted"
      actions={canForce && (
        <Button kind="primary" icon="search" disabled={searchAll.isPending} onClick={() => searchAll.mutate()}>Search for all now</Button>
      )}
    >
      <p className="-mt-3 text-muted">
        {!first ? "" : !first.providers ? "No search provider is switched on, so Bookbag can not look for these books." : (
          <>Bookbag searches for these a few at a time, so that the indexers keep answering. {session && can(session, "history") && <TextLink href="bookSearches">See the searches</TextLink>}</>
        )}
      </p>
      {tabs.length > 1 && (
        <Tabs label="Which kind" tabs={tabs.map((name) => ({
          name: name === "both" ? "Both" : `${KINDS[name].label}s`,
          count: name === "both" ? KIND_NAMES.reduce((n, k) => n + (counts[k] ?? 0), 0) : counts[name],
          on: now === name,
          open: () => update({ kind: name, library: "" }),
        }))} />
      )}
      <div className="flex flex-wrap items-center gap-2">
        <FilterBox label="Filter wanted books" text={address?.q ?? ""} onChange={(q) => update({ q })} />
        {address?.author && <Chip onRemove={() => update({ author: "" })}>{`By ${books[0]?.author ?? "one author"}`}</Chip>}
        {!wide && (
          <select aria-label="Sort by" value={order.sort} onChange={(e) => update({ sort: e.target.value, direction: ["title", "author"].includes(e.target.value) ? "asc" : "desc" })}
            className="min-h-11 rounded-lg border border-line bg-surface px-2">
            <option value="added">Recently added</option>
            <option value="title">Title</option>
            <option value="author">Author</option>
            <option value="searched">Last search</option>
          </select>
        )}
      </div>
      {selected.size > 0 && (
        <SelectionBar count={selected.size} onClear={() => setSelected(new Map())}>
          {may.get && <Button icon="search" onClick={() => search([...selected.values()])}>Search now</Button>}
          {may.keep && <Button icon="close" onClick={() => stop.mutate([...selected.values()])}>Stop looking</Button>}
        </SelectionBar>
      )}
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {first?.total === 0 && (
        <p className="rounded-xl border border-line bg-surface px-4 py-12 text-center text-muted">
          {address?.q || address?.author ? "No wanted books match." : "Nothing is wanted. Get a book from the Books page, and it appears here until it arrives."}
        </p>
      )}
      {!!first?.total && (
        <div className={list.isPlaceholderData ? "opacity-60" : ""}>
          {wide ? (
            <div className="overflow-x-auto rounded-xl border border-line bg-surface">
              <table className="w-full border-collapse">
                <thead>
                  <tr className="border-b border-line">
                    <th scope="col" className="w-10 pl-3 text-left">
                      <input type="checkbox" className="block size-4.5" aria-label="Select every book that is shown" checked={every} onChange={() => select(books, !every)} />
                    </th>
                    <Head name="title" sorting={sorting}>Book</Head>
                    <Head sorting={sorting}>Format</Head>
                    <Head name="released" sorting={sorting}>Released</Head>
                    <Head name="searched" sorting={sorting}>Last search</Head>
                    <Head sorting={sorting}>Last result</Head>
                    <th scope="col"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {books.map((book) => (
                    <tr key={key(book)} className={`border-t border-line ${selected.has(key(book)) ? "bg-soft/30" : "hover:bg-sunk/50"}`}>
                      <td className="pl-3">
                        <input type="checkbox" className="block size-4.5" aria-label={`Select the ${KINDS[book.kind].label} of ${book.title}`} checked={selected.has(key(book))} onChange={(e) => select([book], e.target.checked)} />
                      </td>
                      <td className="min-w-56 px-3 py-2">
                        <a href={bookLink(book.id)} className="flex items-center gap-3">
                          <span className="w-8 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></span>
                          <span>
                            <span className="line-clamp-2 font-semibold">{book.title}</span>
                            <span className="block text-sm text-muted">{book.author}</span>
                          </span>
                        </a>
                      </td>
                      <td className="px-3">{KINDS[book.kind].label}</td>
                      <td className="px-3">{book.released}</td>
                      <td className="px-3 whitespace-nowrap">{book.lastSearch ? ago(book.lastSearch.time) : "Never"}</td>
                      <td className="px-3"><Result book={book} /></td>
                      <td className="px-3">{actions(book)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <ul className="-mx-4 border-y border-line bg-surface">
              {books.map((book) => (
                <li key={key(book)} className="flex items-center gap-3 border-t border-line px-4 py-2.5 first:border-0">
                  <a href={bookLink(book.id)} className="flex min-w-0 flex-1 items-center gap-3">
                    <span className="w-10 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></span>
                    <span className="min-w-0">
                      <span className="block truncate font-semibold">{book.title}</span>
                      <span className="block truncate text-sm text-muted">{KINDS[book.kind].label} by {book.author}</span>
                      <span className="block text-sm"><Result book={book} /></span>
                    </span>
                  </a>
                  {actions(book)}
                </li>
              ))}
            </ul>
          )}
          <More shown={books.length} total={first.total} busy={list.isFetching} more={() => list.fetchNextPage()} what="wanted books" />
        </div>
      )}
    </Shell>
  );
}
