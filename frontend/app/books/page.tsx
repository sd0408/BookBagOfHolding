import type { Metadata } from "next";
import { BooksPage } from "@/components/books-page";

export const metadata: Metadata = { title: "Books" };

export default function Page() {
  return <BooksPage />;
}
