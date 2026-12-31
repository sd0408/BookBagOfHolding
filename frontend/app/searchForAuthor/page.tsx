import type { Metadata } from "next";
import { SearchPage } from "@/components/search-page";

export const metadata: Metadata = { title: "Add a book" };

export default function Page() {
  return <SearchPage page="searchForAuthor" />;
}
