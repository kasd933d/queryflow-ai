import { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';

/** Live schema from /api/schema with an explicit refresh. */
export function useSchema() {
  const [schema, setSchema] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const refresh = useCallback(async (force = false) => {
    setLoading(true);
    try {
      // Manual refreshes and post-insert refreshes bypass the server's 60s cache.
      const data = await api.getSchema({ force });
      setSchema(data);
      setError(null);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { schema, loading, error, refresh };
}
