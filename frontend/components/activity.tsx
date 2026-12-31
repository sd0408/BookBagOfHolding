"use client";

import { keepPreviousData, useInfiniteQuery, useMutation, type Query } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useRefreshBooks } from "@/components/book-actions";
import { Cover } from "@/components/cover";
import { Dialog } from "@/components/dialog";
import { Icon } from "@/components/icon";
import { PageTabs } from "@/components/list";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, Choice } from "@/components/ui";
import { change, read, type KindName } from "@/lib/api";
import { appName, bookLink, KINDS, plural, rights } from "@/lib/books";
import { activityTabs, can } from "@/lib/menu";
import { useSession } from "@/lib/session";

/** The pages of Activity have a title and tabs in common. Someone who only sees this one gets its own name as the title */
export function ActivityShell({ tab, alone, page, actions, children }: {
  tab: string;
  /** This page is not a part of Activity for this person */
  alone?: boolean;
  page?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  const { data: session } = useSession();
  const tabs = session && !alone ? activityTabs(session) : [];
  const together = !alone && (!session || tabs.length > 0);
  const title = together ? "Activity" : tab;
  return (
    <Shell current={title} title={title} page={page} actions={actions}>
      {tabs.length > 0 && <PageTabs label="Activity" tabs={tabs} current={tab} />}
      {children}
    </Shell>
  );
}

/** A list that comes in parts */
export function useParts<T extends { total: number }, R extends { id: number | string }>(
  name: string, query: string, rowsOf: (part: T) => R[],
  { enabled = true, every = false }: { enabled?: boolean; every?: number | false | ((query: Query<{ pages: T[] }>) => number | false) } = {},
) {
  const list = useInfiniteQuery({
    queryKey: ["activity", name, query],
    queryFn: ({ pageParam }) => read<T>(`${name}?${query}&offset=${pageParam}`),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const shown = pages.reduce((n, page) => n + rowsOf(page).length, 0);
      return rowsOf(last).length && shown < last.total ? shown : undefined;
    },
    enabled,
    placeholderData: keepPreviousData,
    refetchInterval: every as number | false,
  });
  // a row can move to the next part while someone reads
  const rows = [...new Map((list.data?.pages ?? []).flatMap(rowsOf).map((row) => [row.id, row])).values()];
  return { list, first: list.data?.pages[0], rows };
}

type About = { bookId: string; title: string; author: string; cover: string; kind: KindName };

export function BookCell({ row }: { row: About }) {
  const text = (
    <span className="min-w-0">
      <span className="line-clamp-2 font-semibold [overflow-wrap:anywhere]">{row.title}</span>
      {row.author && <span className="block text-sm text-muted">{row.author}</span>}
    </span>
  );
  const inside = <><span className="w-9 flex-none"><Cover small title={row.title} author={row.author} src={row.cover} /></span>{text}</>;
  const look = "flex min-w-48 items-center gap-3";
  return row.bookId ? <a href={bookLink(row.bookId)} className={look}>{inside}</a> : <span className={look}>{inside}</span>;
}

export const KindCell = ({ kind }: { kind: KindName }) => (
  <span className="flex items-center gap-1.5 whitespace-nowrap text-muted"><Icon name={KINDS[kind].icon} size={14} />{KINDS[kind].label}</span>
);

export const SELECT = "min-h-11 max-w-full rounded-lg border border-line bg-surface px-2.5 font-semibold sm:min-h-10";

export type Cancelled = { count: number; searching: boolean; silent: string[] };

/** What happens to the book after its download is cancelled */
export function CancelDialog({ download, count = 1, onClose }: {
  /** Without it, every download is cancelled */
  download?: { id: number; title: string; bookId: string };
  count?: number;
  onClose: () => void;
}) {
  const { data: session } = useSession();
  const toast = useToast();
  const refresh = useRefreshBooks();
  const [then, setThen] = useState("other");
  const known = !download || !!download.bookId;
  const what = download ? "the book" : "the books";
  const cancel = useMutation({
    mutationFn: () => change<Cancelled>("dataCancelDownload", { id: download ? String(download.id) : "all", then: known ? then : "wanted" }),
    onSuccess: (done) => {
      if (done.silent.length)
        return toast({ bad: true, text: `Bookbag forgot the download, but ${done.silent.map(appName).join(" and ")} did not confirm it. Check there that it stopped.` });
      const name = download?.title ?? plural(done.count, "download");
      toast({ text: done.searching ? `Cancelled ${name}. Bookbag looks for another release now.` : `Cancelled ${name}.` });
    },
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { onClose(); refresh(); },
  });
  return (
    <Dialog title={download ? `Cancel ${download.title}?` : `Cancel ${plural(count, "download")}?`} onClose={onClose} buttons={
      <>
        <Button onClick={onClose}>Keep downloading</Button>
        <Button kind="primary" disabled={cancel.isPending} onClick={() => cancel.mutate()}>{download ? "Cancel download" : "Cancel all"}</Button>
      </>
    }>
      {known ? (
        <div className="flex flex-col gap-2">
          <Choice name="then" title="Look for another release" checked={then === "other"} onChange={() => setThen("other")}
            text={download ? "Bookbag blocks this release for the book, so that it picks a different one." : "Bookbag blocks these releases for their books, so that it picks different ones."} />
          <Choice name="then" title={`Keep ${what} on the Wanted list`} text="The next scheduled search looks again, and can pick the same release."
            checked={then === "wanted"} onChange={() => setThen("wanted")} />
          {rights(session).keep && (
            <Choice name="then" title={`Stop looking for ${what}`} text="Bookbag marks it as skipped. You can get it again at any time."
              checked={then === "skipped"} onChange={() => setThen("skipped")} />
          )}
        </div>
      ) : <p className="text-muted">Bookbag removes it from the download app. The book is not in Bookbag any more.</p>}
    </Dialog>
  );
}

/** Whether someone may cancel downloads, and change the history and the blocked releases */
export function useMayChange() {
  const { data: session } = useSession();
  return !!session && can(session, "status") && can(session, "history");
}
