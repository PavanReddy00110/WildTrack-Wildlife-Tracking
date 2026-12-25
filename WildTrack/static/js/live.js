(() => {
  const $ = (id) => document.getElementById(id);
  const map = L.map("live-map", { zoomControl: true }).setView([20.5937, 78.9629], 5);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
  }).addTo(map);

  let animalMarker = null;
  let browserMarker = null;
  const routeLine = L.polyline([], { color: "#237451", weight: 4, opacity: .85 }).addTo(map);
  let lastAnimalPoint = null;
  let latestDevice = { valid: false, lat: 0, lon: 0 };
  let browserPosition = null;
  let browserWatchId = null;
  let selectedSource = "gps";

  function setText(id, value) { $(id).textContent = value; }
  function setConnection(connected, error) {
    const el = $("serial-status");
    el.className = "connection-pill " + (connected ? "online" : "offline");
    el.innerHTML = "<i></i>" + (connected ? "Serial connected" : "Serial disconnected");
    if (!connected && error) el.title = error;
  }
  async function postJson(url, body = {}) {
    const response = await fetch(url, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
    const data = await response.json();
    if (!response.ok || data.ok === false) throw new Error(data.message || "Request failed");
    return data;
  }
  function validCoordinates(lat, lon) {
    return Number.isFinite(lat) && Number.isFinite(lon) && lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180 && !(lat === 0 && lon === 0);
  }
  function ensureAnimalMarker(lat, lon) {
    const point = [lat, lon];
    if (!animalMarker) animalMarker = L.marker(point).bindPopup("Animal tracker — coordinates received from device GPS");
    animalMarker.setLatLng(point);
    if (!map.hasLayer(animalMarker)) animalMarker.addTo(map);
    if (!lastAnimalPoint || lastAnimalPoint[0] !== lat || lastAnimalPoint[1] !== lon) {
      routeLine.addLatLng(point); lastAnimalPoint = point;
    }
  }
  function ensureBrowserMarker(lat, lon) {
    const point = [lat, lon];
    if (!browserMarker) browserMarker = L.circleMarker(point, {radius:9,color:"#2563eb",fillColor:"#60a5fa",fillOpacity:.9}).bindPopup("Website/browser location — not the animal's GPS position");
    browserMarker.setLatLng(point);
    if (!map.hasLayer(browserMarker)) browserMarker.addTo(map);
  }
  function renderSelectedLocation(fitMap = false) {
    if (selectedSource === "gps") {
      if (!map.hasLayer(routeLine)) routeLine.addTo(map);
      if (browserMarker && map.hasLayer(browserMarker)) map.removeLayer(browserMarker);
      if (latestDevice.valid) {
        ensureAnimalMarker(latestDevice.lat, latestDevice.lon);
        setText("map-caption", `Device GPS selected · ${latestDevice.lat.toFixed(6)}, ${latestDevice.lon.toFixed(6)}`);
        setText("gps-source", "Device GPS");
        if (fitMap) map.setView([latestDevice.lat, latestDevice.lon], 16);
      } else {
        if (animalMarker && map.hasLayer(animalMarker)) map.removeLayer(animalMarker);
        setText("map-caption", "Device GPS selected, but the device is reporting 0,0 / no valid GPS fix.");
        setText("gps-source", "Device GPS (no fix)");
      }
    } else {
      if (map.hasLayer(routeLine)) map.removeLayer(routeLine);
      if (animalMarker && map.hasLayer(animalMarker)) map.removeLayer(animalMarker);
      if (browserPosition) {
        ensureBrowserMarker(browserPosition.lat, browserPosition.lon);
        setText("map-caption", `Website location selected · ${browserPosition.lat.toFixed(6)}, ${browserPosition.lon.toFixed(6)} (not animal GPS)`);
        setText("gps-source", "Website/browser location");
        if (fitMap) map.setView([browserPosition.lat, browserPosition.lon], 15);
      } else {
        setText("map-caption", "Website location selected. Waiting for browser location permission / coordinates.");
        setText("gps-source", "Website location (waiting)");
      }
    }
  }
  function updateBrowserStatus(position) {
    const lat = position.coords.latitude, lon = position.coords.longitude;
    browserPosition = {lat, lon};
    setText("browser-location-status", `Website location: ${lat.toFixed(6)}, ${lon.toFixed(6)} (not animal GPS)`);
    if (selectedSource === "website") {
      renderSelectedLocation(true);
      setText("coordinates", `Website · Lat ${lat.toFixed(6)} · Lon ${lon.toFixed(6)}`);
    }
  }
  function startBrowserLocation() {
    if (!navigator.geolocation) { setText("browser-location-status", "Geolocation is not supported by this browser."); return; }
    setText("browser-location-status", "Requesting browser location permission…");
    if (browserWatchId !== null) navigator.geolocation.clearWatch(browserWatchId);
    browserWatchId = navigator.geolocation.watchPosition(updateBrowserStatus, (error) => {
      setText("browser-location-status", "Website location unavailable: " + error.message + ". Check browser permission and use HTTPS or localhost.");
    }, {enableHighAccuracy:true, timeout:15000, maximumAge:5000});
  }
  function stopBrowserLocation() {
    if (browserWatchId !== null && navigator.geolocation) { navigator.geolocation.clearWatch(browserWatchId); browserWatchId = null; }
  }
  function chooseSource(source) {
    selectedSource = source;
    const isWebsite = source === "website";
    $("location-source-toggle").checked = isWebsite;
    $("gps-source-label").classList.toggle("active", !isWebsite);
    $("web-source-label").classList.toggle("active", isWebsite);
    if (isWebsite) startBrowserLocation(); else stopBrowserLocation();
    renderSelectedLocation(true);
    if (!isWebsite) {
      setText("coordinates", latestDevice.valid ? `Device GPS · Lat ${latestDevice.lat.toFixed(6)} · Lon ${latestDevice.lon.toFixed(6)}` : "Device GPS · Latitude 0.000000 · Longitude 0.000000 (no fix)");
    } else if (browserPosition) {
      setText("coordinates", `Website · Lat ${browserPosition.lat.toFixed(6)} · Lon ${browserPosition.lon.toFixed(6)}`);
    } else setText("coordinates", "Website location · Waiting for browser coordinates…");
  }
  async function poll() {
    try {
      const response = await fetch("/api/latest", {cache:"no-store"});
      const d = await response.json();
      setConnection(!!d.connected, d.error);
      const lat = Number(d.latitude), lon = Number(d.longitude);
      latestDevice = {valid:d.gps_valid === true && validCoordinates(lat, lon), lat, lon};
      $("gps-status").dataset.valid = String(latestDevice.valid);
      setText("device-gps-coordinates", latestDevice.valid ? `Received device GPS: ${lat.toFixed(6)}, ${lon.toFixed(6)}` : `Received device GPS: ${Number.isFinite(lat)?lat.toFixed(6):"0.000000"}, ${Number.isFinite(lon)?lon.toFixed(6):"0.000000"} · no valid fix`);
      setText("gps-status", latestDevice.valid ? "GPS fix available" : "GPS unavailable (0,0)");
      if (selectedSource === "gps") setText("coordinates", latestDevice.valid ? `Device GPS · Lat ${lat.toFixed(6)} · Lon ${lon.toFixed(6)}` : "Device GPS · Latitude 0.000000 · Longitude 0.000000 (no fix)");
      else if (browserPosition) setText("coordinates", `Website · Lat ${browserPosition.lat.toFixed(6)} · Lon ${browserPosition.lon.toFixed(6)}`);
      else setText("coordinates", "Website location · Waiting for browser coordinates…");
      renderSelectedLocation(false);
      setText("movement-value", Number(d.movement) === 1 ? "Movement" : "Idle");
      setText("movement-sub", Number(d.movement) === 1 ? "Movement detected" : "No movement detected");
      setText("geofence-value", Number(d.geofencing) === 2 ? "Outside fence" : Number(d.geofencing) === 3 ? "Inside fence" : "Not initialized");
      setText("geofence-sub", Number(d.geofencing) === 2 ? "Animal is outside the configured boundary" : Number(d.geofencing) === 3 ? "Animal is within the configured boundary" : "GPS/geofence not initialized");
      setText("voltage-value", d.voltage !== undefined ? Number(d.voltage).toFixed(2) + " V" : "—");
      setText("battery-value", d.battery_percentage !== undefined ? d.battery_percentage + "%" : "—");
      $("battery-bar").style.width = Math.max(0, Math.min(100, Number(d.battery_percentage || 0))) + "%";
      setText("last-received", d.received_at || "No valid serial data");
      setText("raw-data", d.raw || d.error || "No valid serial data received.");
      setText("tracking-session", d.tracking_active ? `Active · #${d.tracking_session_id}` : "Not started");
      $("stop-btn").disabled = !d.tracking_active;
      $("start-btn").disabled = !!d.tracking_active;
    } catch (error) { setConnection(false, error.message); }
  }
  $("location-source-toggle").addEventListener("change", (event) => chooseSource(event.target.checked ? "website" : "gps"));
  $("start-btn").addEventListener("click", async () => {
    $("start-btn").disabled = true;
    try { const data = await postJson("/api/tracking/start"); setText("tracking-session", `Active · #${data.session_id}`); $("stop-btn").disabled = false; }
    catch (error) { alert(error.message); $("start-btn").disabled = false; }
  });
  $("stop-btn").addEventListener("click", async () => {
    $("stop-btn").disabled = true;
    try { const data = await postJson("/api/tracking/stop"); setText("tracking-session", data.message || "Session stopped"); $("start-btn").disabled = false; }
    catch (error) { alert(error.message); $("stop-btn").disabled = false; }
  });
  chooseSource("gps");
  poll();
  window.setInterval(poll, 1500);
})();
