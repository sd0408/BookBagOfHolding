"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { GetMissing } from "@/components/author-actions";
import { Cards, Table, useBookRows } from "@/components/book-list";
import { owned } from "@/components/authors-page";
import { Shell } from "@/components/shell";
import { Button, Loading, Problem, TextLink } from "@/components/ui";
import { read, type Book, type KindCount, type KindName, type Series } from "@/lib/api";
import { authorLink, KIND_NAMES, plural, rights } from "@/lib/books";
import { useAddress, useWide } from "@/lib/hooks";
import { useSession } from "@/lib/session";

export function seriesCounts(books: Book[]) {
  const counts: Partial<Record<KindName, KindCount>> = {};
  for (const kind of KIND_NAMES) {
    const states = books.map((book) => book.states[kind]).filter((state) => !!state);
    if (!states.length) continue;
    const count = (...wanted: string[]) => states.filter((state) => wanted.includes(state)).length;
    counts[kind] = { have: count("have"), wanted: count("wanted", "downloading"), missing: count("skipped", "wanted") };
  }
  return counts;
}

/** The books of a series in their order, with a button for the missing ones */
export function SeriesBooks({ series, author, link }: { series: Series; author?: boolean; link?: string }) {
  const { data: session } = useSession();
  const wide = useWide(768);
  const may = rights(session);
  const rows = useBookRows(may);
  const [getting, setGetting] = useState(false);
  const counts = seriesCounts(series.books);
  const missing = Object.values(counts).some((count) => count.missing);
  const authors = [...new Map(series.books.map((book) => [book.authorId, book.author]))];
  return (
    <section aria-label={series.name} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          {link && <h2 className="font-display text-xl font-bold"><a href={link} className="hover:underline">{series.name}</a></h2>}
          <p className="text-muted">
            {plural(series.books.length, "book")}
            {author && authors.length < 4 && authors.map(([id, name], i) => (
              <span key={id}>{i ? " and " : " by "}<TextLink href={authorLink(id)}>{name}</TextLink></span>
            ))}
            {owned(counts) ? `. In the library: ${owned(counts)}.` : ". None of them are in the library yet."}
          </p>
        </div>
        {may.get && missing && <Button kind={link ? "plain" : "primary"} icon="plus" onClick={() => setGetting(true)}>{may.verb} the missing books</Button>}
      </div>
      {rows.bar}
      {wide ? <Table {...rows.row} books={series.books} columns={["cover", ...(authors.length > 1 ? (["author"] as const) : []), "released", ...KIND_NAMES.filter((kind) => counts[kind])]} />
        : <Cards {...rows.row} books={series.books} />}
      {rows.dialog}
      {getting && <GetMissing verb={may.verb} series={series} counts={counts} onClose={() => setGetting(false)} />}
    </section>
  );
}

export function SeriesPage() {
  const [address] = useAddress();
  const id = address?.seriesid ?? "";
  const { data: series, error, refetch } = useQuery({
    queryKey: ["series", id],
    queryFn: () => read<Series>(`dataSeries?SeriesID=${encodeURIComponent(id)}`),
    enabled: !!address,
  });
  useEffect(() => {
    if (series) document.title = `${series.name} - Bookbag of Holding`;
  }, [series]);
  return (
    <Shell current="Books" title={series?.name ?? "Series"} back={{ href: "books", label: "Books" }}>
      {error && !series && <Problem error={error} retry={refetch} />}
      {!series && !error && <Loading className="h-72" />}
      {series && <SeriesBooks series={series} author />}
    </Shell>
  );
}
