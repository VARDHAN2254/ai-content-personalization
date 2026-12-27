import { Link, Route, Routes, useNavigate } from "react-router-dom";
import { AuthProvider, useAuth } from "../features/auth/AuthContext";
import { LoginPage } from "../features/auth/LoginPage";
import { ProtectedRoute } from "../features/auth/ProtectedRoute";
import { SessionsPage } from "../features/auth/SessionsPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { DocumentsPage } from "../features/documents/DocumentsPage";
import { LessonDetailPage } from "../features/lessons/LessonDetailPage";
import { LessonsPage } from "../features/lessons/LessonsPage";
import { ProfilePage } from "../features/profile/ProfilePage";

function AppShell() {
  const navigate = useNavigate();
  const { status, user, logout } = useAuth();

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-slate-200 bg-white">
        <nav
          aria-label="Primary navigation"
          className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-6 py-4"
        >
          <Link to="/" className="font-semibold text-slate-900">
            AI Content Personalization Engine
          </Link>

          <div className="flex items-center gap-4 text-sm">
            {status === "authenticated" && user ? (
              <>
                <Link to="/dashboard" className="text-slate-700 hover:text-slate-900">
                  Dashboard
                </Link>
                <Link to="/lessons" className="text-slate-700 hover:text-slate-900">
                  Lessons
                </Link>
                <Link to="/documents" className="text-slate-700 hover:text-slate-900">
                  Documents
                </Link>
                <Link to="/profile" className="text-slate-700 hover:text-slate-900">
                  Preferences
                </Link>
                <Link to="/sessions" className="text-slate-700 hover:text-slate-900">
                  Sessions
                </Link>
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 font-medium text-slate-800 hover:bg-slate-50"
                >
                  Sign out
                </button>
              </>
            ) : (
              <>
                    <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700">
                  Phase 6 Feedback &amp; Diff Viewer
                </span>
                <Link
                  to="/login"
                  className="rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800"
                >
                  Sign in
                </Link>
              </>
            )}
          </div>
        </nav>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-12">
        <Routes>
          <Route
            path="/"
            element={
              <section className="rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
                <h1 className="text-2xl font-bold text-slate-900">
                  Multi-Agent AI Content Personalization Engine
                </h1>
                <p className="mt-3 max-w-2xl text-slate-600">
                  Personalized educational platform powered by a five-agent workflow. Sign in with
                  Google or Email OTP to configure your learning profile and manage active
                  sessions.
                </p>
                <div className="mt-6">
                  <Link
                    to="/login"
                    className="inline-block rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
                  >
                    Get started
                  </Link>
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
              <section className="rounded-xl border border-slate-200 bg-white p-8">
                <h1 className="text-xl font-semibold text-slate-900">Page not found</h1>
                <Link
                  to="/"
                  className="mt-4 inline-block text-sm font-medium text-blue-700 underline"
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
