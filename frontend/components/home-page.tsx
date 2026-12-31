"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Cover } from "@/components/cover";
import { RequestBadge, useRequests } from "@/components/requests-page";
import { Shell } from "@/components/shell";
import { Button, Card, Heading, LinkButton, Loading, Problem, TextLink } from "@/components/ui";
import { change, read, type AllStarted, type Download, type Downloads, type Home, type Session, type ShelfBook } from "@/lib/api";
import { allStarted, bookLink, KINDS, number } from "@/lib/books";
import { can } from "@/lib/menu";
import { useSession } from "@/lib/session";


type Need = { count?: number; title: string; text: string; link: string; action: string };

/** What someone has to decide or repair, with the smallest number of words */
export function needs(home: Home): Need[] {
  const { duplicates = 0, files = 0 } = home.waiting;
  const found: Need[] = [...home.notices];
  if (duplicates)
    found.push({
      count: duplicates,
      title: duplicates === 1 ? "Possible duplicate" : "Possible duplicates",
      text: "A book source found a book that you may already have.",
      link: "bookMatches",
      action: "Review",
    });
  if (files)
    found.push({
      count: files,
      title: files === 1 ? "File without a book" : "Files without a book",
      text: `Bookbag could not tell which book ${files === 1 ? "it is" : "they are"}.`,
      link: "unmatchedFiles",
      action: "Match files",
    });
  return found;
}

function Waiting({ home }: { home: Home }) {
  const list = needs(home);
  return (
    <Card className="lg:col-span-3">
      <Heading>Waiting for you</Heading>
      {list.length === 0 && <p className="mt-3 border-t border-line pt-3 text-muted">Nothing needs you right now.</p>}
      <ul className="mt-3">
        {list.map((need) => (
          <li key={need.title + need.text} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line py-3.5">
            {need.count && <span className="min-w-11 font-display text-2xl font-bold">{number(need.count)}</span>}
            <div className="min-w-0 flex-[1_1_200px]">
              <div className="font-semibold">{need.title}</div>
              <div className="text-sm text-muted">{need.text}</div>
            </div>
            <LinkButton href={need.link}>{need.action}</LinkButton>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function DownloadRow({ download }: { download: Download }) {
  const { title, progress } = download;
  return (
    <li className="flex flex-col gap-2 border-t border-line py-3">
      <div className="flex justify-between gap-3">
        <span className="min-w-0 truncate font-semibold" title={title}>
          {title}
        </span>
        {progress !== null && <span>{progress}%</span>}
      </div>
      <div
        role="progressbar"
        aria-label={title}
        aria-valuenow={progress ?? undefined}
        className="h-1.5 overflow-hidden rounded-full bg-sunk"
      >
        <div className="h-full rounded-full bg-primary" style={{ width: `${progress ?? 0}%` }} />
      </div>
      <span className="text-[13px] text-muted">
        {[download.kind, download.app, progress === null && "progress unknown"].filter(Boolean).join(", ")}
      </span>
    </li>
  );
}

function Downloading() {
  const { data, error, refetch } = useQuery({
    queryKey: ["downloads"],
    queryFn: () => read<Downloads>("dataDownloads"),
    refetchInterval: (query) => (query.state.data?.total ? 10_000 : 60_000),
  });
  return (
    <Card className="lg:col-span-2">
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <Heading>Downloading</Heading>
        <TextLink href="activeDownloads">
          {data && data.total > data.downloads.length ? `See all ${number(data.total)}` : "See all activity"}
        </TextLink>
      </div>
      {!data && error && <Problem error={error} retry={refetch} />}
      {!data && !error && <Loading className="h-16" />}
      {data?.total === 0 && <p className="border-t border-line pt-3 text-muted">Nothing is downloading.</p>}
      <ul>{data?.downloads.map((d) => <DownloadRow key={d.id} download={d} />)}</ul>
    </Card>
  );
}

function Shelf({ title, books }: { title: string; books: ShelfBook[] }) {
  return (
    <section>
      <div className="mb-3.5 flex items-baseline justify-between gap-3">
        <Heading>{title}</Heading>
        <TextLink href="books">See all books</TextLink>
      </div>
      {books.length === 0 ? (
        <p className="text-muted">Books appear here when their files arrive.</p>
      ) : (
        <ul className="flex snap-x gap-4 overflow-x-auto pb-2">
          {books.map((book) => (
            <li key={book.id} className="w-28 flex-none snap-start sm:w-32">
              <a href={bookLink(book.id)} className="block">
                <Cover title={book.title} author={book.author} src={book.cover} />
                <span className="mt-2 block truncate text-sm font-semibold">{book.title}</span>
                <span className="block truncate text-[13px] text-muted">{book.author}</span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function MyRequests() {
  const { data } = useRequests("all");
  const requests = data?.pages[0].requests ?? [];
  if (!requests.length) return null;
  return (
    <Card>
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <Heading>My requests</Heading>
        <TextLink href="bookRequests">See all requests</TextLink>
      </div>
      <ul>
        {requests.slice(0, 5).map((r) => (
          <li key={r.id} className="flex items-center gap-3 border-t border-line py-2.5">
            <span className="min-w-0 flex-1">
              <span className="block truncate font-semibold">{r.bookId ? <a href={bookLink(r.bookId)} className="hover:underline">{r.title}</a> : r.title}</span>
              <span className="text-sm text-muted">{KINDS[r.kind].label}</span>
            </span>
            <RequestBadge state={r.state} />
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Stat({ value, label, children }: { value: number; label: string; children: ReactNode }) {
  return (
    <div>
      <dd className="font-display text-[28px] leading-tight font-bold">{number(value)}</dd>
      <dt className="font-semibold">{label}</dt>
      <dd className="text-sm text-muted">{children}</dd>
    </div>
  );
}

function Stats({ home }: { home: Home }) {
  const { ebooks, audiobooks } = home.formats;
  return (
    <Card>
      <dl className="grid grid-cols-2 gap-6 lg:grid-cols-4">
        {audiobooks && (
          <Stat value={audiobooks.have} label="Audiobooks">
            {number(audiobooks.wanted)} more wanted
          </Stat>
        )}
        {ebooks && (
          <Stat value={ebooks.have} label="eBooks">
            {number(ebooks.wanted)} more wanted
          </Stat>
        )}
        {home.authors && (
          <Stat value={home.authors.total} label="Authors">
            {number(home.authors.paused)} paused
          </Stat>
        )}
        <Stat value={home.lookups} label="Lookups waiting">
          {home.hardcoverLeft === null
            ? "Books and authors to look up"
            : `${number(home.hardcoverLeft)} Hardcover requests left today`}
        </Stat>
      </dl>
    </Card>
  );
}

type ScanAnswer = { success: boolean; message?: string; error?: string };

/** Until there is a page for maintenance */
function Tasks({ session }: { session: Session }) {
  const client = useQueryClient();
  const scan = useMutation({
    mutationFn: async (library: "eBook" | "AudioBook") => {
      const answer = await change<ScanAnswer>("libraryScan", { library });
      if (!answer.success) throw new Error(answer.error ?? "The scan did not start.");
      return answer.message;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["session"] }),
  });
  const search = useMutation({
    mutationFn: () => change<AllStarted>("dataSearchWanted", {}).then(allStarted),
  });
  return (
    <div className="-mx-4 flex max-w-[100vw] items-center gap-2 overflow-x-auto px-4 sm:mx-0 sm:flex-wrap sm:px-0">
      <span role="status" className="text-sm text-muted empty:hidden">
        {scan.error?.message ?? search.error?.message ?? scan.data ?? search.data}
      </span>
      <Button icon="search" disabled={search.isPending} onClick={() => search.mutate()}>
        Search for wanted books
      </Button>
      <Button icon="refresh" disabled={scan.isPending} onClick={() => scan.mutate("eBook")}>
        Scan eBooks
      </Button>
      {session.audio && (
        <Button icon="refresh" disabled={scan.isPending} onClick={() => scan.mutate("AudioBook")}>
          Scan audiobooks
        </Button>
      )}
    </div>
  );
}

export function HomePage() {
  const { data: session } = useSession();
  const { data: home, error, refetch } = useQuery({
    queryKey: ["home"],
    queryFn: () => read<Home>("dataHome"),
    refetchInterval: 60_000,
  });
  // friends and guests come to read, and the others to look after the library
  const keeper = !session || session.admin || session.permissions.includes("history");
  return (
    <Shell current="Home" title={keeper ? "Home" : "What would you like to read?"} page="home"
      actions={session && (session.admin || session.permissions.includes("force")) && <Tasks session={session} />}
    >
      {error && !home && <Problem error={error} retry={refetch} />}
      {(!home || !session) && !error && (
        <div role="status" aria-label="Loading" className="flex flex-col gap-5">
          <Loading className="h-48" />
          <Loading className="h-56" />
        </div>
      )}
      {home && session && (
        <>
          {keeper && (
            <div className="grid gap-5 lg:grid-cols-5">
              <Waiting home={home} />
              <Downloading />
            </div>
          )}
          {home.authors && <Shelf title={keeper ? "Just added" : "New in the library"} books={home.justAdded} />}
          {!keeper && session.accounts && can(session, "status") && <MyRequests />}
          <Stats home={home} />
        </>
      )}
    </Shell>
  );
}
