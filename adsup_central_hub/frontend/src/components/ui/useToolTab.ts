import { useSearchParams } from 'react-router-dom';

export function useToolTab<T extends string>(allowed: readonly T[], aliases:Record<string,T> = {}) {
  const [params, setParams] = useSearchParams();
  const requested = params.get('tab') ?? '';
  const tab = allowed.find(id => id === requested || id === aliases[requested]) ?? allowed[0];
  function select(id:T) {
    if(!allowed.includes(id) || tab === id) return;
    const next = new URLSearchParams(params);
    next.set('tab', id);
    setParams(next);
  }
  return [tab, select] as const;
}
