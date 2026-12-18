import React, { createContext, useContext, useEffect, useState, useCallback } from 'react';
import { api } from '../api/endpoints';

export type UserRole = 'patient' | 'pharmacy_staff' | 'admin';

export interface UserProfile {
  id?: number;
  email: string;
  role: UserRole;
  full_name: string;
  pharmacyId?: number | null;
  pharmacyName?: string | null;
}

interface AuthContextType {
  user: UserProfile | null;
  role: UserRole | null;
  token: string | null;
  loading: boolean;
  login: (profile: UserProfile, token: string) => void;
  signIn: (email: string, password: string) => Promise<UserProfile>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserProfile | null>(() => {
    const saved = localStorage.getItem('medfind_user');
    try {
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });

  const [token, setToken] = useState<string | null>(() => localStorage.getItem('medfind_token'));
  const [loading, setLoading] = useState<boolean>(() => Boolean(localStorage.getItem('medfind_token')));

  const logout = useCallback(() => {
    setUser(null);
    setToken(null);
    localStorage.removeItem('medfind_user');
    localStorage.removeItem('medfind_token');
    localStorage.removeItem('medfind_role');
  }, []);

  const login = useCallback((profile: UserProfile, authToken: string) => {
    setUser(profile);
    setToken(authToken);
    localStorage.setItem('medfind_user', JSON.stringify(profile));
    localStorage.setItem('medfind_token', authToken);
    localStorage.setItem('medfind_role', profile.role);
  }, []);

  const signIn = useCallback(
    async (email: string, password: string): Promise<UserProfile> => {
      const res = await api.login(email.trim(), password);
      const data = res.data;
      const profile: UserProfile = {
        id: data.user_id,
        email: data.email || email.trim(),
        role: data.role,
        full_name: data.full_name || email.trim(),
        pharmacyId: data.pharmacy_id ?? null,
        pharmacyName: data.pharmacy_name ?? null,
      };
      login(profile, data.access_token);
      return profile;
    },
    [login]
  );

  // Verify stored JWT on app startup and listen for 401 invalidations
  useEffect(() => {
    const handleUnauthorized = () => logout();
    window.addEventListener('medfind:unauthorized', handleUnauthorized);

    if (!token) {
      setLoading(false);
      return () => window.removeEventListener('medfind:unauthorized', handleUnauthorized);
    }

    let cancelled = false;
    api
      .getMe()
      .then((res) => {
        if (cancelled) return;
        const me = res.data;
        const verifiedProfile: UserProfile = {
          id: me.id,
          email: me.email,
          role: me.role,
          full_name: me.full_name || me.email,
          pharmacyId: me.pharmacy_id ?? null,
          pharmacyName: me.pharmacy_name ?? null,
        };
        setUser(verifiedProfile);
        localStorage.setItem('medfind_user', JSON.stringify(verifiedProfile));
        localStorage.setItem('medfind_role', verifiedProfile.role);
      })
      .catch(() => {
        if (!cancelled) {
          logout();
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
      window.removeEventListener('medfind:unauthorized', handleUnauthorized);
    };
  }, [token, logout]);

  return (
    <AuthContext.Provider
      value={{
        user,
        role: user?.role || null,
        token,
        loading,
        login,
        signIn,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
