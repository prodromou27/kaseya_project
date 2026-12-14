import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router";

import { LoadingState } from "../components/States";
import { AppErrorBoundary } from "../components/AppErrorBoundary";
import { LoginPage } from "../features/auth/LoginPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { NotFoundPage, NotYetAvailablePage } from "../features/placeholder/NotYetAvailable";
import { ApiError } from "../lib/api";
import { RequireAuth } from "../lib/auth";
import { ConfirmProvider } from "../components/ConfirmDialog";
import { CustomerProvider } from "../lib/customerContext";
import { ThemeProvider } from "../lib/theme";
import { AppShell } from "./AppShell";

const AdminPage = lazy(() => import("../features/admin/AdminPage").then((module) => ({ default: module.AdminPage })));
const AssetDetailPage = lazy(() => import("../features/inventory/AssetDetailPage").then((module) => ({ default: module.AssetDetailPage })));
const DeviceIssuesPage = lazy(() => import("../features/devices/DeviceIssuesPage").then((module) => ({ default: module.DeviceIssuesPage })));
const AssetsPage = lazy(() => import("../features/inventory/AssetsPage").then((module) => ({ default: module.AssetsPage })));
const GroupNetworkPage = lazy(() => import("../features/groups/GroupNetworkPage").then((module) => ({ default: module.GroupNetworkPage })));
const GroupMovesPage = lazy(() => import("../features/groups/GroupMovesPage").then((module) => ({ default: module.GroupMovesPage })));
const GroupsPage = lazy(() => import("../features/groups/GroupsPage").then((module) => ({ default: module.GroupsPage })));
const NetworksPage = lazy(() => import("../features/networks/NetworksPage").then((module) => ({ default: module.NetworksPage })));
const PlacementPage = lazy(() => import("../features/groups/PlacementPage").then((module) => ({ default: module.PlacementPage })));
const RingsPage = lazy(() => import("../features/customfields/RingsPage").then((module) => ({ default: module.RingsPage })));
const OnboardingPage = lazy(() => import("../features/onboarding/OnboardingPage").then((module) => ({ default: module.OnboardingPage })));
const OnboardingRunPage = lazy(() => import("../features/onboarding/OnboardingRunPage").then((module) => ({ default: module.OnboardingRunPage })));
const PatchPoliciesPage = lazy(() => import("../features/policies/PatchPoliciesPage").then((module) => ({ default: module.PatchPoliciesPage })));
const DeviceScopesPage = lazy(() => import("../features/scopes/DeviceScopesPage").then((module) => ({ default: module.DeviceScopesPage })));
const DeviceHealthPage = lazy(() => import("../features/health/DeviceHealthPage").then((module) => ({ default: module.DeviceHealthPage })));
const ChangesPage = lazy(() => import("../features/changes/ChangesPage").then((module) => ({ default: module.ChangesPage })));
const NotificationsPage = lazy(() => import("../features/notifications/NotificationsPage").then((module) => ({ default: module.NotificationsPage })));
const WindowsUpdatesPage = lazy(() => import("../features/patching/WindowsUpdatesPage").then((module) => ({ default: module.WindowsUpdatesPage })));
const PatchingOverviewPage = lazy(() => import("../features/patching/PatchingOverviewPage").then((module) => ({ default: module.PatchingOverviewPage })));
const PatchErrorsPage = lazy(() => import("../features/patching/PatchErrorsPage").then((module) => ({ default: module.PatchErrorsPage })));
const PatchStatusPage = lazy(() => import("../features/patching/PatchStatusPage").then((module) => ({ default: module.PatchStatusPage })));
const PatchHistoryPage = lazy(() => import("../features/patching/PatchHistoryPage").then((module) => ({ default: module.PatchHistoryPage })));
const PendingUpdatesPage = lazy(() => import("../features/patching/PendingUpdatesPage").then((module) => ({ default: module.PendingUpdatesPage })));
const SoftwarePage = lazy(() => import("../features/software/SoftwarePage").then((module) => ({ default: module.SoftwarePage })));
const CustomerDetailPage = lazy(() => import("../features/customers/CustomerDetailPage").then((module) => ({ default: module.CustomerDetailPage })));
const CustomersPage = lazy(() => import("../features/customers/CustomersPage").then((module) => ({ default: module.CustomersPage })));
const AllCustomersPage = lazy(() => import("../features/customers/AllCustomersPage").then((module) => ({ default: module.AllCustomersPage })));
const AlertsPage = lazy(() => import("../features/alerts/AlertsPage").then((module) => ({ default: module.AlertsPage })));
const AutomationPage = lazy(() => import("../features/automation/AutomationPage").then((module) => ({ default: module.AutomationPage })));
const CustomFieldsPage = lazy(() => import("../features/customfields/CustomFieldsPage").then((module) => ({ default: module.CustomFieldsPage })));
const ServersPage = lazy(() => import("../features/servers/ServersPage").then((module) => ({ default: module.ServersPage })));
const CleanupPage = lazy(() => import("../features/cleanup/CleanupPage").then((module) => ({ default: module.CleanupPage })));
const CompliancePage = lazy(() => import("../features/compliance/CompliancePage").then((module) => ({ default: module.CompliancePage })));
const LifecyclePage = lazy(() => import("../features/lifecycle/LifecyclePage").then((module) => ({ default: module.LifecyclePage })));
const ConnectVsaPage = lazy(() => import("../features/setup/ConnectVsaPage").then((module) => ({ default: module.ConnectVsaPage })));
const DashboardsListPage = lazy(() => import("../features/dashboard/DashboardsListPage").then((module) => ({ default: module.DashboardsListPage })));
const CustomDashboardPage = lazy(() => import("../features/dashboard/CustomDashboardPage").then((module) => ({ default: module.CustomDashboardPage })));
const ReportsPage = lazy(() => import("../features/reports/ReportsPage").then((module) => ({ default: module.ReportsPage })));

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        refetchOnWindowFocus: false,
        retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
      },
    },
  });
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth fallback={<LoadingState label="Checking your session…" />}>
            <CustomerProvider>
              <ThemeProvider>
                <ConfirmProvider>
                  <AppShell />
                </ConfirmProvider>
              </ThemeProvider>
            </CustomerProvider>
          </RequireAuth>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route path="dashboards" element={<DashboardsListPage />} />
        <Route path="dashboards/:dashboardId" element={<CustomDashboardPage />} />
        <Route path="customers" element={<CustomersPage />} />
        <Route path="customers/:customerId" element={<CustomerDetailPage />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="admin" element={<AdminPage />} />
        <Route path="assets" element={<AssetsPage />} />
        <Route path="assets/:assetId" element={<AssetDetailPage />} />
        <Route path="devices/issues" element={<DeviceIssuesPage />} />
        <Route path="software" element={<SoftwarePage />} />
        <Route path="groups" element={<GroupsPage />} />
        <Route path="networks" element={<NetworksPage />} />
        <Route path="placement" element={<PlacementPage />} />
        <Route path="rings" element={<RingsPage />} />
        <Route path="group-moves" element={<GroupMovesPage />} />
        <Route path="groups/:groupId" element={<GroupNetworkPage />} />
        <Route path="onboarding" element={<OnboardingPage />} />
        <Route path="onboarding/:runId" element={<OnboardingRunPage />} />
        <Route path="patch-policies" element={<PatchPoliciesPage />} />
        <Route path="patching" element={<PatchingOverviewPage />} />
        <Route path="patching/errors" element={<PatchErrorsPage />} />
        <Route path="patching/pending" element={<PendingUpdatesPage />} />
        <Route path="patching/status" element={<PatchStatusPage />} />
        <Route path="patching/history" element={<PatchHistoryPage />} />
        <Route path="device-scopes" element={<DeviceScopesPage />} />
        <Route path="device-health" element={<DeviceHealthPage />} />
        <Route path="changes" element={<ChangesPage />} />
        <Route path="notifications" element={<NotificationsPage />} />
        <Route path="windows-updates" element={<WindowsUpdatesPage />} />
        <Route path="lifecycle" element={<LifecyclePage />} />
        <Route path="compliance" element={<CompliancePage />} />
        <Route path="cleanup" element={<CleanupPage />} />
        <Route path="servers" element={<ServersPage />} />
        <Route path="custom-fields" element={<CustomFieldsPage />} />
        <Route path="automation" element={<AutomationPage />} />
        <Route path="alerts" element={<AlertsPage />} />
        <Route path="all-customers" element={<AllCustomersPage />} />
        <Route path="compliance/:baselineId" element={<CompliancePage />} />
        <Route path="setup" element={<ConnectVsaPage />} />
        <Route path="itglue" element={<NotYetAvailablePage title="IT Glue" phase="P3" />} />
        <Route path="autotask" element={<NotYetAvailablePage title="Autotask PSA" phase="P4" />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export function App() {
  const [queryClient] = useState(makeQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <AppErrorBoundary><BrowserRouter>
        <AppRoutes />
      </BrowserRouter></AppErrorBoundary>
    </QueryClientProvider>
  );
}
