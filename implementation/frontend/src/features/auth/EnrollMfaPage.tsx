import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import type { EnrollmentStarted } from "../../api/types";
import { Field, buttonClass, inputClass } from "../../components/Field";
import { ProblemAlert } from "../../components/ProblemAlert";

/** U1 step 2: scan the server-generated QR code and confirm a current code. */
export function EnrollMfaPage() {
  const state = useLocation().state as { enrollment?: EnrollmentStarted; login?: string } | null;
  const enrollment = state?.enrollment;
  const [code, setCode] = useState("");
  const verify = useMutation<unknown, ApiError, string>({
    mutationFn: (c) => api.verifyEnrollment({ enrollment_token: enrollment!.enrollment_token, code: c }),
  });
  if (!enrollment) {
    return (
      <p>
        This page continues a registration. <Link to="/register" className="underline">Start registration</Link>
      </p>
    );
  }
  if (verify.isSuccess) {
    return (
      <section>
        <h1 className="text-2xl font-semibold">Account activated</h1>
        <p className="mt-2 text-slate-700">
          Your account {state?.login} is active and has a simulated payout account. Sign in with
          your password and authenticator code.
        </p>
        <Link to="/login" className={`${buttonClass} mt-4 inline-block`}>
          Sign in
        </Link>
      </section>
    );
  }
  const submit = (e: FormEvent) => {
    e.preventDefault();
    verify.mutate(code);
  };
  // The SVG comes from our backend; rendering it as an <img> data URI means it can never
  // execute script even if it were tampered with.
  const qrSrc = `data:image/svg+xml;utf8,${encodeURIComponent(enrollment.qr_svg)}`;
  return (
    <form onSubmit={submit} noValidate>
      <h1 className="mb-2 text-2xl font-semibold">Set up your authenticator</h1>
      <p className="mb-4 text-sm text-slate-700">
        Scan this code with an authenticator app, then enter the 6-digit code it shows.
        Registration expires at {new Date(enrollment.expires_at).toLocaleTimeString()}.
      </p>
      <img src={qrSrc} alt="Authenticator QR code" className="mb-4 h-48 w-48 border bg-white" />
      <ProblemAlert error={verify.error} />
      <Field label="Authenticator code">
        {(p) => (
          <input {...p} inputMode="numeric" autoComplete="one-time-code" maxLength={6}
            pattern="[0-9]{6}" className={inputClass} value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
        )}
      </Field>
      <button type="submit" className={buttonClass} disabled={verify.isPending || code.length !== 6}>
        Activate account
      </button>
    </form>
  );
}
