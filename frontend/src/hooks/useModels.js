import { useEffect, useState } from 'react';
import { api } from '../api/client';

const STORAGE_KEY = 'queryflow-model';

function storedSelection() {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

/** Provider/model catalog plus the persisted selection. */
export function useModels() {
  const [catalog, setCatalog] = useState(null);
  const [selection, setSelection] = useState(storedSelection);

  useEffect(() => {
    let active = true;
    api.getModels().then(
      (data) => active && setCatalog(data),
      // Without a catalog the header shows the stored/default provider; nothing else to do.
      () => {},
    );
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (selection) window.localStorage.setItem(STORAGE_KEY, JSON.stringify(selection));
  }, [selection]);

  const providers = catalog?.providers || [];
  const configured = providers.filter((provider) => provider.configured);
  const chosen =
    configured.find((provider) => provider.id === selection?.provider) || configured[0] || providers[0];
  const model = chosen?.models?.includes(selection?.model) ? selection.model : chosen?.models?.[0] || '';
  const effective = chosen ? { provider: chosen.id, model } : selection || {};

  return { catalog, selection: effective, setSelection };
}
