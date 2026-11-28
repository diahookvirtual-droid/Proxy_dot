import { api } from "./api.js";
let watchId = null, current = null, last = 0, onState = () => {};
export const isTracking = () => watchId !== null;
export function startTracking(ref, cb, intervalMs = 7000) {
  if (watchId !== null && current === ref) return;
  stopTracking(); onState = cb || onState; current = ref; last = 0;
  if (!("geolocation" in navigator)) return onState("error", "This browser has no GPS support.");
  onState("waiting", "Waiting for a GPS fix…");
  watchId = navigator.geolocation.watchPosition(async (pos) => {
    const now = Date.now(); if (now - last < intervalMs) return; last = now;
    try {
      await api.postLocation(ref, { latitude: pos.coords.latitude, longitude: pos.coords.longitude, accuracy: pos.coords.accuracy, timestamp: new Date(pos.timestamp).toISOString() });
      onState("live", `Live · ±${Math.round(pos.coords.accuracy)} m. Foreground only: keep this page open and the screen on.`);
    } catch (e) { onState("error", e.message); if (e.status === 409 || e.status === 400) stopTracking(); }
  }, (err) => onState("error", err.code === 1 ? "Location permission denied. Allow it in browser settings." : "Couldn't read your location."),
  { enableHighAccuracy: true, maximumAge: 3000, timeout: 20000 });
}
export function stopTracking() {
  if (watchId !== null) navigator.geolocation.clearWatch(watchId);
  const was = watchId !== null; watchId = null; current = null;
  if (was) onState("off", "Tracking is off.");
}
