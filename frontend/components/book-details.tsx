"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ActionDialog, StateBadge, useGetBooks, useRefreshBooks, type Action } from "@/components/book-actions";
import { Cover } from "@/components/cover";
import { Dialog } from "@/components/dialog";
import { Icon } from "@/components/icon";
import { useToast } from "@/components/toast";
import { Button, Choice, FIELD, Field, Heading, LinkButton, Loading, Problem, TextLink } from "@/components/ui";
import { change, read, type BookDetail, type BookEvent, type Format } from "@/lib/api";
import { ago, authorLink, day, fileLink, KIND_NAMES, KINDS, language, lastResult, number, releasesLink, rights, seriesLink } from "@/lib/books";
import { useSession } from "@/lib/session";

type Rights = ReturnType<typeof rights>;

const isBusy = (format: Format) => format.searching || format.state === "downloading";

export const useBook = (id: string) =>
  useQuery({
    queryKey: ["book", id],
    queryFn: () => read<BookDetail>(`dataBook?BookID=${encodeURIComponent(id)}`),
    enabled: !!id,
    refetchInterval: (query) => (query.state.data?.formats.some(isBusy) ? 5000 : false),
  });

/** Asks which part of an audiobook, or which type of an eBook */
function DownloadDialog({ book, format, onClose }: { book: BookDetail; format: Format; onClose: () => void }) {
  const audio = format.kind === "audiobook";
  const [file, setFile] = useState(audio ? "zip" : format.files[0]);
  return (
    <Dialog
      title={`Download ${book.title}`}
      onClose={onClose}
      buttons={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <LinkButton kind="primary" icon="activity" href={fileLink(book.id, format.kind, file)}>
            Download
          </LinkButton>
        </>
      }
    >
      {audio ? (
        <>
          <div className="flex flex-col gap-2">
            <Choice name="file" title="The whole audiobook" text="One zip file with every part."
              checked={file === "zip"} onChange={() => setFile("zip")} />
            <Choice name="file" title="One part" text="Useful on a phone or a slow connection."
              checked={file !== "zip"} onChange={() => setFile("1")} />
          </div>
          {file !== "zip" && (
            <Field label="Part">
              <select className={FIELD} value={file} onChange={(e) => setFile(e.target.value)}>
                {format.files.map((name, index) => (
                  <option key={name} value={index + 1}>
                    {index + 1} of {format.files.length}: {name}
                  </option>
                ))}
              </select>
            </Field>
          )}
        </>
      ) : (
        <Field label="File type">
          <select className={FIELD} value={file} onChange={(e) => setFile(e.target.value)}>
            {format.files.map((type) => (
              <option key={type} value={type}>
                {type.toUpperCase()}
              </option>
            ))}
          </select>
        </Field>
      )}
    </Dialog>
  );
}

function FormatCard({ book, format, may, act }: {
  book: BookDetail;
  format: Format;
  may: Rights;
  act: (action: Action, kind: Format["kind"]) => void;
}) {
  const [choosing, setChoosing] = useState(false);
  const get = useGetBooks();
  const { kind, state, files, lastSearch } = format;
  const { label, icon } = KINDS[kind];
  const have = state === "have";
  const text = format.searching
    ? "Searching for a release. This can take a minute."
    : have
      ? (format.path || (format.added ? `In the library since ${day(format.added)}.` : "In the library."))
      : state === "downloading"
        ? "A release was sent to the download app."
        : lastSearch
          ? `${lastResult(lastSearch)}, ${ago(lastSearch.time)}.${format.stopped ? " Bookbag does not search for it by itself any more, but you can." : ""}`
          : state === "wanted" ? "Bookbag has not searched for it yet." : "Not in the library.";
  const search = () => get.mutate({ books: [{ id: book.id, title: book.title, kinds: [kind] }], kinds: [kind], search: true });
  return (
    <section aria-label={label} className="flex flex-col gap-3 rounded-xl border border-line bg-surface p-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="flex items-center gap-2.5 font-semibold">
          <Icon name={icon} />
          {label}
        </h3>
        <StateBadge state={state} />
      </div>
      <p role="status" className="text-sm break-words text-muted">{text}</p>
      <div className="flex flex-wrap gap-2 empty:hidden">
        {have && files.length === 1 && (
          <LinkButton kind="primary" icon="activity" href={fileLink(book.id, kind, kind === "ebook" ? files[0] : "1")}>
            Download{kind === "ebook" && ` ${files[0].toUpperCase()}`}
          </LinkButton>
        )}
        {have && files.length > 1 && (
          <Button kind="primary" icon="activity" onClick={() => setChoosing(true)}>
            Download
          </Button>
        )}
        {!have && may.get && state !== "downloading" && (
          <Button kind="primary" icon={state === "wanted" ? "search" : "plus"} disabled={format.searching || get.isPending} onClick={search}>
            {state === "wanted" ? "Search now" : may.verb}
          </Button>
        )}
        {may.get && state !== "downloading" && (
          <LinkButton href={releasesLink(book.id, kind)} icon={have ? "search" : undefined}>
            {have ? "Find a better copy" : "Choose a release"}
          </LinkButton>
        )}
        {may.keep && (state === "wanted" || state === "downloading") && (
          <Button kind="quiet" onClick={() => act("skip", kind)}>
            Stop looking
          </Button>
        )}
      </div>
      {choosing && <DownloadDialog book={book} format={format} onClose={() => setChoosing(false)} />}
    </section>
  );
}

function Reading({ book }: { book: BookDetail }) {
  const toast = useToast();
  const refresh = useRefreshBooks();
  const save = useMutation({
    mutationFn: (state: string) => change("dataSetReading", { BookIDs: book.id, state }),
    onSuccess: refresh,
    onError: (error) => toast({ text: error.message, bad: true }),
  });
  const button = (state: "toread" | "read", on: string, off: string) => (
    <Button
      icon={book.reading === state ? "check" : state === "read" ? "book" : "star"}
      aria-pressed={book.reading === state}
      disabled={save.isPending}
      onClick={() => save.mutate(book.reading === state ? "" : state)}
    >
      {book.reading === state ? on : off}
    </Button>
  );
  return (
    <>
      {button("toread", "On your reading list", "Add to reading list")}
      {button("read", "You read this", "Mark as read")}
    </>
  );
}

const EVENTS: Record<string, string> = {
  Snatched: "Sent to the download app",
  Processed: "Added to the library",
  Failed: "The download failed",
  Aborted: "The download was cancelled",
};

function History({ events }: { events: BookEvent[] }) {
  return (
    <section>
      <Heading>History</Heading>
      <ul className="mt-2 text-sm">
        {events.map((event) => (
          <li key={event.date + event.title + event.kind} className="flex gap-4 border-t border-line py-2.5">
            <span className="w-24 flex-none text-muted">{day(event.date)}</span>
            <span className="min-w-0 break-words">
              {KINDS[event.kind].label}: {EVENTS[event.status] ?? event.status}
              <span className="block text-muted">
                {[event.title, event.provider, event.status === "Failed" && event.reason].filter(Boolean).join(", ")}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Everything about one book. It is on its own page, and next to the list on a large screen */
export function BookDetails({ id, panel }: { id: string; panel?: boolean }) {
  const { data: session } = useSession();
  const { data: book, error, refetch } = useBook(id);
  const [dialog, setDialog] = useState<{ action: Action; kinds: Format["kind"][] } | null>(null);
  const [whole, setWhole] = useState(false);
  const may = rights(session);
  if (error && !book) return <Problem error={error} retry={refetch} />;
  if (!book) return <Loading className="h-72" />;
  const facts = [
    book.released && !book.released.startsWith("0000") && `Released ${day(book.released)}`,
    !!book.pages && `${number(book.pages)} pages`,
    language(book.language),
    book.genre,
    book.publisher,
  ].filter(Boolean) as string[];
  const formats = KIND_NAMES.flatMap((kind) => book.formats.filter((format) => format.kind === kind));
  const long = book.description.length > 400;
  return (
    <article className="flex flex-col gap-5">
      <div className="flex gap-4 sm:gap-6">
        <div className={`flex-none ${panel ? "w-28" : "w-28 sm:w-44"}`}>
          <Cover key={book.cover} title={book.title} author={book.author} src={book.cover} />
        </div>
        <div className="min-w-0">
          <h2 className={`font-display leading-tight font-bold break-words ${panel ? "text-2xl" : "text-2xl sm:text-[32px]"}`}>{book.title}</h2>
          {book.subtitle && <p className="mt-1">{book.subtitle}</p>}
          <p className="mt-1.5 font-semibold">
            <TextLink href={authorLink(book.authorId)}>{book.author}</TextLink>
          </p>
          <ul className="mt-2 text-sm text-muted">
            {facts.map((fact) => <li key={fact}>{fact}</li>)}
            {book.series.map((series) => (
              <li key={series.name}>
                {series.number && `Book ${series.number} of `}
                <TextLink href={seriesLink(series.id)}>{series.name}</TextLink>
              </li>
            ))}
            {!!book.rating && <li>Rated {book.rating} of 5</li>}
          </ul>
        </div>
      </div>
      <div className={`grid gap-3 ${panel ? "" : "md:grid-cols-2"}`}>
        {formats.map((format) => (
          <FormatCard key={format.kind} book={book} format={format} may={may}
            act={(action, kind) => setDialog({ action, kinds: [kind] })} />
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        {session?.accounts && <Reading book={book} />}
        {may.edit && (
          <LinkButton href={`editBook?bookid=${encodeURIComponent(id)}`} icon="edit">
            Edit details
          </LinkButton>
        )}
        {may.edit && (
          <Button kind="danger" onClick={() => setDialog({ action: "remove", kinds: formats.map((format) => format.kind) })}>
            Remove
          </Button>
        )}
      </div>
      {book.description && (
        <section>
          <Heading>About this book</Heading>
          <p className={`mt-2 max-w-3xl leading-relaxed whitespace-pre-line ${long && !whole ? "line-clamp-5" : ""}`}>{book.description}</p>
          {long && (
            <button type="button" onClick={() => setWhole(!whole)} className="mt-1 min-h-9 font-semibold text-soft-ink">
              {whole ? "Show less" : "Show more"}
            </button>
          )}
        </section>
      )}
      {book.history.length > 0 && <History events={book.history} />}
      {(book.link || book.isbn) && (
        <p className="text-sm text-muted">
          {book.isbn && `ISBN ${book.isbn}. `}
          {book.link && <TextLink href={book.link}>See it at the source</TextLink>}
        </p>
      )}
      {dialog && (
        <ActionDialog action={dialog.action} books={[{ id, title: book.title, kinds: dialog.kinds }]} onClose={() => setDialog(null)} />
      )}
    </article>
  );
}
