"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useParts } from "@/components/activity";
import { Dialog } from "@/components/dialog";
import { Icon } from "@/components/icon";
import { Empty, FilterBox, Grid, LoadingRows, More, Tabs } from "@/components/list";
import { Bar } from "@/components/maintenance-page";
import { useMenuName } from "@/components/settings-shell";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, Card, Heading, LinkButton, Problem, TextLink } from "@/components/ui";
import { change, type LibraryUpdate, type ReportRow, type UpdateStep } from "@/lib/api";
import { authorLink, bookLink, number, plural } from "@/lib/books";
import { toQuery, useAddress, useWide } from "@/lib/hooks";

const STEPS = ["Check", "Review", "Update", "Finished"];
const AT: Record<UpdateStep, number> = { "": 0, check: 0, checked: 1, update: 2, updated: 3 };

export function Steps({ step }: { step: UpdateStep }) {
  return (
    <ol className="flex flex-wrap gap-2">
      {STEPS.map((title, i) => (
        <li key={title} aria-current={i === AT[step] ? "step" : undefined}
          className={`inline-flex min-h-9 items-center gap-2 rounded-full px-3.5 text-sm font-semibold ${
            i === AT[step] ? "bg-primary text-on-primary" : i < AT[step] ? "bg-soft text-soft-ink" : "bg-sunk text-muted"}`}>
          {i < AT[step] ? <Icon name="check" size={15} /> : `${i + 1}.`} {title}
        </li>
      ))}
    </ol>
  );
}

const BACK = { href: "maintenance", label: "Maintenance" };
type Action = "check" | "update" | "pause" | "resume" | "undo";

export function LibraryUpdatePage() {
  const menu = useMenuName("Maintenance");
  const [address, setAddress] = useAddress();
  const wide = useWide(800);
  const client = useQueryClient();
  const toast = useToast();
  const [asking, ask] = useState<"update" | "undo" | null>(null);
  const show = address?.show && ["unmatched", "failed"].includes(address.show) ? address.show : "matched";
  const q = address?.q ?? "";
  const { list, first, rows } = useParts<LibraryUpdate, ReportRow>("dataLibraryUpdate", toQuery({ show, q }), (part) => part.rows, {
    enabled: !!address, every: (query) => { const now = query.state.data?.pages[0]; return now && (now.step === "check" || now.step === "update") && !now.paused ? 5000 : false; } });
  const act = useMutation({
    mutationFn: (action: Action) => change("dataChangeUpdate", { action }),
    onError: (error) => toast({ text: error.message, bad: true }),
    onSettled: () => { ask(null); for (const key of ["activity", "maintenance", "session"]) client.invalidateQueries({ queryKey: [key] }); },
  });
  const run = (action: Action, text: string, kind: "primary" | "plain" | "danger" = "plain") =>
    <Button kind={kind} disabled={act.isPending || (!!first?.problem && action === "check")} onClick={() => act.mutate(action)}>{text}</Button>;
  const at = first?.step ?? "";
  const running = at === "check" || at === "update";
  const setShow = (name: string) => setAddress({ show: name === "matched" ? "" : name, q: "" });
  return (
    <Shell current={menu} title="Library update" back={BACK} page="libraryUpdate">
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {first && (
        <>
          <Steps step={at} />
          {first.problem && <p role="alert" className="rounded-xl bg-warn p-4 text-warn-ink">{first.problem} <TextLink href="config">Open settings</TextLink></p>}
          <Card className="flex max-w-4xl flex-col gap-3.5">
            {at === "" && (
              <>
                <Heading>Get better details for the books that you have</Heading>
                <p className="text-muted">Bookbag looks up your {plural(first.library.authors, "author")} at {first.source} and shows what it found. Your library does not change during this check.</p>
                <p className="text-muted">{first.estimate} You can pause it.</p>
                <div>{run("check", "Check my library", "primary")}</div>
              </>
            )}
            {running && (
              <>
                <Heading>{at === "check" ? "Checking your library" : "Updating your library"}{first.paused && ", paused"}</Heading>
                <Bar label={at === "check" ? "Checking your library" : "Updating your library"} done={first.done} total={first.authors} what="authors" />
                {first.reason && <p className={first.held ? "rounded-lg bg-warn px-3 py-2 text-warn-ink" : "text-muted"}>{first.reason}</p>}
                <p className="text-muted">{at === "check" ? "Your library does not change during this check." : "Bookbag made a copy of the database before it started."} You can close this page.</p>
                <div className="flex flex-wrap gap-2">
                  {first.paused ? run("resume", "Continue", "primary") : run("pause", "Pause")}
                  {first.paused && at === "update" && <Button kind="danger" onClick={() => ask("undo")}>Undo the update</Button>}
                  {first.paused && at === "check" && run("check", "Start again")}
                </div>
              </>
            )}
            {at === "checked" && (
              <>
                <Heading>The check is finished</Heading>
                <p className="text-muted">Your library has not changed yet. An update only changes the books that {first.source} knows. It adds no books and touches no files.</p>
                {first.books.uncertain > 0 && (
                  <p className="text-muted">Bookbag is not sure about {plural(first.books.uncertain, "book")}. You can <TextLink href="bookMatches">answer those questions</TextLink> before or after the update.</p>
                )}
                <div className="flex flex-wrap gap-2">
                  <Button kind="primary" icon="refresh" disabled={!first.books.matched} onClick={() => ask("update")}>Update {plural(first.books.matched, "matched book")}</Button>
                  {run("check", "Check again")}
                </div>
              </>
            )}
            {at === "updated" && (
              <>
                <Heading>Your library has been updated</Heading>
                <p className="text-muted">Undo puts the old details back. It keeps the books, files and choices that changed since.</p>
                {first.backup && <p className="text-muted">A copy from before the update is next to your database: <span className="[overflow-wrap:anywhere]">{first.backup}</span></p>}
                <div className="flex flex-wrap gap-2">
                  {first.books.unmatched > 0 && <LinkButton kind="primary" href="libraryCleanup">Clean up the books that were not found</LinkButton>}
                  {run("check", "Check again")}
                  <Button kind="danger" onClick={() => ask("undo")}>Undo the update</Button>
                </div>
              </>
            )}
          </Card>
          {at !== "" && (
            <>
              <Tabs label="Which books" tabs={[
                { name: "Matched", count: first.books.matched, on: show === "matched", open: () => setShow("matched") },
                { name: "Not found", count: first.books.unmatched, on: show === "unmatched", open: () => setShow("unmatched") },
                { name: "Authors that failed", count: first.failed, on: show === "failed", open: () => setShow("failed") },
              ]} />
              <div className="flex"><FilterBox label="Filter by title or author" text={q} onChange={(text) => setAddress({ q: text })} /></div>
              {first.total === 0 ? <Empty text={q ? "Nothing matches." : running ? "Nothing yet." : "There are none."} /> : (
                <div className={list.isPlaceholderData ? "opacity-60" : ""}>
                  <Grid rows={rows} wide={wide} columns={show === "failed" ? [
                    { title: "Author", cell: (row) => <a href={authorLink(row.authorId)} className="font-semibold hover:underline">{row.author}</a> },
                    { title: "What went wrong", cell: (row) => <span className="text-muted">{row.note}</span> },
                  ] : [
                    { title: "In your library", cell: (row) => <OurBook row={row} /> },
                    ...(show === "matched" ? [{ title: `At ${first.source}`, cell: (row: ReportRow) => <span className="[overflow-wrap:anywhere]">{row.found || "Known already"}</span> }] : []),
                  ]} />
                  <More shown={rows.length} total={first.total} busy={list.isFetchingNextPage} more={() => list.fetchNextPage()} what={show === "failed" ? "authors" : "books"} />
                </div>
              )}
            </>
          )}
        </>
      )}
      {asking && first && (
        <Dialog title={asking === "update" ? `Update ${plural(first.books.matched, "book")}?` : "Undo the update?"} onClose={() => ask(null)} buttons={
          <><Button onClick={() => ask(null)}>Cancel</Button>{asking === "update" ? run("update", "Start the update", "primary") : run("undo", "Undo the update", "danger")}</>
        }>
          <p className="text-muted">{asking === "update"
            ? `Bookbag first makes a copy of the database. Then it saves the details from ${first.source}, and refreshes your authors from there from now on. You can undo this.`
            : `This puts the old details of ${number(first.books.matched)} books back. It keeps the books, files and choices that changed since.`}</p>
        </Dialog>
      )}
    </Shell>
  );
}

export function OurBook({ row }: { row: ReportRow }) {
  return (
    <span className="block">
      <a href={bookLink(row.bookId)} className="font-semibold hover:underline [overflow-wrap:anywhere]">{row.title || "No title"}</a>
      <span className="block text-sm text-muted">{row.author}</span>
    </span>
  );
}
