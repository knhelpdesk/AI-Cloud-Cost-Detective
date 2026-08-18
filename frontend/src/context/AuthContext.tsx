import { createContext, useContext, useState } from "react";
import type { ReactNode } from "react";

import { apiFetch, clearStoredAuth, getStoredToken, getStoredUser, persistAuth } from "../lib/api";
import type { AuthResponse, AuthUser } from "../types";

type AuthContextValue = {
  token: string | null;
  user: AuthUser | null;
  isAuthenticated: boolean;
  loginWithCredentials: (email: string, password: string) => Promise<void>;
  signupWithCredentials: (email: string, password: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => getStoredToken());
  const [user, setUser] = useState<AuthUser | null>(() => getStoredUser());

  function applyAuth(auth: AuthResponse) {
    persistAuth(auth);
    setToken(auth.token);
    setUser(auth.user);
  }

  async function loginWithCredentials(email: string, password: string) {
    const auth = await apiFetch<AuthResponse>("/api/auth/login", {
      method: "POST",
      body: { email, password },
    });
    applyAuth(auth);
  }

  async function signupWithCredentials(email: string, password: string) {
    const auth = await apiFetch<AuthResponse>("/api/auth/signup", {
      method: "POST",
      body: { email, password },
    });
    applyAuth(auth);
  }

  function logout() {
    clearStoredAuth();
    setToken(null);
    setUser(null);
  }

  return (
    <AuthContext.Provider
      value={{
        token,
        user,
        isAuthenticated: Boolean(token),
        loginWithCredentials,
        signupWithCredentials,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return context;
}
