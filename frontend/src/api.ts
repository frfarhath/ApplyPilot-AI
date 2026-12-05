// \frontend\src\api.ts

// frontend/src/api.ts
const DEFAULT_API_BASE = "/api/v1";
const BASE = (import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE).replace(/\/$/, "");
const KEY = "applypilot_api_key";

export function getApiBaseUrl() {
  return BASE;
}

export function getHealthUrl() {
  return BASE.replace(/\/api\/v1\/?$/, "") + "/health";
}

export function getApiKey() {
  try {
    return localStorage.getItem(KEY) || "";
  } catch {
    return "";
  }
}

export function setApiKey(value: string) {
  try {
    if (value.trim()) localStorage.setItem(KEY, value.trim());
    else localStorage.removeItem(KEY);
  } catch {
    throw new Error("Your browser blocked local storage. Enable site storage to save the API key.");
  }
}

function makeHeaders(options: RequestInit) {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const key = getApiKey();
  if (key) headers.set("X-API-Key", key);
  return headers;
}

async function responseError(response: Response): Promise<Error> {
  let message = `${response.status} ${response.statusText}`.trim();
  try {
    const data: unknown = await response.json();
    if (typeof data === "string") message = data;
    else if (data && typeof data === "object") {
      const detail = (data as { detail?: unknown; message?: unknown }).detail
        ?? (data as { message?: unknown }).message;
      if (typeof detail === "string") message = detail;
      else if (detail !== undefined) message = JSON.stringify(detail);
    }
  } catch {
    // Keep the HTTP status message when the response is not JSON.
  }
  if (response.status === 401 || response.status === 403) {
    message += " Check the API key in Settings & connection.";
  }
  return new Error(message);
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { ...options, headers: makeHeaders(options) });
  } catch {
    throw new Error(`Cannot reach ApplyPilot at ${BASE}. Start the backend and check the API URL in .env.`);
  }
  if (!response.ok) throw await responseError(response);
  if (response.status === 204) return undefined as T;
  if (response.status === 205) return undefined as T;
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    const text = await response.text();
    return (text as unknown) as T;
  }
  return response.json() as Promise<T>;
}

export async function apiText(path: string): Promise<string> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { headers: makeHeaders({}) });
  } catch {
    throw new Error(`Cannot reach ApplyPilot at ${BASE}.`);
  }
  if (!response.ok) throw await responseError(response);
  return response.text();
}

export async function apiHealth(): Promise<{ status?: string; [key: string]: unknown }> {
  let response: Response;
  try {
    response = await fetch(getHealthUrl());
  } catch {
    throw new Error("Backend health check failed.");
  }
  if (!response.ok) throw await responseError(response);
  return response.json();
}

export function asList<T>(value: unknown): T[] {
  if (Array.isArray(value)) return value as T[];
  if (value && typeof value === "object") {
    const record = value as { items?: unknown; results?: unknown; data?: unknown; jobs?: unknown; applications?: unknown; cvs?: unknown; notifications?: unknown };
    for (const candidate of [record.items, record.results, record.data, record.jobs, record.applications, record.cvs, record.notifications]) {
      if (Array.isArray(candidate)) return candidate as T[];
    }
  }
  return [];
}

export const json = (method: string, body?: unknown): RequestInit => ({
  method,
  ...(body === undefined ? {} : { body: JSON.stringify(body) })
});

export type Profile = {
  id?: number; full_name: string; email: string; phone: string; location: string; summary: string;
  skills: string[]; qualifications: string[]; verified_facts: string[];
  experience_years: number | null; experience_tolerance_years: number;
  max_required_experience_years: number | null; target_titles: string[]; target_skills: string[];
  excluded_title_keywords: string[]; updated_at?: string;
};
export type Cv = { id: number; label: string; filename: string; content_type: string; size_bytes: number; skills: string[]; is_active: boolean; created_at: string };
export type Job = {
  id: number; source: string; title: string; company: string; location: string; remote: boolean | null;
  url: string | null; apply_url: string | null; posted_at: string | null; status: string;
  location_restrictions: string[]; requirements: unknown; eligibility: unknown; filter_reason: string | null;
  match_score: number | null; match_breakdown: unknown; skill_gaps: unknown; explanation: string | null;
  selected_cv_id: number | null; selected_cv_label: string | null; cv_selection_reason: string | null; created_at: string;
  description?: string; cv_selection?: unknown[];
};
export type Application = {
  id: number; job_id: number; job_title: string; company: string; cv_id: number | null; cv_label: string | null;
  status: string; review_status: string; cover_letter: string; email_subject: string; email_body: string;
  answers: { question: string; answer: string }[]; grounding_warnings: string[]; approved_at: string | null;
  submitted_at: string | null; follow_up_at: string | null; notes: string; created_at: string; updated_at: string;
  recipient_email: string; suggested_recipients: string[]; email_status: string;
  email_sent_at: string | null; email_error: string | null; email_attempts: number;
};
export type Dashboard = {
  jobs_by_status: Record<string, number>; jobs_by_source: Record<string, number>;
  applications_by_status: Record<string, number>; applications_by_review: Record<string, number>;
  average_match_score: number | null; unread_notifications: number;
  top_matches: { job_id: number; title: string; company: string; match_score: number; selected_cv: string | null; has_application: boolean }[];
};
export type EmailConfig = { enabled: boolean; configured: boolean };
export type Notification = { id: number; kind: string; title: string; message: string; job_id: number | null; application_id: number | null; is_read: boolean; emailed: boolean; created_at: string };


export type PipelineRunSummary = {
  id: number; trigger: "manual" | "scheduled"; status: string;
  started_at: string | null; finished_at: string | null; error: string | null;
  summary: Record<string, unknown>;
  stages?: { id: number; stage: string; status: string; started_at: string | null;
    finished_at: string | null; counters: Record<string, unknown>; error: string | null; has_more: boolean }[];
};
export type FailedPipelineJob = {
  job_id: number; title: string; company: string; stage: string | null;
  attempts: number; error: string | null; failed_at: string | null;
};
export type AutomationStatus = {
  enabled: boolean; interval_minutes: number; active_run: PipelineRunSummary | null;
  last_run: PipelineRunSummary | null; last_successful_run: PipelineRunSummary | null;
  next_run_at: string | null; overdue: boolean; pending_approvals: number;
  failed_jobs: number; failed_tasks: FailedPipelineJob[];
};
export type PipelineRunStartResult = {
  status: "started" | "skipped"; reason?: string; run_id?: number; trigger?: string;
};
export type PipelineRunFinishResult = { run_id: number; status: string; summary: Record<string, unknown> };
