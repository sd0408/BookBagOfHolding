"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { AUTHOR_STATES, GetMissing, Menu, Portrait, RemoveAuthors, useAuthorActions, useRefreshAuthors, type MenuEntry } from "@/components/author-actions";
import { owned } from "@/components/authors-page";
import { Cards, Table, useBookList, useBookRows } from "@/components/book-list";
import { FindBook } from "@/components/find-book";
import { Icon } from "@/components/icon";
import { Empty, FilterBox, LoadingRows, More, Tabs } from "@/components/list";
import { SeriesBooks } from "@/components/series-page";
import { Shell } from "@/components/shell";
import { Button, Loading, Problem } from "@/components/ui";
import { read, type AuthorDetail, type Series } from "@/lib/api";
import { day, editAuthorLink, KIND_NAMES, KINDS, plural, rights, seriesLink } from "@/lib/books";
import { toQuery, useAddress, useWide, type Query } from "@/lib/hooks";
import { useSession } from "@/lib/session";

const VIEWS = { all: "Everything", library: "In library", wanted: "Wanted", skipped: "Skipped", ignored: "Ignored" } as const;
type View = keyof typeof VIEWS;

/** What Bookbag does with new books, in words */
export function newBooks(author: Pick<AuthorDetail, "kinds" | "state">) {
  if (author.state === "ignored") return "Bookbag ignores this author.";
  if (author.state === "paused") return "Paused, so Bookbag does not look for new books.";
  const wanted = KIND_NAMES.filter((kind) => author.kinds[kind]?.new.wanted).map((kind) => (KINDS[kind].label === "eBook" ? "eBooks" : "audiobooks"));
  return wanted.length ? `Bookbag gets new ${wanted.join(" and ")}.` : "New books are listed, and Bookbag does not get them by itself.";
}

function Waiting({ loading }: { loading: NonNullable<AuthorDetail["loading"]> }) {
  return (
    <div role="status" className="flex flex-col gap-1 rounded-xl bg-info p-4 text-info-ink">
      <span className="font-semibold">{loading.running ? "Loading their books" : "Their books are in line to load"}</span>
      <span>
        {loading.reason || (loading.running ? "This can take a minute. The list appears by itself."
          : loading.ahead ? `${plural(loading.ahead, "lookup")} ${loading.ahead === 1 ? "goes" : "go"} first. You can leave this page.` : "This starts in a moment.")}
      </span>
    </div>
  );
}

function AllSeries({ id }: { id: string }) {
  const { data, error, refetch } = useQuery({
    queryKey: ["authorSeries", id],
    queryFn: () => read<{ series: Series[] }>(`dataAuthorSeries?AuthorID=${encodeURIComponent(id)}`),
  });
  if (error && !data) return <Problem error={error} retry={refetch} />;
  if (!data) return <LoadingRows />;
  if (!data.series.length) return <Empty text="Bookbag knows no series by this author." />;
  return <div className="flex flex-col gap-8">{data.series.map((series) => <SeriesBooks key={series.id} series={series} link={seriesLink(series.id)} />)}</div>;
}

type Props = { author: AuthorDetail; query: Query; setAddress: (values: Query) => void };

function Books({ author, query, setAddress }: Props) {
  const ticking = !!query.tick;
  const { data: session } = useSession();
  const wide = useWide(768);
  const may = rights(session);
  const rows = useBookRows(may);
  const [finding, setFinding] = useState(false);
  const view = query.view in VIEWS ? query.view : "all";
  const order = { sort: query.sort || "released", direction: query.direction || "desc" };
  const { list, books, total } = useBookList(toQuery({ author: author.id, view, q: query.q ?? "", ...order }), true);
  const kinds = KIND_NAMES.filter((kind) => author.kinds[kind]);
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <FilterBox label="Filter books" text={query.q ?? ""} onChange={(q) => { rows.clear(); setAddress({ q }); }} />
        <div className="flex gap-2 sm:ml-auto">
          {(may.get || may.read) && !wide && <Button icon="check" onClick={() => { rows.clear(); setAddress({ tick: ticking ? "" : "1" }); }}>{ticking ? "Done" : "Select"}</Button>}
          {may.get && <Button icon="plus" onClick={() => setFinding(true)}>A book is missing</Button>}
        </div>
      </div>
      {ticking && !rows.bar && <p className="text-muted">Tick the books, and then choose what to do.</p>}
      {rows.bar}
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {list.data && !total && <Empty text={query.q ? "No books match this filter." : author.loading ? "The list appears when their books have loaded." : "There are no books here."} />}
      {total > 0 && (
        <div className={`transition-opacity ${list.isPlaceholderData ? "opacity-60" : ""}`}>
          {wide ? (
            <Table {...rows.row} books={books} columns={["cover", "series", "released", ...kinds]}
              sorting={{ ...order, onSort: (sort, direction) => { rows.clear(); setAddress({ sort, direction }); } }} />
          ) : <Cards {...rows.row} books={books} ticking={ticking} />}
          <More shown={books.length} total={total} busy={list.isFetching} more={() => list.fetchNextPage()} what="books" />
        </div>
      )}
      {rows.dialog}
      {finding && <FindBook author={author.name} kinds={kinds} verb={may.verb} onClose={() => setFinding(false)} />}
    </>
  );
}

function Details({ author, query, setAddress }: Props) {
  const { data: session } = useSession();
  const may = rights(session);
  const actions = useAuthorActions();
  const [dialog, open] = useState<"get" | "remove" | null>(null);
  const kinds = KIND_NAMES.filter((kind) => author.kinds[kind]);
  const set = (state: "following" | "paused" | "ignored") => () => actions.setState.mutate({ authors: [author], state });
  const entries = [
    may.run && author.state !== "following" && { label: "Follow", icon: "check" as const, act: set("following") },
    may.run && author.state === "following" && { label: "Pause", icon: "pause" as const, act: set("paused") },
    ...(may.run ? kinds.map((kind) => ({
      label: `Scan the ${KINDS[kind].label === "eBook" ? "eBook" : "audiobook"} folder`, icon: "folder" as const, act: () => actions.scan.mutate({ author, kind }),
    })) : []),
    may.edit && { label: "Edit details", icon: "edit" as const, href: editAuthorLink(author.id) },
    may.run && author.state !== "ignored" && { label: "Ignore", icon: "block" as const, act: set("ignored") },
    may.run && { label: "Remove", icon: "trash" as const, act: () => open("remove"), bad: true },
  ].filter((entry) => !!entry) satisfies MenuEntry[];
  const life = [author.born && `Born ${day(author.born)}`, author.died && `Died ${day(author.died)}`].filter(Boolean).join(". ");
  const series = query.view === "series";
  const view = query.view in VIEWS ? query.view : "all";
  const show = (name: string) => () => setAddress({ view: name === "all" ? "" : name, q: "", tick: "" });
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-4">
        <Portrait name={author.name} src={author.image} className="size-20 text-2xl sm:size-24 sm:text-3xl" />
        <div className="min-w-0 flex-1 basis-40">
          <h2 className="font-display text-2xl leading-tight font-bold break-words sm:text-[32px]">{author.name}</h2>
          <p className="text-muted">{owned(author.kinds) ? `In the library: ${owned(author.kinds)}.` : "Nothing in the library yet."} {life && `${life}.`}</p>
          <p className="text-muted">
            {author.state !== "following" && <span className="mr-2 rounded-full bg-sunk px-2.5 py-1 text-[13px] font-semibold">{AUTHOR_STATES[author.state]}</span>}
            {newBooks(author)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {may.get && <Button kind="primary" icon="plus" onClick={() => open("get")}>{may.verb} books</Button>}
          {may.run && <Button icon="refresh" disabled={!!author.loading || actions.check.isPending} onClick={() => actions.check.mutate([author])}>Check for new books</Button>}
          {entries.length > 0 && (
            <Menu label="More" entries={entries}>
              <span className="flex min-h-11 items-center gap-2 rounded-lg border border-line bg-surface px-3.5 text-sm font-semibold hover:bg-sunk sm:min-h-10"><Icon name="more" />More</span>
            </Menu>
          )}
        </div>
      </div>
      {author.loading ? <Waiting loading={author.loading} /> : author.notice && (
        <div role="status" className="rounded-xl bg-warn p-4 text-warn-ink">
          <span className="block font-semibold">{author.notice.title}</span>
          {author.notice.text}
        </div>
      )}
      <Tabs label="Which books" tabs={[
        ...(Object.keys(VIEWS) as View[]).filter((name) => name !== "ignored" || author.counts.ignored).map((name) => ({
          name: VIEWS[name], count: author.counts[name], on: !series && view === name, open: show(name),
        })),
        { name: "Series", count: author.series, on: series, open: show("series") },
      ]} />
      {series ? <AllSeries id={author.id} /> : <Books key={view} author={author} query={query} setAddress={setAddress} />}
      {dialog === "get" && <GetMissing verb={may.verb} authors={[author]} counts={author.kinds} onClose={() => open(null)} />}
      {dialog === "remove" && <RemoveAuthors authors={[author]} mayDelete={may.edit} onClose={() => open(null)} onDone={() => window.location.assign("authors")} />}
    </>
  );
}

export function AuthorPage() {
  const [address, setAddress] = useAddress();
  const id = address?.AuthorID ?? "";
  const refresh = useRefreshAuthors();
  const { data: author, error, refetch } = useQuery({
    queryKey: ["author", id],
    queryFn: () => read<AuthorDetail>(`dataAuthor?AuthorID=${encodeURIComponent(id)}`),
    enabled: !!address,
    refetchInterval: ({ state }) => (state.data?.loading ? 3000 : false),
  });
  const busy = !!author?.loading;
  const wasBusy = useRef(false);
  useEffect(() => {
    if (wasBusy.current && !busy) refresh(); // their books are here now
    wasBusy.current = busy;
  });
  useEffect(() => {
    if (author) document.title = `${author.name} - Bookbag of Holding`;
  }, [author]);
  return (
    <Shell current="Authors" title={author?.name ?? "Author"} hideTitle page="authorPage" back={{ href: "authors", label: "Authors" }}>
      {error && !author && <Problem error={error} retry={refetch} />}
      {!author && !error && <><Loading className="h-28" /><LoadingRows /></>}
      {author && address && <Details author={author} query={address} setAddress={setAddress} />}
    </Shell>
  );
}
