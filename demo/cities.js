// Demo road curves for several Indian cities.
// Coordinates are approximate, placed on known bends and flyovers, and should be checked on the map.
// For real road geometry, use "Fetch live OSM curves" in the simulator (uses POST /curves/fetch).
// heading = direction of travel at the curve entry, in degrees (0 = north).
const CITIES = {
  jaipur: {
    name: "Jaipur", center: [26.9124, 75.7873], zoom: 14,
    curves: [
      { id: "JAI-1", name: "Demo bend 1 (R150)", lat: 26.9124, lon: 75.7873, heading: 0, radius_m: 150, length_m: 100, confidence: 0.9 },
      { id: "JAI-2", name: "Demo bend 2 (R110)", lat: 26.9184, lon: 75.7873, heading: 0, radius_m: 110, length_m: 90, confidence: 0.9 },
      { id: "JAI-3", name: "Demo bend 3 (R90)", lat: 26.9244, lon: 75.7873, heading: 0, radius_m: 90, length_m: 80, confidence: 0.9 },
      { id: "JAI-4", name: "Demo bend 4 (R75)", lat: 26.9304, lon: 75.7873, heading: 0, radius_m: 75, length_m: 70, confidence: 0.9 },
    ],
  },
  kolkata: {
    name: "Kolkata", center: [22.5726, 88.3639], zoom: 14,
    curves: [
      { id: "KOL-1", name: "Howrah Bridge approach", lat: 22.5851, lon: 88.3468, heading: 200, radius_m: 70, length_m: 120, confidence: 0.8 },
      { id: "KOL-2", name: "Park Street bend", lat: 22.5530, lon: 88.3530, heading: 90, radius_m: 50, length_m: 90, confidence: 0.7 },
      { id: "KOL-3", name: "EM Bypass flyover", lat: 22.5970, lon: 88.3880, heading: 45, radius_m: 180, length_m: 250, confidence: 0.8 },
    ],
  },
  mumbai: {
    name: "Mumbai", center: [19.0760, 72.8777], zoom: 13,
    curves: [
      { id: "MUM-1", name: "Marine Drive curve", lat: 18.9440, lon: 72.8230, heading: 340, radius_m: 90, length_m: 150, confidence: 0.8 },
      { id: "MUM-2", name: "Western Express flyover", lat: 19.1197, lon: 72.8464, heading: 20, radius_m: 120, length_m: 200, confidence: 0.8 },
      { id: "MUM-3", name: "Bandra-Worli Sea Link ramp", lat: 19.0290, lon: 72.8170, heading: 110, radius_m: 150, length_m: 220, confidence: 0.7 },
    ],
  },
  pune: {
    name: "Pune", center: [18.5204, 73.8567], zoom: 13,
    curves: [
      { id: "PUN-1", name: "Katraj Ghat hairpin", lat: 18.4576, lon: 73.8660, heading: 180, radius_m: 40, length_m: 80, confidence: 0.7 },
      { id: "PUN-2", name: "Nagar Road bend", lat: 18.5540, lon: 73.9030, heading: 60, radius_m: 100, length_m: 160, confidence: 0.8 },
      { id: "PUN-3", name: "Expressway downhill near Lonavala", lat: 18.7546, lon: 73.4062, heading: 270, radius_m: 200, length_m: 300, confidence: 0.8 },
    ],
  },
  bangalore: {
    name: "Bangalore", center: [12.9716, 77.5946], zoom: 13,
    curves: [
      { id: "BLR-1", name: "Silk Board junction", lat: 12.9170, lon: 77.6230, heading: 0, radius_m: 80, length_m: 140, confidence: 0.8 },
      { id: "BLR-2", name: "Outer Ring Road, Marathahalli", lat: 12.9569, lon: 77.7011, heading: 90, radius_m: 160, length_m: 240, confidence: 0.8 },
      { id: "BLR-3", name: "Hosur Road flyover", lat: 12.9100, lon: 77.6400, heading: 300, radius_m: 120, length_m: 180, confidence: 0.7 },
    ],
  },
};
