import { useEffect } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { authService } from '../services/authService';
import { useAppStore } from '../store/useAppStore';

export default function ProtectedRoute({ children }) {
  const { authToken, setAuthSession } = useAppStore();
  const location = useLocation();

  const { data: meData } = useQuery({
    queryKey: ['authMe', authToken],
    queryFn: authService.getMe,
    enabled: Boolean(authToken),
    retry: false,
    staleTime: 60000,
  });

  useEffect(() => {
    if (meData && authToken) {
      setAuthSession(
        authToken,
        {
          id: meData.user_id,
          email: meData.email,
          full_name: meData.full_name || meData.email || 'User',
          tenant_id: meData.tenant_id,
          role: meData.role,
        },
        meData.workspaces
      );
    }
  }, [meData, authToken, setAuthSession]);

  if (!authToken) {
    return <Navigate to="/" replace state={{ from: location.pathname }} />;
  }

  return children;
}
