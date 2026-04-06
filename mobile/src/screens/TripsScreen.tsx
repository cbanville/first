/**
 * F4.3 — Trip list screen skeleton.
 * Full implementation in Phase 4.
 */
import React from 'react';
import { View, Text, StyleSheet, SafeAreaView } from 'react-native';

export default function TripsScreen() {
  return (
    <SafeAreaView style={styles.container}>
      <View style={styles.empty}>
        <Text style={styles.icon}>✈️</Text>
        <Text style={styles.title}>No trips yet</Text>
        <Text style={styles.body}>
          After you've travelled and listened to Spotify, SoundMap will automatically group your
          pins into trips here.
        </Text>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#111' },
  empty: { flex: 1, justifyContent: 'center', alignItems: 'center', padding: 32, gap: 12 },
  icon: { fontSize: 48 },
  title: { fontSize: 22, fontWeight: '700', color: '#fff' },
  body: { fontSize: 15, color: '#aaa', textAlign: 'center', lineHeight: 24 },
});
