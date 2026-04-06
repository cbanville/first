import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import type { BottomTabScreenProps } from '@react-navigation/bottom-tabs';

// ── Root stack (pre-auth) ────────────────────────────────────────────────────
export type RootStackParamList = {
  Splash: undefined;
  Onboarding: undefined;
  LocationPermission: undefined;
  Main: undefined;
};

// ── Main bottom tabs (post-auth) ─────────────────────────────────────────────
export type MainTabParamList = {
  Map: undefined;
  Trips: undefined;
  Settings: undefined;
};

// ── Screen prop types ────────────────────────────────────────────────────────
export type SplashScreenProps = NativeStackScreenProps<RootStackParamList, 'Splash'>;
export type OnboardingScreenProps = NativeStackScreenProps<RootStackParamList, 'Onboarding'>;
export type LocationPermissionScreenProps = NativeStackScreenProps<
  RootStackParamList,
  'LocationPermission'
>;
export type MapScreenProps = BottomTabScreenProps<MainTabParamList, 'Map'>;
export type TripsScreenProps = BottomTabScreenProps<MainTabParamList, 'Trips'>;
