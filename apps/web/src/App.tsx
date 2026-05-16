import React, { Suspense } from 'react';
import { Routes, Route } from 'react-router-dom';
import { useTheme } from './lib/theme';
import MainLayout from './components/layout/MainLayout';
import ProtectedRoute from './components/layout/ProtectedRoute';

const Login = React.lazy(() => import('./pages/Login'));
const Dashboard = React.lazy(() => import('./pages/Dashboard'));
const Profiles = React.lazy(() => import('./pages/Profiles'));
const Search = React.lazy(() => import('./pages/Search'));
const Applications = React.lazy(() => import('./pages/Applications'));
const Settings = React.lazy(() => import('./pages/Settings'));
const Admin = React.lazy(() => import('./pages/Admin'));
const ChangePassword = React.lazy(() => import('./pages/ChangePassword'));

function ThemeProvider({ children }: { children: React.ReactNode }) {
  useTheme();
  return <>{children}</>;
}

export default function App() {
  return (
    <ThemeProvider>
      <Suspense fallback={<div className="p-8 text-fg-muted">Loading…</div>}>
        <Routes>
          {/* Public */}
          <Route path="/login" element={<Login />} />

          {/* Forced password rotation — gated by auth but rendered without
              the main chrome so the user can't navigate away from it. */}
          <Route element={<ProtectedRoute />}>
            <Route path="/settings/password" element={<ChangePassword />} />
          </Route>

          {/* Authenticated app shell */}
          <Route element={<ProtectedRoute />}>
            <Route element={<MainLayout />}>
              <Route path="/" element={<Dashboard />} />
              <Route path="/profiles" element={<Profiles />} />
              <Route path="/search" element={<Search />} />
              <Route path="/applications" element={<Applications />} />
              <Route path="/settings" element={<Settings />} />
              <Route path="/admin" element={<Admin />} />
            </Route>
          </Route>
        </Routes>
      </Suspense>
    </ThemeProvider>
  );
}
