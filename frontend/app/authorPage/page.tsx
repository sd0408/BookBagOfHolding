import type { Metadata } from "next";
import { AuthorPage } from "@/components/author-page";

export const metadata: Metadata = { title: "Author" };

export default function Page() {
  return <AuthorPage />;
}
