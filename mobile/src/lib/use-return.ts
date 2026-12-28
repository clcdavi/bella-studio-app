import { useEffect } from 'react';
import { AppState } from 'react-native';

/** Recarga al volver de otra app o pestaña (Mercado Pago, Gestión). */
export function useReloadOnReturn(reload: () => void) {
  useEffect(() => {
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') reload();
    });
    return () => sub.remove();
  }, [reload]);
}
