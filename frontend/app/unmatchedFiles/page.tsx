import type { Metadata } from "next";
import { FilesPage } from "@/components/files-page";

export const metadata: Metadata = { title: "Files without a book" };

export default function Page() {
  return <FilesPage />;
}
