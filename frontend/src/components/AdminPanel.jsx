import React, { useState } from 'react';
import { api } from '../api';
import { formatDateTime, formatRupiah, toDateTimeLocalValue } from '../utils/format';

export default function AdminPanel({
  tab,
  movies,
  studios,
  showtimes,
  bookings,
  onRefreshCoreData,
  onSuccess,
  onError,
}) {
  // Movie create/edit state
  const [editingMovieId, setEditingMovieId] = useState(null);
  const [movieForm, setMovieForm] = useState({
    title: '',
    genre: 'Action',
    duration_minutes: 120,
    rating: 'PG-13',
    synopsis: '',
    poster_color: '#1E3A5F',
  });

  // Studio create/edit state
  const [editingStudioId, setEditingStudioId] = useState(null);
  const [studioForm, setStudioForm] = useState({
    name: '',
    rows_count: 5,
    cols_count: 8,
  });

  // Showtime create/edit state
  const [editingShowtimeId, setEditingShowtimeId] = useState(null);
  const [showtimeForm, setShowtimeForm] = useState({
    movie_id: '',
    studio_id: '',
    start_time: toDateTimeLocalValue(),
    price: 55000,
  });

  function resetMovieForm() {
    setEditingMovieId(null);
    setMovieForm({
      title: '',
      genre: 'Action',
      duration_minutes: 120,
      rating: 'PG-13',
      synopsis: '',
      poster_color: '#1E3A5F',
    });
  }

  function resetStudioForm() {
    setEditingStudioId(null);
    setStudioForm({ name: '', rows_count: 5, cols_count: 8 });
  }

  function resetShowtimeForm() {
    setEditingShowtimeId(null);
    setShowtimeForm({
      movie_id: '',
      studio_id: '',
      start_time: toDateTimeLocalValue(),
      price: 55000,
    });
  }

  async function handleMovieSubmit(e) {
    e.preventDefault();
    const payload = {
      ...movieForm,
      duration_minutes: Number(movieForm.duration_minutes),
    };
    try {
      if (editingMovieId) {
        await api.updateMovie(editingMovieId, payload);
        onSuccess('Film berhasil diperbarui.');
      } else {
        await api.createMovie(payload);
        onSuccess('Film berhasil ditambahkan.');
      }
      resetMovieForm();
      await onRefreshCoreData();
    } catch (err) {
      onError(err);
    }
  }

  async function handleStudioSubmit(e) {
    e.preventDefault();
    try {
      if (editingStudioId) {
        await api.updateStudio(editingStudioId, { name: studioForm.name });
        onSuccess('Nama studio berhasil diperbarui.');
      } else {
        await api.createStudio({
          name: studioForm.name,
          rows_count: Number(studioForm.rows_count),
          cols_count: Number(studioForm.cols_count),
        });
        onSuccess('Studio dan denah kursi berhasil dibuat.');
      }
      resetStudioForm();
      await onRefreshCoreData();
    } catch (err) {
      onError(err);
    }
  }

  async function handleShowtimeSubmit(e) {
    e.preventDefault();
    try {
      const isoTime = new Date(showtimeForm.start_time).toISOString();
      if (editingShowtimeId) {
        await api.updateShowtime(editingShowtimeId, {
          start_time: isoTime,
          price: Number(showtimeForm.price),
        });
        onSuccess('Jadwal tayang berhasil diperbarui.');
      } else {
        await api.createShowtime({
          movie_id: Number(showtimeForm.movie_id),
          studio_id: Number(showtimeForm.studio_id),
          start_time: isoTime,
          price: Number(showtimeForm.price),
        });
        onSuccess('Jadwal tayang berhasil ditambahkan.');
      }
      resetShowtimeForm();
      await onRefreshCoreData();
    } catch (err) {
      onError(err);
    }
  }

  if (tab === 'admin-movies') {
    return (
      <div className="grid-2">
        <div className="card">
          <h2 style={{ marginTop: 0 }}>
            {editingMovieId ? 'Edit Film' : 'Tambah Film Baru'}
          </h2>
          <form onSubmit={handleMovieSubmit}>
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
                max="500"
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
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn">
                {editingMovieId ? 'Simpan Perubahan' : 'Simpan Film'}
              </button>
              {editingMovieId && (
                <button type="button" className="btn btn-secondary" onClick={resetMovieForm}>
                  Batal Edit
                </button>
              )}
            </div>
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
                  <td style={{ display: 'flex', gap: 6 }}>
                    <button
                      className="btn btn-secondary"
                      style={{ padding: '5px 10px', fontSize: '0.8rem' }}
                      onClick={() => {
                        setEditingMovieId(m.id);
                        setMovieForm({
                          title: m.title,
                          genre: m.genre,
                          duration_minutes: m.duration_minutes,
                          rating: m.rating,
                          synopsis: m.synopsis || '',
                          poster_color: m.poster_color || '#1E3A5F',
                        });
                      }}
                    >
                      Edit
                    </button>
                    <button
                      className="btn btn-danger"
                      style={{ padding: '5px 10px', fontSize: '0.8rem' }}
                      onClick={async () => {
                        if (!window.confirm(`Hapus film "${m.title}"?`)) return;
                        try {
                          await api.deleteMovie(m.id);
                          onSuccess('Film dihapus.');
                          if (editingMovieId === m.id) resetMovieForm();
                          await onRefreshCoreData();
                        } catch (err) {
                          onError(err);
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
    );
  }

  if (tab === 'admin-studios') {
    return (
      <div className="grid-2">
        <div className="card">
          <h2 style={{ marginTop: 0 }}>
            {editingStudioId ? 'Edit Nama Studio' : 'Tambah Studio Baru'}
          </h2>
          <form onSubmit={handleStudioSubmit}>
            <div className="form-group">
              <label>Nama Studio</label>
              <input
                value={studioForm.name}
                onChange={(e) => setStudioForm({ ...studioForm, name: e.target.value })}
                placeholder="mis. Studio 3 - Dolby Atmos"
                required
              />
            </div>
            {!editingStudioId && (
              <>
                <div className="form-group">
                  <label>Jumlah Baris (1–12)</label>
                  <input
                    type="number"
                    min="1"
                    max="12"
                    value={studioForm.rows_count}
                    onChange={(e) =>
                      setStudioForm({ ...studioForm, rows_count: e.target.value })
                    }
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
                    onChange={(e) =>
                      setStudioForm({ ...studioForm, cols_count: e.target.value })
                    }
                    required
                  />
                </div>
              </>
            )}
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn">
                {editingStudioId ? 'Simpan Perubahan' : 'Simpan Studio & Generate Kursi'}
              </button>
              {editingStudioId && (
                <button type="button" className="btn btn-secondary" onClick={resetStudioForm}>
                  Batal Edit
                </button>
              )}
            </div>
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
                  <td style={{ display: 'flex', gap: 6 }}>
                    <button
                      className="btn btn-secondary"
                      style={{ padding: '5px 10px', fontSize: '0.8rem' }}
                      onClick={() => {
                        setEditingStudioId(s.id);
                        setStudioForm({
                          name: s.name,
                          rows_count: s.rows_count,
                          cols_count: s.cols_count,
                        });
                      }}
                    >
                      Edit
                    </button>
                    <button
                      className="btn btn-danger"
                      style={{ padding: '5px 10px', fontSize: '0.8rem' }}
                      onClick={async () => {
                        if (!window.confirm(`Hapus studio "${s.name}"?`)) return;
                        try {
                          await api.deleteStudio(s.id);
                          onSuccess('Studio dihapus.');
                          if (editingStudioId === s.id) resetStudioForm();
                          await onRefreshCoreData();
                        } catch (err) {
                          onError(err);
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
    );
  }

  if (tab === 'admin-showtimes') {
    return (
      <div className="grid-2">
        <div className="card">
          <h2 style={{ marginTop: 0 }}>
            {editingShowtimeId ? 'Edit Jadwal Tayang' : 'Buat Jadwal Tayang'}
          </h2>
          <form onSubmit={handleShowtimeSubmit}>
            {!editingShowtimeId && (
              <>
                <div className="form-group">
                  <label>Film</label>
                  <select
                    value={showtimeForm.movie_id}
                    onChange={(e) =>
                      setShowtimeForm({ ...showtimeForm, movie_id: e.target.value })
                    }
                    required
                  >
                    <option value="">-- Pilih Film --</option>
                    {movies.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.title}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="form-group">
                  <label>Studio</label>
                  <select
                    value={showtimeForm.studio_id}
                    onChange={(e) =>
                      setShowtimeForm({ ...showtimeForm, studio_id: e.target.value })
                    }
                    required
                  >
                    <option value="">-- Pilih Studio --</option>
                    {studios.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({s.capacity} kursi)
                      </option>
                    ))}
                  </select>
                </div>
              </>
            )}
            <div className="form-group">
              <label>Waktu Tayang</label>
              <input
                type="datetime-local"
                value={showtimeForm.start_time}
                onChange={(e) =>
                  setShowtimeForm({ ...showtimeForm, start_time: e.target.value })
                }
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
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn">
                {editingShowtimeId ? 'Simpan Perubahan' : 'Tambah Jadwal'}
              </button>
              {editingShowtimeId && (
                <button type="button" className="btn btn-secondary" onClick={resetShowtimeForm}>
                  Batal Edit
                </button>
              )}
            </div>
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
                  <td style={{ display: 'flex', gap: 6 }}>
                    <button
                      className="btn btn-secondary"
                      style={{ padding: '5px 10px', fontSize: '0.8rem' }}
                      onClick={() => {
                        setEditingShowtimeId(st.id);
                        setShowtimeForm({
                          movie_id: st.movie_id,
                          studio_id: st.studio_id,
                          start_time: toDateTimeLocalValue(st.start_time),
                          price: st.price,
                        });
                      }}
                    >
                      Edit
                    </button>
                    <button
                      className="btn btn-danger"
                      style={{ padding: '5px 10px', fontSize: '0.8rem' }}
                      onClick={async () => {
                        if (!window.confirm(`Hapus jadwal "${st.movie_title}"?`)) return;
                        try {
                          await api.deleteShowtime(st.id);
                          onSuccess('Jadwal dihapus.');
                          if (editingShowtimeId === st.id) resetShowtimeForm();
                          await onRefreshCoreData();
                        } catch (err) {
                          onError(err);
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
    );
  }

  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h2 style={{ margin: 0 }}>Semua Transaksi & Pemesanan ({bookings.length})</h2>
        <button className="btn btn-secondary" onClick={onRefreshCoreData}>
          Refresh Transaksi
        </button>
      </div>
      <table style={{ marginTop: 16 }}>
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
              <td>
                {b.user_name}
                <br />
                <small>{b.user_email}</small>
              </td>
              <td>
                {b.movie_title}
                <br />
                <small>{b.studio_name}</small>
              </td>
              <td>{b.seats.join(', ')}</td>
              <td>{formatRupiah(b.total_price)}</td>
              <td>
                <span className={`status-badge status-${b.status}`}>{b.status}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
