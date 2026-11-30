import React, { useEffect, useMemo, useRef, useState } from "react";
import { MapContainer, TileLayer, Marker, useMapEvents, useMap } from "react-leaflet";
import L from "leaflet";

import markerIcon2x from "leaflet/dist/images/marker-icon-2x.png";
import markerIcon from "leaflet/dist/images/marker-icon.png";
import markerShadow from "leaflet/dist/images/marker-shadow.png";

delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl: markerIcon2x,
  iconUrl: markerIcon,
  shadowUrl: markerShadow,
});

function ClickToSet({ onPick }) {
  useMapEvents({
    click(e) {
      onPick({ lat: e.latlng.lat, lng: e.latlng.lng });
    },
  });
  return null;
}

function FixSize({ open, center }) {
  const map = useMap();
  useEffect(() => {
    if (!open) return;
    const t1 = setTimeout(() => map.invalidateSize(), 50);
    const t2 = setTimeout(() => map.invalidateSize(), 250);
    const t3 = setTimeout(() => {
      if (center) map.setView([center.lat, center.lng], 14, { animate: true });
    }, 300);
    return () => { clearTimeout(t1); clearTimeout(t2); clearTimeout(t3); };
  }, [open, map, center]);
  return null;
}

function haversine(a, b) {
  const R = 6371;
  const toRad = (x) => (x * Math.PI) / 180;
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const lat1 = toRad(a.lat);
  const lat2 = toRad(b.lat);
  const s =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(s));
}

export default function MapPicker({ open, onClose, onConfirm, stores = [] }) {
  const [picked, setPicked] = useState(null);
  const [myPos, setMyPos] = useState(null);

  useEffect(() => {
    if (!open) return;

    // modal ochilganda location + default pick
    if (!navigator.geolocation) {
      const c = { lat: 41.3111, lng: 69.2797 };
      setMyPos(c); setPicked(c);
      return;
    }

    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const c = { lat: pos.coords.latitude, lng: pos.coords.longitude };
        setMyPos(c);
        setPicked(c);
      },
      () => {
        const c = { lat: 41.3111, lng: 69.2797 };
        setMyPos(c); setPicked(c);
      },
      { enableHighAccuracy: true, timeout: 8000 }
    );
  }, [open]);

  const nearest = useMemo(() => {
    if (!picked || !stores.length) return null;
    let best = null;
    let bestD = 1e9;
    for (const s of stores) {
      const d = haversine(picked, s);
      if (d < bestD) {
        bestD = d;
        best = { ...s, distance_km: d };
      }
    }
    return best;
  }, [picked, stores]);

  if (!open) return null;

  return (
    <div className="mapModal">
      <div className="mapSheet">
        <div className="mapTop">
          <div className="mapTitle">Xaritada tanlash</div>
          <button className="mapClose" onClick={onClose}>×</button>
        </div>

        <div className="mapBox">
          <MapContainer
            center={[41.3111, 69.2797]}
            zoom={12}
            style={{ height: "100%", width: "100%" }}
          >
            <FixSize open={open} center={myPos} />
            <TileLayer attribution="" url="https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png" />
            <ClickToSet onPick={setPicked} />
            {picked ? <Marker position={[picked.lat, picked.lng]} /> : null}
          </MapContainer>
        </div>

        <div className="mapInfo">
          <div className="mapLine">
            Tanlangan: <b>{picked ? `${picked.lat.toFixed(5)}, ${picked.lng.toFixed(5)}` : "—"}</b>
          </div>

          <div className="mapLine">
            Do‘kon: <b>{nearest ? `${nearest.name} (~${nearest.distance_km.toFixed(1)} km)` : "—"}</b>
          </div>

          <button
            className="mapConfirm"
            disabled={!picked}
            style={{ opacity: picked ? 1 : 0.5 }}
            onClick={() => {
              if (!picked) return;
              onConfirm?.({ picked, nearest });
              onClose?.();
            }}
          >
            Tasdiqlash
          </button>
        </div>
      </div>
    </div>
  );
}
