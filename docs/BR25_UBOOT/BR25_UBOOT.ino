#define POWER_CTL      D3  // Power switch
#define EXT_PULLUP     D7  // An external strong pullup resistor on D-/D+
#define JL_CLK         D2  // goes to USBDP
#define JL_DAT         D1  // goes to USBDM

bool send_usbkey() {
  pinMode(JL_CLK, OUTPUT);
  pinMode(JL_DAT, OUTPUT);

  // Send the USB key 0x16EF (0001 0110 1110 1111)
  for (uint16_t mask = 0x8000; mask; mask >>= 1) {
    digitalWrite(JL_DAT, (mask & 0x16EF) ? HIGH:LOW);
    
    digitalWrite(JL_CLK, LOW);
    delayMicroseconds(10);
    digitalWrite(JL_CLK, HIGH);
    delayMicroseconds(10);
  }

  pinMode(JL_CLK, INPUT);
  pinMode(JL_DAT, INPUT);

  // wait a bit for the levels to stabilize
  delayMicroseconds(100);

  // Check if both D- and D+ were tied low
  return (digitalRead(JL_DAT) == LOW) && (digitalRead(JL_CLK) == LOW);
  // Alternative approach: check if D+ has gone high
//return digitalRead(JL_CLK) == HIGH;
}

void setup() {
  pinMode(POWER_CTL, OUTPUT);
  digitalWrite(POWER_CTL, LOW);
  delay(1000);
  pinMode(JL_CLK, INPUT);
  pinMode(JL_DAT, INPUT);
  digitalWrite(POWER_CTL, HIGH);

  pinMode(EXT_PULLUP, INPUT);

  // Apply power to the chip
  // Enable the pullup
  pinMode(EXT_PULLUP, OUTPUT);
  digitalWrite(EXT_PULLUP, HIGH);

  // Send the key until an acknowledge is received
  while (!send_usbkey());

  // Disable the pullup
  pinMode(EXT_PULLUP, INPUT);
}

void loop() {
  delay(1000);
}