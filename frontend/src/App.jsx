import React, { useEffect, useMemo, useState } from 'react';
import {
  api,
  clearAuthSession,
  getStoredUser,
  setAuthSession,
} from './api';

function formatRupiah(amount) {
  return new Intl.NumberFormat('id-ID', {
    style: 'currency',
    currency: 'IDR',
    maximumFractionDigits: 0,
  }).format(amount || 0);
}

function formatDateTime(iso) {
  if (!iso) return '-';
  const d = new Date(iso);
  return d.toLocaleString('id-ID', {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
}

function CountdownTimer({ expiresAt, onExpire }) {
  const [remainingSec, setRemainingSec] = useState(() =>
    Math.max(0, Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000))
  );

  useEffect(() => {
    const id = setInterval(() => {
      const diff = Math.max(
        0,
        Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000)
      );
      setRemainingSec(diff);
      if (diff === 0 && onExpire) {
        onExpire();
      }
    }, 1000);
    return () => clearInterval(id);
  }, [expiresAt, onExpire]);

  const mins = String(Math.floor(remainingSec / 60)).padStart(2, '0');
  const secs = String(remainingSec % 60).padStart(2, '0');
  return (
    <span style={{ fontWeight: 700, color: remainingSec < 60 ? '#dc2626' : '#b45309' }}>
      {remainingSec > 0 ? `${mins}:${secs}` : 'Waktu Habis'}
    </span>
  );
}

export default function App() {
  const [user, setUser] = useState(() => getStoredUser());
  const [tab, setTab] = useState(() =>
    getStoredUser()?.role === 'ADMIN' ? 'admin-movies' : 'showtimes'
  );
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  // Auth form
  const [authMode, setAuthMode] = useState('login');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('budi@cinelock.id');
  const [password, setPassword] = useState('budi123');

  // Shared domain data
  const [movies, setMovies] = useState([]);
  const [studios, setStudios] = useState([]);
  const [showtimes, setShowtimes] = useState([]);
  const [bookings, setBookings] = useState([]);

  // Seat selection state
  const [activeShowtimeId, setActiveShowtimeId] = useState(null);
  const [seatData, setSeatData] = useState(null);
  const [selectedSeatIds, setSelectedSeatIds] = useState([]);
  const [loading, setLoading] = useState(false);

  // Admin forms
  const [movieForm, setMovieForm] = useState({
    title: '',
    genre: 'Action',
    duration_minutes: 120,
    rating: 'PG-13',
    synopsis: '',
  });
  const [studioForm, setStudioForm] = useState({
    name: '',
    rows_count: 5,
    cols_count: 8,
  });
  const [showtimeForm, setShowtimeForm] = useState({
    movie_id: '',
    studio_id: '',
    start_time: '2026-12-20T19:00',
    price: 55000,
  });

  function notifyError(err) {
    setSuccess('');
    setError(err?.message || 'Terjadi kesalahan.');
  }

  function notifySuccess(msg) {
    setError('');
    setSuccess(msg);
  }

  async function refreshCoreData(currentUser = user) {
    if (!currentUser) return;
    try {
      const [mRes, sRes, stRes] = await Promise.all([
        api.getMovies(),
        api.getStudios(),
        api.getShowtimes(),
      ]);
      setMovies(mRes.movies || []);
      setStudios(sRes.studios || []);
      setShowtimes(stRes.showtimes || []);
      if (currentUser.role === 'ADMIN') {
        const bRes = await api.getAllBookings();
        setBookings(bRes.bookings || []);
      } else {
        const bRes = await api.getMyBookings();
        setBookings(bRes.bookings || []);
      }
    } catch (err) {
      notifyError(err);
    }
  }

  useEffect(() => {
    if (user) {
      refreshCoreData(user);
    }
  }, [user]);

  async function loadSeatMap(showtimeId) {
    setLoading(true);
    setError('');
    try {
      const data = await api.getShowtimeSeats(showtimeId);
      setActiveShowtimeId(showtimeId);
      setSeatData(data);
      setSelectedSeatIds([]);
    } catch (err) {
      notifyError(err);
    } finally {
      setLoading(false);
    }
  }

  async function handleAuthSubmit(e) {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res =
        authMode === 'login'
          ? await api.login(email, password)
          : await api.register(name, email, password);
      setAuthSession(res.access_token, res.user);
      setUser(res.user);
      setTab(res.user.role === 'ADMIN' ? 'admin-movies' : 'showtimes');
      notifySuccess(`Selamat datang, ${res.user.name}!`);
    } catch (err) {
      notifyError(err);
    } finally {
      setLoading(false);
    }
  }

  function handleLogout() {
    clearAuthSession();
    setUser(null);
    setActiveShowtimeId(null);
    setSeatData(null);
    setError('');
    setSuccess('');
  }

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
    setError('');
    try {
      const res = await api.holdSeats(activeShowtimeId, selectedSeatIds);
      notifySuccess(
        `Berhasil menahan kursi ${res.seats.join(', ')} (Kode: ${res.booking_code}). Selesaikan pembayaran dalam 10 menit!`
      );
      setSelectedSeatIds([]);
      await Promise.all([loadSeatMap(activeShowtimeId), refreshCoreData()]);
      setTab('tickets');
    } catch (err) {
      notifyError(err);
      await loadSeatMap(activeShowtimeId);
    } finally {
      setLoading(false);
    }
  }

  async function handlePayBooking(bookingId) {
    setLoading(true);
    setError('');
    try {
      const res = await api.payBooking(bookingId);
      notifySuccess(`Pembayaran sukses! Tiket ${res.booking_code} (${res.seats.join(', ')}) telah aktif.`);
      await refreshCoreData();
    } catch (err) {
      notifyError(err);
      await refreshCoreData();
    } finally {
      setLoading(false);
    }
  }

  async function handleCancelBooking(bookingId) {
    setLoading(true);
    setError('');
    try {
      const res = await api.cancelBooking(bookingId);
      notifySuccess(res.message);
      await refreshCoreData();
    } catch (err) {
      notifyError(err);
    } finally {
      setLoading(false);
    }
  }

  // Admin Handlers
  async function handleCreateMovie(e) {
    e.preventDefault();
    try {
      await api.createMovie({
        ...movieForm,
        duration_minutes: Number(movieForm.duration_minutes),
      });
      setMovieForm({ title: '', genre: 'Action', duration_minutes: 120, rating: 'PG-13', synopsis: '' });
      notifySuccess('Film berhasil ditambahkan.');
      await refreshCoreData();
    } catch (err) {
      notifyError(err);
    }
  }

  async function handleCreateStudio(e) {
    e.preventDefault();
    try {
      await api.createStudio({
        name: studioForm.name,
        rows_count: Number(studioForm.rows_count),
        cols_count: Number(studioForm.cols_count),
      });
      setStudioForm({ name: '', rows_count: 5, cols_count: 8 });
      notifySuccess('Studio dan denah kursi berhasil dibuat.');
      await refreshCoreData();
    } catch (err) {
      notifyError(err);
    }
  }

  async function handleCreateShowtime(e) {
    e.preventDefault();
    try {
      const isoTime = new Date(showtimeForm.start_time).toISOString();
      await api.createShowtime({
        movie_id: Number(showtimeForm.movie_id),
        studio_id: Number(showtimeForm.studio_id),
        start_time: isoTime,
        price: Number(showtimeForm.price),
      });
      notifySuccess('Jadwal tayang berhasil ditambahkan.');
      await refreshCoreData();
    } catch (err) {
      notifyError(err);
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

  // ==================== LOGIN SCREEN ====================
  if (!user) {
    return (
      <div className="container auth-wrapper">
        <div className="card">
          <h1 style={{ marginTop: 0, color: '#1e3a5f' }}>CineLock Bioskop</h1>
          <p style={{ color: '#475569', marginTop: -8 }}>
            Sistem Pemesanan Tiket Anti-Double Booking (Hold 10 Menit)
          </p>

          {error && <div className="alert alert-error">{error}</div>}
          {success && <div className="alert alert-success">{success}</div>}

          <form onSubmit={handleAuthSubmit}>
            {authMode === 'register' && (
              <div className="form-group">
                <label>Nama Lengkap</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                  placeholder="Nama Anda"
                />
              </div>
            )}
            <div className="form-group">
              <label>Email</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
            <div className="form-group">
              <label>Password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            <button className="btn" style={{ width: '100%' }} disabled={loading}>
              {loading ? 'Memproses...' : authMode === 'login' ? 'Masuk' : 'Daftar Penonton'}
            </button>
          </form>

          <div style={{ marginTop: 12, textAlign: 'center' }}>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ fontSize: '0.85rem' }}
              onClick={() => {
                setAuthMode(authMode === 'login' ? 'register' : 'login');
                setError('');
              }}
            >
              {authMode === 'login'
                ? 'Belum punya akun? Daftar Penonton'
                : 'Sudah punya akun? Login'}
            </button>
          </div>

          <div className="demo-box">
            <strong>Akun Demo Siap Pakai (Klik untuk isi cepat):</strong>
            <div className="demo-btns">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setAuthMode('login');
                  setEmail('admin@cinelock.id');
                  setPassword('admin123');
                }}
              >
                Admin
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setAuthMode('login');
                  setEmail('budi@cinelock.id');
                  setPassword('budi123');
                }}
              >
                Penonton 1 (Budi)
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setAuthMode('login');
                  setEmail('siti@cinelock.id');
                  setPassword('siti123');
                }}
              >
                Penonton 2 (Siti)
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // ==================== MAIN APP ====================
  return (
    <>
      <header className="topbar">
        <div className="brand">
          Cine<span>Lock</span>
        </div>
        <nav className="nav-links">
          {user.role === 'VIEWER' && (
            <>
              <button
                className={`nav-btn ${tab === 'showtimes' ? 'active' : ''}`}
                onClick={() => setTab('showtimes')}
              >
                Jadwal & Pilih Kursi
              </button>
              <button
                className={`nav-btn ${tab === 'tickets' ? 'active' : ''}`}
                onClick={() => {
                  setTab('tickets');
                  refreshCoreData();
                }}
              >
                Tiket Saya ({bookings.length})
              </button>
            </>
          )}

          {user.role === 'ADMIN' && (
            <>
              <button
                className={`nav-btn ${tab === 'admin-movies' ? 'active' : ''}`}
                onClick={() => setTab('admin-movies')}
              >
                Kelola Film
              </button>
              <button
                className={`nav-btn ${tab === 'admin-studios' ? 'active' : ''}`}
                onClick={() => setTab('admin-studios')}
              >
                Kelola Studio
              </button>
              <button
                className={`nav-btn ${tab === 'admin-showtimes' ? 'active' : ''}`}
                onClick={() => setTab('admin-showtimes')}
              >
                Kelola Jadwal
              </button>
              <button
                className={`nav-btn ${tab === 'admin-bookings' ? 'active' : ''}`}
                onClick={() => {
                  setTab('admin-bookings');
                  refreshCoreData();
                }}
              >
                Semua Transaksi
              </button>
            </>
          )}

          <span className="role-pill">{user.role}</span>
          <span style={{ fontSize: '0.9rem' }}>{user.name}</span>
          <button className="nav-btn" onClick={handleLogout}>
            Keluar
          </button>
        </nav>
      </header>

      <main className="container">
        {error && (
          <div className="alert alert-error">
            <span>{error}</span>
            <button className="btn btn-secondary" onClick={() => setError('')}>
              Tutup
            </button>
          </div>
        )}
        {success && (
          <div className="alert alert-success">
            <span>{success}</span>
            <button className="btn btn-secondary" onClick={() => setSuccess('')}>
              Tutup
            </button>
          </div>
        )}

        {/* ==================== VIEWER: SHOWTIMES & SEAT MAP ==================== */}
        {tab === 'showtimes' && (
          <>
            <div className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <h2 style={{ margin: 0 }}>Jadwal Tayang Tersedia</h2>
                <button className="btn btn-secondary" onClick={() => refreshCoreData()}>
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
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
                  <div>
                    <h2 style={{ margin: 0 }}>
                      Denah Kursi — {seatData.showtime.movie_title}
                    </h2>
                    <p style={{ margin: '4px 0 0', color: '#475569' }}>
                      {seatData.showtime.studio_name} · {formatDateTime(seatData.showtime.start_time)} ·{' '}
                      <strong>{formatRupiah(seatData.showtime.price)} / kursi</strong>
                    </p>
                  </div>
                  <button
                    className="btn btn-secondary"
                    onClick={() => loadSeatMap(seatData.showtime.id)}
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
                    <span className="legend-box" style={{ background: '#fef3c7', borderColor: '#f59e0b' }} /> Ditahan (Hold 10 Menit)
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
                    <strong>Kursi dipilih:</strong>{' '}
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
                    Tahan Kursi (10 Menit) & Lanjut Bayar
                  </button>
                </div>
              </div>
            )}
          </>
        )}

        {/* ==================== VIEWER: MY TICKETS ==================== */}
        {tab === 'tickets' && (
          <div className="card">
            <h2 style={{ marginTop: 0 }}>Tiket & Pesanan Saya</h2>
            {bookings.length === 0 ? (
              <p style={{ color: '#475569' }}>Belum ada pesanan tiket. Silakan pilih jadwal terlebih dahulu.</p>
            ) : (
              <div className="grid-2">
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
                          <CountdownTimer
                            expiresAt={b.expires_at}
                            onExpire={() => refreshCoreData()}
                          />
                        </p>
                        <div style={{ display: 'flex', gap: 8 }}>
                          <button
                            className="btn btn-success"
                            disabled={loading}
                            onClick={() => handlePayBooking(b.id)}
                          >
                            Bayar Sekarang
                          </button>
                          <button
                            className="btn btn-danger"
                            disabled={loading}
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
        )}

        {/* ==================== ADMIN: MOVIES ==================== */}
        {tab === 'admin-movies' && (
          <div className="grid-2">
            <div className="card">
              <h2 style={{ marginTop: 0 }}>Tambah Film Baru</h2>
              <form onSubmit={handleCreateMovie}>
                <div className="form-group">
                  <label>Judul Film</label>
                  <input
                    value={movieForm.title}
                    onChange={(e) => setMovieForm({ ...movieForm, title: e.target.value })}
                    required
                  />
                </div>
                <div className="form-group">
                  <label>Genre</label>
                  <input
                    value={movieForm.genre}
                    onChange={(e) => setMovieForm({ ...movieForm, genre: e.target.value })}
                    required
                  />
                </div>
                <div className="form-group">
                  <label>Durasi (menit)</label>
                  <input
                    type="number"
                    min="1"
                    value={movieForm.duration_minutes}
                    onChange={(e) =>
                      setMovieForm({ ...movieForm, duration_minutes: e.target.value })
                    }
                    required
                  />
                </div>
                <div className="form-group">
                  <label>Rating Usia</label>
                  <input
                    value={movieForm.rating}
                    onChange={(e) => setMovieForm({ ...movieForm, rating: e.target.value })}
                    required
                  />
                </div>
                <div className="form-group">
                  <label>Sinopsis</label>
                  <textarea
                    rows="3"
                    value={movieForm.synopsis}
                    onChange={(e) => setMovieForm({ ...movieForm, synopsis: e.target.value })}
                  />
                </div>
                <button className="btn">Simpan Film</button>
              </form>
            </div>

            <div className="card">
              <h2 style={{ marginTop: 0 }}>Daftar Film ({movies.length})</h2>
              <table>
                <thead>
                  <tr>
                    <th>Judul</th>
                    <th>Genre</th>
                    <th>Durasi</th>
                    <th>Aksi</th>
                  </tr>
                </thead>
                <tbody>
                  {movies.map((m) => (
                    <tr key={m.id}>
                      <td><strong>{m.title}</strong></td>
                      <td>{m.genre}</td>
                      <td>{m.duration_minutes} mnt</td>
                      <td>
                        <button
                          className="btn btn-danger"
                          style={{ padding: '5px 10px', fontSize: '0.8rem' }}
                          onClick={async () => {
                            try {
                              await api.deleteMovie(m.id);
                              notifySuccess('Film dihapus.');
                              refreshCoreData();
                            } catch (err) {
                              notifyError(err);
                            }
                          }}
                        >
                          Hapus
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* ==================== ADMIN: STUDIOS ==================== */}
        {tab === 'admin-studios' && (
          <div className="grid-2">
            <div className="card">
              <h2 style={{ marginTop: 0 }}>Tambah Studio Baru</h2>
              <form onSubmit={handleCreateStudio}>
                <div className="form-group">
                  <label>Nama Studio</label>
                  <input
                    value={studioForm.name}
                    onChange={(e) => setStudioForm({ ...studioForm, name: e.target.value })}
                    placeholder="mis. Studio 3 - Dolby Atmos"
                    required
                  />
                </div>
                <div className="form-group">
                  <label>Jumlah Baris (1–12)</label>
                  <input
                    type="number"
                    min="1"
                    max="12"
                    value={studioForm.rows_count}
                    onChange={(e) => setStudioForm({ ...studioForm, rows_count: e.target.value })}
                    required
                  />
                </div>
                <div className="form-group">
                  <label>Jumlah Kursi per Baris (1–16)</label>
                  <input
                    type="number"
                    min="1"
                    max="16"
                    value={studioForm.cols_count}
                    onChange={(e) => setStudioForm({ ...studioForm, cols_count: e.target.value })}
                    required
                  />
                </div>
                <button className="btn">Simpan Studio & Generate Kursi</button>
              </form>
            </div>

            <div className="card">
              <h2 style={{ marginTop: 0 }}>Daftar Studio ({studios.length})</h2>
              <table>
                <thead>
                  <tr>
                    <th>Nama Studio</th>
                    <th>Layout</th>
                    <th>Kapasitas</th>
                    <th>Aksi</th>
                  </tr>
                </thead>
                <tbody>
                  {studios.map((s) => (
                    <tr key={s.id}>
                      <td><strong>{s.name}</strong></td>
                      <td>{s.rows_count} baris x {s.cols_count} kolom</td>
                      <td>{s.capacity} kursi</td>
                      <td>
                        <button
                          className="btn btn-danger"
                          style={{ padding: '5px 10px', fontSize: '0.8rem' }}
                          onClick={async () => {
                            try {
                              await api.deleteStudio(s.id);
                              notifySuccess('Studio dihapus.');
                              refreshCoreData();
                            } catch (err) {
                              notifyError(err);
                            }
                          }}
                        >
                          Hapus
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* ==================== ADMIN: SHOWTIMES ==================== */}
        {tab === 'admin-showtimes' && (
          <div className="grid-2">
            <div className="card">
              <h2 style={{ marginTop: 0 }}>Buat Jadwal Tayang</h2>
              <form onSubmit={handleCreateShowtime}>
                <div className="form-group">
                  <label>Film</label>
                  <select
                    value={showtimeForm.movie_id}
                    onChange={(e) => setShowtimeForm({ ...showtimeForm, movie_id: e.target.value })}
                    required
                  >
                    <option value="">-- Pilih Film --</option>
                    {movies.map((m) => (
                      <option key={m.id} value={m.id}>{m.title}</option>
                    ))}
                  </select>
                </div>
                <div className="form-group">
                  <label>Studio</label>
                  <select
                    value={showtimeForm.studio_id}
                    onChange={(e) => setShowtimeForm({ ...showtimeForm, studio_id: e.target.value })}
                    required
                  >
                    <option value="">-- Pilih Studio --</option>
                    {studios.map((s) => (
                      <option key={s.id} value={s.id}>{s.name} ({s.capacity} kursi)</option>
                    ))}
                  </select>
                </div>
                <div className="form-group">
                  <label>Waktu Tayang</label>
                  <input
                    type="datetime-local"
                    value={showtimeForm.start_time}
                    onChange={(e) => setShowtimeForm({ ...showtimeForm, start_time: e.target.value })}
                    required
                  />
                </div>
                <div className="form-group">
                  <label>Harga Tiket (Rp)</label>
                  <input
                    type="number"
                    min="1000"
                    value={showtimeForm.price}
                    onChange={(e) => setShowtimeForm({ ...showtimeForm, price: e.target.value })}
                    required
                  />
                </div>
                <button className="btn">Tambah Jadwal</button>
              </form>
            </div>

            <div className="card">
              <h2 style={{ marginTop: 0 }}>Daftar Jadwal Tayang ({showtimes.length})</h2>
              <table>
                <thead>
                  <tr>
                    <th>Film & Studio</th>
                    <th>Waktu</th>
                    <th>Harga</th>
                    <th>Sisa</th>
                    <th>Aksi</th>
                  </tr>
                </thead>
                <tbody>
                  {showtimes.map((st) => (
                    <tr key={st.id}>
                      <td>
                        <strong>{st.movie_title}</strong>
                        <br />
                        <small>{st.studio_name}</small>
                      </td>
                      <td>{formatDateTime(st.start_time)}</td>
                      <td>{formatRupiah(st.price)}</td>
                      <td>{st.available_seats}/{st.total_seats}</td>
                      <td>
                        <button
                          className="btn btn-danger"
                          style={{ padding: '5px 10px', fontSize: '0.8rem' }}
                          onClick={async () => {
                            try {
                              await api.deleteShowtime(st.id);
                              notifySuccess('Jadwal dihapus.');
                              refreshCoreData();
                            } catch (err) {
                              notifyError(err);
                            }
                          }}
                        >
                          Hapus
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* ==================== ADMIN: ALL BOOKINGS ==================== */}
        {tab === 'admin-bookings' && (
          <div className="card">
            <h2 style={{ marginTop: 0 }}>Semua Transaksi & Pemesanan ({bookings.length})</h2>
            <table>
              <thead>
                <tr>
                  <th>Kode</th>
                  <th>Penonton</th>
                  <th>Film & Studio</th>
                  <th>Kursi</th>
                  <th>Total</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {bookings.map((b) => (
                  <tr key={b.id}>
                    <td><strong>{b.booking_code}</strong></td>
                    <td>{b.user_name}<br /><small>{b.user_email}</small></td>
                    <td>{b.movie_title}<br /><small>{b.studio_name}</small></td>
                    <td>{b.seats.join(', ')}</td>
                    <td>{formatRupiah(b.total_price)}</td>
                    <td><span className={`status-badge status-${b.status}`}>{b.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </>
  );
}
