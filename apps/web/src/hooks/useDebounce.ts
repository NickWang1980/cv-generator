/**
 * useDebounce — returns a value that lags behind the input by `delayMs`.
 *
 * Common use: typing in a search box should only fire the API request
 * after the user pauses. Pair with TanStack Query's `queryKey`.
 *
 * @example
 *   const [q, setQ] = useState('');
 *   const debouncedQ = useDebounce(q, 300);
 *   useQuery({ queryKey: ['profiles', debouncedQ], ... });
 */
import { useEffect, useState } from 'react';

export function useDebounce<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState<T>(value);

  useEffect(() => {
    const handle = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(handle);
  }, [value, delayMs]);

  return debounced;
}
