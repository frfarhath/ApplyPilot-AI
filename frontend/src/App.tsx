// \frontend\src\App.tsx


import { useEffect, useMemo, useState } from "react";
import {
  Activity, ArrowRight, ArrowUpRight, Bell, BriefcaseBusiness, Check,
  CheckCircle2, ChevronDown, CircleHelp, ClipboardCheck, FileText, Filter,
  LayoutDashboard, Link2, LoaderCircle, MapPin, Menu, MoreHorizontal,
  Plus, RefreshCw, Search, Send, Settings2, ShieldCheck, Sparkles, Target, Upload,
  UserRound, X, Zap
} from "lucide-react";
import { api, apiHealth, apiText, asList, getApiBaseUrl, json, getApiKey, setApiKey, type Application, type Cv, type Dashboard, type EmailConfig, type Job, type Notification, type Profile, type AutomationStatus, type PipelineRunSummary, type PipelineRunStartResult, type PipelineRunFinishResult } from "./api";

type Page = "overview" | "discover" | "matches" | "applications" | "cv-library" | "profile";

const blankProfile: Profile = {
  full_name: "",
  email: "",
  phone: "",
  location: "Sri Lanka",
  summary: "",
  skills: [],
  qualifications: [],
  verified_facts: [],
  experience_years: null,
  experience_tolerance_years: 2,
  max_required_experience_years: null,
  target_titles: [
    "Junior AI Engineer",
    "Associate AI Engineer",
    "GenAI Engineer",
    "Agentic AI Engineer",
    "Software Engineer"
  ],
  target_skills: [],
  excluded_title_keywords: ["MERN", ".NET", "ASP.NET", "C#"]
};

const nav = [
  { id: "overview", label: "Overview", icon: LayoutDashboard, group: "WORKSPACE" },
  { id: "discover", label: "Discover jobs", icon: Search, group: "WORKSPACE" },
  { id: "matches", label: "Best matches", icon: Target, group: "WORKSPACE" },
  { id: "applications", label: "Applications", icon: ClipboardCheck, group: "WORKSPACE" },
  { id: "cv-library", label: "CV library", icon: FileText, group: "MANAGE" },
  { id: "profile", label: "Candidate profile", icon: UserRound, group: "MANAGE" }
] as const;

function App() {
  const [page, setPage] = useState<Page>("overview");
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [applications, setApplications] = useState<Application[]>([]);
  const [cvs, setCvs] = useState<Cv[]>([]);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [showNotifications, setShowNotifications] = useState(false);
  const [profile, setProfile] = useState<Profile>(blankProfile);
  const [health, setHealth] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [query, setQuery] = useState("");
  const [jobFilter, setJobFilter] = useState("all");
  const [selectedApp, setSelectedApp] = useState<Application | null>(null);
  const [showManual, setShowManual] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [apiKey, setKey] = useState(getApiKey());
  const [mobileNav, setMobileNav] = useState(false);
  const [emailConfig, setEmailConfig] = useState<EmailConfig>({
    enabled: false,
    configured: false
  });
  const [automationStatus, setAutomationStatus] = useState<AutomationStatus | null>(null);
  const [pipelineRuns, setPipelineRuns] = useState<PipelineRunSummary[]>([]);
  const [automationBusy, setAutomationBusy] = useState(false);

  const refreshAutomation = async () => {
    const [status, runs] = await Promise.all([
      api<AutomationStatus>("/pipeline/status"),
      api<{ items: PipelineRunSummary[] }>("/pipeline/runs?limit=8")
    ]);
    setAutomationStatus(status);
    setPipelineRuns(asList<PipelineRunSummary>(runs));
  };

  const refresh = async () => {
    setBusy(true);
    setError("");

    try {
      const results = await Promise.allSettled([
        api<Dashboard>("/dashboard"),
        api<unknown>("/jobs?limit=100&sort=score"),
        api<unknown>("/applications"),
        api<unknown>("/cvs"),
        api<unknown>("/notifications?limit=50"),
        api<Profile>("/profile"),
        api<EmailConfig>("/applications/email/config")
      ]);

      if (results[0].status === "fulfilled") {
        setDashboard(results[0].value);
      }

      if (results[1].status === "fulfilled") {
        setJobs(asList<Job>(results[1].value));
      }

      if (results[2].status === "fulfilled") {
        const nextApplications = asList<Application>(results[2].value);
        setApplications(nextApplications);

        setSelectedApp(current =>
          current
            ? (nextApplications.find(item => item.id === current.id) || current)
            : null
        );
      }

      if (results[3].status === "fulfilled") {
        setCvs(asList<Cv>(results[3].value));
      }

      if (results[4].status === "fulfilled") {
        setNotifications(asList<Notification>(results[4].value));
      }

      if (results[5].status === "fulfilled") {
        setProfile({ ...blankProfile, ...results[5].value });
      }

      if (results[6].status === "fulfilled") {
        setEmailConfig(results[6].value);
      }

      const failures = results.filter(
        x => x.status === "rejected"
      ) as PromiseRejectedResult[];

      if (failures.length === results.length) {
        setError(
          failures[0].reason?.message ||
          "Could not connect to the backend."
        );
      } else if (failures.length) {
        setError(
          `Some ApplyPilot data could not be loaded: ${
            failures.map(x => x.reason?.message || "API error").join(" · ")
          }`
        );
      }

      try {
        await refreshAutomation();
      } catch (automationError) {
        // Keep the rest of the dashboard usable if automation endpoints are temporarily unavailable.
        setAutomationStatus(null);
        setPipelineRuns([]);
      }

      try {
        setHealth(await apiHealth());
      } catch {
        setHealth(null);
      }
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  useEffect(() => {
    if (!toast) return;

    const t = window.setTimeout(() => setToast(""), 2500);

    return () => window.clearTimeout(t);
  }, [toast]);

  const notify = (message: string) => setToast(message);

  const act = async (
    fn: () => Promise<unknown>,
    success: string
  ): Promise<boolean> => {
    setBusy(true);
    setError("");

    try {
      await fn();
      await refresh();
      notify(success);
      return true;
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Action failed");
      return false;
    } finally {
      setBusy(false);
    }
  };

  const filteredJobs = useMemo(() => jobs.filter(j => {
    const q = query.toLowerCase();

    const matches =
      !q ||
      `${j.title} ${j.company} ${j.location}`.toLowerCase().includes(q);

    const category =
      jobFilter === "all" ||
      (jobFilter === "matched"
        ? j.status === "matched"
        : jobFilter === "review"
          ? j.status === "processed" || j.status === "raw"
          : j.status === jobFilter);

    return matches && category;
  }), [jobs, query, jobFilter]);

  const matched = jobs
    .filter(j => j.status === "matched")
    .sort((a, b) => (b.match_score || 0) - (a.match_score || 0));

  const pending = applications.filter(
    a =>
      a.review_status !== "approved" &&
      !["submitted", "interview", "offer", "rejected", "withdrawn"].includes(a.status)
  );

  const unread = notifications.filter(n => !n.is_read).length;

  // Load notifications independently when the notification panel opens.
  const loadNotifications = async () => {
    try {
      const result = await api<unknown>("/notifications?limit=50");
      setNotifications(asList<Notification>(result));
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Could not load notifications."
      );
    }
  };

  const toggleNotifications = async () => {
    const opening = !showNotifications;
    setShowNotifications(opening);

    if (opening) {
      await loadNotifications();
    }
  };

  // Mark one notification as read.
  // The dot disappears only after the backend confirms the change.
  const markNotificationRead = async (notification: Notification) => {
    if (!notification.is_read) {
      try {
        await api<Notification>(
          `/notifications/${notification.id}/read`,
          json("POST")
        );

        setNotifications(current =>
          current.map(item =>
            item.id === notification.id
              ? { ...item, is_read: true }
              : item
          )
        );
      } catch (e) {
        setError(
          e instanceof Error
            ? e.message
            : "Could not mark notification as read."
        );
        return;
      }
    }

    setShowNotifications(false);

    // Open the associated application.
    if (notification.application_id) {
      const application = applications.find(
        item => item.id === notification.application_id
      );

      if (application) {
        setSelectedApp(application);
      } else {
        await refresh();

        try {
          const updated = await api<unknown>("/applications");
          const items = asList<Application>(updated);
          setApplications(items);

          const matching = items.find(
            item => item.id === notification.application_id
          );

          if (matching) {
            setSelectedApp(matching);
          } else {
            setPage("applications");
          }
        } catch {
          setPage("applications");
        }
      }

      return;
    }

    // Open Discover jobs for job-related notifications.
    if (notification.job_id) {
      setPage("discover");
      return;
    }

    setPage("overview");
  };

  // Mark all notifications as read.
  const markAllNotificationsRead = async () => {
    try {
      await api("/notifications/read-all", json("POST"));

      setNotifications(current =>
        current.map(item => ({
          ...item,
          is_read: true
        }))
      );

      notify("All notifications marked as read");
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "Could not mark notifications as read."
      );
    }
  };

  const runPipeline = async () => {
    setBusy(true);
    setError("");
    let runId: number | null = null;

    const callStage = async (path: string, limit?: number) => {
      let result: any;
      for (let call = 0; call < 10; call += 1) {
        const query = new URLSearchParams({ run_id: String(runId) });
        if (limit !== undefined) query.set("limit", String(limit));
        if (path === "/pipeline/prepare") query.set("prepare_materials", "true");
        result = await api<any>(`${path}?${query.toString()}`, json("POST", path === "/pipeline/discover" ? {} : undefined));
        if (!result?.has_more) break;
      }
      return result || {};
    };

    try {
      const started = await api<PipelineRunStartResult>(
        "/pipeline/runs/start",
        json("POST", { trigger: "manual" })
      );

      if (started.status !== "started" || !started.run_id) {
        const reason = started.reason === "already_running"
          ? "A pipeline run is already in progress."
          : "The pipeline could not be started.";
        notify(reason);
        await refreshAutomation();
        return;
      }

      runId = started.run_id;
      const discovery = await callStage("/pipeline/discover");
      await callStage("/pipeline/process", 100);
      await callStage("/pipeline/match", 100);
      const preparation = await callStage("/pipeline/prepare", 10);
      await callStage("/pipeline/notify");

      const finished = await api<PipelineRunFinishResult>(
        `/pipeline/runs/${runId}/finish`,
        json("POST")
      );
      await refresh();
      notify(
        `Pipeline ${finished.status} · ${discovery.created ?? 0} new jobs · ${preparation.prepared ?? 0} drafts prepared`
      );
    } catch (e: unknown) {
      if (runId !== null) {
        try {
          await api<PipelineRunFinishResult>(`/pipeline/runs/${runId}/finish`, json("POST"));
        } catch {
          // A failed stage may already have closed the run server-side.
        }
      }
      setError(e instanceof Error ? e.message : "Pipeline failed");
      try { await refreshAutomation(); } catch { /* preserve the original pipeline error */ }
    } finally {
      setBusy(false);
    }
  };

  const saveAutomationSettings = async (enabled: boolean, intervalMinutes: number) => {
    setAutomationBusy(true);
    setError("");
    try {
      await api("/pipeline/settings", json("PUT", {
        enabled,
        interval_minutes: intervalMinutes
      }));
      await refreshAutomation();
      notify(enabled ? "Scheduled automation enabled" : "Scheduled automation paused");
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Could not update automation settings");
    } finally {
      setAutomationBusy(false);
    }
  };

  const retryFailedJobs = async () => {
    setAutomationBusy(true);
    setError("");
    try {
      const result = await api<{ retried: number }>("/pipeline/retry-failed", json("POST", {}));
      await refreshAutomation();
      notify(`${result.retried} failed jobs returned to the retry queue`);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Could not retry failed jobs");
    } finally {
      setAutomationBusy(false);
    }
  };

  const createManual = async (form: FormData) => {
    const body = Object.fromEntries(form.entries());

    await act(
      () => api<Job>(
        "/jobs/manual",
        json("POST", {
          title: body.title,
          company: body.company,
          description: body.description,
          location: body.location,
          url: body.url || null,
          apply_url: body.url || null,
          remote: body.remote === "unknown"
            ? null
            : body.remote === "yes",
          run_pipeline: true
        })
      ),
      "Job imported and analysed"
    );

    setShowManual(false);
  };

  const uploadCv = async (form: FormData) => {
    const file = form.get("file") as File;
    const label = String(form.get("label") || "");

    if (!file) return;

    const data = new FormData();
    data.append("file", file);
    data.append("label", label || file.name);

    await act(
      () => api<Cv>("/cvs", {
        method: "POST",
        body: data
      }),
      "CV uploaded successfully"
    );
  };

  const updateProfile = async (form: FormData) => {
    const get = (k: string) => String(form.get(k) || "");

    const list = (k: string) =>
      get(k).split(",").map(s => s.trim()).filter(Boolean);

    const payload: Profile = {
      ...profile,
      full_name: get("full_name"),
      email: get("email"),
      phone: get("phone"),
      location: get("location"),
      summary: get("summary"),
      skills: list("skills"),
      qualifications: list("qualifications"),
      verified_facts: list("verified_facts"),
      target_titles: list("target_titles"),
      target_skills: list("target_skills"),
      excluded_title_keywords: list("excluded_title_keywords"),
      experience_years: get("experience_years")
        ? Number(get("experience_years"))
        : null,
      experience_tolerance_years: Number(
        get("experience_tolerance_years") || 2
      ),
      max_required_experience_years: get("max_required_experience_years")
        ? Number(get("max_required_experience_years"))
        : null
    };

    await act(
      () => api<Profile>("/profile", json("PUT", payload)),
      "Candidate profile saved"
    );
  };

  const saveMaterials = async (
    app: Application,
    patch: Partial<Application>
  ) => {
    const saved = await act(
      () => api<Application>(
        `/applications/${app.id}/materials`,
        json("PATCH", patch)
      ),
      "Draft updated"
    );

    if (saved) setSelectedApp(null);
  };

  const openEmployer = async (app: Application) => {
    const popup = window.open("about:blank", "_blank");

    if (!popup) {
      setError(
        "Your browser blocked the employer-page pop-up. Allow pop-ups for ApplyPilot and try again."
      );
      return;
    }

    popup.opener = null;

    try {
      const result = await api<{
        apply_url: string;
        note?: string
      }>(`/applications/${app.id}/apply-link`);

      const destination = new URL(result.apply_url);

      if (!["http:", "https:"].includes(destination.protocol)) {
        throw new Error("The backend returned an invalid employer URL.");
      }

      popup.location.href = destination.toString();

      notify(
        "Employer page opened · review and submit manually when ready"
      );
    } catch (e: any) {
      popup?.close();
      setError(e.message || "Could not open the employer page.");
    }
  };

  const reportEmail = (a: Application, fallback: string) =>
    notify(
      a.email_status === "sent"
        ? `Email sent to ${a.recipient_email}`
        : a.email_status === "failed"
          ? "Email failed · open the application to retry"
          : fallback
    );

  const runEmailAction = async (
    path: string,
    body: unknown,
    fallback: string
  ) => {
    setBusy(true);
    setError("");

    try {
      const res = await api<Application>(
        path,
        json("POST", body)
      );

      await refresh();
      reportEmail(res, fallback);
    } catch (e: unknown) {
      setError(
        e instanceof Error ? e.message : "Action failed"
      );
    } finally {
      setBusy(false);
    }
  };

  const pageTitle =
    nav.find(n => n.id === page)?.label || "Overview";

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileNav ? "mobile-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark">
            <Sparkles size={19} />
          </div>

          <div>
            <strong>applypilot<span>.</span></strong>
            <small>YOUR CAREER CO-PILOT</small>
          </div>

          <button
            className="mobile-close icon-button"
            onClick={() => setMobileNav(false)}
          >
            <X size={18} />
          </button>
        </div>

        <div className="workspace-switch">
          <div className="workspace-avatar">FR</div>
          <div>
            <b>My workspace</b>
            <small>Personal account</small>
          </div>
          <ChevronDown size={15} />
        </div>

        {["WORKSPACE", "MANAGE"].map(group => (
          <div className="nav-group" key={group}>
            <p>{group}</p>

            {nav.filter(n => n.group === group).map(n => (
              <button
                key={n.id}
                className={`nav-link ${page === n.id ? "active" : ""}`}
                onClick={() => {
                  setPage(n.id);
                  setMobileNav(false);
                }}
              >
                <n.icon size={18} />
                <span>{n.label}</span>

                {n.id === "applications" && pending.length > 0 && (
                  <em>{pending.length}</em>
                )}
              </button>
            ))}

            {group === "MANAGE" && (
              <button
                className="nav-link"
                onClick={() => {
                  setShowSettings(true);
                  setMobileNav(false);
                }}
              >
                <Settings2 size={18} />
                <span>Settings & connection</span>
              </button>
            )}
          </div>
        ))}

        <div className="sidebar-bottom">
          <div className="tip-card">
            <div className="tip-icon">
              <Zap size={16} />
            </div>
            <b>Small steps, big moves.</b>
            <p>Keep your profile current to get sharper matches.</p>
            <button onClick={() => setPage("profile")}>
              Review profile <ArrowRight size={13} />
            </button>
          </div>

          <div className="user-mini">
            <div className="avatar">F</div>
            <div>
              <b>{profile.full_name || "Your profile"}</b>
              <small>{profile.location || "Sri Lanka"}</small>
            </div>
            <MoreHorizontal size={18} />
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="top-left">
            <button
              className="mobile-menu icon-button"
              onClick={() => setMobileNav(true)}
            >
              <Menu size={20} />
            </button>

            <div className="crumb">
              Workspace <span>/</span> <b>{pageTitle}</b>
            </div>
          </div>

          <div className="top-actions">
            <div className={`connection ${
              health?.status === "ok" ? "online" : "offline"
            }`}>
              <i />
              {health?.status === "ok"
                ? "Local AI connected"
                : "Connection check"}
            </div>

            <div className="notification-wrapper">
              <button
                className="icon-button notification-button"
                onClick={() => void toggleNotifications()}
                title="Notifications"
                aria-label={`Notifications, ${unread} unread`}
                aria-expanded={showNotifications}
              >
                <Bell size={18} />
                {unread > 0 && <i />}
              </button>

              {showNotifications && (
                <NotificationPanel
                  notifications={notifications}
                  unread={unread}
                  onClose={() => setShowNotifications(false)}
                  onOpen={notification =>
                    void markNotificationRead(notification)
                  }
                  onMarkAllRead={() =>
                    void markAllNotificationsRead()
                  }
                />
              )}
            </div>

            <button
              className="top-avatar"
              onClick={() => setPage("profile")}
            >
              F
            </button>
          </div>
        </header>

        <div className="content">
          {error && (
            <div className="error-banner">
              <CircleHelp size={17} />
              <span>{error}</span>
              <button onClick={() => setError("")}>
                <X size={16} />
              </button>
            </div>
          )}

          {page === "overview" && (
            <Overview
              dashboard={dashboard}
              jobs={jobs}
              apps={applications}
              notifications={notifications}
              pending={pending.length}
              busy={busy}
              onRun={runPipeline}
              onNavigate={setPage}
              onOpenApp={setSelectedApp}
              onRefresh={refresh}
              automationStatus={automationStatus}
              pipelineRuns={pipelineRuns}
              automationBusy={automationBusy}
              onSaveAutomation={saveAutomationSettings}
              onRetryFailed={retryFailedJobs}
              onRefreshAutomation={refreshAutomation}
            />
          )}

          {page === "discover" && (
            <JobsPage
              title="Discover opportunities"
              subtitle="Bring promising roles into one focused workspace."
              jobs={filteredJobs}
              query={query}
              setQuery={setQuery}
              filter={jobFilter}
              setFilter={setJobFilter}
              onManual={() => setShowManual(true)}
              onRun={runPipeline}
              busy={busy}
              onSave={(j: Job) =>
                act(
                  () => api(`/jobs/${j.id}/save`, json("POST")),
                  "Job saved to applications"
                )
              }
              onDismiss={(j: Job) =>
                act(
                  () => api(`/jobs/${j.id}/dismiss`, json("POST")),
                  "Job dismissed"
                )
              }
              onPrepare={(j: Job) =>
                act(
                  () => api(
                    "/applications/prepare",
                    json("POST", {
                      job_id: j.id,
                      cv_id: j.selected_cv_id
                    })
                  ),
                  "Application draft prepared"
                )
              }
              onSelectCv={(j: Job) =>
                act(
                  () => api(`/jobs/${j.id}/select-cv`, json("POST")),
                  "Best CV selected"
                )
              }
            />
          )}

          {page === "matches" && (
            <JobsPage
              title="Your strongest matches"
              subtitle="Prioritised by fit, eligibility and your candidate profile."
              jobs={matched}
              query={query}
              setQuery={setQuery}
              filter="matched"
              setFilter={setJobFilter}
              onManual={() => setShowManual(true)}
              onRun={runPipeline}
              busy={busy}
              onSave={(j: Job) =>
                act(
                  () => api(`/jobs/${j.id}/save`, json("POST")),
                  "Job saved to applications"
                )
              }
              onDismiss={(j: Job) =>
                act(
                  () => api(`/jobs/${j.id}/dismiss`, json("POST")),
                  "Job dismissed"
                )
              }
              onPrepare={(j: Job) =>
                act(
                  () => api(
                    "/applications/prepare",
                    json("POST", {
                      job_id: j.id,
                      cv_id: j.selected_cv_id
                    })
                  ),
                  "Application draft prepared"
                )
              }
              onSelectCv={(j: Job) =>
                act(
                  () => api(`/jobs/${j.id}/select-cv`, json("POST")),
                  "Best CV selected"
                )
              }
            />
          )}

          {page === "applications" && (
           <ApplicationsPage
              apps={applications}
              onOpen={setSelectedApp}
              onRefresh={refresh}
              onError={setError}
            />
          )}

          {page === "cv-library" && (
            <CvPage
              cvs={cvs}
              onUpload={uploadCv}
              onUpdate={(cv: Cv, patch: Partial<Cv>) =>
                act(
                  () => api(`/cvs/${cv.id}`, json("PATCH", patch)),
                  "CV details updated"
                )
              }
              onDelete={(cv: Cv) =>
                act(
                  () => api(`/cvs/${cv.id}`, { method: "DELETE" }),
                  "CV deleted"
                )
              }
            />
          )}

          {page === "profile" && (
            <ProfilePage
              profile={profile}
              onSave={updateProfile}
            />
          )}
        </div>

        <footer className="footer">
          <span>
            ApplyPilot AI <b>·</b> Local-first career workspace
          </span>
          <span>
            <ShieldCheck size={13} />
            Your applications are never submitted automatically
          </span>
        </footer>
      </main>

      {showManual && (
        <Modal
          title="Add a job manually"
          subtitle="Paste a job description or a LinkedIn post. ApplyPilot will analyse it locally."
          onClose={() => setShowManual(false)}
        >
          <form
            className="form-grid"
            action={undefined}
            onSubmit={e => {
              e.preventDefault();
              void createManual(new FormData(e.currentTarget));
            }}
          >
            <label>
              Job title
              <input
                name="title"
                required
                placeholder="e.g. Junior AI Engineer"
              />
            </label>

            <label>
              Company
              <input name="company" placeholder="Company name" />
            </label>

            <label className="full">
              Job description
              <textarea
                name="description"
                required
                minLength={20}
                rows={7}
                placeholder="Paste the full job description or post text..."
              />
            </label>

            <label>
              Location
              <input name="location" placeholder="Sri Lanka / Remote" />
            </label>

            <label>
              Job URL
              <input name="url" type="url" placeholder="https://..." />
            </label>

            <label>
              Remote role
              <select name="remote">
                <option value="unknown">Not specified</option>
                <option value="yes">Yes</option>
                <option value="no">No</option>
              </select>
            </label>

            <div className="modal-actions full">
              <button
                type="button"
                className="btn secondary"
                onClick={() => setShowManual(false)}
              >
                Cancel
              </button>

              <button className="btn primary" disabled={busy}>
                Import & analyse <ArrowRight size={16} />
              </button>
            </div>
          </form>
        </Modal>
      )}

      {showSettings && (
        <Modal
          title="Connection settings"
          subtitle="Connect this interface to your local ApplyPilot backend."
          onClose={() => setShowSettings(false)}
        >
          <div className="settings-panel">
            <div className="setting-row">
              <div>
                <b>Backend API</b>
                <small>{getApiBaseUrl()} · local backend :8001</small>
              </div>
              <span className="status-pill success">Local</span>
            </div>

            <label>
              API key (optional)
              <input
                value={apiKey}
                onChange={e => setKey(e.target.value)}
                placeholder="Only needed if API_KEY is configured"
              />
            </label>

            <p className="helper">
              The key is stored in this browser only and sent as the
              X-Api-Key header. Leave blank when API_KEY is not configured.
            </p>

            <div className="modal-actions">
              <button
                className="btn secondary"
                onClick={() => {
                  try {
                    setApiKey("");
                    setKey("");
                    notify("API key cleared");
                  } catch (error) {
                    setError(
                      error instanceof Error
                        ? error.message
                        : "Could not clear API key."
                    );
                  }
                }}
              >
                Clear
              </button>

              <button
                className="btn primary"
                onClick={() => {
                  try {
                    setApiKey(apiKey);
                    setShowSettings(false);
                    void refresh();
                    notify("Connection settings saved");
                  } catch (error) {
                    setError(
                      error instanceof Error
                        ? error.message
                        : "Could not save API key."
                    );
                  }
                }}
              >
                Save settings
              </button>
            </div>
          </div>
        </Modal>
      )}

      {selectedApp && (
        <ApplicationModal
          app={selectedApp}
          cvs={cvs}
          onClose={() => setSelectedApp(null)}
          onSave={(patch: Partial<Application>) => saveMaterials(selectedApp, patch)}
          onSaveTracking={(patch: { notes: string; follow_up_at: string | null }) =>
            act(
              () => api(
                `/applications/${selectedApp.id}/tracking`,
                json("PATCH", patch)
              ),
              "Tracking details saved"
            )
          }
          onUpdateStatus={(status: string) =>
            act(
              () => api(
                `/applications/${selectedApp.id}/status`,
                json("PATCH", { status })
              ),
              "Application outcome updated"
            )
          }
          onApprove={(ack: boolean, send: boolean) =>
            runEmailAction(
              `/applications/${selectedApp.id}/approve`,
              {
                acknowledge_warnings: ack,
                send_email: send
              },
              "Materials approved"
            )
          }
          emailConfig={emailConfig}
          onSaveRecipient={(email: string) =>
            act(
              () => api(
                `/applications/${selectedApp.id}/recipient`,
                json("PATCH", { recipient_email: email })
              ),
              "Recipient saved"
            )
          }
          onSendEmail={() => {
            if (
              window.confirm(
                `Send the approved email with the selected CV to ${selectedApp.recipient_email}?`
              )
            ) {
              void runEmailAction(
                `/applications/${selectedApp.id}/send-email`,
                undefined,
                "Email attempt finished"
              );
            }
          }}
          onReject={() =>
            act(
              () => api(
                `/applications/${selectedApp.id}/reject`,
                json("POST")
              ),
              "Draft rejected"
            )
          }
          onOpenEmployer={() => openEmployer(selectedApp)}
          onMarkSubmitted={() => {
            if (
              window.confirm(
                "Confirm that you personally submitted this application on the employer's website?"
              )
            ) {
              void act(
                () => api(
                  `/applications/${selectedApp.id}/mark-submitted`,
                  json("POST")
                ),
                "Marked as manually submitted"
              );
            }
          }}
        />
      )}

      {toast && (
        <div className="toast">
          <CheckCircle2 size={17} />
          {toast}
        </div>
      )}
    </div>
  );
}

/* -------------------------------------------------------
   NOTIFICATION PANEL
------------------------------------------------------- */

function NotificationPanel({
  notifications,
  unread,
  onClose,
  onOpen,
  onMarkAllRead
}: {
  notifications: Notification[];
  unread: number;
  onClose: () => void;
  onOpen: (notification: Notification) => void;
  onMarkAllRead: () => void;
}) {
  return (
    <div className="notification-popover">
      <div className="notification-popover-header">
        <div>
          <h3>Notifications</h3>
          <span>
            {unread === 0
              ? "You're all caught up"
              : `${unread} unread notification${unread === 1 ? "" : "s"}`}
          </span>
        </div>

        <button
          className="icon-button"
          onClick={onClose}
          title="Close notifications"
        >
          <X size={17} />
        </button>
      </div>

      {unread > 0 && (
        <div className="notification-toolbar">
          <button onClick={onMarkAllRead}>
            <Check size={14} />
            Mark all as read
          </button>
        </div>
      )}

      <div className="notification-popover-list">
        {notifications.length > 0 ? (
          notifications.map(notification => (
            <button
              type="button"
              key={notification.id}
              className={`notification-item ${
                notification.is_read ? "is-read" : "is-unread"
              }`}
              onClick={() => onOpen(notification)}
            >
              <span
                className={`notification-item-dot ${
                  notification.is_read ? "read" : "unread"
                }`}
              />

              <span className="notification-item-content">
                <strong>{notification.title}</strong>
                <span>{notification.message}</span>
                <small>
                  {new Date(notification.created_at).toLocaleString()}
                </small>
              </span>
            </button>
          ))
        ) : (
          <div className="notification-empty">
            <Bell size={24} />
            <strong>No notifications yet</strong>
            <span>New job matches and updates will appear here.</span>
          </div>
        )}
      </div>

      <div className="notification-popover-footer">
        <span>{notifications.length} notifications loaded</span>
        <button onClick={onClose}>Close</button>
      </div>
    </div>
  );
}

/* -------------------------------------------------------
   OVERVIEW
------------------------------------------------------- */

function Overview({
  dashboard,
  jobs,
  apps,
  pending,
  busy,
  onRun,
  onNavigate,
  onRefresh,
  automationStatus,
  pipelineRuns,
  automationBusy,
  onSaveAutomation,
  onRetryFailed,
  onRefreshAutomation
}: any) {
  const totalJobs = Object.values(
    dashboard?.jobs_by_status || {}
  ).reduce((a: number, b: any) => a + Number(b), 0);

  const submitted = apps.filter(
    (application: Application) => Boolean(application.submitted_at)
  ).length;

  const stats = [
    {
      label: "Jobs discovered",
      value: totalJobs,
      delta: "Across configured sources",
      icon: BriefcaseBusiness,
      tone: "violet"
    },
    {
      label: "Strong matches",
      value: dashboard?.jobs_by_status?.matched || 0,
      delta: "Passed your fit filters",
      icon: Target,
      tone: "mint"
    },
    {
      label: "Need your review",
      value: pending,
      delta: "Drafts waiting for a decision",
      icon: ClipboardCheck,
      tone: "peach"
    },
    {
      label: "Manually submitted",
      value: submitted,
      delta: "Tracked after your confirmation",
      icon: Send,
      tone: "blue"
    }
  ];

  const top = dashboard?.top_matches || [];

  return (
    <div className="page-stack">
      <section className="welcome-row">
        <div>
          <div className="eyebrow">
            <span className="eyebrow-dot" />
            YOUR JOB SEARCH, IN ONE PLACE
          </div>

          <h1>
            Make your next move
            <br />
            <span>count.</span>
          </h1>

          <p className="page-subtitle">
            A calmer, smarter way to discover roles and prepare every application.
          </p>
        </div>

        <div className="welcome-art">
          <div className="orbit orbit-one" />
          <div className="orbit orbit-two" />

          <div className="art-card">
            <div className="art-spark">
              <Sparkles size={22} />
            </div>
            <b>Stay in your lane.</b>
            <span>Let the right roles find you.</span>
            <div className="art-bars">
              <i /><i /><i /><i /><i /><i />
            </div>
          </div>

          <div className="floating-chip">
            <Check size={13} /> Human-approved
          </div>
        </div>
      </section>

      <div className="quick-actions">
        <button
          className="btn primary"
          onClick={onRun}
          disabled={busy}
        >
          {busy
            ? <LoaderCircle className="spin" size={16} />
            : <RefreshCw size={16} />}
          Run full pipeline
        </button>

        <button
          className="btn secondary"
          onClick={() => onNavigate("discover")}
        >
          <Search size={16} /> Explore jobs
        </button>

        <button
          className="btn ghost"
          onClick={() => onNavigate("cv-library")}
        >
          <Upload size={16} /> Manage CVs
        </button>

        <button className="refresh-link" onClick={onRefresh}>
          <RefreshCw size={14} /> Refresh data
        </button>
      </div>

      <section className="stats-grid">
        {stats.map((s: any) => (
          <div className="stat-card" key={s.label}>
            <div className={`stat-icon ${s.tone}`}>
              <s.icon size={19} />
            </div>
            <div className="stat-label">{s.label}</div>
            <div className="stat-value">{s.value ?? "—"}</div>
            <div className="stat-foot">{s.delta}</div>
            <div className="stat-corner">
              <ArrowUpRight size={16} />
            </div>
          </div>
        ))}
      </section>

      <div className="dashboard-grid">
        <section className="panel matches-panel">
          <div className="panel-head">
            <div>
              <div className="eyebrow">CURATED FOR YOU</div>
              <h2>Top opportunities</h2>
            </div>

            <button
              className="text-button"
              onClick={() => onNavigate("matches")}
            >
              View all <ArrowRight size={15} />
            </button>
          </div>

          {top.length ? (
            <div className="top-list">
              {top.slice(0, 5).map((j: any) => (
                <div className="top-job" key={j.job_id}>
                  <div className="company-logo">
                    {(j.company || "J").slice(0, 1).toUpperCase()}
                  </div>

                  <div className="job-info">
                    <b>{j.title}</b>
                    <span>{j.company || "Company not listed"}</span>
                    <small>
                      {j.selected_cv
                        ? `Suggested CV · ${j.selected_cv}`
                        : "CV selection pending"}
                    </small>
                  </div>

                  <div className="score-wrap">
                    <strong>{Math.round(j.match_score || 0)}%</strong>
                    <span>match</span>
                  </div>

                  <button
                    className="icon-button tiny"
                    onClick={() => onNavigate("matches")}
                  >
                    <ArrowUpRight size={16} />
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              icon={Target}
              title="Your matches will appear here"
              text="Run discovery and matching to see roles ranked against your profile."
              action="Find opportunities"
              onClick={() => onNavigate("discover")}
            />
          )}
        </section>

        <section className="panel progress-panel">
          <div className="panel-head">
            <div>
              <div className="eyebrow">YOUR MOMENTUM</div>
              <h2>Application journey</h2>
            </div>
            <Activity size={19} className="muted-icon" />
          </div>

          <div className="journey">
            <div className="journey-item">
              <div className="journey-node purple">
                <Search size={15} />
              </div>
              <div>
                <b>Discover</b>
                <span>{totalJobs} roles collected</span>
              </div>
              <strong>{totalJobs}</strong>
            </div>

            <div className="journey-line" />

            <div className="journey-item">
              <div className="journey-node green">
                <Target size={15} />
              </div>
              <div>
                <b>Match</b>
                <span>
                  {dashboard?.jobs_by_status?.matched || 0} roles fit your profile
                </span>
              </div>
              <strong>{dashboard?.jobs_by_status?.matched || 0}</strong>
            </div>

            <div className="journey-line" />

            <div className="journey-item">
              <div className="journey-node orange">
                <FileText size={15} />
              </div>
              <div>
                <b>Prepare</b>
                <span>{apps.length} application drafts</span>
              </div>
              <strong>{apps.length}</strong>
            </div>

            <div className="journey-line" />

            <div className="journey-item">
              <div className="journey-node blue">
                <Send size={15} />
              </div>
              <div>
                <b>Track</b>
                <span>{submitted} manually submitted</span>
              </div>
              <strong>{submitted}</strong>
            </div>
          </div>

          <div className="journey-note">
            <ShieldCheck size={16} />
            <span>You stay in control. Nothing is submitted without your action.</span>
          </div>
        </section>
      </div>

      <AutomationPanel
        status={automationStatus}
        runs={pipelineRuns}
        busy={automationBusy}
        onSaveSettings={onSaveAutomation}
        onRetryFailed={onRetryFailed}
        onRefresh={onRefreshAutomation}
      />

      <div className="dashboard-grid">
        <section className="panel insight-panel">
          <div className="insight-top">
            <div className="insight-icon">
              <Sparkles size={18} />
            </div>
            <span>PROFILE INSIGHT</span>
          </div>

          <h2>
            Better inputs.
            <br />
            Better opportunities.
          </h2>

          <p>
            Keep your skills, experience and verified facts up to date.
            Your local AI uses these details to assess fit and prepare
            grounded application drafts.
          </p>

          <button
            className="text-button"
            onClick={() => onNavigate("profile")}
          >
            Update your profile <ArrowRight size={15} />
          </button>

          <div className="insight-decoration">✳</div>
        </section>
      </div>
    </div>
  );
}

function AutomationPanel({ status, runs, busy, onSaveSettings, onRetryFailed, onRefresh }: any) {
  const [intervalMinutes, setIntervalMinutes] = useState<number>(status?.interval_minutes || 360);

  useEffect(() => {
    if (status?.interval_minutes) setIntervalMinutes(status.interval_minutes);
  }, [status?.interval_minutes]);

  const formatDate = (value: string | null | undefined) => value
    ? new Date(value).toLocaleString()
    : "—";
  const statusLabel = status?.active_run
    ? "Running"
    : status?.enabled ? "Scheduled automation on" : "Scheduled automation off";
  // Keep scheduled activation locked until the existing n8n workflows are integrated and tested.
  const scheduleActivationReady = false;

  return (
    <section className="panel automation-panel">
      <div className="panel-head automation-head">
        <div>
          <div className="eyebrow">AUTOMATION CONTROL</div>
          <h2>Pipeline automation</h2>
          <p>Discover, evaluate and prepare application drafts while keeping final decisions with you.</p>
        </div>
        <span className={`automation-state ${status?.active_run ? "running" : status?.enabled ? "enabled" : "paused"}`}>
          <i /> {statusLabel}
        </span>
      </div>

      {!status ? (
        <div className="automation-unavailable">Automation status is unavailable. Check your API connection and backend version.</div>
      ) : (
        <>
          <div className="automation-controls">
            <div className="automation-setting-copy">
              <b>Scheduled runs</b>
              <span>n8n checks the schedule; the backend enforces this interval.</span>
            </div>
            <label className="automation-interval">
              <span>Interval</span>
              <select value={intervalMinutes} onChange={event => setIntervalMinutes(Number(event.target.value))} disabled={busy}>
                <option value={60}>Every hour</option>
                <option value={180}>Every 3 hours</option>
                <option value={360}>Every 6 hours</option>
                <option value={720}>Every 12 hours</option>
                <option value={1440}>Every 24 hours</option>
              </select>
            </label>
            <button className="btn secondary small" disabled={busy || intervalMinutes === status.interval_minutes} onClick={() => onSaveSettings(status.enabled, intervalMinutes)}>
              Save interval
            </button>
            <button className={`btn small ${status.enabled ? "secondary" : "primary"}`} disabled={busy || (!status.enabled && !scheduleActivationReady)} onClick={() => onSaveSettings(!status.enabled, intervalMinutes)}>
              {status.enabled ? "Pause schedule" : "Enable schedule"}
            </button>
          </div>

          <div className="automation-metrics">
            <div><span>Next scheduled run</span><b>{status.enabled ? formatDate(status.next_run_at) : "Paused"}</b></div>
            <div><span>Pending approvals</span><b>{status.pending_approvals}</b></div>
            <div><span>Failed jobs</span><b>{status.failed_jobs}</b></div>
            <div><span>Last run</span><b>{status.last_run ? `${status.last_run.status} · ${formatDate(status.last_run.started_at)}` : "No runs yet"}</b></div>
          </div>

          {!scheduleActivationReady && !status.enabled && <div className="automation-alert">Scheduled activation is locked until the n8n workflows are integrated and end-to-end tested. Manual pipeline runs remain available.</div>}
          {status.overdue && <div className="automation-alert">The scheduled pipeline is overdue. Check that the n8n workflow is available and active.</div>}

          {status.failed_tasks?.length > 0 && (
            <div className="automation-failures">
              <div className="automation-subhead"><b>Jobs needing retry</b><button className="text-button" disabled={busy} onClick={onRetryFailed}>Retry all failed jobs <RefreshCw size={13} /></button></div>
              {status.failed_tasks.slice(0, 4).map((job: any) => (
                <div className="automation-failure-row" key={job.job_id}>
                  <span><b>{job.title}</b><small>{job.company || "Company not listed"} · {job.stage || "Unknown stage"} · {job.attempts} attempts</small></span>
                  <small>{job.error || "No error details"}</small>
                </div>
              ))}
            </div>
          )}

          <div className="automation-history">
            <div className="automation-subhead"><b>Recent executions</b><button className="text-button" onClick={onRefresh}>Refresh <RefreshCw size={13} /></button></div>
            {runs.length ? runs.slice(0, 6).map((run: PipelineRunSummary) => (
              <div className="automation-run-row" key={run.id}>
                <span className={`run-status-dot ${run.status}`} />
                <div><b>Run #{run.id} · {run.trigger}</b><small>{formatDate(run.started_at)}</small></div>
                <strong>{run.status}</strong>
              </div>
            )) : <div className="automation-empty">No pipeline executions recorded yet.</div>}
          </div>

          <div className="automation-safety"><ShieldCheck size={15} /><span>Applications are prepared as drafts only. No job-site submission or employer email is sent automatically.</span></div>
        </>
      )}
    </section>
  );
}

/* -------------------------------------------------------
   JOBS
------------------------------------------------------- */

function JobsPage({
  title,
  subtitle,
  jobs,
  query,
  setQuery,
  filter,
  setFilter,
  onManual,
  onRun,
  busy,
  onSave,
  onDismiss,
  onPrepare,
  onSelectCv
}: any) {
  const [activeJob, setActiveJob] = useState<Job | null>(null);

  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="THE OPPORTUNITY BOARD"
        title={title}
        subtitle={subtitle}
        action={
          <button className="btn primary" onClick={onManual}>
            <Plus size={16} /> Add a job
          </button>
        }
      />

      <div className="toolbar">
        <div className="search-box">
          <Search size={17} />
          <input
            value={query}
            onChange={e => setQuery(e.target.value)}
            placeholder="Search roles, companies or locations..."
          />
          {query && (
            <button onClick={() => setQuery("")}>
              <X size={14} />
            </button>
          )}
        </div>

        <div className="filter-select">
          <Filter size={15} />
          <select
            value={filter}
            onChange={e => setFilter(e.target.value)}
          >
            <option value="all">All jobs</option>
            <option value="matched">Matched</option>
            <option value="review">Needs analysis</option>
            <option value="filtered_out">Filtered out</option>
            <option value="dismissed">Dismissed</option>
          </select>
          <ChevronDown size={14} />
        </div>

        <button
          className="btn secondary compact"
          onClick={onRun}
          disabled={busy}
        >
          {busy
            ? <LoaderCircle className="spin" size={15} />
            : <RefreshCw size={15} />}
          Run pipeline
        </button>
      </div>

      <div className="results-meta">
        <span><b>{jobs.length}</b> opportunities</span>
        <span>Sorted by relevance <ChevronDown size={13} /></span>
      </div>

      {jobs.length ? (
        <div className="job-grid">
          {jobs.map((j: Job) => (
            <JobCard
              key={j.id}
              job={j}
              onSelect={() => setActiveJob(j)}
              onSave={() => onSave(j)}
              onDismiss={() => onDismiss(j)}
              onPrepare={() => onPrepare(j)}
              onSelectCv={() => onSelectCv(j)}
            />
          ))}
        </div>
      ) : (
        <div className="panel">
          <EmptyState
            icon={BriefcaseBusiness}
            title="No jobs to show yet"
            text="Run discovery or add a job description manually. You can also paste a LinkedIn job post—no scraping is used."
            action="Add a job manually"
            onClick={onManual}
          />
        </div>
      )}

      {activeJob && (
        <JobDetailModal
          job={activeJob}
          onClose={() => setActiveJob(null)}
          onSave={() => {
            onSave(activeJob);
            setActiveJob(null);
          }}
          onPrepare={() => {
            onPrepare(activeJob);
            setActiveJob(null);
          }}
          onDismiss={() => {
            onDismiss(activeJob);
            setActiveJob(null);
          }}
          onSelectCv={() => onSelectCv(activeJob)}
        />
      )}
    </div>
  );
}

function JobCard({
  job,
  onSelect,
  onSave,
  onDismiss,
  onPrepare,
  onSelectCv
}: any) {
  const score = job.match_score;

  return (
    <article className="job-card">
      <div className="job-card-top">
        <div className="company-logo large">
          {(job.company || "J").slice(0, 1).toUpperCase()}
        </div>

        <div className="job-source">
          {job.source?.replaceAll("_", " ") || "Imported"}
          <span>·</span>
          {job.status.replaceAll("_", " ")}
        </div>

        <button
          className="icon-button tiny"
          onClick={onSelect}
        >
          <MoreHorizontal size={17} />
        </button>
      </div>

      <h3>{job.title}</h3>
      <p className="company-name">
        {job.company || "Company not listed"}
      </p>

      <div className="job-meta">
        <span>
          <MapPin size={13} />
          {job.location || "Location not specified"}
        </span>
        {job.remote === true && (
          <span className="remote-tag">Remote</span>
        )}
      </div>

      <div className="job-score-row">
        <div
          className="score-ring"
          style={{
            "--score": `${Math.max(
              0,
              Math.min(100, score || 0)
            ) * 3.6}deg`
          } as any}
        >
          <span>
            {score === null ? "—" : `${Math.round(score)}%`}
          </span>
        </div>

        <div>
          <b>
            {score === null
              ? "Not scored"
              : score >= 75
                ? "Strong fit"
                : score >= 55
                  ? "Potential fit"
                  : "Needs review"}
          </b>
          <small>
            {job.selected_cv_label
              ? `CV · ${job.selected_cv_label}`
              : "CV not selected yet"}
          </small>
        </div>
      </div>

      {job.explanation && (
        <p className="job-explanation">{job.explanation}</p>
      )}

      {job.filter_reason && (
        <p className="filter-reason">{job.filter_reason}</p>
      )}

      <div className="job-card-actions">
        <button
          className="btn primary small"
          onClick={score !== null && score >= 60 ? onPrepare : onSelect}
        >
          {score !== null && score >= 60
            ? "Prepare application"
            : "View details"}
        </button>

        <button className="btn secondary small" onClick={onSave}>
          Save
        </button>

        <button
          className="icon-button tiny"
          onClick={onDismiss}
          title="Dismiss"
        >
          <X size={15} />
        </button>
      </div>
    </article>
  );
}

function JobDetailModal({
  job,
  onClose,
  onSave,
  onPrepare,
  onDismiss,
  onSelectCv
}: any) {
  let externalUrl = "";

  try {
    const candidate = job.apply_url || job.url;
    const parsed = candidate ? new URL(candidate) : null;

    if (parsed && ["http:", "https:"].includes(parsed.protocol)) {
      externalUrl = parsed.toString();
    }
  } catch {
    externalUrl = "";
  }

  return (
    <Modal
      title={job.title}
      subtitle={`${job.company || "Company not listed"} · ${
        job.location || "Location not specified"
      }`}
      onClose={onClose}
    >
      <div className="detail-content">
        {externalUrl && (
          <a
            className="text-button external-job-link"
            href={externalUrl}
            target="_blank"
            rel="noopener noreferrer"
          >
            Open original job posting <Link2 size={14} />
          </a>
        )}

        <div className="detail-score">
          <div
            className="score-ring big"
            style={{
              "--score": `${Math.max(
                0,
                Math.min(100, job.match_score || 0)
              ) * 3.6}deg`
            } as any}
          >
            <span>
              {job.match_score === null
                ? "—"
                : `${Math.round(job.match_score)}%`}
            </span>
          </div>

          <div>
            <b>Match score</b>
            <small>
              {job.explanation || "No match explanation is available yet."}
            </small>
          </div>
        </div>

        <div className="detail-block">
          <h4>Eligibility</h4>
          <p>
            {job.eligibility
              ? JSON.stringify(job.eligibility, null, 2)
              : "Eligibility has not been assessed yet."}
          </p>
        </div>

        <div className="detail-block">
          <h4>Skill gaps</h4>
          <p>
            {job.skill_gaps
              ? JSON.stringify(job.skill_gaps, null, 2)
              : "No skill-gap details available."}
          </p>
        </div>

        <div className="detail-block">
          <h4>CV selection</h4>
          <p>
            {job.selected_cv_label || "No CV selected"} · {
              job.cv_selection_reason ||
              "Select a CV after uploading your documents."
            }
          </p>
          <button className="text-button" onClick={onSelectCv}>
            Re-evaluate best CV <RefreshCw size={14} />
          </button>
        </div>

        {job.description && (
          <div className="detail-block">
            <h4>Job description</h4>
            <p className="prewrap">{job.description}</p>
          </div>
        )}

        <div className="modal-actions">
          <button className="btn secondary" onClick={onDismiss}>
            Dismiss
          </button>
          <button className="btn secondary" onClick={onSave}>
            Save role
          </button>
          <button className="btn primary" onClick={onPrepare}>
            Prepare application <ArrowRight size={15} />
          </button>
        </div>
      </div>
    </Modal>
  );
}

/* -------------------------------------------------------
   APPLICATIONS
------------------------------------------------------- */

function ApplicationsPage({ apps, onOpen, onRefresh, onError }: any) {
  const [filter, setFilter] = useState("all");

  const shown = apps.filter(
    (a: Application) =>
      filter === "all" ||
      a.status === filter ||
      a.review_status === filter
  );

  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="FROM DRAFT TO DONE"
        title="Application tracker"
        subtitle="Every application, review decision and follow-up—kept in one place."
        action={
          <button className="btn secondary" onClick={onRefresh}>
            <RefreshCw size={15} /> Refresh
          </button>
        }
      />

      <div className="tracker-summary">
        <div>
          <span>Total tracked</span>
          <b>{apps.length}</b>
        </div>
        <div>
          <span>Awaiting review</span>
          <b>
            {apps.filter(
              (a: Application) =>
                a.review_status === "draft" ||
                a.review_status === "none"
            ).length}
          </b>
        </div>
        <div>
          <span>Approved</span>
          <b>
            {apps.filter(
              (a: Application) => a.review_status === "approved"
            ).length}
          </b>
        </div>
        <div>
          <span>Submitted manually</span>
          <b>
            {apps.filter(
              (a: Application) => Boolean(a.submitted_at)
            ).length}
          </b>
        </div>
      </div>

      <div className="toolbar">
        <div className="filter-select">
          <Filter size={15} />
          <select
            value={filter}
            onChange={e => setFilter(e.target.value)}
          >
            <option value="all">All applications</option>
            {[
              "saved",
              "prepared",
              "submitted",
              "interview",
              "offer",
              "rejected",
              "withdrawn",
              "draft",
              "approved"
            ].map(s => (
              <option key={s} value={s}>
                {s.replaceAll("_", " ")}
              </option>
            ))}
          </select>
          <ChevronDown size={14} />
        </div>

        <span className="toolbar-hint">
          Select an application to review its materials and history.
        </span>
      </div>

      <div className="panel table-panel">
        {shown.length ? (
          <div className="application-table">
            <div className="table-head">
              <span>ROLE / COMPANY</span>
              <span>STATUS</span>
              <span>REVIEW</span>
              <span>CV</span>
              <span>UPDATED</span>
              <span>REVIEW</span>
              <span>ACTION</span>
            </div>

            {shown.map((a: Application) => (
              <div
                className="application-row"
                key={a.id}
                role="button"
                tabIndex={0}
                onClick={() => onOpen(a)}
                onKeyDown={e => {
                  if (e.key === "Enter") onOpen(a);
                }}
              >
                <div className="table-role">
                  <div className="company-logo">
                    {(a.company || "J").slice(0, 1).toUpperCase()}
                  </div>
                  <div>
                    <b>{a.job_title}</b>
                    <small>{a.company}</small>
                  </div>
                </div>

                <span><StatusPill value={a.status} /></span>
                <span><StatusPill value={a.review_status} /></span>
                <span className="cv-cell">{a.cv_label || "—"}</span>
                <span className="date-cell">
                  {new Date(a.updated_at).toLocaleDateString()}
                </span>
                <span className="application-open-label">Review</span>
                <button
                  className="btn danger small application-delete"
                  type="button"
                  onClick={async e => {
                  e.stopPropagation();
                    if (!window.confirm(`Delete the application for ${a.job_title} at ${a.company}?`)) return;
                    try {
                      await api(`/applications/${a.id}`, { method: "DELETE" });
                      await onRefresh();
                    } catch (error) {
                      onError(error instanceof Error ? error.message : "Could not delete application.");
                    }
                  }}
                >
                  Delete
                </button>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState
            icon={ClipboardCheck}
            title="Your tracker is ready"
            text="Save a role or prepare an application from your matches. It will appear here for review and tracking."
          />
        )}
      </div>
    </div>
  );
}

/* -------------------------------------------------------
   APPLICATION REVIEW MODAL
------------------------------------------------------- */

function ApplicationModal({
  app,
  onClose,
  onSave,
  onSaveTracking,
  onUpdateStatus,
  onApprove,
  onReject,
  onOpenEmployer,
  onMarkSubmitted,
  emailConfig,
  onSaveRecipient,
  onSendEmail
}: any) {
  const [cover, setCover] = useState(app.cover_letter || "");
  const [subject, setSubject] = useState(app.email_subject || "");
  const [body, setBody] = useState(app.email_body || "");
  const [answers, setAnswers] = useState<{ question: string; answer: string }[]>(app.answers || []);
  const [notes, setNotes] = useState(app.notes || "");
  const [outcome, setOutcome] = useState(app.status || "submitted");
  const [follow, setFollow] = useState(
    app.follow_up_at ? app.follow_up_at.slice(0, 10) : ""
  );
  const [tab, setTab] = useState("cover");
  const [acknowledgeWarnings, setAcknowledgeWarnings] = useState(false);
  const [recipient, setRecipient] = useState(app.recipient_email || "");
  const [sendOnApprove, setSendOnApprove] = useState(true);

  const recipientSaved =
    Boolean(app.recipient_email) &&
    recipient.trim().toLowerCase() === app.recipient_email;

  const emailLocked =
    app.email_status === "sent" ||
    app.email_status === "sending";

  const willSend =
    Boolean(emailConfig.enabled) &&
    sendOnApprove &&
    recipientSaved;

  const submitted =
    Boolean(app.submitted_at) ||
    ["submitted", "interview", "offer", "rejected", "withdrawn"].includes(
      app.status
    );

  const hasWarnings = (app.grounding_warnings || []).length > 0;

  const answersDirty =
    JSON.stringify(answers) !== JSON.stringify(app.answers || []);

  const dirty =
    cover !== app.cover_letter ||
    subject !== app.email_subject ||
    body !== app.email_body ||
    answersDirty;

  const tabs = [
    { id: "cover", label: "Cover letter" },
    { id: "email", label: "Email draft" },
    ...(answers.length
      ? [{ id: "answers", label: `Questions (${answers.length})` }]
      : []),
    { id: "facts", label: "Grounding check" }
  ];

  return (
    <Modal
      title={app.job_title}
      subtitle={`${app.company} · Application #${app.id}`}
      onClose={onClose}
      wide
    >
      <div className="review-layout">
        <div className="review-main">
          <div className="review-status-line">
            <StatusPill value={app.status} />
            <StatusPill value={app.review_status} />

            {app.email_status && app.email_status !== "none" && (
              <StatusPill value={`email_${app.email_status}`} />
            )}

            {app.cv_label && (
              <span className="cv-attached">
                <FileText size={13} />
                {app.cv_label}
              </span>
            )}
          </div>

          <div className="tabs">
            {tabs.map(t => (
              <button
                className={tab === t.id ? "selected" : ""}
                key={t.id}
                onClick={() => setTab(t.id)}
              >
                {t.label}
              </button>
            ))}
          </div>

          {tab === "cover" && (
            <label className="editor-label">
              Edit your cover letter
              <textarea
                rows={15}
                value={cover}
                onChange={e => setCover(e.target.value)}
              />
            </label>
          )}

          {tab === "email" && (
            <div className="email-editor">
              <label>
                Subject
                <input
                  value={subject}
                  onChange={e => setSubject(e.target.value)}
                />
              </label>

              <label>
                Email body
                <textarea
                  rows={12}
                  value={body}
                  onChange={e => setBody(e.target.value)}
                />
              </label>

              <p className="helper">
                If you send this email yourself, attach the selected CV manually.
                ApplyPilot does not send applications to employers.
              </p>
            </div>
          )}

          {tab === "answers" && (
            <div className="answers-editor">
              {answers.map((
                item: { question: string; answer: string },
                index: number
              ) => (
                <label key={`${item.question}-${index}`}>
                  {item.question}
                  <textarea
                    rows={3}
                    value={item.answer || ""}
                    onChange={e =>
                      setAnswers(current =>
                        current.map((answer: any, i: number) =>
                          i === index
                            ? { ...answer, answer: e.target.value }
                            : answer
                        )
                      )
                    }
                  />
                </label>
              ))}
            </div>
          )}

          {tab === "facts" && (
            <div className="grounding-box">
              {app.grounding_warnings?.length ? (
                <>
                  <div className="warning-title">
                    <CircleHelp size={17} /> Claims to verify
                  </div>

                  {app.grounding_warnings.map((w: string, i: number) => (
                    <p key={i}>• {w}</p>
                  ))}
                </>
              ) : (
                <div className="verified-title">
                  <ShieldCheck size={18} />
                  No grounding warnings were reported.
                </div>
              )}

              <p className="helper">
                Read every detail before approval. ApplyPilot drafts from
                the candidate profile and selected CV; you remain responsible
                for accuracy.
              </p>
            </div>
          )}

          <div className="editor-actions">
            {dirty && <span className="unsaved">Unsaved changes</span>}

            <button
              className="btn secondary"
              onClick={() =>
                onSave({
                  cover_letter: cover,
                  email_subject: subject,
                  email_body: body,
                  answers
                })
              }
              disabled={!dirty || emailLocked}
            >
              Save edits
            </button>
          </div>

          {!submitted && !emailLocked && (
            <div className="approval-actions">
              <button className="btn secondary" onClick={onReject}>
                Reject draft
              </button>

              <div className="approval-control">
                {hasWarnings && (
                  <label className="acknowledge-label">
                    <input
                      type="checkbox"
                      checked={acknowledgeWarnings}
                      onChange={e =>
                        setAcknowledgeWarnings(e.target.checked)
                      }
                    />
                    I reviewed and accept the grounding warnings
                  </label>
                )}

                {emailConfig.enabled && (
                  <label className="acknowledge-label">
                    <input
                      type="checkbox"
                      checked={willSend}
                      disabled={!recipientSaved}
                      onChange={e =>
                        setSendOnApprove(e.target.checked)
                      }
                    />
                    Email the employer with the selected CV on approval
                    {!recipientSaved && " (confirm a recipient first)"}
                  </label>
                )}

                <button
                  className="btn primary"
                  onClick={() => onApprove(acknowledgeWarnings, willSend)}
                  disabled={
                    dirty ||
                    (!cover.trim() && !body.trim()) ||
                    (hasWarnings && !acknowledgeWarnings)
                  }
                >
                  {willSend
                    ? "Approve & email employer"
                    : "Approve materials"}
                  <Check size={15} />
                </button>
              </div>
            </div>
          )}
        </div>

        <aside className="review-side">
          <div className="side-card">
            <b>Human review checklist</b>
            <ul>
              <li><CheckCircle2 size={15} /> Confirm your details</li>
              <li><CheckCircle2 size={15} /> Verify skills and claims</li>
              <li><CheckCircle2 size={15} /> Check company and role</li>
              <li><CheckCircle2 size={15} /> Approve before applying</li>
            </ul>
          </div>

          <div className="side-card">
            <b>Application timeline</b>

            <div className="timeline-entry">
              <i />
              <span>Draft created</span>
              <small>{new Date(app.created_at).toLocaleDateString()}</small>
            </div>

            {app.approved_at && (
              <div className="timeline-entry">
                <i />
                <span>Materials approved</span>
                <small>
                  {new Date(app.approved_at).toLocaleDateString()}
                </small>
              </div>
            )}

            {app.submitted_at && (
              <div className="timeline-entry">
                <i />
                <span>Marked submitted</span>
                <small>
                  {new Date(app.submitted_at).toLocaleDateString()}
                </small>
              </div>
            )}
          </div>

          <div className="side-card">
            <b>Employer email</b>

            {emailLocked ? (
              <p>
                {app.email_status === "sent"
                  ? `Sent to ${app.recipient_email} on ${
                      new Date(app.email_sent_at).toLocaleString()
                    }. This does not confirm the employer received it, and the application is not marked as submitted.`
                  : "Sending…"}
              </p>
            ) : (
              <>
                <label>
                  Recipient address
                  <input
                    type="email"
                    value={recipient}
                    onChange={e => setRecipient(e.target.value)}
                    placeholder="recruiter@company.com"
                  />
                </label>

                {(app.suggested_recipients || [])
                  .filter((x: string) => x !== recipient)
                  .map((x: string) => (
                    <button
                      key={x}
                      className="text-button"
                      onClick={() => setRecipient(x)}
                    >
                      Use {x}
                    </button>
                  ))}

                <button
                  className="btn secondary block"
                  disabled={!recipient.trim() || recipientSaved}
                  onClick={() => onSaveRecipient(recipient)}
                >
                  Confirm recipient
                </button>

                <p className="helper">
                  Only an address you confirm here is used.
                  Suggestions come from the job post.
                </p>

                {app.email_status === "failed" && (
                  <p className="helper" style={{ color: "#b34f3c" }}>
                    Last attempt failed: {app.email_error}
                  </p>
                )}

                {emailConfig.enabled &&
                  app.review_status === "approved" &&
                  !submitted && (
                    <button
                      className="btn primary block"
                      disabled={!recipientSaved}
                      onClick={onSendEmail}
                    >
                      <Send size={15} />
                      {app.email_status === "failed"
                        ? "Retry email"
                        : "Send email now"}
                    </button>
                  )}

                {!emailConfig.enabled && (
                  <p className="helper">
                    Employer email is off (EMPLOYER_EMAIL_ENABLED=false).
                  </p>
                )}
              </>
            )}
          </div>

          <div className="side-card">
            <b>Next step</b>

            {app.review_status === "approved" && !submitted ? (
              <>
                <p>
                  Open the employer's application page and submit manually.
                </p>

                <button
                  className="btn primary block"
                  onClick={onOpenEmployer}
                >
                  <Link2 size={15} /> Open employer page
                </button>

                <button
                  className="btn secondary block"
                  onClick={onMarkSubmitted}
                >
                  I submitted manually
                </button>
              </>
            ) : submitted ? (
              <>
                <p>Update your outcome and follow-up notes.</p>

                <label>
                  Application outcome
                  <select
                    value={outcome}
                    onChange={e => setOutcome(e.target.value)}
                  >
                    {[
                      "submitted",
                      "interview",
                      "offer",
                      "rejected",
                      "withdrawn"
                    ].map(value => (
                      <option key={value} value={value}>
                        {value.replaceAll("_", " ")}
                      </option>
                    ))}
                  </select>
                </label>

                <button
                  className="btn secondary block"
                  onClick={() => onUpdateStatus(outcome)}
                  disabled={outcome === app.status}
                >
                  Update outcome
                </button>

                <label>
                  Follow-up date
                  <input
                    type="date"
                    value={follow}
                    onChange={e => setFollow(e.target.value)}
                  />
                </label>

                <label>
                  Notes
                  <textarea
                    rows={3}
                    value={notes}
                    onChange={e => setNotes(e.target.value)}
                  />
                </label>

                <button
                  className="btn secondary block"
                  onClick={() =>
                    onSaveTracking({
                      notes,
                      follow_up_at: follow
                        ? new Date(`${follow}T12:00:00`).toISOString()
                        : null
                    })
                  }
                >
                  Save tracking notes
                </button>
              </>
            ) : (
              <p>
                Review and approve your materials to unlock the employer link.
              </p>
            )}
          </div>
        </aside>
      </div>
    </Modal>
  );
}

/* -------------------------------------------------------
   CV LIBRARY
------------------------------------------------------- */

function CvPage({ cvs, onUpload, onUpdate, onDelete }: any) {
  const [preview, setPreview] = useState<{
    id: number;
    text: string
  } | null>(null);

  const [loading, setLoading] = useState(false);

  const loadPreview = async (cv: Cv) => {
    setLoading(true);

    try {
      const text = await apiText(`/cvs/${cv.id}/text`);
      setPreview({ id: cv.id, text });
    } catch (error) {
      setPreview({
        id: cv.id,
        text: error instanceof Error
          ? error.message
          : "Unable to load preview."
      });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="YOUR DOCUMENT COLLECTION"
        title="CV library"
        subtitle="Keep your original CVs organised. ApplyPilot compares them and recommends the best fit—without rewriting them."
      />

      <div className="cv-intro">
        <div className="cv-intro-icon">
          <FileText size={22} />
        </div>

        <div>
          <b>Your CVs stay yours.</b>
          <p>
            Upload PDF or DOCX files. The AI extracts skills to compare
            each existing CV with a job. Original files are never modified
            or generated.
          </p>
        </div>

        <div className="cv-count">
          <strong>{cvs.length}</strong>
          <span>CVs stored</span>
        </div>
      </div>

      <div className="upload-card">
        <form
          onSubmit={e => {
            e.preventDefault();
            void onUpload(new FormData(e.currentTarget));
            e.currentTarget.reset();
          }}
        >
          <div className="upload-symbol">
            <Upload size={22} />
          </div>

          <div className="upload-copy">
            <b>Add an existing CV</b>
            <span>
              PDF or DOCX · Maximum file size is configured by your backend.
            </span>
          </div>

          <label className="btn secondary file-picker">
            Choose file
            <input
              type="file"
              name="file"
              accept=".pdf,.docx"
              required
            />
          </label>

          <input
            className="label-input"
            name="label"
            placeholder="CV label (e.g. AI / Software)"
          />

          <button className="btn primary" type="submit">
            <Plus size={15} /> Upload CV
          </button>
        </form>
      </div>

      <div className="section-heading">
        <h2>Your documents</h2>
        <span>{cvs.length} files</span>
      </div>

      {cvs.length ? (
        <div className="cv-grid">
          {cvs.map((cv: Cv) => (
            <div className="cv-card" key={cv.id}>
              <div className="cv-file-icon">
                <FileText size={22} />
                <span>
                  {cv.filename.toLowerCase().endsWith(".pdf")
                    ? "PDF"
                    : "DOCX"}
                </span>
              </div>

              <div className="cv-card-content">
                <b>{cv.label}</b>
                <span>{cv.filename}</span>
                <small>
                  {(cv.size_bytes / 1024).toFixed(0)} KB · Added{" "}
                  {new Date(cv.created_at).toLocaleDateString()}
                </small>

                <div className="skill-tags">
                  {(cv.skills || []).slice(0, 5).map((s: string) => (
                    <em key={s}>{s}</em>
                  ))}
                </div>
              </div>

              <div className="cv-card-actions">
                <button
                  className="icon-button"
                  title="Preview extracted text"
                  onClick={() => void loadPreview(cv)}
                >
                  <FileText size={16} />
                </button>

                <button
                  className="icon-button"
                  title={cv.is_active ? "Deactivate" : "Activate"}
                  onClick={() =>
                    onUpdate(cv, { is_active: !cv.is_active })
                  }
                >
                  {cv.is_active
                    ? <CheckCircle2 size={16} />
                    : <Activity size={16} />}
                </button>

                <button
                  className="icon-button danger"
                  title="Delete CV"
                  onClick={() => {
                    if (confirm(`Delete ${cv.label}?`)) onDelete(cv);
                  }}
                >
                  <X size={16} />
                </button>
              </div>

              <span className={`active-label ${cv.is_active ? "on" : ""}`}>
                {cv.is_active ? "ACTIVE" : "INACTIVE"}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <EmptyState
          icon={FileText}
          title="Your CV library is empty"
          text="Upload your existing PDF or DOCX CVs to let ApplyPilot compare them against each role."
        />
      )}

      {preview && (
        <Modal
          title="Extracted CV text"
          subtitle={
            cvs.find((c: Cv) => c.id === preview.id)?.filename || ""
          }
          onClose={() => setPreview(null)}
        >
          <pre className="cv-preview">
            {loading ? "Loading..." : preview.text}
          </pre>
        </Modal>
      )}
    </div>
  );
}

/* -------------------------------------------------------
   PROFILE
------------------------------------------------------- */

function ProfilePage({ profile, onSave }: any) {
  const csv = (v: string[]) => (v || []).join(", ");

  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="THE SIGNAL BEHIND YOUR MATCHES"
        title="Candidate profile"
        subtitle="Tell ApplyPilot what is true about you and what roles you want. These verified details ground every recommendation and draft."
      />

      <form
        className="profile-form panel"
        onSubmit={e => {
          e.preventDefault();
          void onSave(new FormData(e.currentTarget));
        }}
      >
        <div className="form-section">
          <div className="form-section-title">
            <div className="section-icon lilac">
              <UserRound size={18} />
            </div>
            <div>
              <h2>Personal details</h2>
              <p>Basic information used in application drafts.</p>
            </div>
          </div>

          <div className="form-grid">
            <label>
              Full name
              <input name="full_name" defaultValue={profile.full_name} />
            </label>

            <label>
              Email address
              <input
                name="email"
                type="email"
                defaultValue={profile.email}
              />
            </label>

            <label>
              Phone number
              <input name="phone" defaultValue={profile.phone} />
            </label>

            <label>
              Location
              <input
                name="location"
                defaultValue={profile.location || "Sri Lanka"}
              />
            </label>

            <label className="full">
              Professional summary
              <textarea
                name="summary"
                rows={3}
                defaultValue={profile.summary}
              />
            </label>
          </div>
        </div>

        <div className="form-section">
          <div className="form-section-title">
            <div className="section-icon mint">
              <Sparkles size={18} />
            </div>
            <div>
              <h2>Skills & qualifications</h2>
              <p>
                Separate items with commas. Use only skills and
                qualifications you can support.
              </p>
            </div>
          </div>

          <div className="form-grid">
            <label className="full">
              Skills
              <input
                name="skills"
                defaultValue={csv(profile.skills)}
                placeholder="Python, FastAPI, React, PostgreSQL"
              />
            </label>

            <label className="full">
              Qualifications
              <input
                name="qualifications"
                defaultValue={csv(profile.qualifications)}
                placeholder="BSc Computer Science, certifications..."
              />
            </label>

            <label className="full">
              Verified facts
              <textarea
                name="verified_facts"
                rows={3}
                defaultValue={csv(profile.verified_facts)}
                placeholder="Facts the AI is allowed to use in your application drafts..."
              />
            </label>
          </div>
        </div>

        <div className="form-section">
          <div className="form-section-title">
            <div className="section-icon peach">
              <Target size={18} />
            </div>
            <div>
              <h2>Role preferences</h2>
              <p>
                Control the roles and skills ApplyPilot should prioritise or exclude.
              </p>
            </div>
          </div>

          <div className="form-grid">
            <label className="full">
              Target job titles
              <input
                name="target_titles"
                defaultValue={csv(profile.target_titles)}
                placeholder="Junior AI Engineer, GenAI Engineer..."
              />
            </label>

            <label className="full">
              Target skills
              <input
                name="target_skills"
                defaultValue={csv(profile.target_skills)}
                placeholder="LLM, LangGraph, Python..."
              />
            </label>

            <label className="full">
              Excluded title keywords
              <input
                name="excluded_title_keywords"
                defaultValue={csv(profile.excluded_title_keywords)}
                placeholder="MERN, .NET, ASP.NET, C#"
              />
            </label>

            <label>
              Years of experience
              <input
                name="experience_years"
                type="number"
                min="0"
                step="0.5"
                defaultValue={profile.experience_years ?? ""}
              />
            </label>

            <label>
              Experience tolerance (years)
              <input
                name="experience_tolerance_years"
                type="number"
                min="0"
                step="0.5"
                defaultValue={profile.experience_tolerance_years ?? 2}
              />
            </label>

            <label>
              Maximum required experience
              <input
                name="max_required_experience_years"
                type="number"
                min="0"
                step="0.5"
                defaultValue={profile.max_required_experience_years ?? ""}
              />
            </label>
          </div>
        </div>

        <div className="profile-save">
          <div>
            <ShieldCheck size={16} />
            <span>Your verified facts are used to avoid invented claims.</span>
          </div>
          <button className="btn primary">
            <Check size={16} /> Save candidate profile
          </button>
        </div>
      </form>
    </div>
  );
}

/* -------------------------------------------------------
   SHARED COMPONENTS
------------------------------------------------------- */

function PageHeading({
  eyebrow,
  title,
  subtitle,
  action
}: any) {
  return (
    <div className="page-heading">
      <div>
        <div className="eyebrow">{eyebrow}</div>
        <h1>{title}</h1>
        <p className="page-subtitle">{subtitle}</p>
      </div>

      {action && (
        <div className="heading-action">{action}</div>
      )}
    </div>
  );
}

function StatusPill({ value }: any) {
  const v = String(value || "unknown");

  return (
    <span
      className={`status-pill ${
        ["approved", "offer", "interview", "submitted", "email_sent"].includes(v)
          ? "success"
          : ["rejected", "withdrawn", "filtered_out", "email_failed"].includes(v)
            ? "danger"
            : ["draft", "prepared", "saved", "none", "email_sending"].includes(v)
              ? "warning"
              : "neutral"
      }`}
    >
      {v.replaceAll("_", " ")}
    </span>
  );
}

function EmptyState({
  icon: Icon,
  title,
  text,
  action,
  onClick
}: any) {
  return (
    <div className="empty-state">
      <div className="empty-icon">
        <Icon size={22} />
      </div>
      <b>{title}</b>
      <p>{text}</p>

      {action && (
        <button
          className="btn secondary small"
          onClick={onClick}
        >
          {action} <ArrowRight size={14} />
        </button>
      )}
    </div>
  );
}

function Modal({
  title,
  subtitle,
  onClose,
  children,
  wide
}: any) {
  return (
    <div
      className="modal-backdrop"
      onMouseDown={e => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <section className={`modal ${wide ? "wide" : ""}`}>
        <header className="modal-header">
          <div>
            <h2>{title}</h2>
            <p>{subtitle}</p>
          </div>

          <button className="icon-button" onClick={onClose}>
            <X size={19} />
          </button>
        </header>

        <div className="modal-body">{children}</div>
      </section>
    </div>
  );
}

export default App;
