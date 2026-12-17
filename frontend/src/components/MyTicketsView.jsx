import React, { useState } from 'react';
import { api } from '../api';
import { formatDateTime, formatRupiah } from '../utils/format';
import CountdownTimer from './CountdownTimer';

export default function MyTicketsView({ bookings, onRefreshCoreData, onSuccess, onError }) {
  const [loadingId, setLoadingId] = useState(null);

  async function handlePayBooking(bookingId) {
    setLoadingId(bookingId);
    try {
      const res = await api.payBooking(bookingId);
      onSuccess(
        `${res.message} Tiket ${res.booking_code} (${res.seats.join(', ')}) telah aktif.`
      );
      await onRefreshCoreData();
    } catch (err) {
      onError(err);
      await onRefreshCoreData();
    } finally {
      setLoadingId(null);
    }
  }

  async function handleCancelBooking(bookingId) {
    if (!window.confirm('Batalkan pesanan ini dan lepas kursi kembali?')) return;
    setLoadingId(bookingId);
    try {
      const res = await api.cancelBooking(bookingId);
      onSuccess(res.message);
      await onRefreshCoreData();
    } catch (err) {
      onError(err);
      await onRefreshCoreData();
    } finally {
      setLoadingId(null);
    }
  }

  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h2 style={{ margin: 0 }}>Tiket & Pesanan Saya</h2>
        <button className="btn btn-secondary" onClick={onRefreshCoreData}>
          Refresh Tiket
        </button>
      </div>

      {bookings.length === 0 ? (
        <p style={{ color: '#475569', marginTop: 16 }}>
          Belum ada pesanan tiket. Silakan pilih jadwal terlebih dahulu.
        </p>
      ) : (
        <div className="grid-2" style={{ marginTop: 16 }}>
          {bookings.map((b) => (
            <div key={b.id} className="card" style={{ marginBottom: 0 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <strong>{b.booking_code}</strong>
                <span className={`status-badge status-${b.status}`}>{b.status}</span>
              </div>
              <h3 style={{ margin: '8px 0 4px' }}>{b.movie_title}</h3>
              <p style={{ margin: '0 0 4px', fontSize: '0.9rem', color: '#475569' }}>
                {b.studio_name} · {formatDateTime(b.start_time)}
              </p>
              <p style={{ margin: '0 0 6px' }}>
                <strong>Kursi:</strong> {b.seats.join(', ')} ·{' '}
                <strong>{formatRupiah(b.total_price)}</strong>
              </p>
              {b.status === 'PENDING' && (
                <>
                  <p style={{ margin: '0 0 12px', fontSize: '0.9rem' }}>
                    Sisa waktu bayar:{' '}
                    <CountdownTimer expiresAt={b.expires_at} onExpire={onRefreshCoreData} />
                  </p>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button
                      className="btn btn-success"
                      disabled={loadingId === b.id}
                      onClick={() => handlePayBooking(b.id)}
                    >
                      {loadingId === b.id ? 'Memproses...' : 'Bayar Sekarang'}
                    </button>
                    <button
                      className="btn btn-danger"
                      disabled={loadingId === b.id}
                      onClick={() => handleCancelBooking(b.id)}
                    >
                      Batalkan
                    </button>
                  </div>
                </>
              )}
              {b.status === 'PAID' && (
                <p style={{ margin: '8px 0 0', fontSize: '0.85rem', color: '#065f46' }}>
                  Lunas pada {formatDateTime(b.paid_at)} — Tunjukkan kode tiket di pintu studio.
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
