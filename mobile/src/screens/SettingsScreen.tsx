/**
 * Settings screen — Phase 1 scaffold.
 * Provides Sign Out and a placeholder for privacy/data controls.
 */
import React from 'react';
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  SafeAreaView,
  Alert,
} from 'react-native';
import { clearSession, getSupabaseToken } from '../services/tokenService';
import { EDGE_FUNCTIONS } from '../constants/spotify';

export default function SettingsScreen() {
  async function handleSignOut() {
    Alert.alert('Sign out', 'Are you sure you want to disconnect Spotify?', [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Sign out',
        style: 'destructive',
        onPress: async () => {
          await clearSession();
          // Navigator will react to session absence on next render cycle
        },
      },
    ]);
  }

  async function handleDeleteAccount() {
    Alert.alert(
      'Delete all data',
      'This will permanently delete all your plays, trips, and account data. This cannot be undone.',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Delete everything',
          style: 'destructive',
          onPress: async () => {
            try {
              const token = await getSupabaseToken();
              const res = await fetch(EDGE_FUNCTIONS.deleteAccount, {
                method: 'POST',
                headers: { Authorization: `Bearer ${token}` },
              });
              if (!res.ok) throw new Error('delete failed');
              await clearSession();
            } catch {
              Alert.alert('Error', 'Could not delete your data. Please try again.');
            }
          },
        },
      ],
    );
  }

  return (
    <SafeAreaView style={styles.container}>
      <View style={styles.section}>
        <Text style={styles.sectionTitle}>Account</Text>

        <TouchableOpacity style={styles.row} onPress={handleSignOut}>
          <Text style={styles.rowLabel}>Disconnect Spotify</Text>
          <Text style={styles.rowChevron}>›</Text>
        </TouchableOpacity>
      </View>

      <View style={styles.section}>
        <Text style={styles.sectionTitle}>Privacy & Data</Text>

        <TouchableOpacity style={styles.row}>
          <Text style={styles.rowLabel}>Privacy Policy</Text>
          <Text style={styles.rowChevron}>›</Text>
        </TouchableOpacity>

        <TouchableOpacity style={[styles.row, styles.dangerRow]} onPress={handleDeleteAccount}>
          <Text style={styles.dangerLabel}>Delete All My Data</Text>
        </TouchableOpacity>
      </View>

      <Text style={styles.version}>SoundMap MVP v1.0</Text>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#111' },
  section: {
    marginTop: 32,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderColor: '#333',
  },
  sectionTitle: {
    color: '#888',
    fontSize: 12,
    fontWeight: '600',
    textTransform: 'uppercase',
    letterSpacing: 0.8,
    marginHorizontal: 16,
    marginVertical: 8,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: 16,
    paddingVertical: 14,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderColor: '#333',
  },
  rowLabel: { color: '#fff', fontSize: 16 },
  rowChevron: { color: '#555', fontSize: 20 },
  dangerRow: { justifyContent: 'center' },
  dangerLabel: { color: '#f44', fontSize: 16 },
  version: { color: '#444', fontSize: 12, textAlign: 'center', marginTop: 40 },
});
