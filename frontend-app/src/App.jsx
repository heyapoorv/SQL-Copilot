import { Suspense, lazy, useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Toaster } from 'react-hot-toast';
import ErrorBoundary from './components/ErrorBoundary';
import AuthModal from './components/AuthModal';
import ProtectedRoute from './components/ProtectedRoute';
import DashboardLayout from './layouts/DashboardLayout';
import { setUnauthorizedHandler } from './services/api';
import { useAppStore } from './store/useAppStore';

const LandingPage = lazy(() => import('./pages/LandingPage'));
const ChatCopilot = lazy(() => import('./pages/ChatCopilot'));
const Dashboard = lazy(() => import('./pages/Dashboard'));
const WorkflowMonitor = lazy(() => import('./pages/WorkflowMonitor'));
const DatabaseExplorer = lazy(() => import('./pages/DatabaseExplorer'));
const QueryHistory = lazy(() => import('./pages/QueryHistory'));
const Settings = lazy(() => import('./pages/Settings'));
const AdminConsole = lazy(() => import('./pages/AdminConsole'));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10000,
      refetchOnWindowFocus: false,
    },
  },
});

function PageLoader() {
  return (
    <div className="p-8 h-full min-h-screen bg-background flex items-center justify-center text-on-card animate-pulse">
      Loading view...
    </div>
  );
}

function App() {
  useEffect(() => {
    setUnauthorizedHandler(() => {
      useAppStore.getState().logout();
      queryClient.clear();
    });
  }, []);

  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <Suspense fallback={<PageLoader />}>
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route
                element={
                  <ProtectedRoute>
                    <DashboardLayout />
                  </ProtectedRoute>
                }
              >
                <Route path="/app" element={<ChatCopilot />} />
                <Route path="/dashboard" element={<Dashboard />} />
                <Route path="/workflow" element={<WorkflowMonitor />} />
                <Route path="/database" element={<DatabaseExplorer />} />
                <Route path="/history" element={<QueryHistory />} />
                <Route path="/settings" element={<Settings />} />
                <Route path="/admin" element={<AdminConsole />} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
        <Toaster position="bottom-right" />
        <AuthModal />
      </QueryClientProvider>
    </ErrorBoundary>
  );
}

export default App;
