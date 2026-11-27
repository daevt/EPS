import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { type ApiError, useIdempotentMutation } from "../../api/client";
import { api } from "../../api/endpoints";
import { keys } from "../../api/queryClient";
import type { PolicyVersion } from "../../api/types";
import { Field, buttonClass, inputClass } from "../../components/Field";
import { ProblemAlert } from "../../components/ProblemAlert";

/**
 * A2. Only the two evidence-required flags are editable. The edit is based on the version
 * shown; if another Admin published first, the server answers STALE_POLICY_VERSION and the
 * page reloads the current policy for fresh review.
 */
export function PolicyPage() {
  const qc = useQueryClient();
  const current = useQuery({ queryKey: keys.admin.policy, queryFn: api.policy });
  const history = useQuery({ queryKey: keys.admin.policyHistory, queryFn: api.policyHistory });
  const [goods, setGoods] = useState(false);
  const [services, setServices] = useState(true);
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => {
    if (current.data) {
      setGoods(current.data.goods_evidence_required);
      setServices(current.data.services_evidence_required);
    }
  }, [current.data]);
  const publish = useIdempotentMutation<PolicyVersion, Parameters<typeof api.publishPolicy>[0]>(
    (body, key) => api.publishPolicy(body, key),
    {
      onSuccess: (v) => {
        setNotice(v.version === current.data?.version
          ? "Nothing changed — no new version was published."
          : `Version ${v.version} published. It applies to escrows created from now on.`);
        setReason("");
        qc.invalidateQueries({ queryKey: keys.admin.policy });
      },
      onError: (e) => {
        if (e.problem.code === "STALE_POLICY_VERSION") qc.invalidateQueries({ queryKey: keys.admin.policy });
      },
    },
  );
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setNotice(null);
    if (current.data) {
      publish.mutate({
        base_version: current.data.version,
        goods_evidence_required: goods,
        services_evidence_required: services,
        change_reason: reason,
      });
    }
  };
  return (
    <section className="max-w-3xl">
      <h1 className="text-2xl font-semibold">Evidence policy</h1>
      <ProblemAlert error={(current.error as ApiError) ?? publish.error} />
      {current.data && (
        <form onSubmit={submit} className="mt-4 rounded border bg-white p-4">
          <p className="mb-3 text-sm text-slate-600">
            Editing version {current.data.version}. Changes apply only to escrows created after
            publishing; existing escrows keep their captured policy.
          </p>
          <label className="block text-sm">
            <input type="checkbox" checked={goods} onChange={(e) => setGoods(e.target.checked)} />{" "}
            GOODS: delivery evidence (at least one file) required
          </label>
          <label className="mt-2 block text-sm">
            <input type="checkbox" checked={services} onChange={(e) => setServices(e.target.checked)} />{" "}
            SERVICES: delivery evidence (at least one file) required
          </label>
          <div className="mt-4">
            <Field label="Reason for the change">
              {(p) => <textarea {...p} rows={2} maxLength={1000} className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} />}
            </Field>
          </div>
          {notice && <p role="status" className="mb-3 text-sm text-green-800">{notice}</p>}
          <button type="submit" className={buttonClass} disabled={!reason.trim() || publish.isPending}>
            Publish
          </button>
        </form>
      )}
      <h2 className="mt-8 text-lg font-semibold">History</h2>
      <table className="mt-2 w-full bg-white text-sm">
        <thead>
          <tr className="border-b text-left text-slate-600">
            <th className="p-2">Version</th><th className="p-2">GOODS</th><th className="p-2">SERVICES</th>
            <th className="p-2">Reason</th><th className="p-2">Published</th>
          </tr>
        </thead>
        <tbody>
          {history.data?.map((v) => (
            <tr key={v.version} className="border-b">
              <td className="p-2">{v.version}</td>
              <td className="p-2">{v.goods_evidence_required ? "Required" : "Optional"}</td>
              <td className="p-2">{v.services_evidence_required ? "Required" : "Optional"}</td>
              <td className="p-2">{v.change_reason}</td>
              <td className="p-2">{new Date(v.created_at).toLocaleString()}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
