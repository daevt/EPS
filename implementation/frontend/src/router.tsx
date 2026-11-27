/** Routes from plan.md §5.1. Exported as data so tests can mount them in a memory router. */
import { Navigate, type RouteObject } from "react-router-dom";
import { EnrollMfaPage } from "./features/auth/EnrollMfaPage";
import { LoginMfaPage } from "./features/auth/LoginMfaPage";
import { LoginPage } from "./features/auth/LoginPage";
import { RegisterPage } from "./features/auth/RegisterPage";
import { AnalyticsPage } from "./features/admin/AnalyticsPage";
import { AuditPage } from "./features/admin/AuditPage";
import { DisputeQueue } from "./features/admin/DisputeQueue";
import { DisputeReview } from "./features/admin/DisputeReview";
import { PolicyPage } from "./features/admin/PolicyPage";
import { ReconciliationPage } from "./features/admin/ReconciliationPage";
import { DisputePage } from "./features/disputes/DisputePage";
import { CreateEscrowPage } from "./features/escrows/CreateEscrowPage";
import { EscrowDetailPage } from "./features/escrows/EscrowDetailPage";
import { EscrowListPage } from "./features/escrows/EscrowListPage";
import { OverviewPage } from "./features/escrows/OverviewPage";
import { NotificationsPage } from "./features/notifications/NotificationsPage";
import { AdminHome, AdminLayout } from "./layouts/AdminLayout";
import { LandingPage, PublicLayout } from "./layouts/PublicLayout";
import { RequireAuth } from "./layouts/RequireAuth";
import { RequirePermission } from "./layouts/RequirePermission";
import { WorkspaceLayout } from "./layouts/WorkspaceLayout";

export const routes: RouteObject[] = [
  {
    element: <PublicLayout />,
    children: [
      { path: "/", element: <LandingPage /> },
      { path: "/register", element: <RegisterPage /> },
      { path: "/register/verify", element: <EnrollMfaPage /> },
      { path: "/login", element: <LoginPage /> },
      { path: "/login/mfa", element: <LoginMfaPage /> },
    ],
  },
  {
    path: "/app",
    element: (
      <RequireAuth role="USER">
        <WorkspaceLayout />
      </RequireAuth>
    ),
    children: [
      { index: true, element: <OverviewPage /> },
      { path: "buying", element: <EscrowListPage key="buying" role="BUYER" /> },
      { path: "selling", element: <EscrowListPage key="selling" role="SELLER" /> },
      { path: "escrows/new", element: <CreateEscrowPage /> },
      { path: "escrows/:id", element: <EscrowDetailPage /> },
      { path: "escrows/:id/dispute", element: <DisputePage /> },
      { path: "notifications", element: <NotificationsPage /> },
    ],
  },
  {
    path: "/admin",
    element: (
      <RequireAuth role="ADMIN">
        <AdminLayout />
      </RequireAuth>
    ),
    children: [
      { index: true, element: <AdminHome /> },
      { path: "disputes", element: <RequirePermission permission="DISPUTE_RESOLVE"><DisputeQueue /></RequirePermission> },
      { path: "disputes/:id", element: <RequirePermission permission="DISPUTE_RESOLVE"><DisputeReview /></RequirePermission> },
      { path: "policy", element: <RequirePermission permission="POLICY_MANAGE"><PolicyPage /></RequirePermission> },
      { path: "analytics", element: <RequirePermission permission="ANALYTICS_VIEW"><AnalyticsPage /></RequirePermission> },
      { path: "audit", element: <RequirePermission permission="AUDIT_VIEW"><AuditPage /></RequirePermission> },
      { path: "reconciliation", element: <RequirePermission permission="RECONCILE"><ReconciliationPage /></RequirePermission> },
    ],
  },
  { path: "*", element: <Navigate to="/" replace /> },
];
