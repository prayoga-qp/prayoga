// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The PRAYOGA API: typed calls, error handling (limits), uploads and live job progress.

export type Limits = Record<string, boolean | number | string>;

export interface Usage {
  projects: number;          // the projects that count against the plan (not illustrative copies, not snapshots)
  projects_owned?: number;   // every project the user owns
  files: number;
  storage_mb: number;
  jobs_active: number;
  jobs_today: number;
  cpu_hours_month: number;
}

export interface Me {
  id: number;
  email: string;
  name: string;
  role: "user" | "admin";      // the site role: "admin" is a site admin (group admins: groups[].group_admin)
  status: "pending" | "active" | "disabled";
  plan: string;
  plan_name: string;
  overrides: Limits;
  limits: Limits;
  usage: Usage;
  unread_notifications: number;
  created_at: string;
  last_login: string | null;
  organization?: string;      // from the registration form (Keycloak): "Organization(s) affiliated with"
  country?: string;
  is_teacher?: boolean;       // may make classes (an admin grants it)
  is_study_coordinator?: boolean;   // collects the study's consent in the classes an admin assigns (A7d)
  email_notices?: boolean;    // class notices also by e-mail (when the server sends mail)
  examples_hidden?: boolean;  // a student in an open class: illustrative projects and copies of them are hidden
  examples_granted?: string[];  // ... except these (grants)
  examples_group_allowed?: string[];  // an edu site: what the user's groups allow (open once nothing else closes them)
  examples_block?: ("site" | "account" | "class")[];  // why they are hidden: an edu site (G7), the account switch, an open class
  groups?: UserGroup[];       // the user's groups and roles there (G3)
  // the group whose values of the plan apply (G8; null: the site's) - its own values or not, and its pool
  plan_group?: { id: string; name: string; own_values: boolean;
    pool: { caps: Record<string, number>; usage: Record<string, number> } | null } | null;
}

/** A user's membership of a group (G3): status, student-only, and the roles there. */
export interface UserGroup {
  id: string; name: string; kind: string; status: "active" | "pending"; student_only: boolean;
  group_admin: boolean; teacher: boolean; study_coordinator: boolean;
}

export interface LimitSpec {
  key: string;
  label: string;
  kind: "bool" | "int" | "float" | "choice";
  unit: string;
  help: string;
  choices: string[];
  product: string;
  fallback: boolean | number | string;
  plans: Record<string, boolean | number | string>;
}

export interface Registry {
  limits: LimitSpec[];
  products: { key: string; name: string }[];
  job_kinds: { key: string; product: string; label: string }[];
}

export interface Project {
  id: string;
  product: string;
  name: string;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  file_count?: number;          // in the project list
  settings_version?: number;    // the saved set-up's version: sent back with a save (a stale save gets 409)
  my_role?: ProjectRole | null; // in the project list and the project: owner / editor / viewer (null: an admin's view)
  owner_name?: string | null;   // in the project list, for projects shared with the user
  assignment_id?: string | null; // a student's copy of an assignment, or a submitted snapshot of one
  frozen_at?: string | null;     // a submitted snapshot: read-only
}

export type ProjectRole = "owner" | "editor" | "viewer";
export type ProjectAction = "view" | "download" | "export" | "upload" | "edit_settings" | "run" | "cancel" | "delete_input"
  | "delete_result" | "rename" | "delete_project" | "manage_members" | "read_secrets";

export interface Member {
  user_id: number;
  name: string;
  email?: string;               // for the owner only
  role: ProjectRole;
  status: "active" | "invited";
  created_at: string;
  accepted_at: string | null;
}

export interface Invitation {
  project_id: string;
  project: string;
  product: string;
  role: ProjectRole;
  invited_by: string | null;
  created_at: string;
  hidden?: boolean;            // a copy of an illustrative project hidden from the invitee (a class, the account switch)
  hidden_reason?: string;      // "hidden while you're a student in “…”"
}

export interface StoredFile {
  id: string;
  project_id: string | null;
  job_id: string | null;
  owner_id?: number;                   // who uploaded it, or whose job made it
  kind: "input" | "result" | "copy";   // "copy": of another project's files (a DFT run imported into SKFitter)
  name: string;
  size: number;
  content_type: string;
  status: "pending" | "ready";
  created_at: string;
  expires_at?: string;
}

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface Job {
  id: string;
  kind: string;
  product: string;
  project_id: string | null;
  status: JobStatus;
  progress: number;
  message: string;
  metric: number | null;
  error: string;
  queue: string;
  time_limit_s: number;
  cpu_seconds: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  owner_id: number;
  params?: Record<string, unknown>;
  result?: Record<string, any> | null;
  log?: string;
  queue_position?: number | null;     // a queued job of a one-at-a-time queue (Quantum ESPRESSO): 1 = next
  figures_possible?: boolean;
  started_by?: string | null;         // in a project's job list: who started it (shared projects)         // a finished run without figures whose stored results allow them ("Make figures")
}

export interface ProjectDetail extends Project {
  files: StoredFile[];
  jobs: Job[];
  limits?: Limits;                  // an illustrative project run with Advanced resources: the limits for its work
  advanced_resources?: boolean;
  can?: Partial<Record<ProjectAction, boolean>>;   // what the user may do here (missing: an older server - all)
  submission?: SnapshotInfo | null;                // a submitted snapshot: who, when, which (classes)
  // a student's copy or a submission: its class and assignment (the trail Classes › <class> › <assignment>)
  assignment_trail?: { class_id: string; class_title: string; assignment_id: string; assignment_title: string };
}

/** A submitted snapshot's header (GET /projects/<id> of a snapshot). The e-mail for the class's staff only. */
export interface SnapshotInfo {
  submission_id?: number;
  assignment_id: string;
  assignment: string;
  class_id: string;
  class_title: string;
  student_id: number;
  student: string;
  email?: string;
  mine: boolean;
  submitted_at: string;
  n: number;
  m: number;
  late: boolean;
  due_at: string | null;
  note: string;
  student_removed: boolean;
  roll_number?: string;      // the student's roll number in the class (the print's cover)
  copy_id: string | null;
  title: string;
  others: { project_id: string; n: number; submitted_at: string; late: boolean }[];
  answers?: SubmittedAnswer[] | null;
  runs?: Run[] | null;
  // the marking guides ({question id: guide}): the staff always; the student as the assignment's setting allows
  marking_guides?: Record<string, string>;
  guides_to_students?: GuidesToStudents;
  guides_shown_to_students?: boolean;
}

export interface AccessRequest {
  id: number;
  user_id: number;
  user_email: string | null;
  limit_key: string;
  requested_value: string | null;
  message: string;
  status: "open" | "approved" | "rejected";
  created_at: string;
  decided_at: string | null;
  decision_note: string;
}

export interface Notice {
  id: number;
  kind: string;
  title: string;
  body: string;
  created_at: string;
  read: boolean;
  link?: string | null;        // where to act (an app path)
  ref?: string | null;         // an invitation's project id
  invitation?: "pending" | "hidden" | "done";
  hidden_reason?: string;
}

export interface Plan {
  key: string;
  name: string;
  description: string;
  limits: Limits;
  users?: number;
}

export interface AdminUser extends Omit<Me, "limits" | "unread_notifications"> {
  limits?: Limits;
  examples_closed?: boolean;   // the account switch "Illustrative projects: closed"
  student_signup?: boolean;    // ticked "I'm joining PRAYOGA as a student in a course" at registration
}

/** A plan limit a request would exceed (the server's 403/422 body and the forms' live checks). */
export interface LimitInfo {
  detail: string;
  limit: string;
  allowed: number;
  requested: number;
}

export const ACTIVE: JobStatus[] = ["queued", "running"];

/** An error from the API. A refused request because of a plan limit carries ``limit`` (the limit key). */
export class ApiError extends Error {
  status: number;
  limit?: string;
  allowed?: unknown;
  requested?: unknown;

  constructor(status: number, body: any) {
    super(ApiError.message(status, body));
    this.status = status;
    if (body && typeof body === "object" && body.limit) {
      this.limit = body.limit;
      this.allowed = body.allowed;
      this.requested = body.requested;
    }
  }

  static message(status: number, body: any): string {
    const d = body && typeof body === "object" ? body.detail : body;
    if (typeof d === "string" && d) return d;
    if (d && typeof d === "object" && typeof d.message === "string" && d.message) return d.message;
    if (Array.isArray(d) && d.length) {
      // FastAPI validation errors
      return d.map((e: any) => `${(e.loc || []).filter((x: any) => x !== "body").join(".")}: ${e.msg}`).join("; ");
    }
    if (status === 0) return "The server cannot be reached. Check your connection.";
    return `Request failed (${status}).`;
  }

  get isLimit(): boolean {
    return this.status === 403 && !!this.limit;
  }
}

type TokenSource = () => Promise<string | null>;
let tokenSource: TokenSource = async () => null;
let onUnauthorized: () => void = () => {};

export function configureApi(source: TokenSource, unauthorized: () => void) {
  tokenSource = source;
  onUnauthorized = unauthorized;
}

export const API = "/api";

async function headers(extra?: Record<string, string>): Promise<Record<string, string>> {
  const token = await tokenSource();
  return { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(extra ?? {}) };
}

async function parse(res: Response): Promise<any> {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

export async function request<T = any>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API + path, {
      method,
      headers: await headers(body === undefined ? undefined : { "Content-Type": "application/json" }),
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, null);
  }
  const data = await parse(res);
  if (res.status === 401) onUnauthorized();
  if (!res.ok) throw new ApiError(res.status, data);
  return data as T;
}

/** A file sent as a form (multipart, field "file"): course packages (G9c). */
export async function postFile<T = any>(path: string, file: File | Blob, name = "upload"): Promise<T> {
  const form = new FormData();
  form.append("file", file, (file as File).name ?? name);
  let res: Response;
  try {
    res = await fetch(API + path, { method: "POST", headers: await headers(), body: form });
  } catch {
    throw new ApiError(0, null);
  }
  const data = await parse(res);
  if (res.status === 401) onUnauthorized();
  if (!res.ok) throw new ApiError(res.status, data);
  return data as T;
}

export const get = <T = any>(path: string) => request<T>("GET", path);
export const post = <T = any>(path: string, body?: unknown) => request<T>("POST", path, body ?? {});
export const patch = <T = any>(path: string, body: unknown) => request<T>("PATCH", path, body);
export const put = <T = any>(path: string, body: unknown) => request<T>("PUT", path, body);
export const del = <T = any>(path: string) => request<T>("DELETE", path);

/** The contents of a file the API serves (or redirects to), e.g. to show a stored plot. */
export async function fileBlob(path: string): Promise<Blob> {
  const res = await fetch(API + path, { headers: await headers() });
  if (!res.ok) throw new ApiError(res.status, await parse(res));
  return res.blob();
}

/** Download what a POST answers (a file made on request): saves it under ``filename``. */
export async function downloadPost(path: string, body: unknown, filename: string) {
  const res = await fetch(API + path, { method: "POST", headers: await headers({ "Content-Type": "application/json" }),
    body: JSON.stringify(body) });
  if (!res.ok) throw new ApiError(res.status, await parse(res));
  saveBlob(await res.blob(), filename);
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Download a file the API serves (or redirects to): saves it under ``filename``. */
export async function download(path: string, filename: string) {
  const res = await fetch(API + path, { headers: await headers() });
  if (!res.ok) throw new ApiError(res.status, await parse(res));
  saveBlob(await res.blob(), filename);
}

// -- uploads: reserve (limits are checked) -> send to storage -> complete ----------------------------------------
export interface UploadLink {
  method: "PUT" | "POST";
  url: string;
  headers?: Record<string, string>;
  fields?: Record<string, string>;
}

export function sendToStorage(link: UploadLink, file: Blob, onProgress?: (fraction: number) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open(link.method, link.url);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve();
      else {
        let body: any = xhr.responseText;
        try {
          body = JSON.parse(xhr.responseText);
        } catch {
          /* S3 answers XML */
        }
        reject(new ApiError(xhr.status, xhr.status === 413 ? "The file is larger than allowed." : body));
      }
    };
    xhr.onerror = () => reject(new ApiError(0, null));
    if (link.method === "POST") {
      const form = new FormData();
      Object.entries(link.fields ?? {}).forEach(([k, v]) => form.append(k, v));
      form.append("file", file);
      xhr.send(form);
    } else {
      Object.entries(link.headers ?? {}).forEach(([k, v]) => xhr.setRequestHeader(k, v));
      xhr.send(file);
    }
  });
}

/** Files above this go in parts (resumable): the server says the part size. */
export const PARTS_ABOVE = 64 * 1024 * 1024;
export const PART_RETRIES = 5;
export const PART_PARALLEL = 3;

export interface PartsInfo {
  method: "parts";
  part_size: number;
  count: number;
  received: Record<string, number>;
}

export interface UploadOptions {
  /** extra fields of the reservation (e.g. purpose) */
  extra?: Record<string, unknown>;
  /** milliseconds before retry i (tests make it 0) */
  backoff?: (attempt: number) => number;
  /** the transfer of one link (tests replace it) */
  send?: typeof sendToStorage;
}

function resumeKey(projectId: string, file: File): string {
  return `prayoga.upload.${projectId}.${file.name}.${file.size}.${file.lastModified}`;
}

function remembered(key: string): string | null {
  try {
    return globalThis.localStorage?.getItem(key) ?? null;
  } catch {
    return null;
  }
}

function remember(key: string, value: string | null) {
  try {
    if (value === null) globalThis.localStorage?.removeItem(key);
    else globalThis.localStorage?.setItem(key, value);
  } catch {
    /* no storage: no resume after a reload, the upload still works */
  }
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Reserve (limits are checked) -> send to storage -> complete. Files above PARTS_ABOVE go in parts, PART_PARALLEL
 *  at a time, each retried PART_RETRIES times; the file id is remembered in the browser, so the same file chosen
 *  again (after a lost connection or a reload) sends only the parts that are missing. */
export async function uploadFile(projectId: string, file: File, onProgress?: (f: number) => void,
                                 opts: UploadOptions = {}): Promise<StoredFile> {
  const contentType = file.type || "application/octet-stream";
  if (file.size <= PARTS_ABOVE) {
    const start = await post<{ file: StoredFile; upload: UploadLink }>(`/projects/${projectId}/files`, {
      name: file.name,
      size: file.size,
      content_type: contentType,
      ...opts.extra,
    });
    await sendToStorage(start.upload, file, onProgress);
    return post<StoredFile>(`/files/${start.file.id}/complete`);
  }
  const key = resumeKey(projectId, file);
  let fileId = remembered(key);
  let info: PartsInfo | null = null;
  if (fileId) {
    try {
      info = await get<PartsInfo>(`/files/${fileId}/parts`);
    } catch {
      info = null;                                        // gone (cleaned up, completed, another account): start again
    }
  }
  if (!info) {
    const start = await post<{ file: StoredFile; upload: PartsInfo }>(`/projects/${projectId}/files`, {
      name: file.name,
      size: file.size,
      content_type: contentType,
      parts: true,
      ...opts.extra,
    });
    fileId = start.file.id;
    info = start.upload;
    remember(key, fileId);
  }
  await sendParts(fileId!, file, info, onProgress, opts.backoff, opts.send);
  const done = await post<StoredFile>(`/files/${fileId}/complete`);
  remember(key, null);
  return done;
}

/** The parts of ``info`` that have not arrived, PART_PARALLEL at a time, each retried; progress over all bytes. */
export async function sendParts(fileId: string, file: Blob, info: PartsInfo, onProgress?: (f: number) => void,
                                backoff: (attempt: number) => number = (i) => 1000 * 2 ** i,
                                send: typeof sendToStorage = sendToStorage): Promise<void> {
  const size = (n: number) => Math.min(info.part_size, file.size - (n - 1) * info.part_size);
  const todo: number[] = [];
  let done = 0;
  for (let n = 1; n <= info.count; n++) {
    if (info.received[String(n)] === size(n)) done += size(n);
    else todo.push(n);
  }
  const inflight = new Map<number, number>();
  const report = () => onProgress?.((done + [...inflight.values()].reduce((a, b) => a + b, 0)) / file.size);
  report();
  const one = async (n: number) => {
    const blob = file.slice((n - 1) * info.part_size, (n - 1) * info.part_size + size(n));
    for (let attempt = 0; ; attempt++) {
      try {
        const link = await post<UploadLink>(`/files/${fileId}/parts/${n}`);
        await send(link, blob, (f) => {
          inflight.set(n, f * blob.size);
          report();
        });
        inflight.delete(n);
        done += blob.size;
        report();
        return;
      } catch (err) {
        inflight.delete(n);
        if (attempt + 1 >= PART_RETRIES || (err instanceof ApiError && [401, 403, 404, 409, 413].includes(err.status)))
          throw err;
        await sleep(backoff(attempt));
      }
    }
  };
  const queue = [...todo];
  await Promise.all(Array.from({ length: Math.min(PART_PARALLEL, queue.length) }, async () => {
    for (let n = queue.shift(); n !== undefined; n = queue.shift()) await one(n);
  }));
}

// -- live job progress: Server-Sent Events read with fetch (EventSource cannot send the login token) -------------
export function parseSSE(buffer: string): { events: { event: string; data: string }[]; rest: string } {
  const events: { event: string; data: string }[] = [];
  const blocks = buffer.split(/\r?\n\r?\n/);
  const rest = blocks.pop() ?? "";
  for (const block of blocks) {
    let event = "message";
    const data: string[] = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith(":")) continue;
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
    }
    if (data.length) events.push({ event, data: data.join("\n") });
  }
  return { events, rest };
}

export async function followJob(jobId: string, onUpdate: (job: Job) => void, signal: AbortSignal): Promise<void> {
  const res = await fetch(`${API}/jobs/${jobId}/events`, { headers: await headers(), signal });
  if (!res.ok || !res.body) throw new ApiError(res.status, await parse(res));
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const { events, rest } = parseSSE(buffer);
    buffer = rest;
    for (const e of events) if (e.event === "job") onUpdate(JSON.parse(e.data));
  }
}

// -- formatting -----------------------------------------------------------------------------------------------
export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 ** 3).toFixed(2)} GB`;
}

/** The server stores every time in UTC; some answers send it without a zone ("2027-01-02T05:29:00"), which the browser
 *  would read as local time - the Wannier page showed one moment as 10:59 pm and 05:29 pm. Such a time is read as UTC. */
export function parseServerTime(iso: string): Date {
  return new Date(/T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(iso) ? `${iso}Z` : iso);
}

export function formatDate(iso: string | null | undefined, withTime = false): string {
  if (!iso) return "-";
  const d = parseServerTime(iso);
  return withTime
    ? d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function formatDuration(seconds: number): string {
  if (seconds > 0 && seconds < 1) return "< 1 s";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  return `${(seconds / 3600).toFixed(seconds % 3600 === 0 ? 0 : 1)} h`;
}

export function formatLimit(spec: LimitSpec | undefined, value: unknown): string {
  if (value === undefined || value === null) return "-";
  if (typeof value === "boolean") return value ? "On" : "Off";
  if (spec?.unit === "s" && typeof value === "number") return formatDuration(value);
  if (spec?.unit === "MB" && typeof value === "number" && value >= 1024)
    return `${(value / 1024).toFixed(value % 1024 === 0 ? 0 : 1)} GB`;
  const num = typeof value === "number" ? value.toLocaleString() : String(value);
  return spec?.unit ? `${num} ${spec.unit}` : num;
}


// == classes and assignments =========================================================================================
export type ClassRole = "teacher" | "ta" | "student";
export type ClassAction = "view" | "view_roster" | "export" | "approve_joins" | "edit" | "manage_tas" | "remove_student"
  | "delete_submissions" | "grant" | "manage_assignments" | "delete" | "start" | "submit";
export type ClassStatus = "draft" | "open" | "closed";

export interface Submission {
  id: number;
  assignment_id: string;
  student_id: number;
  project_id: string | null;
  from_project_id: string | null;
  submitted_at: string;
  late: boolean;
  due_at: string | null;        // the due date when it was submitted (it may have moved since)
  note: string;
  student_removed: boolean;
  marks?: { total: number; max_total: number };   // when it has marks (a student: after the release)
}

export interface StudentRow {
  user_id: number;
  name: string;
  email: string | null;
  status: "active" | "removed";
  roll_number?: string;
  copy: { id: string; updated_at: string; started_at: string } | null;
  last_job: { kind: string; status: JobStatus; at: string } | null;
  submissions: Submission[];
}

export interface AssignmentInfo {
  id: string;
  class_id: string;
  title: string;
  description: string;
  status: ClassStatus;
  due_at: string | null;
  created_at: string;
  updated_at: string;
  template?: { id: string; name: string; product: string } | null;   // teacher, TAs
  copies?: number;
  submitted?: number;
  submissions?: number;
  students?: StudentRow[];
  my_copy?: { id: string; name: string; product: string } | null;     // a student
  my_submissions?: Submission[];
  students_total?: number;      // teacher, TAs: the class's active students
  due_history?: DueChange[];    // the assignment page: the due date's changes, oldest first
  questions?: Question[];       // the assignment page
  marks_released_at?: string | null;   // the marks released to the students (by the teacher or a TA)
  marks_released_by?: string | null;
  guides_to_students?: GuidesToStudents;   // teacher, TAs: the marking guides on students' own submissions
  // made from a course package (teacher, TAs; G9b): its key and version, and a later version in a library
  package?: { id: string | null; key: string; item: string | null; version: number; library?: string | null;
              newer: { id: string; version: number; title: string; library: string } | null };
}

export type GuidesToStudents = "never" | "released" | "always";
export const GUIDES_TO_STUDENTS: { value: GuidesToStudents; label: string }[] = [
  { value: "never", label: "Never" }, { value: "released", label: "After the marks are released" },
  { value: "always", label: "Always (on their submission)" }];

export type QuestionKind = "text" | "number" | "figure" | "table";

export interface Question {
  id: string;
  number: number;
  position: number;
  text: string;                 // Markdown + LaTeX
  kinds: QuestionKind[];
  marks: number | null;
  require_frozen?: boolean;     // numbers, figures and tables must be frozen from a run (typed numbers do not count)
  marking_guide?: string;       // the teacher and TAs only (G9b): the expected answer and how to mark it
  version: number;
  updated_at: string;
}

/** A frozen output attached to an answer (Freeze & Attach), with where it came from. */
export interface FrozenAttachment {
  id: string;
  question_id: string | null;
  kind: "figure" | "table" | "value";
  label: string;
  name: string;
  content_type: string;
  size: number;
  sha256: string;
  value: string | null;
  provenance: { job_id?: string; kind?: string; params?: Record<string, unknown>; created_at?: string;
    finished_at?: string; file?: string; path?: string; frozen_at?: string; [k: string]: unknown };
  frozen_at: string;
  stale?: ("setup_changed" | "newer_run")[];   // the re-freeze warning (working answers only)
}

export interface AnswerEntry {
  question: Question;
  text: string;                 // the explanation (Markdown + LaTeX)
  value?: string;               // a typed number (a "number" question) and its unit
  unit?: string;
  question_version: number | null;     // the question's version when last saved
  updated_at: string | null;
  attachments: FrozenAttachment[];
  history?: { id: number; saved_at: string; text: string }[];
}

/** What a submission keeps of an answer. */
export interface SubmittedAnswer {
  question_id: string;
  number: number;
  question: string;
  kinds: QuestionKind[];
  marks: number | null;
  version: number;
  answer: string;
  value?: string;
  unit?: string;
  require_frozen?: boolean;
  answered_version: number | null;
  updated_at: string | null;
  attachments: FrozenAttachment[];
}

export interface Run {
  id: string;
  kind: string;
  status: JobStatus;
  params: Record<string, unknown>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_s: number | null;
  cpu_seconds: number;
}

export interface DueChange { at: string; by: string | null; from: string | null; to: string | null; }

export interface NextDue { assignment_id: string; title: string; due_at: string; overdue: boolean; }

export interface DueSoon extends NextDue { class_id: string; class_title: string; }

export interface ClassMemberInfo {
  user_id: number;
  name: string;
  email?: string;
  role: ClassRole;
  status: "requested" | "active" | "removed";
  message: string;
  roll_number?: string;
  consented?: boolean;          // only once the study coordinator has released the choices (A7d)
  requested_at: string;
  decided_at: string | null;
  removed_at: string | null;
  submissions?: number;         // for the teacher and the TAs: the student's submissions in the class
  outside_group?: boolean;      // a TA who is not a member of the class's group (a co-teacher elsewhere; G4)
}

export interface Grant {
  id: number;
  user_id: number;
  user: string;
  example_id: string;
  example: string;
  reason: string;
  class_id: string | null;
  class_title: string;
  granted_by: string | null;
  granted_by_id: number | null;
  granted_at: string;
  withdrawn_by: string | null;
  withdrawn_at: string | null;
  in_force: boolean;
}

export interface ClassInfo {
  id: string;
  title: string;
  term: string;
  status: ClassStatus;
  teacher: string;
  teacher_id: number;
  advanced: boolean;
  created_at: string;
  updated_at: string;
  my_role: ClassRole | null;
  my_status: "requested" | "active" | "removed" | null;
  can: Record<ClassAction, boolean>;
  students: number;
  requests?: number;
  removed?: number;
  join_code?: string;
  assignments?: AssignmentInfo[];
  members?: ClassMemberInfo[];
  grants?: Grant[];
  submissions_total?: number;
  next_due?: NextDue | null;
  my_roll_number?: string;      // a student: their roll number in the class
  group_id?: string | null;     // the class's group (G3) and its name
  group?: string | null;
  grantable_examples?: string[];  // an edu site: the illustrative projects the class's group allows (absent: any)
  group_admin?: boolean;        // the viewer administers the class's group: may remove TAs (G4)
  consent_released?: boolean;   // teacher / TAs: the study's choices are released (the roster shows them)
  study?: "on" | "paused" | null;   // the research study (members): null when it is off - nothing is shown then
  study_requested_at?: string | null;   // the teacher: when they asked for the research study
  similarity_threshold?: number | null;          // teacher / TAs: similar answers' T (Jaccard; null: the default)
  similarity_containment?: number | null;        // T_c ("of the shorter"; null: the default)
  similarity_defaults?: { threshold: number; containment: number };
}

/** Similar answers (1.0.1): teacher and TAs only - a flag for review, never a verdict. */
export interface SimilarSide {
  student_id: number; student: string; roll_number: string; submission_id: number; submission: number; latest: boolean;
  project_id: string | null; submitted_at: string | null; late: boolean; answer: string;
}
export interface SimilarPair {
  score: number; containment: number; shared: number; same_values: string[]; flagged: boolean;
  flagged_by: ("score" | "containment")[]; a: SimilarSide; b: SimilarSide;
}
export interface SimilarityResult {
  threshold: number; containment: number; common_share: number; floor: number; defaults: boolean;
  submissions: "latest" | "all"; pairs: number; flagged: number; method: string; note: string;
  questions: { id: string; number: number; text: string; compared: number; skipped_short: number; common_dropped: number;
    common_share_of_answer: number; common_heavy: boolean; flagged: number; pairs: SimilarPair[] }[];
}

export interface ClassList {
  classes: ClassInfo[];
  requests: { class_id: string; title: string; term: string; teacher: string; requested_at: string }[];
  can_teach: boolean;
  teaching_groups?: { id: string; name: string }[];   // the groups the user teaches in (G3)
}

/** The access-request key of a request for the Teacher permission (not a limit). */
export const TEACHER_REQUEST = "role.teacher";
