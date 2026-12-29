#pragma once

// Copy to local.h for a connected build. Leave blank for offline controls.
constexpr char WIFI_SSID[] = "";
constexpr char WIFI_PASSWORD[] = "";
constexpr char BRIDGE_HOST[] = "";  // DNS name matching the server certificate
constexpr unsigned short BRIDGE_PORT = 8765;
constexpr char DEVICE_TOKEN[] = "";
constexpr char ROOT_CA[] = "";  // e.g. R"PEM(-----BEGIN CERTIFICATE----- ... )PEM"
