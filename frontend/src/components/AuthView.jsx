import React, { useState } from 'react';
import { api, setAuthSession } from '../api';

export default function AuthView({ error, success, onError, onSuccess, onAuthSuccess }) {
  const [authMode, setAuthMode] = useState('login');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('budi@cinelock.id');
  const [password, setPassword] = useState('budi123');
  const [loading, setLoading] = useState(false);

  async function handleAuthSubmit(e) {
    e.preventDefault();
    setLoading(true);
    try {
      const res =
        authMode === 'login'
          ? await api.login(email, password)
          : await api.register(name, email, password);
      setAuthSession(res.access_token, res.user);
      onAuthSuccess(res.user);
      onSuccess(`Selamat datang, ${res.user.name}!`);
    } catch (err) {
      onError(err);
    } finally {
      setLoading(false);
    }
  }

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
