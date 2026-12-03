import { useCallback, useEffect, useState } from 'react';
import { api, getSessionToken, setSessionToken, setUnauthorizedHandler } from '../api/client';

const USER_KEY = 'queryflow-user';

function readStoredUser() {
  try {
    const raw = window.localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function storeUser(user) {
  try {
    if (user) window.localStorage.setItem(USER_KEY, JSON.stringify(user));
    else window.localStorage.removeItem(USER_KEY);
  } catch {
    // Storage is a convenience; the in-memory session still works.
  }
}

/** Sign-in state: token + user, restored from storage on load. */
export function useAuth() {
  const [session, setSession] = useState(() => {
    const token = getSessionToken();
    const user = readStoredUser();
    return token && user ? { token, user } : null;
  });

  useEffect(() => {
    // Any 401 from the API means the token expired or was revoked: sign out so
    // the login screen appears instead of a wall of failed requests.
    setUnauthorizedHandler(() => {
      setSessionToken(null);
      storeUser(null);
      setSession(null);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  const login = useCallback(async (username, password) => {
    const data = await api.login({ username, password });
    setSessionToken(data.token);
    storeUser(data.user);
    setSession({ token: data.token, user: data.user });
    return data.user;
  }, []);

  const logout = useCallback(() => {
    setSessionToken(null);
    storeUser(null);
    setSession(null);
  }, []);

  return { session, login, logout };
}
