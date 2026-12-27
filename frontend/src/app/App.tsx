import { Link, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { AuthProvider, useAuth } from "../features/auth/AuthContext";
import { LoginPage } from "../features/auth/LoginPage";
import { ProtectedRoute } from "../features/auth/ProtectedRoute";
import { SessionsPage } from "../features/auth/SessionsPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { DocumentsPage } from "../features/documents/DocumentsPage";
import { LessonDetailPage } from "../features/lessons/LessonDetailPage";
import { LessonsPage } from "../features/lessons/LessonsPage";
import { ProfilePage } from "../features/profile/ProfilePage";

function BrandMark() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 28 28"
      className="h-6 w-6 shrink-0 text-pine"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M5 7.5C5 6.4 5.9 5.5 7 5.5H12.5C13.3 5.5 14 6.2 14 7V22.5C13.3 21.6 12.1 21 10.7 21H7C5.9 21 5 20.1 5 19V7.5Z" />
      <path d="M23 7.5C23 6.4 22.1 5.5 21 5.5H15.5C14.7 5.5 14 6.2 14 7V22.5C14.7 21.6 15.9 21 17.3 21H21C22.1 21 23 20.1 23 19V7.5Z" />
    </svg>
  );
}

function navLinkClass({ isActive }: { isActive: boolean }) {
  return `rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
    isActive
      ? "bg-pine-soft text-pine"
      : "text-ink-muted hover:bg-paper-canvas hover:text-ink"
  }`;
}

function AppShell() {
  const navigate = useNavigate();
  const location = useLocation();
  const { status, user, logout } = useAuth();
  const isLoginRoute = location.pathname === "/login";

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="flex min-h-screen flex-col bg-paper-canvas text-ink">
      <header className="sticky top-0 z-10 border-b border-paper-border bg-paper-linen/95 backdrop-blur-sm">
        <nav
          aria-label="Primary navigation"
          className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-3.5"
        >
          <Link to="/" className="flex items-center gap-2.5 text-ink">
            <BrandMark />
            <span className="font-editorial text-lg font-semibold leading-tight tracking-tight">
              AI Content Personalization Engine
            </span>
          </Link>

          <div className="flex flex-wrap items-center gap-1.5 text-sm">
            {status === "authenticated" && user ? (
              <>
                <NavLink to="/dashboard" className={navLinkClass}>
                  Dashboard
                </NavLink>
                <NavLink to="/lessons" className={navLinkClass}>
                  Lessons
                </NavLink>
                <NavLink to="/documents" className={navLinkClass}>
                  Documents
                </NavLink>
                <NavLink to="/profile" className={navLinkClass}>
                  Preferences
                </NavLink>
                <NavLink to="/sessions" className={navLinkClass}>
                  Sessions
                </NavLink>
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  className="ml-2 rounded-lg border border-paper-border-strong bg-paper-surface px-3 py-1.5 text-sm font-medium text-ink transition-colors hover:bg-paper-canvas"
                >
                  Sign out
                </button>
              </>
            ) : (
              <>
                <span className="hidden rounded-full border border-pine-border bg-pine-soft px-3 py-1 text-xs font-medium text-pine sm:inline-block">
                  Editorial Study Edition
                </span>
                {!isLoginRoute ? (
                  <Link
                    to="/login"
                    className="rounded-lg bg-pine px-4 py-1.5 font-medium text-white transition-colors hover:bg-pine-hover"
                  >
                    Sign in
                  </Link>
                ) : null}
              </>
            )}
          </div>
        </nav>
      </header>

      <main
        className={
          isLoginRoute
            ? "flex flex-1 flex-col"
            : "mx-auto w-full max-w-6xl flex-1 px-6 py-10"
        }
      >
        <Routes>
          <Route
            path="/"
            element={
              <section className="paper-card overflow-hidden rounded-2xl">
                <div className="grid items-center gap-8 p-8 sm:p-12 lg:grid-cols-12">
                  <div className="lg:col-span-7">
                    <span className="inline-block rounded-full border border-pine-border bg-pine-soft px-3 py-1 text-xs font-medium text-pine">
                      Learn in your own words.
                    </span>
                    <h1 className="mt-5 text-4xl font-medium leading-tight text-ink sm:text-5xl">
                      Multi-Agent AI Content Personalization Engine
                    </h1>
                    <p className="mt-4 max-w-2xl text-base leading-relaxed text-ink-muted">
                      Upload study material or explore any topic. A five-agent workflow drafts
                      structured lessons, adapts them to your pace and style, and lets you compare
                      every revision side by side.
                    </p>
                    <div className="mt-8 flex flex-wrap gap-3">
                      <Link
                        to="/login"
                        className="inline-flex items-center justify-center rounded-lg bg-pine px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-pine-hover"
                      >
                        Get started
                      </Link>
                      <Link
                        to="/login"
                        className="inline-flex items-center justify-center rounded-lg border border-paper-border-strong bg-paper-surface px-5 py-2.5 text-sm font-medium text-ink transition-colors hover:bg-paper-linen"
                      >
                        Sign in
                      </Link>
                    </div>
                  </div>
                  <div className="hidden lg:col-span-5 lg:flex lg:justify-center">
                    <div className="w-full max-w-sm rounded-xl border border-paper-border bg-paper-linen p-6">
                      <div className="space-y-4">
                        <div className="flex items-center justify-between border-b border-paper-border pb-3">
                          <span className="text-xs font-medium uppercase tracking-wider text-ink-muted">
                            Workflow
                          </span>
                          <span className="rounded-full bg-pine-soft px-2.5 py-0.5 text-xs font-medium text-pine">
                            Verified
                          </span>
                        </div>
                        <ul className="space-y-3 text-sm text-ink">
                          <li className="flex items-start gap-2.5">
                            <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-pine" />
                            <span>Private PDF, DOCX, and TXT ingestion</span>
                          </li>
                          <li className="flex items-start gap-2.5">
                            <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-pine" />
                            <span>Adapted to your level, style, and language</span>
                          </li>
                          <li className="flex items-start gap-2.5">
                            <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-terracotta" />
                            <span>Transparent version history &amp; side-by-side diffs</span>
                          </li>
                        </ul>
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            }
          />
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/dashboard"
            element={
              <ProtectedRoute>
                <DashboardPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/documents"
            element={
              <ProtectedRoute>
                <DocumentsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/lessons"
            element={
              <ProtectedRoute>
                <LessonsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/lessons/:lessonId"
            element={
              <ProtectedRoute>
                <LessonDetailPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/profile"
            element={
              <ProtectedRoute>
                <ProfilePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/sessions"
            element={
              <ProtectedRoute>
                <SessionsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="*"
            element={
              <section className="paper-card mx-auto max-w-lg rounded-2xl p-8 text-center">
                <h1 className="text-2xl font-medium text-ink">Page not found</h1>
                <p className="mt-2 text-sm text-ink-muted">
                  The page you were looking for doesn&apos;t exist or has been moved.
                </p>
                <Link
                  to="/"
                  className="mt-5 inline-block rounded-lg bg-pine px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-pine-hover"
                >
                  Return home
                </Link>
              </section>
            }
          />
        </Routes>
      </main>
    </div>
  );
}

export function App() {
  return (
    <AuthProvider>
      <AppShell />
    </AuthProvider>
  );
}
