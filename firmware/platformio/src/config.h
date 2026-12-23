#pragma once
#if __has_include("secrets.h")
#include "secrets.h"
#else
#warning "src/secrets.h not found - using secrets.example.h (copy it and fill in your Wi-Fi + server IP)"
#include "secrets.example.h"
#endif

#define DEVICE_ID          "pocketpal-01"
#define SAMPLE_RATE        16000      // must match server config.SAMPLE_RATE
#define MAX_RECORD_S       10         // push-to-talk limit
#define MIN_RECORD_MS      400
#define MIC_SHIFT          14         // INMP441 32-bit slot -> 16-bit; lower = louder (server normalises too)
#define SPEAKER_VOLUME     180        // 0..256
#define TZ_OFFSET_S        (5 * 3600) // PKT, only used if the server time call fails
#define REMINDER_RECHIME_S 120        // repeat an unacknowledged reminder every 2 min
#define REMINDER_GIVEUP_S  600        // after 10 min log it as "missed"
#define HTTP_TIMEOUT_MS    45000

#define SERVO_CENTER       90
#define OLED_ADDR          0x3C
