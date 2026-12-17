import React, { useCallback, useEffect, useState } from 'react';
import { api, clearAuthSession, getStoredUser } from './api';
import AdminPanel from './components/AdminPanel';
import AuthView from './components/AuthView';
import MyTicketsView from './components/MyTicketsView';
import ShowtimeSeatView from './components/ShowtimeSeatView';

export default function App() {
  const [user, setUser] = useState(() => getStoredUser());
  const [tab, setTab] = useState(() =>
    getStoredUser()?.role === 'ADMIN' ? 'admin-movies' : 'showtimes'
  );
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const [movies, setMovies] = useState([]);
  const [studios, setStudios] = useState([]);
  const [showtimes, setShowtimes] = useState([]);
  const [bookings, setBookings] = useState([]);

  const notifyError = useCallback((err) => {
    setSuccess('');
    if (err?.status === 401) {
      clearAuthSession();
      setUser(null);
    }
    setError(err?.message || 'Terjadi kesalahan.');
  }, []);

  const notifySuccess = useCallback((msg) => {
    setError('');
    setSuccess(msg);
  }, []);

  const refreshCoreData = useCallback(
    async (currentUser = user) => {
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
        const bRes =
          currentUser.role === 'ADMIN'
            ? await api.getAllBookings()
            : await api.getMyBookings();
        setBookings(bRes.bookings || []);
      } catch (err) {
        notifyError(err);
      }
    },
    [user, notifyError]
  );

  useEffect(() => {
    if (user) {
      refreshCoreData(user);
    }
  }, [user, refreshCoreData]);

  function handleLogout() {
    clearAuthSession();
    setUser(null);
    setError('');
    setSuccess('');
  }

  if (!user) {
    return (
      <AuthView
        error={error}
        success={success}
        onError={notifyError}
        onSuccess={notifySuccess}
        onAuthSuccess={(loggedInUser) => {
          setUser(loggedInUser);
          setTab(loggedInUser.role === 'ADMIN' ? 'admin-movies' : 'showtimes');
        }}
      />
    );
  }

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

        {tab === 'showtimes' && (
          <ShowtimeSeatView
            showtimes={showtimes}
            onRefreshCoreData={() => refreshCoreData()}
            onSuccess={notifySuccess}
            onError={notifyError}
            onAfterHold={() => setTab('tickets')}
          />
        )}

        {tab === 'tickets' && (
          <MyTicketsView
            bookings={bookings}
            onRefreshCoreData={() => refreshCoreData()}
            onSuccess={notifySuccess}
            onError={notifyError}
          />
        )}

        {user.role === 'ADMIN' && tab.startsWith('admin-') && (
          <AdminPanel
            tab={tab}
            movies={movies}
            studios={studios}
            showtimes={showtimes}
            bookings={bookings}
            onRefreshCoreData={() => refreshCoreData()}
            onSuccess={notifySuccess}
            onError={notifyError}
          />
        )}
      </main>
    </>
  );
}
