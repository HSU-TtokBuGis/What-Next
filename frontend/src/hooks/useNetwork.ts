import { useEffect, useState } from 'react';
import NetInfo from '@react-native-community/netinfo';

/** 오프라인이면 false. 확인 전(null)은 온라인으로 간주한다. */
export function useOnline() {
  const [online, setOnline] = useState(true);
  useEffect(() => {
    const unsub = NetInfo.addEventListener((s) => {
      setOnline(s.isConnected !== false && s.isInternetReachable !== false);
    });
    return unsub;
  }, []);
  return online;
}

export async function isOnline() {
  const s = await NetInfo.fetch();
  return s.isConnected !== false && s.isInternetReachable !== false;
}
