import axios from "axios";

function readCookie(name) {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "",
  withCredentials: true,
  headers: { "Content-Type": "application/json" },
});

apiClient.interceptors.request.use((config) => {
  const method = (config.method || "get").toUpperCase();
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrfToken = readCookie("jobapply_csrf");
    if (csrfToken) {
      config.headers["X-CSRF-Token"] = csrfToken;
    }
  }
  return config;
});

export const authApi = {
  register: (payload) => apiClient.post("/api/auth/register", payload).then((r) => r.data),
  login: (payload) => apiClient.post("/api/auth/login", payload).then((r) => r.data),
  logout: () => apiClient.post("/api/auth/logout"),
  getProfile: () => apiClient.get("/api/profile").then((r) => r.data),
  updateProfile: (payload) => apiClient.put("/api/profile", payload).then((r) => r.data),
  getPreferences: () => apiClient.get("/api/preferences").then((r) => r.data),
  updatePreferences: (payload) => apiClient.put("/api/preferences", payload).then((r) => r.data),
};