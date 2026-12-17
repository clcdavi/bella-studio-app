import { useCallback, useEffect, useRef, useState } from 'react';

interface State<T> {
  key: string | null;
  data: T | null;
  error: string | null;
}

/**
 * Carga datos de forma asíncrona. `deps` define cuándo recargar (como useEffect).
 * `loading` es true mientras la respuesta vigente no corresponde a los deps actuales.
 */
export function useRequest<T>(fn: () => Promise<T>, deps: readonly unknown[]) {
  const [nonce, setNonce] = useState(0);
  const key = `${JSON.stringify(deps)}#${nonce}`;
  const [state, setState] = useState<State<T>>({ key: null, data: null, error: null });
  const fnRef = useRef(fn);

  useEffect(() => {
    fnRef.current = fn;
  });

  useEffect(() => {
    let alive = true;
    fnRef.current().then(
      (data) => alive && setState({ key, data, error: null }),
      (e: unknown) =>
        alive && setState({ key, data: null, error: e instanceof Error ? e.message : 'Error inesperado' }),
    );
    return () => {
      alive = false;
    };
  }, [key]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const setData = useCallback((data: T) => setState((s) => ({ ...s, data })), []);

  return { data: state.data, error: state.error, loading: state.key !== key, reload, setData };
}
