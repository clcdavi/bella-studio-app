import { useCallback, useRef, useState } from 'react';

import { useRequest } from './use-request';

const PAGE = 20;

/**
 * Lista por páginas. `fetchPage` recibe cuántos saltear y cuántos traer.
 * Al cambiar `deps` empieza de nuevo por la primera página.
 */
export function usePages<T extends { id: string }>(
  fetchPage: (offset: number, limit: number) => Promise<T[]>,
  deps: readonly unknown[],
) {
  const first = useRequest(() => fetchPage(0, PAGE), deps);
  // Lo cargado de más vale solo para la primera página a la que se sumó.
  const [extra, setExtra] = useState<{ base: T[] | null; items: T[]; done: boolean }>({
    base: null,
    items: [],
    done: false,
  });
  const [loadingMore, setLoadingMore] = useState(false);
  const busy = useRef(false);

  const base = first.data;
  const more = extra.base === base ? extra : { base, items: [], done: false };
  const loaded = (base?.length ?? 0) + more.items.length;
  const hasMore = !first.loading && !!base && base.length === PAGE && !more.done;

  const loadMore = useCallback(async () => {
    if (!hasMore || busy.current) return;
    busy.current = true;
    setLoadingMore(true);
    try {
      const page = await fetchPage(loaded, PAGE);
      setExtra({ base, items: [...more.items, ...page], done: page.length < PAGE });
    } finally {
      busy.current = false;
      setLoadingMore(false);
    }
  }, [hasMore, fetchPage, loaded, base, more.items]);

  // Si un salón se publica entre dos páginas, uno puede venir repetido.
  const data = base && [...new Map([...base, ...more.items].map((x) => [x.id, x])).values()];
  return { ...first, data, hasMore, loadMore, loadingMore };
}
