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
  /** What the review is about */
  waiting: { duplicates?: number; files?: number };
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
  /** Wanted, but Bookbag does not search for it by itself any more */
  stopped: boolean;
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
  stopped: boolean;
};
export type WantedList = {
  total: number;
  counts: Partial<Record<KindName, number>>;
  providers: boolean;
  books: WantedBook[];
};

/** What a search for all does. The others wait, because Bookbag searched for them not long ago */
export type AllStarted = { started: number; waiting: number };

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
/** A book that Bookbag searches for, or that it searched for */
export type BookSearch = {
  id: number;
  bookId: string;
  title: string;
  author: string;
  cover: string;
  kind: KindName;
  due: number;
  asked: boolean;
  failures: number;
  /** An older version searched for it. An admin decides whether Bookbag searches again */
  held: boolean;
  searching: boolean;
  lastSearch: LastSearch | null;
};
export type SearchList = { total: number; searches: BookSearch[] };
export type Indexer = {
  id: string;
  name: string;
  used: number;
  limit: number;
  /** False when the limit is a guess */
  known: boolean;
  /** How many requests Bookbag may use by itself */
  may: number;
  downloads: number;
  maxDownloads: number;
  setLimit: number;
  setDownloads: number;
  /** Until when Bookbag leaves it alone, or 0 */
  waits: number;
  why: string;
};
/** The wanted books that were searched for without a result, and how many others there are */
export type Searched = Partial<Record<KindName, {
  count: number;
  /** Releases existed, but none was suitable */
  rejected: number;
  /** Searched by an older version, which didn't write down whether the indexers answered */
  old: number;
  others: number;
}>>;
export type SearchStatus = {
  now: (Pick<BookSearch, "bookId" | "title" | "author" | "cover" | "kind"> & { id: string })[];
  run: { started: number; total: number; done: number } | null;
  counts: { next: number; later: number; stopped: number; done: number };
  why: "" | "none" | "feeds" | "paused" | "off" | "limits";
  until: number;
  today: number;
  foundToday: number;
  aDay: number;
  indexers: Indexer[];
  held: number;
  pace: { share: number; assumed: number; min: number; max: number; tries: number };
};

export type LookupList = { total: number; lookups: Lookup[]; hold: string; canEndHold: boolean; hardcoverLeft: number | null };

type Edition = { id: string; title: string; subtitle: string; released: string; isbn: string; cover: string; link: string };
/** Whether a book that a source found is the same as one of ours */
export type Question = {
  id: number;
  reason: string;
  author: string;
  source: string;
  ours: Edition & { states: Partial<Record<KindName, State>> };
  theirs: Edition;
};
export type QuestionList = { total: number; questions: Question[] };

export type LooseFile = {
  id: string;
  name: string;
  folder: string;
  /** What the scan read in the file or in its name */
  title: string;
  author: string;
  size: number;
  kind: KindName;
  match: { id: string; title: string } | null;
};
export type FileList = { total: number; files: LooseFile[]; trying: { running: boolean; done: number; total: number; matched: number } };
export type FileChoice = Pick<Book, "id" | "title" | "author" | "cover" | "released" | "states">;

export type Scan = {
  kind: KindName;
  folder: string;
  running: boolean;
  stopping: boolean;
  /** Why a scan makes no sense now */
  problem: string;
  /** In folders, which are usually authors */
  done: number;
  total: number;
  new: number;
  /** About the last scan since Bookbag started, or 0 */
  finished: number;
  result: "" | "finished" | "stopped" | "failed";
};
export type UpdateStep = "" | "check" | "checked" | "update" | "updated";
export type Maintenance = {
  /** When Bookbag started, which changes with a restart */
  started: number;
  supervised: boolean;
  processing: boolean;
  /** Whether Bookbag looks for missing covers and portraits */
  pictures: boolean;
  scans: Scan[];
  /** Only for admins */
  update?: { step: UpdateStep; paused: boolean; done: number; total: number };
};

export type ReportRow = {
  id: string;
  /** Empty in a list of authors */
  bookId: string;
  authorId: string;
  title: string;
  author: string;
  /** What the source calls it */
  found: string;
  note: string;
  keep: boolean;
};
export type LibraryUpdate = {
  step: UpdateStep;
  paused: boolean;
  source: string;
  /** Why it can not start */
  problem: string;
  /** Why it is waiting */
  reason: string;
  held: boolean;
  backup: string;
  authors: number;
  done: number;
  failed: number;
  books: { matched: number; uncertain: number; unmatched: number };
  library: { authors: number; books: number };
  estimate: string;
  rows: ReportRow[];
  total: number;
};
export type CleanupGroup = "missing" | "author" | "chosen" | "similar" | "file";
export type Cleanup = {
  step: "" | "check" | "delete" | "undo";
  done: number;
  /** Of how many books, while it runs */
  steps: number;
  total: number;
  message: string;
  error: string;
  problem: string;
  source: string;
  checked: number;
  groups: Record<CleanupGroup, number>;
  kept: Record<CleanupGroup, number>;
  /** How many books an undo would bring back */
  undo: number;
  backup: string;
  rows: ReportRow[];
};
