// All addresses are relative, like the links, so that Bookbag can run under a path such as /bookbag.
// See bookbagofholding/web/data.py for the other side.

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(name: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    // without this header a refusal is a redirect to the sign-in page, and a change is refused
    response = await fetch(name, { ...init, headers: { "X-Requested-With": "XMLHttpRequest" } });
  } catch {
    throw new ApiError("Bookbag does not answer. Check that it is running, and try again.", 0);
  }
  if (response.status === 401) {
    window.location.reload(); // home is the only page that shows the sign-in form, and the others go there
    throw new ApiError("Please sign in again.", 401);
  }
  const body = await response.json().catch(() => null);
  if (!response.ok || body === null) {
    throw new ApiError(body?.message ?? "Bookbag could not do this. The log says more.", response.status);
  }
  return body as T;
}

export const read = <T>(name: string) => request<T>(name);

export const change = <T>(name: string, values: Record<string, string>) =>
  request<T>(name, { method: "POST", body: new URLSearchParams(values) });

export type Session = {
  name: string;
  role: string;
  admin: boolean;
  permissions: string[];
  audio: boolean;
  accounts: boolean;
  signOut: boolean;
  scanning: boolean;
  review: number;
  downloads: number;
};

export type Notice = { title: string; text: string; link: string; action: string };
export type ShelfBook = {
  id: string;
  title: string;
  author: string;
  authorId: string;
  cover: string;
  added: string;
  kinds: ("ebook" | "audiobook")[];
};
export type Count = { have: number; wanted: number };

export type Home = {
  waiting: { duplicates?: number; files?: number };
  notices: Notice[];
  justAdded: ShelfBook[];
  formats: { ebooks?: Count; audiobooks?: Count };
  authors: { total: number; paused: number } | null;
  lookups: number;
  hardcoverLeft: number | null;
};

export type Download = { id: number; title: string; kind: string; app: string; progress: number | null };
export type Downloads = { downloads: Download[]; total: number };

export type PageSwitch = { name: string; title: string; new: boolean; ready: boolean };
export type PageSwitches = { pages: PageSwitch[] };
