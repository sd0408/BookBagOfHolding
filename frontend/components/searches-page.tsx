"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { ActivityShell, BookCell, KindCell, useParts } from "@/components/activity";
import { useGetBooks } from "@/components/book-actions";
import { Dialog } from "@/components/dialog";
import { Icon } from "@/components/icon";
import { Empty, FilterBox, Grid, LoadingRows, More, Tabs } from "@/components/list";
import { useToast } from "@/components/toast";
import { Button, Card, Field, FIELD, Heading, Loading, Problem } from "@/components/ui";
import { change, read, type BookSearch, type Indexer, type SearchList, type SearchStatus } from "@/lib/api";
import { ago, ahead, lastResult, number, plural, releasesLink, rights } from "@/lib/books";
import { toQuery, useAddress, useWide } from "@/lib/hooks";
import { can } from "@/lib/menu";
import { useSession } from "@/lib/session";

const SHOW = { next: "In line", later: "Waiting", stopped: "Not being searched for", done: "Searched" };
type Show = keyof typeof SHOW;
const EMPTY: Record<Show, string> = {
  next: "No book is in line. Every wanted book has a date for its next search.",
  later: "No book waits for its next search.",
  stopped: "Bookbag has not given up on any book.",
  done: "Bookbag has not searched for a book yet.",
};

/** Why no search runs. Empty while they do */
export function reason({ why, until }: Pick<SearchStatus, "why" | "until">, now = Date.now() / 1000) {
  switch (why) {
    case "none": return "No search provider is switched on, so Bookbag can not look for books.";
    case "feeds": return "Only RSS feeds are switched on. Bookbag compares them with every wanted book, and has nothing to search one by one.";
    case "paused": return "The searches are paused. You can still search for a book by hand.";
    case "off": return "The scheduled search is off, so Bookbag only searches for what you ask for.";
    case "limits": return `The indexers have no room left for searches by Bookbag itself. It continues ${ahead(until - now)}. You can still search for a book by hand.`;
    default: return "";
  }
}

/** How long the books in line take */
export function duration(books: number, aDay: number) {
  if (!books || !aDay) return "";
  const days = Math.ceil(books / aDay);
  return days <= 1 ? "less than a day" : `about ${plural(days, "day")}`;
}

function Bar({ value, most, mark, label }: { value: number; most: number; mark?: number; label: string }) {
  const part = (n: number) => `${Math.min(100, most ? (100 * n) / most : 0)}%`;
  return (
    <span role="progressbar" aria-label={label} aria-valuenow={value} aria-valuemin={0} aria-valuemax={most} className="relative block h-2 rounded-full bg-sunk">
      <span className="block h-full rounded-full bg-primary transition-[width] motion-reduce:transition-none" style={{ width: part(value) }} />
      {mark !== undefined && mark < most && <span aria-hidden="true" className="absolute -inset-y-1 w-0.5 bg-ink" style={{ left: part(mark) }} />}
    </span>
  );
}

function Now({ status, actions }: { status: SearchStatus; actions: ReactNode }) {
  const why = reason(status);
  const { run, counts, now, aDay } = status;
  const long = duration(counts.next, aDay);
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Heading>{now.length ? "Searching now" : why ? "Not searching" : counts.next ? "Between two searches" : "Nothing to search for right now"}</Heading>
        <div className="flex flex-wrap gap-2 empty:hidden">{actions}</div>
      </div>
      {now.length > 0 && (
        <ul className="mt-3 flex flex-col gap-3">
          {now.map((row) => <li key={row.id} className="flex flex-wrap items-center gap-x-5 gap-y-1"><BookCell row={row} /><KindCell kind={row.kind} /></li>)}
        </ul>
      )}
      {why && <p role="status" className="mt-3 flex items-center gap-3 rounded-lg bg-warn p-3 text-warn-ink"><Icon name="warn" />{why}</p>}
      {run && (
        <div className="mt-4 flex flex-col gap-2">
          <span className="flex flex-wrap justify-between gap-x-4">
            <span className="font-semibold">Search for all, started {ago(run.started)}</span>
            <span>{number(run.done)} of {plural(run.total, "book")}</span>
          </span>
          <Bar label="Search for all" value={run.done} most={run.total} />
        </div>
      )}
      <p className="mt-4 text-muted">
        Bookbag searched for {plural(status.today, "book")} in the last 24 hours, and found {number(status.foundToday)}.
        {long && ` The limits allow about ${plural(aDay, "book")} a day, so the ${plural(counts.next, "book")} in line take ${long}.`}
      </p>
    </Card>
  );
}

function Limits({ status, change: open }: { status: SearchStatus; change?: () => void }) {
  if (!status.indexers.length) return null;
  const now = Date.now() / 1000;
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Heading>What the indexers allow</Heading>
        {open && <Button icon="gear" onClick={open}>Change pace and limits</Button>}
      </div>
      <p className="mt-1 text-sm text-muted">
        In the last 24 hours. Bookbag stops at the line, which is {status.pace.share}% of the limit. The rest is for books that you search for by hand.
      </p>
      <ul className="mt-4 grid gap-x-8 gap-y-5 md:grid-cols-2">
        {status.indexers.map((indexer) => (
          <li key={indexer.id} className="flex min-w-0 flex-col gap-2">
            <span className="flex flex-wrap justify-between gap-x-4">
              <span className="min-w-0 font-semibold [overflow-wrap:anywhere]">{indexer.name}</span>
              <span>{number(indexer.used)} of {number(indexer.limit)} requests</span>
            </span>
            <Bar label={`Requests to ${indexer.name}`} value={indexer.used} most={indexer.limit} mark={indexer.may} />
            <span className="text-sm text-muted">
              {[
                !indexer.known && `This indexer does not say what its limit is, so Bookbag assumes ${number(indexer.limit)}.${open ? " Enter the real limit to go faster." : ""}`,
                indexer.maxDownloads > 0 && `${number(indexer.downloads)} of ${plural(indexer.maxDownloads, "download")}.`,
                indexer.waits > now && `It waits, and continues ${ahead(indexer.waits - now)}${indexer.why ? `: ${indexer.why}` : "."}`,
              ].filter(Boolean).join(" ")}
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function PaceDialog({ status, onClose }: { status: SearchStatus; onClose: () => void }) {
  const toast = useToast();
  const client = useQueryClient();
  const [values, setValues] = useState<Record<string, string>>(() => ({
    ...Object.fromEntries(Object.entries(status.pace).map(([name, value]) => [name, String(value)])),
    ...Object.fromEntries(status.indexers.flatMap((i: Indexer) => [[`limit_${i.id}`, String(i.setLimit || "")], [`downloads_${i.id}`, String(i.setDownloads || "")]])),
  }));
  const save = useMutation({
    mutationFn: () => change("dataSearchPace", values),
    onSuccess: () => {
      toast({ text: "Saved the pace of the searches." });
      client.invalidateQueries({ queryKey: ["activity"] });
      onClose();
    },
  });
  const field = (name: string, label: string, hint?: string, placeholder?: string) => (
    <Field label={label} hint={hint}>
      <input type="number" inputMode="numeric" min={0} className={FIELD} placeholder={placeholder} value={values[name]}
        onChange={(e) => setValues({ ...values, [name]: e.target.value })} />
    </Field>
  );
  return (
    <Dialog title="Pace and limits" onClose={onClose} buttons={
      <>
        <Button onClick={onClose}>Cancel</Button>
        <Button kind="primary" disabled={save.isPending} onClick={() => save.mutate()}>Save</Button>
      </>
    }>
      {save.error && <p role="alert" className="rounded-lg bg-bad p-3 text-bad-ink">{save.error.message}</p>}
      {field("share", "Use at most this percentage of each limit", "This is for searches by Bookbag itself, and for many books at once.")}
      <div className="grid grid-cols-2 gap-3">
        {field("min", "Shortest wait in days")}
        {field("max", "Longest wait in days")}
      </div>
      <p className="-mt-2 text-[13px] text-muted">After a search, each book waits a random number of days between these two.</p>
      {field("tries", "Stop after this many searches without a result", "The book stays wanted, and you can always search for it by hand. Enter 0 to never stop.")}
      {status.indexers.map((indexer) => (
        <fieldset key={indexer.id} className="grid grid-cols-2 gap-3 rounded-xl border border-line p-3.5">
          <legend className="px-1 font-semibold">{indexer.name}</legend>
          {field(`limit_${indexer.id}`, "Requests a day", undefined, indexer.known ? `${indexer.limit}, says the indexer` : "Unknown")}
          {field(`downloads_${indexer.id}`, "Downloads a day", undefined, indexer.maxDownloads ? `${indexer.maxDownloads}, says the indexer` : "Unknown")}
        </fieldset>
      ))}
      {field("assumed", "Requests a day for an indexer with an unknown limit")}
    </Dialog>
  );
}

export function when(row: Pick<BookSearch, "searching" | "asked" | "due">, show: string, now = Date.now() / 1000) {
  if (row.searching) return "Searching now";
  if (show === "later") return `Next search ${ahead(row.due - now)}`;
  if (show === "next") return row.asked ? "Someone asked for it" : "When its turn comes";
  return "";
}

export function SearchesPage() {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const wide = useWide(900);
  const client = useQueryClient();
  const toast = useToast();
  const getBooks = useGetBooks();
  const [changing, setChanging] = useState(false);
  const show = (address?.show && address.show in SHOW ? address.show : "next") as Show;
  const q = address?.q ?? "";
  const { data: status, error, refetch } = useQuery({
    queryKey: ["activity", "dataSearchStatus"], queryFn: () => read<SearchStatus>("dataSearchStatus"), refetchInterval: 5000,
  });
  const { list, first, rows } = useParts<SearchList, BookSearch>("dataSearches", toQuery({ show, q }), (part) => part.searches, { enabled: !!address, every: 15_000 });
  const refresh = () => client.invalidateQueries({ queryKey: ["activity"] });
  const pause = useMutation({
    mutationFn: (on: boolean) => change("dataPauseSearches", { on: on ? "1" : "" }),
    onSuccess: (_, on) => toast({ text: on ? "Paused the searches." : "The searches continue." }),
    onError: (e) => toast({ text: e.message, bad: true }),
    onSettled: refresh,
  });
  const paused = status?.why === "paused";
  const may = rights(session);
  return (
    <ActivityShell tab="Searches">
      {error && !status && <Problem error={error} retry={refetch} />}
      {!status && !error && <Loading className="h-48" />}
      {status && (
        <>
          <Now status={status} actions={may.run && status.why !== "none" && status.why !== "feeds" && (
            <Button icon={paused ? "refresh" : "pause"} disabled={pause.isPending} onClick={() => pause.mutate(!paused)}>{paused ? "Continue" : "Pause"}</Button>
          )} />
          <Limits status={status} change={session && can(session, "config") ? () => setChanging(true) : undefined} />
        </>
      )}
      <Tabs label="Which searches" tabs={(Object.keys(SHOW) as Show[]).map((name) => ({
        name: SHOW[name], count: status?.counts[name], on: show === name, open: () => setAddress({ show: name === "next" ? "" : name }),
      }))} />
      {show === "stopped" && status && (
        <p className="text-muted">
          The indexers did not have these books in {plural(status.pace.tries, "search", "searches")}, so Bookbag does not search for them by itself any more, and a search for all leaves them out.
          They are still wanted, and you can search for one by hand at any time.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <FilterBox label="Filter searches" text={q} onChange={(text) => setAddress({ q: text })} />
      </div>
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {first?.total === 0 && <Empty text={q ? "No book matches." : EMPTY[show]} />}
      {!!first?.total && (
        <div className={list.isPlaceholderData ? "opacity-60" : ""}>
          <Grid rows={rows} wide={wide}
            columns={[
              { title: "Book", cell: (row) => <BookCell row={row} /> },
              { title: "Format", cell: (row) => <KindCell kind={row.kind} /> },
              ...(show === "next" || show === "later" ? [{ title: "Next", cell: (row: BookSearch) => when(row, show) }] : []),
              { title: "Last search", cell: (row) => (
                <span className="text-muted">{lastResult(row.lastSearch)}{row.lastSearch && `, ${ago(row.lastSearch.time)}`}</span>
              ) },
            ]}
            actions={may.get && show !== "done" ? (row) => (
              <>
                <Button icon="search" aria-label={`Search for ${row.title} now`} disabled={row.searching}
                  onClick={() => getBooks.mutate({ books: [{ id: row.bookId, title: row.title, kinds: [row.kind] }], kinds: [row.kind], search: true })}>Search now</Button>
                <a href={releasesLink(row.bookId, row.kind)} className="inline-flex min-h-11 items-center px-2 font-semibold text-soft-ink hover:underline sm:min-h-10">Choose release</a>
              </>
            ) : undefined}
          />
          <More shown={rows.length} total={first.total} busy={list.isFetchingNextPage} more={() => list.fetchNextPage()} what="searches" />
        </div>
      )}
      {changing && status && <PaceDialog status={status} onClose={() => setChanging(false)} />}
    </ActivityShell>
  );
}
