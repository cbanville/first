/**
 * F3 — Interactive Map screen.
 *
 * Phase 1 scaffold: renders the map centred on last known location and
 * shows an empty-state prompt. Pin rendering and clustering are wired up
 * but data-fetching is deferred to Phase 3.
 */
import React, { useEffect, useRef, useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  ActivityIndicator,
} from 'react-native';
import MapView, { Region } from 'react-native-maps';
import * as Location from 'expo-location';

const DEFAULT_REGION: Region = {
  latitude: 48.8566,
  longitude: 2.3522,
  latitudeDelta: 30,
  longitudeDelta: 30,
};

export default function MapScreen() {
  const mapRef = useRef<MapView>(null);
  const [region, setRegion] = useState<Region>(DEFAULT_REGION);
  const [locating, setLocating] = useState(true);

  useEffect(() => {
    Location.getLastKnownPositionAsync()
      .then((position) => {
        if (position) {
          setRegion({
            latitude: position.coords.latitude,
            longitude: position.coords.longitude,
            latitudeDelta: 5,
            longitudeDelta: 5,
          });
        }
      })
      .finally(() => setLocating(false));
  }, []);

  return (
    <View style={styles.container}>
      {locating && (
        <View style={styles.locatingBanner}>
          <ActivityIndicator size="small" color="#1DB954" />
          <Text style={styles.locatingText}>Finding your location…</Text>
        </View>
      )}

      <MapView
        ref={mapRef}
        style={styles.map}
        region={region}
        showsUserLocation
        showsMyLocationButton={false}
        mapType="standard"
        // Pins and clustering added in Phase 3
      />

      {/* Empty state overlay — hidden once pins exist */}
      <View style={styles.emptyState} pointerEvents="none">
        <Text style={styles.emptyIcon}>🎵</Text>
        <Text style={styles.emptyTitle}>Start travelling</Text>
        <Text style={styles.emptyBody}>
          Open Spotify and hit play. SoundMap will automatically pin every track to where you
          heard it.
        </Text>
      </View>

      {/* Locate-me button */}
      <TouchableOpacity
        style={styles.locateButton}
        onPress={() =>
          Location.getLastKnownPositionAsync().then((p) => {
            if (p && mapRef.current) {
              mapRef.current.animateToRegion({
                latitude: p.coords.latitude,
                longitude: p.coords.longitude,
                latitudeDelta: 0.05,
                longitudeDelta: 0.05,
              });
            }
          })
        }
        accessibilityLabel="Centre map on my location"
      >
        <Text style={styles.locateButtonText}>◎</Text>
      </TouchableOpacity>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#111' },
  map: { ...StyleSheet.absoluteFillObject },
  locatingBanner: {
    position: 'absolute',
    top: 12,
    alignSelf: 'center',
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    backgroundColor: 'rgba(0,0,0,0.75)',
    borderRadius: 20,
    paddingHorizontal: 14,
    paddingVertical: 6,
    zIndex: 10,
  },
  locatingText: { color: '#fff', fontSize: 13 },
  emptyState: {
    position: 'absolute',
    bottom: 100,
    left: 24,
    right: 24,
    backgroundColor: 'rgba(17,17,17,0.88)',
    borderRadius: 16,
    padding: 24,
    alignItems: 'center',
    gap: 8,
  },
  emptyIcon: { fontSize: 36 },
  emptyTitle: { fontSize: 18, fontWeight: '700', color: '#fff' },
  emptyBody: { fontSize: 14, color: '#aaa', textAlign: 'center', lineHeight: 20 },
  locateButton: {
    position: 'absolute',
    bottom: 180,
    right: 16,
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: 'rgba(17,17,17,0.9)',
    justifyContent: 'center',
    alignItems: 'center',
    shadowColor: '#000',
    shadowOpacity: 0.3,
    shadowRadius: 4,
    elevation: 4,
  },
  locateButtonText: { color: '#1DB954', fontSize: 22 },
});
