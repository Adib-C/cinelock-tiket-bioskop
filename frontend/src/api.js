const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

export function getStoredToken() {
  return localStorage.getItem('cinelock_token');
}

export function setAuthSession(token, user) {
  localStorage.setItem('cinelock_token', token);
  localStorage.setItem('cinelock_user', JSON.stringify(user));
}

export function getStoredUser() {
  const raw = localStorage.getItem('cinelock_user');
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function clearAuthSession() {
  localStorage.removeItem('cinelock_token');
  localStorage.removeItem('cinelock_user');
}

async function request(path, options = {}) {
  const token = getStoredToken();
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new Error('Tidak dapat terhubung ke server backend. Pastikan API berjalan.');
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    let message = `Terjadi kesalahan (HTTP ${response.status})`;
    if (typeof data.detail === 'string') {
      message = data.detail;
    } else if (Array.isArray(data.detail) && data.detail.length > 0) {
      message = data.detail.map((e) => e.msg || JSON.stringify(e)).join('; ');
    }
    const err = new Error(message);
    err.status = response.status;
    throw err;
  }
  return data;
}

export const api = {
  login: (email, password) =>
    request('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  register: (name, email, password) =>
    request('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({ name, email, password }),
    }),
  getMovies: () => request('/api/movies'),
  createMovie: (payload) =>
    request('/api/movies', { method: 'POST', body: JSON.stringify(payload) }),
  updateMovie: (id, payload) =>
    request(`/api/movies/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  deleteMovie: (id) => request(`/api/movies/${id}`, { method: 'DELETE' }),

  getStudios: () => request('/api/studios'),
  createStudio: (payload) =>
    request('/api/studios', { method: 'POST', body: JSON.stringify(payload) }),
  updateStudio: (id, payload) =>
    request(`/api/studios/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  deleteStudio: (id) => request(`/api/studios/${id}`, { method: 'DELETE' }),

  getShowtimes: () => request('/api/showtimes'),
  createShowtime: (payload) =>
    request('/api/showtimes', { method: 'POST', body: JSON.stringify(payload) }),
  updateShowtime: (id, payload) =>
    request(`/api/showtimes/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  deleteShowtime: (id) => request(`/api/showtimes/${id}`, { method: 'DELETE' }),

  getShowtimeSeats: (showtimeId) => request(`/api/showtimes/${showtimeId}/seats`),
  holdSeats: (showtimeId, seatIds) =>
    request('/api/bookings/hold', {
      method: 'POST',
      body: JSON.stringify({ showtime_id: showtimeId, seat_ids: seatIds }),
    }),
  payBooking: (bookingId) =>
    request(`/api/bookings/${bookingId}/pay`, { method: 'POST' }),
  cancelBooking: (bookingId) =>
    request(`/api/bookings/${bookingId}/cancel`, { method: 'POST' }),
  getMyBookings: () => request('/api/bookings/me'),
  getAllBookings: () => request('/api/admin/bookings'),
};
