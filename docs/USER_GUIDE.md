# User Guide
## Multi-Agent AI Content Personalization Engine

Welcome! This guide walks learners through signing in, configuring preferences, generating personalized lessons, uploading study documents, reviewing changes, and providing feedback.

---

## 1. Signing In & Managing Sessions
- Open `/login`.
- **Continue with Google:** Uses Google OpenID Connect (PKCE). For your protection, matching email addresses are **not** linked automatically — if an account already exists with Email OTP, sign in first and click **Link Google account** under **Sessions**.
- **Email OTP:** Enter your email address, choose **Sign in** or **Account recovery**, and submit. Enter the 6-digit verification code sent to your inbox (codes expire after 10 minutes and are single-use).
- **Sessions (`/sessions`):** View active devices using non-secret session handles, revoke individual sessions, or click **Sign out everywhere**.

---

## 2. Setting Your Learning Preferences (`/profile`)
1. Navigate to **Preferences**.
2. Choose your:
   - **Learning level** (`Beginner`, `Intermediate`, `Advanced`)
   - **Explanation style** (`Concise`, `Step by step`, `Analogy rich`, `Socratic`, `Example driven`)
   - **Preferred language**
   - **Content length** (`Short`, `Medium`, `Long`)
   - **Learning objectives** (up to 10, one per line)
3. Click **Save preferences**. Future lesson generations and re-personalizations use these settings.

---

## 3. Mode A — Topic-Based Lessons (`/lessons`)
1. Enter a topic (e.g., *Binary Search Trees*), optional title, and optional learning objectives.
2. Click **Generate lesson**. Generation runs asynchronously — you can monitor progress on the lesson page or click **Cancel job**.
3. Once completed, review the formatted lesson, validation status, and automated-check disclaimer.
4. Click **Re-personalize from baseline** anytime after updating your preferences to create a new immutable version (`v2`, `v3`, …) without losing older versions.

---

## 4. Mode B — Uploading Study Material (`/documents`)
- Supported formats:
  - **PDF / DOCX:** up to `10 MB` (max `50` pages / `200,000` characters; no OCR or macros; encrypted PDFs are rejected).
  - **TXT:** up to `2 MB`, strict UTF-8 (files `≤ 256 KB` process immediately; larger files queue asynchronously).
- Once a document shows **ready**, click **Personalize lesson** to generate a source-grounded lesson with **Source section citations** listed beneath the lesson.
- **Deleting a document:** Clicking **Delete** removes the original file and extracted sections. Any lesson already created from it shows a **Source document deleted** badge and remains readable and re-personalizable using its saved baseline snapshot.

---

## 5. Change Diff Viewer
Inside any lesson with a generated version, scroll to **Change diff viewer**:
- Compare **Baseline vs. vN** or any **vA vs. vB**.
- Every block carries an explicit text marker (never relying on color alone):
  - **`+ Added`** — new personalized content
  - **`− Removed`** — content omitted from the target version
  - **`~ Modified`** — rewritten block shown side-by-side

---

## 6. Feedback & Manual Progress Tracking
- **Lesson feedback:** Rate difficulty, clarity, and usefulness (`1`–`5`) with optional written notes. Your preferences are **never** modified silently — if the Feedback Agent suggests an adjustment, a banner appears with explicit **Accept** and **Dismiss** buttons.
- **Mark Complete:** Click **Mark Complete** on a lesson to record explicit `100%` completion in your learning history and dashboard.
