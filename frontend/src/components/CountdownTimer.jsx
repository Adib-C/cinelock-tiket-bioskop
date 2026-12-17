import React, { useEffect, useRef, useState } from 'react';

export default function CountdownTimer({ expiresAt, onExpire }) {
  const onExpireRef = useRef(onExpire);
  const firedRef = useRef(false);

  useEffect(() => {
    onExpireRef.current = onExpire;
  }, [onExpire]);

  const computeRemaining = () =>
    Math.max(0, Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000));

  const [remainingSec, setRemainingSec] = useState(computeRemaining);

  useEffect(() => {
    firedRef.current = false;
    setRemainingSec(computeRemaining());

    const id = setInterval(() => {
      const diff = computeRemaining();
      setRemainingSec(diff);
      if (diff === 0 && !firedRef.current) {
        firedRef.current = true;
        clearInterval(id);
        if (onExpireRef.current) {
          onExpireRef.current();
        }
      }
    }, 1000);

    return () => clearInterval(id);
  }, [expiresAt]);

  const mins = String(Math.floor(remainingSec / 60)).padStart(2, '0');
  const secs = String(remainingSec % 60).padStart(2, '0');
  return (
    <span style={{ fontWeight: 700, color: remainingSec < 60 ? '#dc2626' : '#b45309' }}>
      {remainingSec > 0 ? `${mins}:${secs}` : 'Waktu Habis'}
    </span>
  );
}
