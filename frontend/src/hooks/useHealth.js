import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api/client';

const POLL_MS = 30000;

/** Polls /api/health every 30 seconds. */
export function useHealth() {
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const mounted = useRef(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.getHealth();
      if (!mounted.current) return;
      setHealth(data);
      setError(null);
    } catch (failure) {
      if (!mounted.current) return;
      setHealth(null);
      setError(failure.message);
    } finally {
      if (mounted.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    refresh();
    const timer = window.setInterval(refresh, POLL_MS);
    return () => {
      mounted.current = false;
      window.clearInterval(timer);
    };
  }, [refresh]);

  return { health, loading, error, refresh };
}
