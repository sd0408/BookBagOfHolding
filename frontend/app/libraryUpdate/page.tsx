import type { Metadata } from "next";
import { LibraryUpdatePage } from "@/components/library-update-page";

export const metadata: Metadata = { title: "Library update" };

export default function Page() {
  return <LibraryUpdatePage />;
}
