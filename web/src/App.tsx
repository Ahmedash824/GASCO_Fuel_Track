import { Navigate, Route, Routes } from 'react-router';

import { RequireAuth, RequirePermission } from './auth/guards';
import { Layout } from './components/Layout';
import { ChangePasswordPage } from './pages/ChangePasswordPage';
import { HomePage } from './pages/HomePage';
import { LoginPage } from './pages/LoginPage';
import { UsersPage } from './pages/users/UsersPage';
import { DriversPage } from './pages/fleet/DriversPage';
import { VehiclesPage } from './pages/fleet/VehiclesPage';
import { ImportPage } from './pages/imports/ImportPage';
import { ReferencePage } from './pages/reference/ReferencePage';
import { NewTransactionPage } from './pages/transactions/NewTransactionPage';
import { RulesPage } from './pages/transactions/RulesPage';
import { TransactionPage } from './pages/transactions/TransactionPage';
import { TransactionsPage } from './pages/transactions/TransactionsPage';
import { useAuth } from './auth/AuthContext';

/**
 * Full-screen page for a FORCED password change (voluntary changes use /account/password
 * inside the app shell). Once the change is done this route just goes home: right after
 * saving, the page navigates while the guard may still see the old user state.
 */
function ChangePasswordRoute() {
  const { state } = useAuth();
  if (state.status === 'authenticated' && state.user.must_change_password) {
    return <ChangePasswordPage />;
  }
  return <Navigate to="/" replace />;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/change-password"
        element={
          <RequireAuth>
            <ChangePasswordRoute />
          </RequireAuth>
        }
      />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route index element={<HomePage />} />
        <Route path="account/password" element={<ChangePasswordPage />} />
        <Route
          path="transactions"
          element={
            <RequirePermission permission="tx:read">
              <TransactionsPage />
            </RequirePermission>
          }
        />
        <Route
          path="transactions/new"
          element={
            <RequirePermission permission="tx:submit">
              <NewTransactionPage />
            </RequirePermission>
          }
        />
        <Route
          path="transactions/:id"
          element={
            <RequirePermission permission="tx:read">
              <TransactionPage />
            </RequirePermission>
          }
        />
        <Route
          path="rules"
          element={
            <RequirePermission permission="fleet:read">
              <RulesPage />
            </RequirePermission>
          }
        />
        <Route
          path="vehicles"
          element={
            <RequirePermission permission="fleet:read">
              <VehiclesPage />
            </RequirePermission>
          }
        />
        <Route
          path="drivers"
          element={
            <RequirePermission permission="fleet:read">
              <DriversPage />
            </RequirePermission>
          }
        />
        <Route
          path="reference"
          element={
            <RequirePermission permission="org:read">
              <ReferencePage />
            </RequirePermission>
          }
        />
        <Route
          path="import"
          element={
            <RequirePermission permission="fleet:manage">
              <ImportPage />
            </RequirePermission>
          }
        />
        <Route
          path="users"
          element={
            <RequirePermission permission="users:read">
              <UsersPage />
            </RequirePermission>
          }
        />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
