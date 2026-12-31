"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useParts } from "@/components/activity";
import { useRefreshBooks } from "@/components/book-actions";
import { Dialog } from "@/components/dialog";
import { OurBook } from "@/components/library-update-page";
import { Empty, FilterBox, Grid, LoadingRows, More, Tabs } from "@/components/list";
import { Bar } from "@/components/maintenance-page";
import { useMenuName } from "@/components/settings-shell";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, Card, Heading, Problem, TextLink } from "@/components/ui";
import { change, type Cleanup, type CleanupGroup, type ReportRow } from "@/lib/api";
import { ago, number, plural } from "@/lib/books";
import { toQuery, useAddress, useWide } from "@/lib/hooks";

const GROUPS: Record<CleanupGroup, { title: string; text: string; tab: string }> = {
  missing: { title: "Not in your folders", text: "This includes books that are Wanted.", tab: "Not in your folders" },
  author: { title: "The author was not found", text: "The source knows no book by this author, so it may be the wrong author.", tab: "Author not found" },
  chosen: { title: "Edited, owned or on a reading list", text: "Someone chose these, but Bookbag finds no file.", tab: "Chosen by someone" },
  similar: { title: "Looks like a file in your folders", text: "Bookbag does not know the book of that file. Match the file first.", tab: "Looks like a file" },
  file: { title: "In your library", text: "You have the file, or it is downloading. Bookbag never deletes these.", tab: "In your library" },
};
const NAMES = Object.keys(GROUPS) as CleanupGroup[];

/** How many books the ticked groups would delete */
export const chosenCount = (cleanup: Pick<Cleanup, "groups" | "kept">, groups: CleanupGroup[]) =>
  groups.reduce((n, name) => n + cleanup.groups[name] - cleanup.kept[name], 0);

const RUNNING = { check: "Looking through your folders", delete: "Deleting books", undo: "Putting the books back" };

export function LibraryCleanupPage() {
  const menu = useMenuName("Maintenance");
  const [address, setAddress] = useAddress();
  const wide = useWide(800);
  const client = useQueryClient();
  const refreshBooks = useRefreshBooks();
  const toast = useToast();
  const [ticked, tick] = useState<CleanupGroup[]>(["missing"]);
  const [asking, ask] = useState<"delete" | "undo" | null>(null);
  const show = address?.show && address.show in GROUPS ? (address.show as CleanupGroup) : "missing";
  const q = address?.q ?? "";
  const { list, first, rows } = useParts<Cleanup, ReportRow>("dataCleanup", toQuery({ show, q }), (part) => part.rows, {
    enabled: !!address, every: (query) => (query.state.data?.pages[0]?.step ? 1500 : false) });
  const act = useMutation({
    mutationFn: ({ action, groups = [], BookID = "" }: { action: string; groups?: CleanupGroup[]; BookID?: string }) =>
      change("dataChangeCleanup", { action, groups: groups.join(","), BookID }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { ask(null); client.invalidateQueries({ queryKey: ["maintenance"] }); refreshBooks(); },
  });
  const count = first ? chosenCount(first, ticked) : 0;
  const groupTotal = first ? first.groups[show] : 0;
  const ready = !!first && !first.step && !first.problem;
  return (
    <Shell current={menu} title="Library cleanup" back={{ href: "maintenance", label: "Maintenance" }} page="libraryCleanup">
      <p className="text-muted">{first?.source || "The new book source"} does not know these books. Tick the groups that you want to delete. Bookbag never deletes a file here.</p>
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {first && (
        <>
          {first.problem && <p role="status" className="rounded-xl bg-warn p-4 text-warn-ink">{first.problem} <TextLink href="libraryUpdate">Open the library update</TextLink></p>}
          {first.error && !first.step && <p role="alert" className="rounded-xl bg-bad p-4 text-bad-ink">{first.error}</p>}
          {first.message && !first.step && <p role="status" className="rounded-xl bg-soft p-4 text-soft-ink">{first.message}</p>}
          {first.step && <Card><Heading>{RUNNING[first.step]}</Heading><div className="mt-3"><Bar label={RUNNING[first.step]} done={first.done} total={first.steps} what="books" /></div></Card>}
          {!first.checked && !first.step && (
            <Card className="flex max-w-4xl flex-col items-start gap-3">
              <Heading>First, Bookbag looks through your folders</Heading>
              <p className="text-muted">This shows which of these books you have a file of. It changes nothing.</p>
              <Button kind="primary" icon="search" disabled={!ready || act.isPending} onClick={() => act.mutate({ action: "check" })}>Check my folders</Button>
            </Card>
          )}
          {!!first.checked && (
            <Card className="max-w-4xl">
              <ul>
                {NAMES.map((name) => (
                  <li key={name} className="border-t border-line first:border-0">
                    <label className="flex items-start gap-3 py-3">
                      <input type="checkbox" className="mt-0.5 size-5 flex-none" disabled={name === "file" || !first.groups[name]} checked={name !== "file" && !!first.groups[name] && ticked.includes(name)}
                        onChange={() => tick(ticked.includes(name) ? ticked.filter((n) => n !== name) : [...ticked, name])} />
                      <span className="min-w-0 flex-1">
                        <span className="block font-semibold">{GROUPS[name].title}</span>
                        <span className="block text-sm text-muted">{GROUPS[name].text}{first.kept[name] > 0 && ` You keep ${number(first.kept[name])} of them.`}</span>
                      </span>
                      <span className="font-semibold">{number(first.groups[name])}</span>
                    </label>
                  </li>
                ))}
              </ul>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Button kind="primary" icon="trash" disabled={!ready || !count || act.isPending} onClick={() => ask("delete")}>Delete {plural(count, "book")}</Button>
                <Button icon="refresh" disabled={!ready || act.isPending} onClick={() => act.mutate({ action: "check" })}>Check my folders again</Button>
                <span className="text-sm text-muted">Checked {ago(first.checked)}.</span>
              </div>
            </Card>
          )}
          {first.undo > 0 && !first.step && (
            <div className="flex max-w-4xl flex-wrap items-center gap-3 rounded-xl border border-line bg-surface px-4 py-3">
              <span className="min-w-0 flex-[1_1_16rem]">The last cleanup deleted {plural(first.undo, "book")}. You can put {first.undo === 1 ? "it" : "them"} back.</span>
              <Button disabled={!ready || act.isPending} onClick={() => ask("undo")}>Undo the cleanup</Button>
            </div>
          )}
          {!!first.checked && (
            <>
              <Tabs label="Which books" tabs={NAMES.map((name) => ({ name: GROUPS[name].tab, count: first.groups[name], on: show === name, open: () => setAddress({ show: name === "missing" ? "" : name, q: "" }) }))} />
              {(groupTotal > 0 || q) && <div className="flex"><FilterBox label="Filter by title or author" text={q} onChange={(text) => setAddress({ q: text })} /></div>}
              {first.total === 0 || !rows.length ? <Empty text={q ? "No book matches." : "This group is empty."} /> : (
                <div className={list.isPlaceholderData ? "opacity-60" : ""}>
                  <Grid rows={rows} wide={wide}
                    columns={[
                      { title: "Book", cell: (row) => <OurBook row={row} /> },
                      { title: "Why it is here", cell: (row) => <span className="text-muted [overflow-wrap:anywhere]">{row.note || GROUPS[show].title}</span> },
                    ]}
                    actions={show === "file" ? undefined : (row) => (
                      <Button aria-pressed={row.keep} aria-label={`Keep ${row.title}`} icon={row.keep ? "check" : undefined} disabled={act.isPending || !!first.step}
                        onClick={() => act.mutate({ action: row.keep ? "unkeep" : "keep", BookID: row.bookId })}>{row.keep ? "Kept" : "Keep"}</Button>
                    )} />
                  <More shown={rows.length} total={first.total} busy={list.isFetchingNextPage} more={() => list.fetchNextPage()} what="books" />
                </div>
              )}
            </>
          )}
        </>
      )}
      {asking && first && (
        <Dialog title={asking === "delete" ? `Delete ${plural(count, "book")}?` : `Put ${plural(first.undo, "book")} back?`} onClose={() => ask(null)} buttons={
          asking === "delete" ? (
            <>
              <Button onClick={() => ask(null)}>Do not delete</Button>
              <Button kind="danger" disabled={act.isPending} onClick={() => act.mutate({ action: "delete", groups: ticked })}>Delete books</Button>
            </>
          ) : (
            <>
              <Button onClick={() => ask(null)}>Cancel</Button>
              <Button kind="primary" disabled={act.isPending} onClick={() => act.mutate({ action: "undo" })}>Put them back</Button>
            </>
          )
        }>
          <p className="text-muted">{asking === "delete"
            ? "Bookbag checks your folders again, makes a copy of the database, and then deletes the books from its list. You can undo this. It does not touch any file."
            : "They come back with the details and the status that they had before the cleanup."}</p>
        </Dialog>
      )}
    </Shell>
  );
}
