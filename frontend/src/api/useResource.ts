import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

export interface Resource<T> {
  /** True while the answer for the current key has not arrived. */
  loading: boolean;
  /** The last answer received, also while a newer one loads. */
  data: T | undefined;
  /** The failure of the current key, if any. */
  error: unknown;
  /** Asks the same key again. */
  reload: () => void;
}

interface Result<T> {
  key: string;
  data?: T;
  error?: unknown;
}

/**
 * Loads data for a key and loads again when the key changes; a null key loads nothing. An answer that arrives after
 * the key changed is dropped.
 */
export function useResource<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>): Resource<T> {
  const [result, setResult] = useState<Result<T> | null>(null);
  const [round, setRound] = useState(0);
  const loadRef = useRef(load);
  const fullKey = key === null ? null : `${key}#${round}`;

  useLayoutEffect(() => {
    loadRef.current = load;
  });

  useEffect(() => {
    if (fullKey === null) {
      return;
    }
    const controller = new AbortController();
    loadRef.current(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setResult({ key: fullKey, data });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setResult({ key: fullKey, error });
      },
    );
    return () => controller.abort();
  }, [fullKey]);

  const reload = useCallback(() => setRound((value) => value + 1), []);
  const current = result?.key === fullKey;
  return {
    loading: fullKey !== null && !current,
    data: result?.data,
    error: current ? result?.error : undefined,
    reload,
  };
}
