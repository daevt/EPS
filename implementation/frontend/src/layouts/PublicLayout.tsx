import { Link, Outlet } from "react-router-dom";
import { SimulatedBanner } from "../components/SimulatedBanner";
import { homeFor, useMe } from "./session";

export function PublicLayout() {
  const { data: me } = useMe();
  return (
    <div className="min-h-screen bg-slate-50">
      <SimulatedBanner />
      <header className="flex items-center justify-between border-b bg-white px-6 py-3">
        <Link to="/" className="text-lg font-semibold">
          EPS — Escrow Payment System
        </Link>
        <nav className="flex gap-4 text-sm">
          {me ? (
            <Link to={homeFor(me)}>Go to my workspace</Link>
          ) : (
            <>
              <Link to="/login">Sign in</Link>
              <Link to="/register">Register</Link>
            </>
          )}
        </nav>
      </header>
      <main className="mx-auto max-w-xl p-6">
        <Outlet />
      </main>
    </div>
  );
}

export function LandingPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold">Hold payments safely until delivery is confirmed</h1>
      <p className="mt-3 text-slate-700">
        The Buyer's payment is held by EPS and released to the Seller only after acceptance —
        or refunded, by agreement or by an Admin dispute decision. This is an academic
        prototype: all money movements are simulated.
      </p>
      <div className="mt-6 flex gap-3">
        <Link to="/register" className="rounded bg-indigo-600 px-4 py-2 text-white">
          Create an account
        </Link>
        <Link to="/login" className="rounded border border-slate-300 bg-white px-4 py-2">
          Sign in
        </Link>
      </div>
    </section>
  );
}
