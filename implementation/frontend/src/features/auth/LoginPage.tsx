import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import type { LoginChallenge } from "../../api/types";
import { Field, buttonClass, inputClass } from "../../components/Field";
import { ProblemAlert } from "../../components/ProblemAlert";

/** U2 step 1: password. Errors stay generic (no account enumeration). */
export function LoginPage() {
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from;
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const start = useMutation<LoginChallenge, ApiError, void>({
    mutationFn: () => api.login({ login_identifier: login, password }),
    onSuccess: (challenge) => navigate("/login/mfa", { state: { challenge, from } }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    start.mutate();
  };
  return (
    <form onSubmit={submit} noValidate>
      <h1 className="mb-4 text-2xl font-semibold">Sign in</h1>
      <ProblemAlert error={start.error} />
      <Field label="Email (login)">
        {(p) => (
          <input {...p} type="email" autoComplete="username" className={inputClass} value={login}
            onChange={(e) => setLogin(e.target.value)} />
        )}
      </Field>
      <Field label="Password">
        {(p) => (
          <input {...p} type="password" autoComplete="current-password" className={inputClass}
            value={password} onChange={(e) => setPassword(e.target.value)} />
        )}
      </Field>
      <button type="submit" className={buttonClass} disabled={start.isPending || !login || !password}>
        Continue
      </button>
      <p className="mt-4 text-sm">
        No account? <Link to="/register" className="underline">Register</Link>
      </p>
    </form>
  );
}
