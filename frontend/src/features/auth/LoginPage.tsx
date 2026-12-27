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

function EditorialIllustration() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 360 220"
      className="w-full max-w-sm"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
    >
      {/* Subtle architectural line-art arches */}
      <path
        d="M210 155V86C210 67 224 53 242 53C260 53 274 67 274 86V155"
        stroke="#2D5A43"
        strokeWidth="1.2"
        strokeOpacity="0.45"
      />
      <path
        d="M242 155V96C242 82 252 72 266 72C280 72 290 82 290 96V155"
        stroke="#B5653B"
        strokeWidth="1.1"
        strokeOpacity="0.45"
      />
      <path d="M54 156L176 92L312 156L190 206L54 156Z" stroke="#CBC3B4" strokeWidth="1" />

      {/* Stacked paper sheets */}
      <path
        d="M66 138L130 105L190 132L126 165L66 138Z"
        fill="#FFFFFF"
        stroke="#2D5A43"
        strokeWidth="1.2"
      />
      <path
        d="M66 146L126 173L190 140"
        stroke="#2D5A43"
        strokeWidth="1.1"
        strokeOpacity="0.7"
      />
      <path
        d="M66 154L126 181L190 148"
        stroke="#2D5A43"
        strokeWidth="1.1"
        strokeOpacity="0.45"
      />

      {/* Open book centered */}
      <path
        d="M118 118C138 106 160 106 178 122C196 106 218 106 238 118L222 146C204 136 188 138 178 150C168 138 152 136 134 146L118 118Z"
        fill="#FAF8F4"
        stroke="#2D5A43"
        strokeWidth="1.4"
      />
      <path d="M178 122V150" stroke="#9E532E" strokeWidth="1.3" />
      <path d="M138 124C149 119 161 120 170 127" stroke="#CBC3B4" strokeWidth="1" />
      <path d="M142 132C152 128 162 129 170 135" stroke="#CBC3B4" strokeWidth="1" />
      <path d="M218 124C207 119 195 120 186 127" stroke="#CBC3B4" strokeWidth="1" />
      <path d="M214 132C204 128 194 129 186 135" stroke="#CBC3B4" strokeWidth="1" />

      {/* Accent paper sheets leaning behind */}
      <path
        d="M108 108V48L158 28V88"
        fill="#F7F5F0"
        stroke="#2D5A43"
        strokeWidth="1.2"
        strokeOpacity="0.65"
      />
      <path d="M120 62L146 52" stroke="#CBC3B4" strokeWidth="1" />
      <path d="M120 74L146 64" stroke="#CBC3B4" strokeWidth="1" />
      <path d="M120 86L140 78" stroke="#CBC3B4" strokeWidth="1" />

      {/* Minimal terracotta bookmark accent */}
      <path d="M196 112L204 114L202 129L196 124L192 127L196 112Z" fill="#B5653B" fillOpacity="0.85" />
    </svg>
  );
}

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
    <div className="grid flex-1 lg:grid-cols-2">
      {/* Editorial left panel */}
      <aside className="hidden flex-col justify-between border-r border-paper-border bg-paper-linen px-12 py-14 lg:flex xl:px-20">
        <div>
          <span className="inline-block rounded-full border border-pine-border bg-pine-soft px-3 py-1 text-xs font-medium text-pine">
            Personalized learning &amp; research
          </span>
        </div>

        <div className="my-auto max-w-md py-8">
          <div className="mb-8">
            <EditorialIllustration />
          </div>
          <h2 className="text-4xl font-medium leading-tight text-ink xl:text-5xl">
            Learn in your own words.
          </h2>
          <p className="mt-4 text-base leading-relaxed text-ink-muted">
            A calm, structured learning workspace that adapts uploaded documents and complex topics
            to your level, explanation style, and preferred language.
          </p>
        </div>

        <p className="text-xs text-ink-muted">
          Protected with HttpOnly cookies · CSRF double-submit verification · Multi-agent workflow
        </p>
      </aside>

      {/* Sign-in card panel */}
      <div className="flex flex-1 items-center justify-center bg-paper-canvas px-6 py-12 sm:px-10">
        <section className="paper-card w-full max-w-md rounded-2xl p-8 sm:p-10">
          <div className="text-center">
            <h1 className="text-3xl font-medium text-ink">Sign in</h1>
            <p className="mt-2 text-sm text-ink-muted">
              Sign in with Google or a one-time email code. Sessions use secure HttpOnly cookies.
            </p>
          </div>

          {errorMessage ? (
            <div
              role="alert"
              className="mt-5 rounded-lg border border-crimson-border bg-crimson-soft px-4 py-3 text-sm text-crimson"
            >
              {errorMessage}
            </div>
          ) : null}

          {statusMessage ? (
            <div
              role="status"
              className="mt-5 rounded-lg border border-pine-border bg-pine-soft px-4 py-3 text-sm text-pine"
            >
              {statusMessage}
            </div>
          ) : null}

          <div className="mt-7">
            <a
              href={`${API_BASE}/auth/google/start?intent=login`}
              className="flex w-full items-center justify-center gap-2.5 rounded-lg border border-paper-border-strong bg-paper-surface px-4 py-2.5 text-sm font-medium text-ink transition-colors hover:bg-paper-linen"
            >
              <svg aria-hidden="true" viewBox="0 0 24 24" className="h-4 w-4">
                <path
                  fill="#4285F4"
                  d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                />
                <path
                  fill="#34A853"
                  d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                />
                <path
                  fill="#FBBC05"
                  d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
                />
                <path
                  fill="#EA4335"
                  d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
                />
              </svg>
              <span>Continue with Google</span>
            </a>
          </div>

          <div className="my-6 flex items-center gap-3 text-xs font-medium uppercase tracking-wider text-ink-muted">
            <span className="h-px flex-1 bg-paper-border" />
            <span>Or email OTP</span>
            <span className="h-px flex-1 bg-paper-border" />
          </div>

          {step === "request" ? (
            <form onSubmit={handleRequestOtp} className="space-y-4" noValidate>
              <div>
                <label htmlFor="otp-email" className="block text-sm font-medium text-ink">
                  Email address
                </label>
                <input
                  id="otp-email"
                  type="email"
                  autoComplete="email"
                  required
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink placeholder:text-ink-muted/70 focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
                />
              </div>

              <div>
                <label htmlFor="otp-purpose" className="block text-sm font-medium text-ink">
                  Purpose
                </label>
                <select
                  id="otp-purpose"
                  value={purpose}
                  onChange={(e) => setPurpose(e.target.value as OtpPurpose)}
                  className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-sm text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
                >
                  <option value="login">Sign in</option>
                  <option value="account_recovery">Account recovery</option>
                </select>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="mt-2 w-full rounded-lg bg-pine px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-pine-hover disabled:opacity-50"
              >
                {submitting ? "Sending…" : "Send verification code"}
              </button>
            </form>
          ) : (
            <form onSubmit={handleVerifyOtp} className="space-y-4" noValidate>
              <div>
                <label htmlFor="otp-code" className="block text-sm font-medium text-ink">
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
                  className="mt-1.5 w-full rounded-lg border border-paper-border-strong bg-paper-surface px-3.5 py-2.5 text-center font-mono text-lg tracking-[0.35em] text-ink focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15"
                />
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full rounded-lg bg-pine px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-pine-hover disabled:opacity-50"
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
                className="w-full text-sm font-medium text-pine underline underline-offset-2 hover:text-pine-hover"
              >
                Use a different email or resend
              </button>
            </form>
          )}
        </section>
      </div>
    </div>
  );
}
