/**
 * Post-auth onboarding — shown after first successful Spotify login.
 * In the current navigation flow this is skipped in favour of LocationPermissionScreen,
 * but kept here for a future animated tutorial overlay (F1.5).
 */
import React from 'react';
import { View, Text, TouchableOpacity, StyleSheet, SafeAreaView } from 'react-native';
import type { OnboardingScreenProps } from '../navigation/types';

export default function OnboardingScreen({ navigation }: OnboardingScreenProps) {
  return (
    <SafeAreaView style={styles.container}>
      <View style={styles.content}>
        <Text style={styles.title}>You're connected!</Text>
        <Text style={styles.body}>
          SoundMap will now quietly pin every track you listen to on Spotify to the place where you
          heard it.{'\n\n'}
          No effort required — just live your life and we'll capture the music.
        </Text>
      </View>

      <TouchableOpacity
        style={styles.button}
        onPress={() => navigation.replace('LocationPermission')}
        accessibilityRole="button"
      >
        <Text style={styles.buttonText}>Next: Enable Location</Text>
      </TouchableOpacity>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#111',
    paddingHorizontal: 24,
    justifyContent: 'space-between',
    paddingBottom: 40,
  },
  content: {
    flex: 1,
    justifyContent: 'center',
  },
  title: {
    fontSize: 32,
    fontWeight: '800',
    color: '#fff',
    marginBottom: 20,
  },
  body: {
    fontSize: 16,
    color: '#ccc',
    lineHeight: 26,
  },
  button: {
    backgroundColor: '#1DB954',
    borderRadius: 32,
    paddingVertical: 16,
    alignItems: 'center',
  },
  buttonText: {
    color: '#fff',
    fontSize: 17,
    fontWeight: '700',
  },
});
