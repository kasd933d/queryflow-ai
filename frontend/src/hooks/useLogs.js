import { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';

const PAGE_SIZE = 20;

/** Audit log feed with "load more" paging. */
export function useLogs() {
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.getLogs({ limit: PAGE_SIZE, offset: 0 });
      setItems(data.items || []);
      setTotal(data.total || 0);
      setError(null);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadMore = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.getLogs({ limit: PAGE_SIZE, offset: items.length });
      setItems((current) => [...current, ...(data.items || [])]);
      setTotal(data.total || 0);
      setError(null);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setLoading(false);
    }
  }, [items.length]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { items, total, loading, error, refresh, loadMore, hasMore: items.length < total };
}
