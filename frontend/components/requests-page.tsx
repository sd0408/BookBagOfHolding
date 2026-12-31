"use client";

import { keepPreviousData, useInfiniteQuery, useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { ActivityShell } from "@/components/activity";
import { useGetBooks, useRefreshBooks } from "@/components/book-actions";
import { Cover } from "@/components/cover";
import { Dialog } from "@/components/dialog";
import { Icon } from "@/components/icon";
import { Empty, LoadingRows, More, Tabs } from "@/components/list";
import { useToast } from "@/components/toast";
import { Button, LinkButton, Problem } from "@/components/ui";
import { change, read, type BookRequest, type RequestList, type RequestState } from "@/lib/api";
import { ago, bookLink, KINDS, lastResult, releasesLink, rights } from "@/lib/books";
import { useAddress } from "@/lib/hooks";
import { useSession } from "@/lib/session";

const VIEWS = { all: "All", open: "On the way", ready: "Ready" } as const;
const WAITING: RequestState[] = ["lookup", "unknown", "wanted", "searching"];
const LOOKS: Record<RequestState, [string, string]> = {
  lookup: ["Being looked up", "bg-info text-info-ink"],
  unknown: ["Not found at the book sources", "bg-bad text-bad-ink"],
  wanted: ["Still looking", "bg-warn text-warn-ink"],
  searching: ["Searching now", "bg-info text-info-ink"],
  downloading: ["Downloading", "bg-info text-info-ink"],
  ready: ["Ready", "bg-soft text-soft-ink"],
  stopped: ["Stopped", "bg-sunk text-muted"],
};

export function RequestBadge({ state }: { state: RequestState }) {
  const [text, look] = LOOKS[state];
  return <span className={`inline-block rounded-full px-2.5 py-1 text-[13px] leading-none font-semibold ${look}`}>{text}</span>;
}

/** What happened last, in a few words */
export function requestNote(request: BookRequest, providers: boolean) {
  if (request.state === "stopped") return "Bookbag does not look for it any more.";
  if (request.state !== "wanted") return "";
  if (request.lastSearch) return `${lastResult(request.lastSearch)}, ${ago(request.lastSearch.time)}`;
  return providers ? "Waits for the next search" : "No search provider is switched on";
}

export const useRequests = (view: string, enabled = true) =>
  useInfiniteQuery({
    queryKey: ["requests", view],
    queryFn: ({ pageParam }) => read<RequestList>(`dataRequests?view=${view}&offset=${pageParam}`),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const shown = pages.reduce((n, page) => n + page.requests.length, 0);
      return last.requests.length && shown < last.total ? shown : undefined;
    },
    enabled,
    placeholderData: keepPreviousData,
    refetchInterval: ({ state }) =>
      state.data?.pages.some((page) => page.requests.some((r) => r.state === "searching" || r.state === "lookup")) ? 5000 : 60_000,
  });

export function RequestsPage() {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const toast = useToast();
  const refresh = useRefreshBooks();
  const get = useGetBooks();
  const [asking, ask] = useState<BookRequest | null>(null);
  const view = address?.view && address.view in VIEWS ? address.view : "all";
  const list = useRequests(view, !!address);
  const stop = useMutation({
    mutationFn: (request: BookRequest) => change("dataStopRequest", { RequestID: String(request.id) }),
    onSuccess: (_, request) => toast({ text: friend ? `You don't ask for ${request.title} any more.` : `Stopped looking for ${request.title}.` }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { ask(null); refresh(); },
  });
  const may = rights(session);
  const { friend } = may;
  const first = list.data?.pages[0];
  const requests = [...new Map(list.data?.pages.flatMap((page) => page.requests).map((r) => [r.id, r])).values()];
  const again = (r: BookRequest) => get.mutate({ books: [{ id: r.bookId, title: r.title, kinds: [r.kind] }], kinds: [r.kind], search: true });
  const buttons = (r: BookRequest) => (
    <>
      {r.state === "ready" && <LinkButton href={bookLink(r.bookId)} label={`Open ${r.title}`}>{may.download && friend ? "Download" : "Open"}</LinkButton>}
      {!friend && r.state === "wanted" && <LinkButton href={releasesLink(r.bookId, r.kind)} label={`Choose a release for ${r.title}`}>Choose release</LinkButton>}
      {friend && r.state === "stopped" && r.bookId && <Button disabled={get.isPending} onClick={() => again(r)}>Request again</Button>}
      {friend && WAITING.includes(r.state) && <Button kind="quiet" disabled={stop.isPending} aria-label={`Cancel the request for ${r.title}`} onClick={() => stop.mutate(r)}>Cancel request</Button>}
      {!friend && (WAITING.includes(r.state) || r.state === "downloading") && (
        <Button kind="danger" disabled={stop.isPending} aria-label={`Stop ${r.title}`} onClick={() => (r.state === "downloading" ? ask(r) : stop.mutate(r))}>Stop</Button>
      )}
    </>
  );
  return (
    <ActivityShell tab={friend ? "My requests" : "Requests"} alone={friend}
      actions={friend && may.search && <LinkButton href="searchForAuthor" kind="primary" icon="plus">Request a book</LinkButton>}
    >
      <p className={friend ? "-mt-3 text-muted" : "text-muted"}>
        {friend ? "Bookbag looks for these books. Come back here to see when one is ready." : "Bookbag looks for a requested book at once. Nothing here needs your answer."}
      </p>
      <Tabs label="Which requests" tabs={Object.entries(VIEWS).map(([name, title]) => ({ name: title, on: view === name, open: () => setAddress({ view: name === "all" ? "" : name }) }))} />
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {first?.total === 0 && (
        <Empty text={view !== "all" ? "No request matches." : friend ? "You have not asked for a book yet." : "No friend has asked for a book yet."} />
      )}
      {!!first?.total && (
        <div className={list.isPlaceholderData ? "opacity-60" : ""}>
          <ul className="-mx-4 border-y border-line bg-surface sm:mx-0 sm:rounded-xl sm:border">
            {requests.map((r) => {
              const about = [r.author, !friend && `asked by ${r.by}`, ago(r.time)].filter(Boolean).join(", ");
              const title = <span className="line-clamp-2 font-semibold">{r.title || "A book without a title"}</span>;
              return (
                <li key={r.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line px-4 py-3 first:border-0">
                  <span className="w-10 flex-none"><Cover small title={r.title} author={r.author} src={r.cover} /></span>
                  <div className="min-w-0 flex-[1_1_12rem]">
                    {r.bookId ? <a href={bookLink(r.bookId)} className="hover:underline">{title}</a> : title}
                    <span className="flex items-center gap-1.5 text-sm text-muted"><Icon name={KINDS[r.kind].icon} size={14} />{KINDS[r.kind].label}</span>
                    <span className="block text-sm text-muted">{about}</span>
                  </div>
                  <div className="flex-[0_1_15rem] max-sm:flex-[1_1_100%]">
                    <RequestBadge state={r.state} />
                    <span className="mt-1 block text-[13px] text-muted empty:hidden">{requestNote(r, first.providers)}</span>
                  </div>
                  <div className="flex gap-2 empty:hidden sm:w-64 sm:justify-end">{buttons(r)}</div>
                </li>
              );
            })}
          </ul>
          <More shown={requests.length} total={first.total} busy={list.isFetching} more={() => list.fetchNextPage()} what="requests" />
        </div>
      )}
      {asking && (
        <Dialog title={`Stop ${asking.title}?`} onClose={() => ask(null)} buttons={
          <>
            <Button onClick={() => ask(null)}>Keep it</Button>
            <Button kind="danger" disabled={stop.isPending} onClick={() => stop.mutate(asking)}>Cancel the download</Button>
          </>
        }>
          <p className="text-muted">Bookbag removes the download from the download app, and stops looking for this book.</p>
        </Dialog>
      )}
    </ActivityShell>
  );
}
