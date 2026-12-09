#pragma once

// ─────────────────────────────────────────────────────────────
//  Wi-Fi credentials — EDIT THESE TWO LINES ONLY
//
//  Nusxa oling:
//      cp include/secrets.example.h include/secrets.h
//
//  Keyin include/secrets.h ichida SSID va parolni yozing.
//  secrets.h git'ga qo'shilmaydi (.gitignore da).
//
//  Wokwi simulyatsiyasida bu qiymatlar ishlatilmaydi — u yerda
//  build flag orqali "Wokwi-GUEST" beriladi (pastdagi #ifndef'lar
//  tufayli).
// ─────────────────────────────────────────────────────────────
#ifndef WIFI_SSID
#define WIFI_SSID     "YOUR_WIFI_SSID"
#endif

#ifndef WIFI_PASSWORD
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"
#endif
