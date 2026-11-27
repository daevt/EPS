import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import type { LoginChallenge, Me } from "../../api/types";
import { Field, buttonClass, inputClass } from "../../components/Field";
import { ProblemAlert } from "../../components/ProblemAlert";
import { homeFor } from "../../layouts/session";

/** U2 step 2: authenticator code; the server then creates the session. */
export function LoginMfaPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const state = useLocation().state as { challenge?: LoginChallenge; from?: string } | null;
  const [code, setCode] = useState("");
  const finish = useMutation<Me, ApiError, void>({
    mutationFn: () => api.loginMfa({ challenge_token: state!.challenge!.challenge_token, code }),
    onSuccess: (me) => {
      qc.setQueryData(keys.me, me);
      const from = state?.from;
      const allowed = from && from.startsWith(homeFor(me));
      navigate(allowed ? from : homeFor(me), { replace: true });
    },
  });
  if (!state?.challenge) {
    return (
      <p>
        Your sign-in has not started. <Link to="/login" className="underline">Sign in</Link>
      </p>
    );
  }
  const submit = (e: FormEvent) => {
    e.preventDefault();
    finish.mutate();
  };
  return (
    <form onSubmit={submit} noValidate>
      <h1 className="mb-4 text-2xl font-semibold">Enter your authenticator code</h1>
      <ProblemAlert error={finish.error} />
      <Field label="Authenticator code">
        {(p) => (
          <input {...p} inputMode="numeric" autoComplete="one-time-code" maxLength={6}
            className={inputClass} value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
        )}
      </Field>
      <button type="submit" className={buttonClass} disabled={finish.isPending || code.length !== 6}>
        Sign in
      </button>
    </form>
  );
}
