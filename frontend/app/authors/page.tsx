import type { Metadata } from "next";
import { AuthorsPage } from "@/components/authors-page";

export const metadata: Metadata = { title: "Authors" };

export default function Page() {
  return <AuthorsPage />;
}
