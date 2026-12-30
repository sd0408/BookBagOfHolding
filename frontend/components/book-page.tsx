"use client";

import { useEffect } from "react";
import { BookDetails, useBook } from "@/components/book-details";
import { Shell } from "@/components/shell";
import { useAddress } from "@/lib/hooks";

export function BookPage() {
  const [address] = useAddress();
  const id = address?.BookID ?? "";
  const { data: book } = useBook(id);
  useEffect(() => {
    if (book) document.title = `${book.title} - Bookbag of Holding`;
  }, [book]);
  return (
    <Shell current="Books" title={book?.title ?? "Book"} hideTitle back={{ href: "books", label: "Books" }}>
      {address && <BookDetails id={id || "?"} />}
    </Shell>
  );
}
