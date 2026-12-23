#pragma once
#include <Arduino.h>

bool faceBegin();                         // after Wire.begin()
void faceSet(const char* name);           // neutral happy calm sleepy concerned excited love listening thinking offline
const char* faceGet();
void faceUpdate();                        // call every loop; redraws at ~25 fps with blinking
void faceShowText(const String& l1, const String& l2 = "", uint32_t ms = 3000);  // status overlay
