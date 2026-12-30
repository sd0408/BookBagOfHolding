import type { Metadata } from "next";
import { EditBookPage } from "@/components/edit-book-page";

export const metadata: Metadata = { title: "Edit book details" };

export default function Page() {
  return <EditBookPage />;
}
