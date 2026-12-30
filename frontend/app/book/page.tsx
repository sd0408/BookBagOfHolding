import type { Metadata } from "next";
import { BookPage } from "@/components/book-page";

export const metadata: Metadata = { title: "Book" };

export default function Page() {
  return <BookPage />;
}
