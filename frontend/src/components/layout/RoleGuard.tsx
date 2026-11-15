import React from 'react';
import { Navigate, Outlet } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { UserRole } from '../../types/auth';

export interface RoleGuardProps {
  allowedRoles: UserRole[];
  redirectPath?: string;
  children?: React.ReactNode;
}

export const RoleGuard: React.FC<RoleGuardProps> = ({
  allowedRoles,
  redirectPath = '/unauthorized',
  children,
}) => {
  const { user, role } = useAuth();

  if (!user || !role) {
    return <Navigate to="/login" replace />;
  }

  const hasAccess = allowedRoles.includes(role);

  if (!hasAccess) {
    // If a Customer attempts to access staff operational screens, redirect them to the portal
    if (role === 'CUSTOMER') {
      return <Navigate to="/portal" replace />;
    }
    return <Navigate to={redirectPath} replace />;
  }

  return children ? <>{children}</> : <Outlet />;
};

