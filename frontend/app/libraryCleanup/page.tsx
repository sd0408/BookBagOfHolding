import type { Metadata } from "next";
import { LibraryCleanupPage } from "@/components/library-cleanup-page";

export const metadata: Metadata = { title: "Library cleanup" };

export default function Page() {
  return <LibraryCleanupPage />;
}
