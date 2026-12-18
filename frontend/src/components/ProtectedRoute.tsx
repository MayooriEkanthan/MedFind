import React from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuth, UserRole } from '../context/AuthContext';

interface ProtectedRouteProps {
  allowedRoles: UserRole[];
}

export const ProtectedRoute: React.FC<ProtectedRouteProps> = ({ allowedRoles }) => {
  const { user, role, token, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div style={{ padding: '4rem 1rem', textAlign: 'center', color: '#64748b', fontWeight: 600 }}>
        Verifying session...
      </div>
    );
  }

  if (!token || !user || !role) {
    const preferredRole = allowedRoles.includes('admin') && !allowedRoles.includes('pharmacy_staff')
      ? 'admin'
      : 'pharmacy_staff';
    return <Navigate to={`/login?role=${preferredRole}`} state={{ from: location }} replace />;
  }

  if (!allowedRoles.includes(role)) {
    const requiredRole = allowedRoles[0];
    return <Navigate to={`/login?role=${requiredRole}`} state={{ from: location }} replace />;
  }

  return <Outlet />;
};
