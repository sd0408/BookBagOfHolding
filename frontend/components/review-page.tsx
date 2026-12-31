"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useEffectEvent, useState, type ReactNode } from "react";
import { useParts } from "@/components/activity";
import { StateBadge } from "@/components/book-actions";
import { Cover } from "@/components/cover";
import { Empty, FilterBox, LoadingRows, More, PageTabs } from "@/components/list";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, Card, Heading, Problem, TextLink } from "@/components/ui";
import { change, type Question, type QuestionList } from "@/lib/api";
import { bookLink, KIND_NAMES, KINDS, number } from "@/lib/books";
import { toQuery, useAddress, useWide } from "@/lib/hooks";
import { can, reviewTabs } from "@/lib/menu";
import { useSession } from "@/lib/session";

/** Both parts of Review have a title and tabs in common */
export function ReviewShell({ tab, page, children }: { tab: string; page: string; children: ReactNode }) {
  const { data: session } = useSession();
  return (
    <Shell current="Review" title="Review" page={page}>
      {session && <PageTabs label="Review" tabs={reviewTabs(session)} current={tab} />}
      {children}
    </Shell>
  );
}

type Answer = "same" | "different";

function Edition({ label, book, author, children }: { label: string; book: Question["ours"] | Question["theirs"]; author: string; children: ReactNode }) {
  const facts = [book.released && `Released ${book.released}`, book.isbn && `ISBN ${book.isbn}`].filter(Boolean);
  return (
    <div className="flex min-w-0 flex-[1_1_16rem] flex-col gap-3 rounded-xl border border-line p-4">
      <span className="text-sm font-semibold text-muted">{label}</span>
      <div className="flex gap-4">
        <span className="w-20 flex-none sm:w-26"><Cover title={book.title} author={author} src={book.cover} /></span>
        <div className="min-w-0">
          <span className="block text-[17px] leading-snug font-bold [overflow-wrap:anywhere]">{book.title}</span>
          {book.subtitle && <span className="block text-muted [overflow-wrap:anywhere]">{book.subtitle}</span>}
          <ul className="mt-2 text-sm text-muted">{facts.map((fact) => <li key={fact as string}>{fact}</li>)}</ul>
        </div>
      </div>
      <div className="mt-auto flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">{children}</div>
    </div>
  );
}

/** The one that comes after this one, without those that someone wants to decide later. The last one goes back to the start */
export function following<T extends { id: number }>(rows: T[], id: number, later: number[]) {
  const at = rows.findIndex((row) => row.id === id);
  const others = [...rows.slice(at + 1), ...rows.slice(0, Math.max(at, 0))];
  return (others.find((row) => !later.includes(row.id)) ?? others[0])?.id ?? null;
}

export function ReviewPage() {
  const { data: session } = useSession();
  const [address, setAddress] = useAddress();
  const client = useQueryClient();
  const toast = useToast();
  const wide = useWide(1024);
  const [chosen, choose] = useState<number | null>(null);
  const [later, setLater] = useState<number[]>([]);
  const [last, setLast] = useState<{ question: Question; answer: Answer } | null>(null);
  const q = address?.q ?? "";
  const { list, first, rows } = useParts<QuestionList, Question>("dataQuestions", toQuery({ q }), (part) => part.questions, { enabled: !!address });
  const at = Math.max(0, rows.findIndex((row) => row.id === chosen));
  const question = rows[at] as Question | undefined;
  const refresh = () => Promise.all(["activity", "session"].map((key) => client.invalidateQueries({ queryKey: [key] })));

  const answer = useMutation({
    mutationFn: async ({ question, answer }: { question: Question; answer: Answer }) => {
      await change("dataAnswer", { id: String(question.id), answer });
      const next = following(rows, question.id, later);
      setLast({ question, answer });
      await refresh(); // the buttons wait, so that a second click never answers the next question
      choose(next);
    },
    onError: (error) => { toast({ text: error.message, bad: true }); refresh(); },
  });
  const undo = useMutation({
    mutationFn: async (id: number) => {
      await change("dataAnswer", { id: String(id), answer: "undo" });
      await refresh();
      choose(id);
    },
    onSuccess: () => setLast(null),
    onError: (error) => { setLast(null); toast({ text: error.message, bad: true }); },
  });
  const busy = answer.isPending || undo.isPending;
  const may = !!session && can(session, "status");
  const decide = (what: Answer) => question && may && !busy && answer.mutate({ question, answer: what });
  const wait = () => {
    if (!question || busy) return;
    choose(following(rows, question.id, [...later, question.id]));
    setLater([...later, question.id]);
  };

  const onKey = useEffectEvent((event: KeyboardEvent) => {
    const typing = event.target instanceof HTMLElement && event.target.closest("input, select, textarea, dialog");
    if (typing || event.repeat || event.ctrlKey || event.metaKey || event.altKey) return;
    const key = event.key.toLowerCase();
    if (key === "s") decide("same");
    else if (key === "d") decide("different");
    else if (key === "l") wait();
  });
  useEffect(() => {
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  return (
    <ReviewShell tab="Possible duplicates" page="bookMatches">
      {(!!first?.total || q) && <div className="flex"><FilterBox label="Filter by title or author" text={q} onChange={(text) => setAddress({ q: text })} /></div>}
      {list.error && !list.data && <Problem error={list.error} retry={list.refetch} />}
      {!list.data && !list.error && <LoadingRows />}
      {last && (
        <div role="status" className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-xl bg-soft px-4 py-2 text-soft-ink">
          <span className="min-w-0 flex-1">
            {last.answer === "same" ? `Saved. ${last.question.theirs.title} is the book that you have.` : `Saved. Bookbag adds ${last.question.theirs.title} as a book of its own, and does not download it.`}
          </span>
          <Button disabled={busy} onClick={() => undo.mutate(last.question.id)}>Undo</Button>
        </div>
      )}
      {first?.total === 0 && <Empty text={q ? "No question matches." : "Bookbag has no questions about duplicates."} />}
      {question && (
        <div className="flex items-start gap-5">
          {wide && (
            <div className="sticky top-5 max-h-[calc(100dvh-2.5rem)] w-72 flex-none overflow-y-auto rounded-xl border border-line bg-surface">
              <ul aria-label="Questions">
                {rows.map((row) => (
                  <li key={row.id} className="border-b border-line">
                    <button type="button" aria-current={row.id === question.id || undefined} onClick={() => choose(row.id)}
                      className={`w-full px-3.5 py-3 text-left ${row.id === question.id ? "bg-soft" : "hover:bg-sunk"}`}>
                      <span className="line-clamp-2 text-sm font-semibold">{row.ours.title}</span>
                      <span className="block text-[13px] text-muted">{row.author}{later.includes(row.id) && ", for later"}</span>
                    </button>
                  </li>
                ))}
              </ul>
              <More shown={rows.length} total={first?.total ?? 0} busy={list.isFetchingNextPage} more={() => list.fetchNextPage()} what="questions" />
            </div>
          )}
          <div className="min-w-0 flex-1">
            <Card>
              <div className="flex items-baseline justify-between gap-3">
                <Heading>Are these the same book?</Heading>
                <span className="text-sm whitespace-nowrap text-muted">{number(at + 1)} of {number(first?.total ?? 0)}</span>
              </div>
              <p className="mt-1 mb-4 text-muted">{question.author}. {question.reason}</p>
              <div className="flex flex-wrap gap-4">
                <Edition label="In your library" book={question.ours} author={question.author}>
                  {KIND_NAMES.filter((kind) => question.ours.states[kind]).map((kind) => (
                    <span key={kind} className="flex items-center gap-1.5">{KINDS[kind].label} <StateBadge state={question.ours.states[kind]!} /></span>
                  ))}
                  <TextLink href={bookLink(question.ours.id)}>Open</TextLink>
                </Edition>
                <Edition label={`Found at ${question.source}`} book={question.theirs} author={question.author}>
                  <span className="text-muted">Not in your library</span>
                  {/^https?:/.test(question.theirs.link) && <a href={question.theirs.link} target="_blank" rel="noreferrer" className="text-soft-ink underline underline-offset-2">Open at {question.source}</a>}
                </Edition>
              </div>
              <div className="mt-5 grid gap-2 sm:flex">
                {may && <Button kind="primary" icon="check" disabled={busy} onClick={() => decide("same")}>Same book</Button>}
                {may && <Button icon="close" disabled={busy} onClick={() => decide("different")}>Different books</Button>}
                {rows.length > 1 && <Button kind="quiet" disabled={busy} onClick={wait}>Decide later</Button>}
              </div>
              <p className="mt-3.5 text-sm text-muted">
                Your files stay as they are.{wide && may && " Keys: S for same, D for different, L for later."}
              </p>
            </Card>
          </div>
        </div>
      )}
    </ReviewShell>
  );
}
