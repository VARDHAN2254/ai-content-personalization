import { Link, Route, Routes } from "react-router-dom";

export function App() {
  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-slate-200 bg-white">
        <nav
          aria-label="Primary navigation"
          className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4"
        >
          <Link to="/" className="font-semibold text-slate-900">
            AI Content Personalization Engine
          </Link>
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700">
            Phase 2 Foundation
          </span>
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
                  Frontend presentation scaffold (React, TypeScript strict, Tailwind CSS).
                  Authentication, topic generation, document upload, lesson viewer, diff viewer,
                  and feedback workflows follow in Phases 3–6.
                </p>
              </section>
            }
          />
          <Route
            path="*"
            element={
              <section className="rounded-xl border border-slate-200 bg-white p-8">
                <h1 className="text-xl font-semibold text-slate-900">Page not found</h1>
                <Link to="/" className="mt-4 inline-block text-sm font-medium text-blue-700 underline">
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
