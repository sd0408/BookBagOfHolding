"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { ActivityShell, BookCell, CancelDialog, KindCell, SELECT, useMayChange, useParts } from "@/components/activity";
import { useRefreshBooks } from "@/components/book-actions";
import { Dialog } from "@/components/dialog";
import { Empty, FilterBox, Grid, LoadingRows, More } from "@/components/list";
import { useToast } from "@/components/toast";
import { Button, LinkButton, Problem } from "@/components/ui";
import { change, type DownloadHistory, type DownloadResult, type PastDownload } from "@/lib/api";
import { appName, moment, plural, releasesLink, rights, size } from "@/lib/books";
import { toQuery, useAddress, useWide } from "@/lib/hooks";
import { useSession } from "@/lib/session";

const RESULTS: Record<DownloadResult, [string, string]> = {
  finished: ["Finished", "bg-soft text-soft-ink"],
  running: ["Downloading", "bg-info text-info-ink"],
  failed: ["Failed", "bg-bad text-bad-ink"],
};

function ResultBadge({ result }: { result: DownloadResult }) {
  const [text, look] = RESULTS[result];
  return <span className={`inline-block rounded-full px-2.5 py-1 text-[13px] leading-none font-semibold ${look}`}>{text}</span>;
}

/** Marks a download as failed and looks for another release, in one step */
function useTryAnother() {
  const toast = useToast();
  const refresh = useRefreshBooks();
  return useMutation({
    mutationFn: (row: PastDownload) => change<{ searching: boolean }>("dataRetryDownload", { id: String(row.id) }),
    onSuccess: ({ searching }, row) => toast({
      text: searching ? `Looking for another release of ${row.title}.` : `${row.title} is on the Wanted list again. No search provider can look for it right now.`,
      link: { href: releasesLink(row.bookId, row.kind), label: "Choose a release" },
    }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: refresh,
  });
}

function Details({ row, mayChange, onCancel, onClose }: { row: PastDownload; mayChange: boolean; onCancel: () => void; onClose: () => void }) {
  const toast = useToast();
  const refresh = useRefreshBooks();
  const may = rights(useSession().data);
  const again = useTryAnother();
  const remove = useMutation({
    mutationFn: () => change("dataDeleteHistory", { id: String(row.id) }),
    onSuccess: () => toast({ text: "Deleted the entry." }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { onClose(); refresh(); },
  });
  const finished = row.result === "finished";
  const facts = [
    ["Release", row.release],
    [finished ? "File" : "Reason", row.note || (row.result === "failed" ? "The download app gave no reason" : "")],
    ["Provider", row.provider],
    ["Downloaded with", appName(row.app)],
    ["Size", size(row.size)],
    ["Date", moment(row.date)],
  ].filter(([, value]) => value);
  return (
    <Dialog title={`${row.title} ${{ finished: "is finished", failed: "did not finish", running: "is downloading" }[row.result]}`} onClose={onClose}
      buttons={mayChange && (row.result === "running" ? <Button kind="danger" onClick={onCancel}>Cancel download</Button> : (
        <>
          <Button kind="danger" disabled={remove.isPending} onClick={() => remove.mutate()}>Delete entry</Button>
          {row.bookId && may.search && <LinkButton href={releasesLink(row.bookId, row.kind)}>Choose a release</LinkButton>}
          {row.again && (
            <Button kind="primary" disabled={again.isPending} onClick={() => again.mutate(row, { onSettled: onClose })}>
              {finished ? "This is the wrong book" : "Try another release"}
            </Button>
          )}
        </>
      ))}
    >
      <dl>
        {facts.map(([name, value]) => (
          <div key={name} className="flex gap-4 border-t border-line py-2.5 first:border-0">
            <dt className="w-32 flex-none text-muted">{name}</dt>
            <dd className="min-w-0 [overflow-wrap:anywhere]">{value}</dd>
          </div>
        ))}
      </dl>
      {mayChange && row.again && (
        <p className="text-sm text-muted">
          {finished
            ? "Is it the wrong book, or damaged? Bookbag then blocks this release for the book and looks for another one. The files that you have stay where they are."
            : "Another try blocks this release for the book, so that Bookbag picks a different one."}
        </p>
      )}
    </Dialog>
  );
}

const CLEAR: [DownloadResult, string, string][] = [
  ["finished", "Finished downloads", "Only the entries go. The books stay in your library."],
  ["failed", "Failed downloads", "Releases that are blocked stay blocked."],
  ["running", "Unfinished downloads", "These are cancelled, and the books go back to Wanted."],
];

function ClearHistory({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const refresh = useRefreshBooks();
  const [chosen, choose] = useState<DownloadResult[]>(["finished", "failed"]);
  const clear = useMutation({
    mutationFn: () => change<{ count: number }>("dataClearHistory", { results: chosen.join(",") }),
    onSuccess: ({ count }) => toast({ text: `Cleared ${plural(count, "entry", "entries")}.` }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { onClose(); refresh(); },
  });
  return (
    <Dialog title="Clear the history?" onClose={onClose} buttons={
      <>
        <Button onClick={onClose}>Cancel</Button>
        <Button kind="danger" disabled={!chosen.length || clear.isPending} onClick={() => clear.mutate()}>Clear history</Button>
      </>
    }>
      <div className="flex flex-col gap-2">
        {CLEAR.map(([name, title, text]) => (
          <label key={name} className="flex gap-3 rounded-xl border border-line p-3.5 hover:bg-sunk">
            <input type="checkbox" className="mt-0.5 size-4.5 flex-none" checked={chosen.includes(name)}
              onChange={() => choose(chosen.includes(name) ? chosen.filter((c) => c !== name) : [...chosen, name])} />
            <span>
              <span className="block font-semibold">{title}</span>
              <span className="block text-sm text-muted">{text}</span>
            </span>
          </label>
        ))}
      </div>
    </Dialog>
  );
}

export function HistoryPage() {
  const [address, setAddress] = useAddress();
  const wide = useWide(900);
  const mayChange = useMayChange();
  const again = useTryAnother();
  const [open, setOpen] = useState<PastDownload | "clear" | null>(null);
  const [cancelling, cancel] = useState<PastDownload | null>(null);
  const { q = "", result = "", provider = "" } = address ?? {};
  const order = { sort: address?.sort || "date", direction: address?.direction || "desc" };
  const { list, first, rows } = useParts<DownloadHistory, PastDownload>(
    "dataHistory", toQuery({ q, result, provider, ...order }), (part) => part.downloads,
    { enabled: !!address, every: (query) => (query.state.data?.pages.some((page) => page.downloads.some((row) => row.result === "running")) ? 30_000 : false) },
  );
  const filtered = !!(q || result || provider);
  return (
    <ActivityShell tab="History" page="history">
      <div className="flex flex-wrap items-center gap-2">
        <FilterBox label="Filter history" text={q} onChange={(text) => setAddress({ q: text })} />
        <select aria-label="Result" value={result} onChange={(e) => setAddress({ result: e.target.value })} className={SELECT}>
          <option value="">Result: any</option>
          {Object.entries(RESULTS).map(([name, [text]]) => <option key={name} value={name}>{text}</option>)}
        </select>
        {(first?.providers.length ?? 0) > 1 && (
          <select aria-label="Provider" value={provider} onChange={(e) => setAddress({ provider: e.target.value })} className={SELECT}>
            <option value="">Provider: any</option>
            {first?.providers.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
          </select>
        )}
        {mayChange && (first?.total || filtered) ? <Button kind="danger" className="sm:ml-auto" onClick={() => setOpen("clear")}>Clear history</Button> : null}
      </div>
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {first?.total === 0 && <Empty text={filtered ? "No download matches." : "Bookbag has not downloaded anything yet."} />}
      {!!first?.total && (
        <div className={list.isPlaceholderData ? "opacity-60" : ""}>
          <Grid rows={rows} wide={wide} sorting={{ ...order, onSort: (sort, direction) => setAddress({ sort, direction }) }}
            columns={[
              { title: "Book", sort: "title", cell: (row) => <BookCell row={row} /> },
              { title: "Format", cell: (row) => <KindCell kind={row.kind} /> },
              { title: "Found at", sort: "provider", cell: (row) => row.provider },
              { title: "When", sort: "date", cell: (row) => <span className="whitespace-nowrap">{moment(row.date)}</span> },
              { title: "Result", cell: (row) => <ResultBadge result={row.result} /> },
            ]}
            actions={(row) => (
              <>
                {mayChange && row.result === "failed" && row.again && (
                  <Button aria-label={`Try another release of ${row.title}`} disabled={again.isPending} onClick={() => again.mutate(row)}>Try another</Button>
                )}
                <Button aria-label={`Details of ${row.title}`} onClick={() => setOpen(row)}>Details</Button>
              </>
            )}
          />
          <More shown={rows.length} total={first.total} busy={list.isFetchingNextPage} more={() => list.fetchNextPage()} what="downloads" />
        </div>
      )}
      {open === "clear" && <ClearHistory onClose={() => setOpen(null)} />}
      {open && open !== "clear" && (
        <Details row={open} mayChange={mayChange} onCancel={() => { cancel(open); setOpen(null); }} onClose={() => setOpen(null)} />
      )}
      {cancelling && <CancelDialog download={cancelling} onClose={() => cancel(null)} />}
    </ActivityShell>
  );
}
