/**
 * F1.1 + F1.2 — Splash / value prop screen with Spotify connect CTA.
 *
 * Displays the app's core value proposition and triggers the Spotify OAuth
 * PKCE flow when the user taps "Connect Spotify".
 */
import React, { useState } from 'react';
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  SafeAreaView,
  ActivityIndicator,
  Alert,
} from 'react-native';

import { useSpotifyAuth } from '../hooks/useSpotifyAuth';
import type { SplashScreenProps } from '../navigation/types';

export default function SplashScreen({ navigation }: SplashScreenProps) {
  const [error, setError] = useState<string | null>(null);

  const { promptAsync, isLoading, isReady } = useSpotifyAuth({
    onSuccess: () => {
      // Auth done — navigate to location permission step
      navigation.replace('LocationPermission');
    },
    onError: (message) => {
      setError(message);
      Alert.alert('Authentication Failed', message);
    },
  });

  return (
    <SafeAreaView style={styles.container}>
      {/* Logo / wordmark */}
      <View style={styles.hero}>
        <Text style={styles.emoji}>🎵</Text>
        <Text style={styles.title}>SoundMap</Text>
        <Text style={styles.tagline}>Your travels. Your music. Your memories.</Text>
      </View>

      {/* Value props */}
      <View style={styles.features}>
        <FeatureRow icon="📍" text="Pins every track to where you heard it — automatically" />
        <FeatureRow icon="🗺️" text="Builds a living map of your musical world" />
        <FeatureRow icon="🎧" text="Replay any trip as a Spotify playlist" />
      </View>

      {/* CTA */}
      <View style={styles.footer}>
        {error ? <Text style={styles.errorText}>{error}</Text> : null}

        <TouchableOpacity
          style={[styles.button, (!isReady || isLoading) && styles.buttonDisabled]}
          onPress={promptAsync}
          disabled={!isReady || isLoading}
          accessibilityRole="button"
          accessibilityLabel="Connect Spotify"
        >
          {isLoading ? (
            <ActivityIndicator color="#fff" />
          ) : (
            <Text style={styles.buttonText}>Connect Spotify</Text>
          )}
        </TouchableOpacity>

        <Text style={styles.disclaimer}>
          We only access your recently played tracks and playlist creation. We never control
          playback or access your private data.
        </Text>
      </View>
    </SafeAreaView>
  );
}

function FeatureRow({ icon, text }: { icon: string; text: string }) {
  return (
    <View style={styles.featureRow}>
      <Text style={styles.featureIcon}>{icon}</Text>
      <Text style={styles.featureText}>{text}</Text>
    </View>
  );
}

const SPOTIFY_GREEN = '#1DB954';

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#111',
    paddingHorizontal: 24,
  },
  hero: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    paddingTop: 48,
  },
  emoji: {
    fontSize: 64,
    marginBottom: 16,
  },
  title: {
    fontSize: 40,
    fontWeight: '800',
    color: '#fff',
    letterSpacing: -1,
  },
  tagline: {
    marginTop: 8,
    fontSize: 16,
    color: '#aaa',
    textAlign: 'center',
  },
  features: {
    flex: 1,
    justifyContent: 'center',
    gap: 20,
  },
  featureRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 16,
  },
  featureIcon: {
    fontSize: 28,
    width: 40,
    textAlign: 'center',
  },
  featureText: {
    flex: 1,
    fontSize: 15,
    color: '#ddd',
    lineHeight: 22,
  },
  footer: {
    paddingBottom: 40,
    gap: 16,
  },
  button: {
    backgroundColor: SPOTIFY_GREEN,
    borderRadius: 32,
    paddingVertical: 16,
    alignItems: 'center',
  },
  buttonDisabled: {
    opacity: 0.5,
  },
  buttonText: {
    color: '#fff',
    fontSize: 17,
    fontWeight: '700',
  },
  errorText: {
    color: '#f44',
    textAlign: 'center',
    fontSize: 14,
  },
  disclaimer: {
    color: '#666',
    fontSize: 12,
    textAlign: 'center',
    lineHeight: 18,
  },
});
