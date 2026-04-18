/*
 * ESP32-S3 I2C Scanner
 * Scans for I2C devices and displays their addresses
 */

#include <Wire.h>

// Define custom I2C pins for ESP32-S3
#define I2C_SDA 8  // Change to your desired SDA pin
#define I2C_SCL 9  // Change to your desired SCL pin

void setup() {
  Serial.begin(115200);
  
  // Wait for serial monitor to open
  while (!Serial) {
    delay(10);
  }
  
  Serial.println("\nI2C Scanner");
  Serial.println("===========");
  
  // Initialize I2C with custom pins
  Wire.begin(I2C_SDA, I2C_SCL);
  
  Serial.print("I2C initialized with SDA: GPIO");
  Serial.print(I2C_SDA);
  Serial.print(" SCL: GPIO");
  Serial.println(I2C_SCL);
  Serial.println();
}

void loop() {
  byte error, address;
  int deviceCount = 0;
  
  Serial.println("Scanning I2C bus...");
  
  // Scan addresses 1 to 127
  for (address = 1; address < 127; address++) {
    // Start transmission to the address
    Wire.beginTransmission(address);
    error = Wire.endTransmission();
    
    if (error == 0) {
      // Device found
      Serial.print("I2C device found at address 0x");
      if (address < 16) {
        Serial.print("0");
      }
      Serial.print(address, HEX);
      Serial.print(" (");
      Serial.print(address);
      Serial.println(")");
      
      deviceCount++;
    }
    else if (error == 4) {
      // Unknown error
      Serial.print("Unknown error at address 0x");
      if (address < 16) {
        Serial.print("0");
      }
      Serial.println(address, HEX);
    }
  }
  
  if (deviceCount == 0) {
    Serial.println("No I2C devices found\n");
  }
  else {
    Serial.print("\nFound ");
    Serial.print(deviceCount);
    Serial.println(" device(s)\n");
  }
  
  // Wait 5 seconds before next scan
  delay(5000);
}
