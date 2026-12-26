import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, apiRequest } from "../../services/apiClient";
import type { AuthMeResponse, MessageResponse, OtpPurpose } from "../../types/api";
import { useAuth } from "./AuthContext";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "/api/v1";

const ERROR_MESSAGES: Record<string, string> = {
  account_link_required:
    "An account with this email already exists. Sign in with your linked provider first to connect Google.",
};

export function LoginPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { ensureCsrf, applyAuthenticated } = useAuth();

  const urlError = searchParams.get("error");
  const [step, setStep] = useState<"request" | "verify">("request");
  const [email, setEmail] = useState("");
  const [purpose, setPurpose] = useState<OtpPurpose>("login");
  const [code, setCode] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(
    urlError ? (ERROR_MESSAGES[urlError] ?? "Sign-in could not be completed. Please try again.") : null
  );
  const [submitting, setSubmitting] = useState(false);

  async function handleRequestOtp(event: FormEvent) {
    event.preventDefault();
    setErrorMessage(null);
    setStatusMessage(null);
    const trimmed = email.trim();
    if (!trimmed || !trimmed.includes("@")) {
      setErrorMessage("Please enter a valid email address.");
      return;
    }
    setSubmitting(true);
    try {
      const csrf = await ensureCsrf(false);
      const res = await apiRequest<MessageResponse>("/auth/otp/request", {
        method: "POST",
        csrfToken: csrf,
        body: { email: trimmed, purpose },
      });
      setStatusMessage(res.message);
      setStep("verify");
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : "Could not send verification code. Please try again."
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleVerifyOtp(event: FormEvent) {
    event.preventDefault();
    setErrorMessage(null);
    const trimmedCode = code.trim();
    if (!/^\d{6}$/.test(trimmedCode)) {
      setErrorMessage("Enter the 6-digit numeric verification code.");
      return;
    }
    setSubmitting(true);
    try {
      const csrf = await ensureCsrf(false);
      const me = await apiRequest<AuthMeResponse>("/auth/otp/verify", {
        method: "POST",
        csrfToken: csrf,
        body: { email: email.trim(), code: trimmedCode, purpose },
      });
      await applyAuthenticated(me);
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : "Verification failed. Please check the code."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="mx-auto max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
      <h1 className="text-2xl font-bold text-slate-900">Sign in</h1>
      <p className="mt-2 text-sm text-slate-600">
        Sign in with Google or a one-time email code. Sessions use secure HttpOnly cookies.
      </p>

      {errorMessage ? (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          {errorMessage}
        </div>
      ) : null}

      {statusMessage ? (
        <div
          role="status"
          className="mt-4 rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800"
        >
          {statusMessage}
        </div>
      ) : null}

      <div className="mt-6">
        <a
          href={`${API_BASE}/auth/google/start?intent=login`}
          className="flex w-full items-center justify-center rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-900 hover:bg-slate-50"
        >
          Continue with Google
        </a>
      </div>

      <div className="my-6 flex items-center gap-3 text-xs uppercase tracking-wide text-slate-400">
        <span className="h-px flex-1 bg-slate-200" />
        <span>Or email OTP</span>
        <span className="h-px flex-1 bg-slate-200" />
      </div>

      {step === "request" ? (
        <form onSubmit={handleRequestOtp} className="space-y-4" noValidate>
          <div>
            <label htmlFor="otp-email" className="block text-sm font-medium text-slate-700">
              Email address
            </label>
            <input
              id="otp-email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
            />
          </div>

          <div>
            <label htmlFor="otp-purpose" className="block text-sm font-medium text-slate-700">
              Purpose
            </label>
            <select
              id="otp-purpose"
              value={purpose}
              onChange={(e) => setPurpose(e.target.value as OtpPurpose)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
            >
              <option value="login">Sign in</option>
              <option value="account_recovery">Account recovery</option>
            </select>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {submitting ? "Sending…" : "Send verification code"}
          </button>
        </form>
      ) : (
        <form onSubmit={handleVerifyOtp} className="space-y-4" noValidate>
          <div>
            <label htmlFor="otp-code" className="block text-sm font-medium text-slate-700">
              6-digit verification code
            </label>
            <input
              id="otp-code"
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tracking-widest text-slate-900"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {submitting ? "Verifying…" : "Verify and sign in"}
          </button>

          <button
            type="button"
            onClick={() => {
              setStep("request");
              setCode("");
              setErrorMessage(null);
            }}
            className="w-full text-sm font-medium text-slate-600 underline"
          >
            Use a different email or resend
          </button>
        </form>
      )}
    </section>
  );
}
