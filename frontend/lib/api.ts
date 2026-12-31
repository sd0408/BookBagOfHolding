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

export const change = <T>(name: string, values: Record<string, string> | FormData) =>
  request<T>(name, { method: "POST", body: values instanceof FormData ? values : new URLSearchParams(values) });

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
  /** Authors and books that wait for a book source */
  lookups: number;
  /** What this person asked for, or for a manager what friends asked for, and isn't there yet */
  requests: number;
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

export type KindName = "ebook" | "audiobook";
export type State = "have" | "wanted" | "downloading" | "skipped" | "ignored";
export type LastSearch = { time: number; result: "downloaded" | "failed" | "rejected" | "nothing"; found: number };

export type Book = {
  id: string;
  title: string;
  subtitle: string;
  author: string;
  authorId: string;
  cover: string;
  released: string;
  rating: number;
  pages: number;
  language: string;
  genre: string;
  series: string;
  added: string;
  /** Only the kinds that this person may see */
  states: Partial<Record<KindName, State>>;
  /** Its place in the series that is shown */
  number?: string;
};
export type BookList = { total: number; books: Book[] };
export type SavedView = { name: string; query: string };
export type BookChoices = {
  counts: { library: number; wanted: number; all: number };
  languages: string[];
  genres: string[];
  views: SavedView[];
};

export type Format = {
  kind: KindName;
  state: State;
  searching: boolean;
  added: string;
  /** The types of an eBook, or the names of the parts of an audiobook */
  files: string[];
  path: string;
  lastSearch: LastSearch | null;
};
export type BookEvent = { date: string; kind: KindName; title: string; provider: string; status: string; reason: string };
export type BookDetail = Omit<Book, "states" | "added" | "series"> & {
  publisher: string;
  isbn: string;
  link: string;
  description: string;
  series: { id: number; name: string; number: string }[];
  seriesDisplay: string;
  reading: "" | "toread" | "read";
  formats: Format[];
  history: BookEvent[];
};

export type WantedBook = Pick<Book, "id" | "title" | "author" | "authorId" | "cover" | "released"> & {
  kind: KindName;
  state: State;
  searching: boolean;
  lastSearch: LastSearch | null;
};
export type WantedList = {
  total: number;
  counts: Partial<Record<KindName, number>>;
  /** In how many seconds the next scheduled search starts */
  nextSearch: number | null;
  searchingAll: boolean;
  providers: boolean;
  books: WantedBook[];
};

export type Release = {
  title: string;
  provider: string;
  mode: string;
  url: string;
  size: number;
  date: string;
  score: number;
  /** Why Bookbag would not take it by itself, or empty */
  problem: string;
  blocked: boolean;
};

export type BookEdit = {
  title: string;
  subtitle: string;
  author: string;
  released: string;
  series: string;
  number: string;
  genre: string;
  language: string;
  description: string;
  keep: boolean;
  cover: string;
  authors: string[];
  allSeries: string[];
};
export type OtherCover = { source: string; label: string; link: string };

export type AuthorState = "following" | "paused" | "ignored";
export type KindCount = { have: number; wanted: number; missing: number };
export type AuthorRow = {
  id: string;
  name: string;
  image: string;
  state: AuthorState;
  loading: boolean;
  /** Without the ignored ones */
  books: number;
  kinds: Partial<Record<KindName, KindCount>>;
};
export type AuthorView = "following" | "paused" | "nothing" | "all" | "ignored";
export type AuthorList = { total: number; counts: Record<AuthorView, number>; authors: AuthorRow[] };

export type AuthorDetail = {
  id: string;
  name: string;
  image: string;
  state: AuthorState;
  born: string;
  died: string;
  neverLoaded: boolean;
  /** Their books are being looked up, or wait for that */
  loading: { running: boolean; ahead: number; reason: string } | null;
  notice: { title: string; text: string } | null;
  counts: Record<"all" | "library" | "wanted" | "skipped" | "ignored", number>;
  kinds: Partial<Record<KindName, KindCount & { new: { wanted: boolean; own: boolean } }>>;
  series: number;
};
export type AuthorEdit = {
  name: string;
  born: string;
  died: string;
  image: string;
  keep: boolean;
  new: Partial<Record<KindName, "" | "wanted" | "skipped">>;
};
export type Series = { id: number; name: string; books: Book[] };

export type Sources = { sources: { name: string; label: string }[]; first: string };
export type FoundAuthor = { name: string; knownFor: string[]; id: string };
export type FoundBook = Pick<Book, "id" | "title" | "subtitle" | "author" | "released" | "cover" | "states"> & {
  known: boolean;
  /** Empty for an author whose books are not in Bookbag */
  authorId: string;
};
export type LibraryMatches = { books: Book[]; total: number; authors: { id: string; name: string; image: string; books: number }[] };

export type RequestState = "lookup" | "unknown" | "wanted" | "searching" | "downloading" | "ready" | "stopped";
export type BookRequest = {
  id: number;
  /** Empty while the book is being looked up */
  bookId: string;
  title: string;
  author: string;
  cover: string;
  kind: KindName;
  state: RequestState;
  time: number;
  by: string;
  lastSearch: LastSearch | null;
};
export type RequestList = { total: number; providers: boolean; requests: BookRequest[] };

type ListedAuthor = { name: string; authorid: string; books?: number };
export type ListStatus = {
  running: boolean;
  stopping: boolean;
  total: number;
  processed: number;
  current: string;
  added: ListedAuthor[];
  existing: ListedAuthor[];
  waiting: ListedAuthor[];
  not_found: string[];
  stopped: string[];
  notice: string;
  books_added: number;
  audio_wanted: number;
  ebook_wanted: number;
  error: string;
};
export type CsvRow = {
  title: string;
  author: string;
  isbn: string;
  match: { id: string; title: string; author: string; states: Partial<Record<KindName, State>> } | null;
};

/** What every list of Activity says about a release */
type Activity = {
  id: number;
  /** Empty for a book that is not in Bookbag any more */
  bookId: string;
  title: string;
  author: string;
  cover: string;
  kind: KindName;
  release: string;
  provider: string;
  date: string;
};
export type RunningDownload = Activity & { app: string };
export type RunningList = { total: number; providers: boolean; downloads: RunningDownload[] };
/** In percent, or null when the download app does not say */
export type Progress = { progress: Record<string, number | null>; total: number };

export type DownloadResult = "running" | "failed" | "finished";
export type PastDownload = Activity & {
  app: string;
  size: number;
  result: DownloadResult;
  /** Where the file went, or why it failed */
  note: string;
  /** Someone can try another release instead */
  again: boolean;
};
export type DownloadHistory = { total: number; providers: { id: string; name: string }[]; downloads: PastDownload[] };

export type BlockedRelease = Activity & {
  reason: string;
  onlyThisBook: boolean;
  /** The settings can switch off what blocked it */
  works: boolean;
};
export type BlockedList = { total: number; reasons: { id: string; name: string }[]; releases: BlockedRelease[] };

export type Lookup = {
  id: number;
  type: string;
  what: string;
  title: string;
  /** The ID of an author or a book that Bookbag has */
  key: string;
  by: string;
  status: string;
  reason: string;
  tries: number;
  next: number;
  retry: boolean;
  front: boolean;
  cancel: boolean;
};
export type LookupList = { total: number; lookups: Lookup[]; hold: string; canEndHold: boolean; hardcoverLeft: number | null };
