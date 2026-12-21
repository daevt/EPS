import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { ApiError } from "../../api/client";
import { api } from "../../api/endpoints";
import type { EnrollmentStarted } from "../../api/types";
import { Field, buttonClass, inputClass } from "../../components/Field";
import { ProblemAlert } from "../../components/ProblemAlert";
import { fieldErrors } from "../../components/problemText";

/** U1 step 1: create a pending account; MFA enrolment follows (no session is created). */
export function RegisterPage() {
  const navigate = useNavigate();
  const [values, setValues] = useState({ login_identifier: "", display_name: "", password: "" });
  const register = useMutation<EnrollmentStarted, ApiError, typeof values>({
    mutationFn: api.register,
    onSuccess: (enrollment) =>
      navigate("/register/verify", { state: { enrollment, login: values.login_identifier } }),
  });
  const errors = fieldErrors(register.error);
  const set = (k: keyof typeof values) => (e: { target: { value: string } }) =>
    setValues((v) => ({ ...v, [k]: e.target.value }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    register.mutate(values);
  };
  return (
    <form onSubmit={submit} noValidate>
      <h1 className="mb-4 text-2xl font-semibold">Create an account</h1>
      <ProblemAlert error={register.error} />
      <Field label="Email (login)" error={errors.login_identifier}>
        {(p) => (
          <input {...p} type="email" autoComplete="username" className={inputClass}
            value={values.login_identifier} onChange={set("login_identifier")} required />
        )}
      </Field>
      <Field label="Display name" error={errors.display_name}>
        {(p) => (
          <input {...p} className={inputClass} value={values.display_name}
            onChange={set("display_name")} required />
        )}
      </Field>
      <Field label="Password" error={errors.password} hint="At least 8 characters.">
        {(p) => (
          <input {...p} type="password" autoComplete="new-password" className={inputClass}
            value={values.password} onChange={set("password")} required />
        )}
      </Field>
      <button type="submit" className={buttonClass} disabled={register.isPending}>
        Continue to authenticator setup
      </button>
      <p className="mt-4 text-sm">
        Already registered? <Link to="/login" className="underline">Sign in</Link>
      </p>
    </form>
  );
}
