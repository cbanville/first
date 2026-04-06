/**
 * F1.3 + F1.4 — Location & background permission request screen.
 *
 * Requests "Always" location permission with a plain-English explanation
 * before surfacing the system prompt, as required by both Apple App Store
 * guidelines and the PRD spec.
 */
import React, { useState } from 'react';
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  SafeAreaView,
  Alert,
  Platform,
} from 'react-native';
import * as Location from 'expo-location';
import type { LocationPermissionScreenProps } from '../navigation/types';

export default function LocationPermissionScreen({ navigation }: LocationPermissionScreenProps) {
  const [isRequesting, setIsRequesting] = useState(false);

  async function requestPermissions() {
    setIsRequesting(true);
    try {
      // Step 1: Foreground permission (required before background)
      const { status: foreground } = await Location.requestForegroundPermissionsAsync();
      if (foreground !== 'granted') {
        Alert.alert(
          'Location Required',
          'SoundMap needs location access to pin your music to places. Please enable it in Settings.',
          [{ text: 'OK' }],
        );
        setIsRequesting(false);
        return;
      }

      // Step 2: Background permission (iOS requires separate request)
      if (Platform.OS === 'ios') {
        const { status: background } = await Location.requestBackgroundPermissionsAsync();
        if (background !== 'granted') {
          // App still works with foreground-only, but background capture is limited
          Alert.alert(
            'Background Location',
            'For best results, allow "Always" location access so SoundMap can capture music while your phone is in your pocket.',
            [{ text: 'Continue anyway' }],
          );
        }
      } else {
        // Android: background permission requested together with foreground
        await Location.requestBackgroundPermissionsAsync();
      }

      // Proceed to main app
      navigation.replace('Main');
    } finally {
      setIsRequesting(false);
    }
  }

  return (
    <SafeAreaView style={styles.container}>
      <View style={styles.content}>
        <Text style={styles.icon}>📍</Text>
        <Text style={styles.title}>One more thing</Text>
        <Text style={styles.body}>
          To pin your music to the places you visit, SoundMap needs to know where you are when a
          new track plays.
        </Text>

        <View style={styles.bulletList}>
          <Bullet text="We only capture location at the moment of a play event — not continuously." />
          <Bullet text="Your location data never leaves SoundMap's servers or gets shared." />
          <Bullet text="You can delete all your data at any time from Settings." />
        </View>

        <Text style={styles.body}>
          On the next screen, please choose{' '}
          <Text style={styles.highlight}>"Always Allow"</Text> for the best experience.
        </Text>
      </View>

      <View style={styles.footer}>
        <TouchableOpacity
          style={[styles.button, isRequesting && styles.buttonDisabled]}
          onPress={requestPermissions}
          disabled={isRequesting}
          accessibilityRole="button"
        >
          <Text style={styles.buttonText}>
            {isRequesting ? 'Requesting…' : 'Enable Location Access'}
          </Text>
        </TouchableOpacity>

        <TouchableOpacity
          onPress={() => navigation.replace('Main')}
          accessibilityRole="button"
        >
          <Text style={styles.skipText}>Skip for now</Text>
        </TouchableOpacity>
      </View>
    </SafeAreaView>
  );
}

function Bullet({ text }: { text: string }) {
  return (
    <View style={styles.bulletRow}>
      <Text style={styles.bulletDot}>•</Text>
      <Text style={styles.bulletText}>{text}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#111',
    paddingHorizontal: 24,
  },
  content: {
    flex: 1,
    justifyContent: 'center',
    gap: 20,
  },
  icon: {
    fontSize: 56,
    textAlign: 'center',
  },
  title: {
    fontSize: 28,
    fontWeight: '800',
    color: '#fff',
    textAlign: 'center',
  },
  body: {
    fontSize: 15,
    color: '#ccc',
    lineHeight: 24,
    textAlign: 'center',
  },
  highlight: {
    color: '#1DB954',
    fontWeight: '700',
  },
  bulletList: {
    gap: 12,
  },
  bulletRow: {
    flexDirection: 'row',
    gap: 10,
  },
  bulletDot: {
    color: '#1DB954',
    fontSize: 16,
    marginTop: 2,
  },
  bulletText: {
    flex: 1,
    color: '#aaa',
    fontSize: 14,
    lineHeight: 22,
  },
  footer: {
    paddingBottom: 40,
    gap: 16,
    alignItems: 'center',
  },
  button: {
    backgroundColor: '#1DB954',
    borderRadius: 32,
    paddingVertical: 16,
    alignItems: 'center',
    width: '100%',
  },
  buttonDisabled: {
    opacity: 0.5,
  },
  buttonText: {
    color: '#fff',
    fontSize: 17,
    fontWeight: '700',
  },
  skipText: {
    color: '#666',
    fontSize: 14,
  },
});
