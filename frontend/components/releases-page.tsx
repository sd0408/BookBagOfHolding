"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useRefreshBooks } from "@/components/book-actions";
import { useBook } from "@/components/book-details";
import { Cover } from "@/components/cover";
import { Icon } from "@/components/icon";
import { Shell } from "@/components/shell";
import { useToast } from "@/components/toast";
import { Button, Heading, LoadingBar, Problem } from "@/components/ui";
import { change, read, type KindName, type Release } from "@/lib/api";
import { bookLink, KIND_NAMES, KINDS, number, plural, size } from "@/lib/books";
import { useAddress, useWide } from "@/lib/hooks";

const TYPES: Record<string, string> = { nzb: "NZB", torrent: "Torrent", torznab: "Torrent", magnet: "Torrent", direct: "Direct" };
const typeOf = (release: Release) => TYPES[release.mode] ?? release.mode;

function Score({ release }: { release: Release }) {
  return (
    <span className="flex items-center gap-2 font-semibold">
      {release.score}
      <span aria-hidden="true" className="h-1.5 w-14 overflow-hidden rounded-full bg-sunk">
        <span className={`block h-full rounded-full ${release.problem ? "bg-warn-ink" : "bg-primary"}`} style={{ width: `${release.score}%` }} />
      </span>
    </span>
  );
}

type RowsProps = { releases: Release[]; wide: boolean; busy: string; started: string[]; take: (r: Release) => void; block: (r: Release) => void };

function Rows({ releases, wide, busy, started, take, block }: RowsProps) {
  const buttons = (release: Release, first: boolean) => (
    <div className="flex items-center justify-end gap-1">
      <Button kind={first && !release.problem ? "primary" : "plain"} icon={wide ? undefined : "activity"} className="flex-1" disabled={!!busy || started.includes(release.url)} onClick={() => take(release)}
        aria-label={`Download ${release.title}`}>
        {started.includes(release.url) ? "Sent" : busy === release.url ? "Sending" : "Download"}
      </Button>
      <button type="button" aria-label={`Block ${release.title}`} title="Never take this release for this book" disabled={release.blocked} onClick={() => block(release)}
        className="flex size-11 flex-none items-center justify-center rounded-lg text-muted hover:bg-sunk disabled:opacity-30 sm:size-10">
        <Icon name="block" size={16} />
      </button>
    </div>
  );
  if (!wide)
    return (
      <ul className="flex flex-col gap-3">
        {releases.map((release, index) => (
          <li key={release.url} className="flex flex-col gap-2 rounded-xl border border-line bg-surface p-4">
            <span className="font-semibold break-words">{release.title}</span>
            <span className="text-sm text-muted">
              {[`Match ${release.score}`, typeOf(release), release.provider, size(release.size)].filter(Boolean).join(", ")}
            </span>
            {release.problem && <span className="text-sm text-warn-ink">{release.problem}</span>}
            {buttons(release, index === 0)}
          </li>
        ))}
      </ul>
    );
  return (
    <div className="overflow-x-auto rounded-xl border border-line bg-surface">
      <table className="w-full border-collapse">
        <thead>
          <tr className="border-b border-line text-left text-[13px] text-muted">
            {["Release", "Match", "Provider", "Type", "Size"].map((name) => <th key={name} scope="col" className="h-11 px-3 font-semibold">{name}</th>)}
            <th scope="col"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {releases.map((release, index) => (
            <tr key={release.url} className="border-t border-line">
              <td className="px-3 py-2.5 break-words [overflow-wrap:anywhere]">
                <span className="font-semibold">{release.title}</span>
                {release.problem && <span className="block text-sm text-warn-ink">{release.problem}</span>}
              </td>
              <td className="px-3"><Score release={release} /></td>
              <td className="px-3">{release.provider}</td>
              <td className="px-3">{typeOf(release)}</td>
              <td className="px-3 whitespace-nowrap">{size(release.size)}</td>
              <td className="px-3">{buttons(release, index === 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ReleasesPage() {
  const [address, setAddress] = useAddress();
  const wide = useWide(900);
  const client = useQueryClient();
  const toast = useToast();
  const refresh = useRefreshBooks();
  const [type, setType] = useState("");
  const [provider, setProvider] = useState("");
  const [started, setStarted] = useState<string[]>([]);
  const id = address?.bookid ?? "";
  const kind: KindName = address?.library === "AudioBook" ? "audiobook" : "ebook";
  const { data: book, error: bookError, refetch: again } = useBook(id);
  const about = { BookID: id, kind };
  const listKey = ["releases", id, kind, address?.everything ?? ""];
  const list = useQuery({
    queryKey: listKey,
    queryFn: () => read<{ releases: Release[] }>(`dataReleases?${new URLSearchParams({ ...about, everything: address?.everything ?? "" })}`),
    enabled: !!book,
    // it asks every provider, so only do that when someone wants it
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: false,
  });
  const take = useMutation({
    mutationFn: ({ url, provider, mode, size }: Release) => change("dataDownloadRelease", { ...about, url, provider, mode, size: String(size) }),
    onSuccess: (_, release) => {
      setStarted([...started, release.url]);
      toast({ text: "The release was sent to the download app.", link: { href: bookLink(id), label: "Back to the book" } });
      refresh();
    },
    onError: (error) => toast({ text: error.message, bad: true }),
  });
  const block = useMutation({
    mutationFn: ({ url, provider, title }: Release) => change("dataBlockRelease", { ...about, url, provider, title }),
    onSuccess: (_, blocked) => {
      toast({ text: "Bookbag will not take this release for this book." });
      client.setQueryData<{ releases: Release[] }>(listKey, (old) => old && {
        releases: old.releases.map((r) => (r.url === blocked.url ? { ...r, blocked: true, problem: "You blocked it" } : r)),
      });
    },
    onError: (error) => toast({ text: error.message, bad: true }),
  });

  const all = list.data?.releases ?? [];
  const options = (values: string[]) => [...new Set(values)].sort();
  const shown = all.filter((r) => (!type || typeOf(r) === type) && (!provider || r.provider === provider));
  const good = shown.filter((r) => !r.problem);
  const bad = shown.filter((r) => r.problem);
  const rows = { wide, busy: take.isPending ? take.variables.url : "", started, take: take.mutate, block: block.mutate };
  const box = "min-h-11 max-w-full rounded-lg border border-line bg-surface px-2.5 font-semibold sm:min-h-10";
  const pick = (label: string, value: string, set: (v: string) => void, names: string[]) =>
    names.length > 1 && (
      <select aria-label={label} value={value} onChange={(e) => set(e.target.value)} className={box}>
        <option value="">{label}: any</option>
        {names.map((name) => <option key={name}>{name}</option>)}
      </select>
    );
  return (
    <Shell current="Books" title="Choose a release" hideTitle page="interactiveSearch" back={{ href: id ? bookLink(id) : "books", label: book?.title ?? "Books" }}>
      {bookError && !book && <Problem error={bookError} retry={again} />}
      {address && !id && <p className="text-muted">Open this page from a book.</p>}
      {book && (
        <>
          <div className="flex items-center gap-4">
            <div className="w-14 flex-none"><Cover small title={book.title} author={book.author} src={book.cover} /></div>
            <div className="min-w-0">
              <p aria-hidden="true" className="font-display text-[28px] leading-tight font-bold">Choose a release</p>
              <p className="text-muted">{KINDS[kind].label} of {book.title} by {book.author}</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {book.formats.length > 1 && (
              <select aria-label="Format" value={KINDS[kind].library} onChange={(e) => setAddress({ library: e.target.value, everything: "" })} className={box}>
                {KIND_NAMES.map((name) => <option key={name} value={KINDS[name].library}>{KINDS[name].label}</option>)}
              </select>
            )}
            {pick("Type", type, setType, options(all.map(typeOf)))}
            {pick("Provider", provider, setProvider, options(all.map((r) => r.provider)))}
            <div className="flex flex-wrap gap-2 sm:ml-auto">
              {!address?.everything && !list.isFetching && <Button onClick={() => setAddress({ everything: "1" })}>Look in every category</Button>}
              <Button icon="refresh" disabled={list.isFetching} onClick={() => list.refetch()}>Search again</Button>
            </div>
          </div>
          {list.isFetching && <LoadingBar text="Asking your search providers. This can take a minute." />}
          {list.error && !list.isFetching && <Problem error={list.error} retry={list.refetch} />}
          {list.data && !list.isFetching && all.length === 0 && (
            <div className="rounded-xl border border-line bg-surface px-4 py-12 text-center text-muted">
              No provider has a release of this book right now. Bookbag keeps looking while the book is on the Wanted list.
            </div>
          )}
          {good.length > 0 && (
            <>
              <Heading>{plural(good.length, "release passes", "releases pass")} your filters</Heading>
              <Rows releases={good} {...rows} />
            </>
          )}
          {bad.length > 0 && (
            <>
              <Heading>{plural(bad.length, "release does", "releases do")} not pass</Heading>
              <p className="-mt-3 text-sm text-muted">Bookbag does not take these by itself, but you can.</p>
              <Rows releases={bad} {...rows} />
            </>
          )}
          {all.length > 0 && shown.length === 0 && <p className="text-muted">None of the {number(all.length)} releases match your choices above.</p>}
        </>
      )}
    </Shell>
  );
}
