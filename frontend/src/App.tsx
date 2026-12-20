import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { Layout } from "./components/Layout";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { AdminPage } from "./pages/AdminPage";
import { CapturePage } from "./pages/CapturePage";
import { EntitiesPage } from "./pages/EntitiesPage";
import { LoginPage } from "./pages/LoginPage";
import { RecoverPage } from "./pages/RecoverPage";
import { RegisterPage } from "./pages/RegisterPage";
import { SearchPage } from "./pages/SearchPage";
import { SettingsPage } from "./pages/SettingsPage";
import { ThesesPage } from "./pages/ThesesPage";
import { ThesisDetailPage } from "./pages/ThesisDetailPage";
import { TimelinePage } from "./pages/TimelinePage";

const AnalyticsPage = lazy(() =>
  import("./pages/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage })),
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: false, refetchOnWindowFocus: false },
  },
});

function RequireFullAuth({ children }: { children: React.ReactNode }) {
  const { session, isLoading } = useAuth();
  if (isLoading) return <p className="p-6 text-sm text-slate-400">Loading...</p>;
  if (!session) return <Navigate to="/login" replace />;
  if (session.scope === "recovery_rebind") return <Navigate to="/recover" replace />;
  return <>{children}</>;
}

function RequireAdmin({ children }: { children: React.ReactNode }) {
  const { session, isLoading } = useAuth();
  if (isLoading) return <p className="p-6 text-sm text-slate-400">Loading...</p>;
  if (!session) return <Navigate to="/login" replace />;
  if (session.user.role !== "admin") return <Navigate to="/" replace />;
  return <>{children}</>;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route element={<Layout />}>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/recover" element={<RecoverPage />} />
              <Route
                path="/"
                element={
                  <RequireFullAuth>
                    <CapturePage />
                  </RequireFullAuth>
                }
              />
              <Route
                path="/search"
                element={
                  <RequireFullAuth>
                    <SearchPage />
                  </RequireFullAuth>
                }
              />
              <Route
                path="/entities"
                element={
                  <RequireFullAuth>
                    <EntitiesPage />
                  </RequireFullAuth>
                }
              />
              <Route
                path="/timelines/:entityType/:entityId"
                element={
                  <RequireFullAuth>
                    <TimelinePage />
                  </RequireFullAuth>
                }
              />
              <Route
                path="/theses"
                element={
                  <RequireFullAuth>
                    <ThesesPage />
                  </RequireFullAuth>
                }
              />
              <Route
                path="/theses/:thesisId"
                element={
                  <RequireFullAuth>
                    <ThesisDetailPage />
                  </RequireFullAuth>
                }
              />
              <Route
                path="/analytics"
                element={
                  <RequireFullAuth>
                    <Suspense
                      fallback={<p className="p-6 text-sm text-slate-400">Loading analytics...</p>}
                    >
                      <AnalyticsPage />
                    </Suspense>
                  </RequireFullAuth>
                }
              />
              <Route
                path="/settings"
                element={
                  <RequireFullAuth>
                    <SettingsPage />
                  </RequireFullAuth>
                }
              />
              <Route
                path="/admin"
                element={
                  <RequireAdmin>
                    <AdminPage />
                  </RequireAdmin>
                }
              />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
