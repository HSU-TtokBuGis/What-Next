// 간단한 화면 스택 (화면을 벗어나면 언마운트 → 카메라는 한 번에 하나만 켜진다, expo-camera 권장)
import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { BackHandler } from "react-native";

export type Route = { name: string; params?: any; key: string };
type Nav = {
  route: Route;
  push: (name: string, params?: any) => void;
  replace: (name: string, params?: any) => void;
  reset: (name: string, params?: any) => void;
  pop: () => void;
  canPop: boolean;
  /** 화면별 뒤로가기 가로채기 (true를 돌려주면 기본 동작 안 함) */
  setBackHandler: (fn: (() => boolean) | null) => void;
};

const Ctx = createContext<Nav | null>(null);
let seq = 0;
const mk = (name: string, params?: any): Route => ({ name, params, key: `${name}-${++seq}` });

export function NavProvider({ initial, children }: { initial: string; children: (r: Route) => React.ReactNode }) {
  const [stack, setStack] = useState<Route[]>([mk(initial)]);
  const back = useRef<(() => boolean) | null>(null);
  const push = useCallback((n: string, p?: any) => { back.current = null; setStack(s => [...s, mk(n, p)]); }, []);
  const replace = useCallback((n: string, p?: any) => { back.current = null; setStack(s => [...s.slice(0, -1), mk(n, p)]); }, []);
  const reset = useCallback((n: string, p?: any) => { back.current = null; setStack([mk(n, p)]); }, []);
  const pop = useCallback(() => { back.current = null; setStack(s => (s.length > 1 ? s.slice(0, -1) : s)); }, []);
  const route = stack[stack.length - 1];
  const nav: Nav = { route, push, replace, reset, pop, canPop: stack.length > 1, setBackHandler: fn => { back.current = fn; } };
  useEffect(() => {
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      if (back.current && back.current()) return true;
      if (stack.length > 1) { pop(); return true; }
      return false;
    });
    return () => sub.remove();
  }, [stack.length, pop]);
  return <Ctx.Provider value={nav}>{children(route)}</Ctx.Provider>;
}

export function useNav() {
  const n = useContext(Ctx);
  if (!n) throw new Error("NavProvider 밖");
  return n;
}
