import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { formatDateTime, formatRupiah } from '../utils/format';

export default function ShowtimeSeatView({
  showtimes,
  onRefreshCoreData,
  onSuccess,
  onError,
  onAfterHold,
}) {
  const [activeShowtimeId, setActiveShowtimeId] = useState(null);
  const [seatData, setSeatData] = useState(null);
  const [selectedSeatIds, setSelectedSeatIds] = useState([]);
  const [loading, setLoading] = useState(false);

  async function loadSeatMap(showtimeId, preserveSelection = false) {
    if (!preserveSelection) {
      setLoading(true);
    }
    try {
      const data = await api.getShowtimeSeats(showtimeId);
      setActiveShowtimeId(showtimeId);
      setSeatData(data);
      if (preserveSelection) {
        const availIds = new Set(
          (data.seats || []).filter((s) => s.status === 'AVAILABLE').map((s) => s.id)
        );
        setSelectedSeatIds((prev) => prev.filter((id) => availIds.has(id)));
      } else {
        setSelectedSeatIds([]);
      }
    } catch (err) {
      onError(err);
    } finally {
      if (!preserveSelection) {
        setLoading(false);
      }
    }
  }

  // Auto-refresh seat map every 10 seconds while a showtime is open
  useEffect(() => {
    if (!activeShowtimeId) return;
    const intervalId = setInterval(() => {
      loadSeatMap(activeShowtimeId, true);
    }, 10000);
    return () => clearInterval(intervalId);
  }, [activeShowtimeId]);

  function toggleSeat(seat) {
    if (seat.status !== 'AVAILABLE') return;
    setSelectedSeatIds((prev) =>
      prev.includes(seat.id)
        ? prev.filter((id) => id !== seat.id)
        : prev.length >= 6
        ? prev
        : [...prev, seat.id]
    );
  }

  async function handleHoldSeats() {
    if (!activeShowtimeId || selectedSeatIds.length === 0) return;
    setLoading(true);
    try {
      const res = await api.holdSeats(activeShowtimeId, selectedSeatIds);
      onSuccess(
        `Berhasil menahan kursi ${res.seats.join(', ')} (Kode: ${res.booking_code}). Selesaikan pembayaran dalam 10 menit!`
      );
      setSelectedSeatIds([]);
      await Promise.all([loadSeatMap(activeShowtimeId), onRefreshCoreData()]);
      onAfterHold();
    } catch (err) {
      onError(err);
      await loadSeatMap(activeShowtimeId);
    } finally {
      setLoading(false);
    }
  }

  const groupedSeats = useMemo(() => {
    if (!seatData?.seats) return [];
    const map = new Map();
    for (const s of seatData.seats) {
      if (!map.has(s.row_label)) map.set(s.row_label, []);
      map.get(s.row_label).push(s);
    }
    return Array.from(map.entries());
  }, [seatData]);

  return (
    <>
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h2 style={{ margin: 0 }}>Jadwal Tayang Tersedia</h2>
          <button className="btn btn-secondary" onClick={onRefreshCoreData}>
            Refresh Jadwal
          </button>
        </div>
        <div className="grid-3" style={{ marginTop: 16 }}>
          {showtimes.map((st) => (
            <div
              key={st.id}
              className="card"
              style={{
                marginBottom: 0,
                borderTop: `4px solid ${st.poster_color || '#1e3a5f'}`,
              }}
            >
              <h3 style={{ margin: '0 0 6px' }}>{st.movie_title}</h3>
              <div style={{ fontSize: '0.85rem', color: '#475569' }}>
                {st.genre} · {st.duration_minutes} menit · {st.rating}
              </div>
              <p style={{ margin: '10px 0 4px', fontWeight: 600 }}>{st.studio_name}</p>
              <p style={{ margin: '0 0 8px', fontSize: '0.9rem' }}>
                {formatDateTime(st.start_time)}
              </p>
              <p style={{ margin: '0 0 12px', fontWeight: 700, color: '#1e3a5f' }}>
                {formatRupiah(st.price)} · Sisa {st.available_seats}/{st.total_seats} kursi
              </p>
              <button
                className="btn"
                style={{ width: '100%' }}
                onClick={() => loadSeatMap(st.id)}
              >
                Lihat Denah & Pilih Kursi
              </button>
            </div>
          ))}
        </div>
      </div>

      {seatData && (
        <div className="card">
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: 10,
            }}
          >
            <div>
              <h2 style={{ margin: 0 }}>Denah Kursi — {seatData.showtime.movie_title}</h2>
              <p style={{ margin: '4px 0 0', color: '#475569' }}>
                {seatData.showtime.studio_name} · {formatDateTime(seatData.showtime.start_time)} ·{' '}
                <strong>{formatRupiah(seatData.showtime.price)} / kursi</strong>{' '}
                <small>(Auto-refresh tiap 10 detik)</small>
              </p>
            </div>
            <button
              className="btn btn-secondary"
              onClick={() => loadSeatMap(seatData.showtime.id, true)}
            >
              Perbarui Status Kursi
            </button>
          </div>

          <div className="legend" style={{ marginTop: 16 }}>
            <div className="legend-item">
              <span className="legend-box" style={{ background: '#fff' }} /> Tersedia
            </div>
            <div className="legend-item">
              <span className="legend-box" style={{ background: '#1e3a5f' }} /> Pilihan Anda
            </div>
            <div className="legend-item">
              <span
                className="legend-box"
                style={{ background: '#fef3c7', borderColor: '#f59e0b' }}
              />{' '}
              Ditahan (Hold 10 Menit)
            </div>
            <div className="legend-item">
              <span className="legend-box" style={{ background: '#cbd5e1' }} /> Terisi (Terjual)
            </div>
          </div>

          <div className="screen-bar">LAYAR BIOSKOP</div>

          <div className="seat-grid">
            {groupedSeats.map(([rowLabel, rowSeats]) => (
              <div key={rowLabel} className="seat-row">
                <span className="row-label">{rowLabel}</span>
                {rowSeats.map((seat) => {
                  const isSelected = selectedSeatIds.includes(seat.id);
                  const cssClass = isSelected ? 'SELECTED' : seat.status;
                  return (
                    <button
                      key={seat.id}
                      type="button"
                      className={`seat ${cssClass}`}
                      disabled={seat.status !== 'AVAILABLE'}
                      title={
                        seat.status === 'AVAILABLE'
                          ? `Pilih kursi ${seat.seat_code}`
                          : `Kursi ${seat.seat_code} (${seat.status})`
                      }
                      onClick={() => toggleSeat(seat)}
                    >
                      {seat.seat_code}
                    </button>
                  );
                })}
              </div>
            ))}
          </div>

          <div
            style={{
              marginTop: 20,
              paddingTop: 16,
              borderTop: '1px solid #cbd5e1',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: 12,
            }}
          >
            <div>
              <strong>Kursi dipilih (maks. 6):</strong>{' '}
              {selectedSeatIds.length > 0
                ? seatData.seats
                    .filter((s) => selectedSeatIds.includes(s.id))
                    .map((s) => s.seat_code)
                    .join(', ')
                : 'Belum ada'}
              <br />
              <strong>Total:</strong>{' '}
              {formatRupiah(selectedSeatIds.length * seatData.showtime.price)}
            </div>
            <button
              className="btn"
              disabled={selectedSeatIds.length === 0 || loading}
              onClick={handleHoldSeats}
            >
              {loading ? 'Memproses...' : 'Tahan Kursi (10 Menit) & Lanjut Bayar'}
            </button>
          </div>
        </div>
      )}
    </>
  );
}
